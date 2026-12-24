"""Explain it back: a cause chain is checked against the code, and verdicts are remembered across projects."""
from __future__ import annotations

import os
import tempfile
import unittest

from codelens.passes import explainback as eb
from codelens.passes.ask import ask
from tests.helpers import TempProject


class ExplainBackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.TemporaryDirectory()
        os.environ["CODELENS_HOME"] = cls.home.name
        cls.tp = TempProject({
            "src/map/load.ts": ("import { draw } from './draw';\n"
                                "export async function loadPins() {\n"
                                "  const centres = await fetch('/api/zip').then(r => r.json()).catch(() => null);\n"
                                "  return draw(centres);\n}\n"),
            "src/map/draw.ts": "export function draw(centres) {\n  const pending = centres == null;\n  return pending ? [] : centres;\n}\n",
            "src/other.ts": "export const unrelated = 1;\n",
        })
        cls.p = cls.tp.project

    @classmethod
    def tearDownClass(cls):
        cls.tp.close()
        os.environ.pop("CODELENS_HOME", None)
        cls.home.cleanup()

    def chain(self, text, exp="log centres at src/map/load.ts:3", wi="if the cause were wrong the pins would draw after a slow read"):
        return eb.check_chain(self.p, {"chain": text, "experiment": exp, "whatif": wi, "q": "why is the map empty"})

    def test_a_chain_that_holds_in_the_code(self):
        R = self.chain("src/map/load.ts:3 the zip fetch fails and catch returns null for centres\n"
                       "src/map/draw.ts:2 pending is true because centres is null")
        self.assertTrue(R["done"], R)
        self.assertEqual(R["steps"][1]["link"], "one imports the other")

    def test_words_not_on_the_line_and_a_missing_link_are_refused(self):
        R = self.chain("src/map/load.ts:3 the websocket times out\nsrc/other.ts:1 unrelated is one")
        self.assertFalse(R["done"])
        self.assertIn("read it again", R["steps"][0]["why"][0])
        self.assertTrue(any("add the step between" in w for w in R["steps"][1]["why"]))

    def test_no_experiment_no_finish(self):
        R = self.chain("src/map/load.ts:3 catch returns null for centres\nsrc/map/draw.ts:2 pending is true", exp="I think so", wi="")
        self.assertFalse(R["done"])
        self.assertEqual(len(R["gaps"]), 2)

    def test_verdicts_hide_a_form_and_patterns_are_looked_for(self):
        text = "}).catch(() => null);"
        for _ in range(3):
            eb.verdict({"lens": "swallow", "text": text, "verdict": "not"})
        self.assertTrue(eb.muted(eb.load(), "swallow", ".then(r => r.json()).catch(() => null);") or eb.muted(eb.load(), "swallow", text))
        self.assertTrue(eb.teach({"lens": "drawing", "pattern": r"\bdraw\(", "note": "where pins are drawn"})["ok"])
        o = ask(self.p, "why is the map slow")
        self.assertIn("drawing", {lv["id"] for lv in o["levers"]})
        self.assertGreaterEqual(o["learned"]["verdicts"], 3)
        self.assertTrue(os.path.exists(os.path.join(self.home.name, "learned.json")))


if __name__ == "__main__":
    unittest.main()
