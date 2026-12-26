"""Ask: a symptom question is answered with the code that decides it, on any repository."""
from __future__ import annotations

import unittest

from codelens.passes.ask import ask, ask_brief, is_question
from tests.helpers import TempProject


class AskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tp = TempProject({
            "reports/runner.py": ('"""Builds a report: asks the model, then the warehouse."""\n'
                                  'import httpx\nfrom anthropic import Anthropic\n\nclient = Anthropic()\n\n'
                                  'async def build(q):\n    msg = client.messages.create(model="claude-haiku-4-5", max_tokens=4000, messages=[q])\n'
                                  '    async with httpx.AsyncClient() as c:\n        r = await c.get("https://warehouse.example/q")\n'
                                  '    try:\n        return r.json()\n    except Exception:\n        pass\n'),
            "reports/cache.py": "from functools import lru_cache\n\n@lru_cache(maxsize=64)\ndef kept(k):\n    return k\n",
            "web/MapCanvas.tsx": "export function MapCanvas() {\n  const [loading, setLoading] = useState(true);\n  fetch('/api/pins').then(r => r.json()).catch(() => null);\n  return null;\n}\n",
        })
        cls.p = cls.tp.project

    @classmethod
    def tearDownClass(cls):
        cls.tp.close()

    def test_a_plain_word_is_not_a_question(self):
        self.assertFalse(is_question("atlas"))
        self.assertTrue(is_question("make reports cheaper"))

    def test_cost_finds_the_model_options_and_the_library_knobs(self):
        o = ask(self.p, "make the reports cheaper")
        self.assertEqual(o["topic"], "reports")
        self.assertIn("cost", o["symptoms"])
        model = next(l for l in o["levers"] if l["id"] == "model")
        self.assertTrue(any(h["path"] == "reports/runner.py" and "max_tokens" in h["text"] for h in model["hits"]))
        lib = next(l for l in o["libs"] if l["pkg"] == "anthropic")
        self.assertIn("Anthropic", lib["names"])
        self.assertIn("max_tokens=4000", ask_brief(self.p, "make the reports cheaper"))

    def test_a_question_names_a_cause_in_its_own_words(self):
        from codelens.passes.ask import causes_of, is_question
        for q, want in (("why is there a race in the uploader", ["race"]),
                        ("why does it crash with cannot read properties of undefined", ["null"]),
                        ("why are accents garbled in the export", ["encoding"]),
                        ("the date is off by one day after DST", ["off by one", "time zone"]),
                        ("none of the rows show", []), ("concurrent uploads are slow", [])):
            self.assertEqual(causes_of(q), want, q)
        self.assertTrue(is_question("why is there a race in the uploader"))    # a cause alone makes it a question

    def test_a_leak_question_looks_at_what_is_opened_and_kept(self):
        o = ask(self.p, "why does memory keep growing in the map")
        self.assertEqual(o["symptoms"], ["leaks"])
        self.assertEqual([l["id"] for l in o["levers"]], ["swallow"])    # the levers for leaks that the map has
        self.assertEqual(ask(self.p, "why does memory keep growing in the reports")["levers"][0]["id"], "cache")

    def test_hang_points_at_a_call_with_no_time_limit_and_a_dropped_error(self):
        o = ask(self.p, "why does the report hang forever")
        whys = {(s["path"], s["why"].split()[0]) for s in o["suspects"]}
        self.assertIn(("reports/runner.py", "leaves"), whys)
        self.assertIn(("reports/runner.py", "catches"), whys)

    def test_a_short_word_matches_part_of_a_file_name(self):
        o = ask(self.p, "why is the map slow")
        self.assertEqual(o["topic"], "map")
        self.assertIn("web/MapCanvas.tsx", {h["path"] for l in o["levers"] for h in l["hits"]})


if __name__ == "__main__":
    unittest.main()
