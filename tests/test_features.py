"""The Features pass and the tutor brief: requests grouped into features and traced to the screen that sets them going."""
from __future__ import annotations

import json
import unittest

from codelens import api
from codelens.passes.course import rules
from codelens.passes.features import features
from codelens.passes.tutor import tutor
from tests.helpers import TempProject


class FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tp = TempProject({
            "package.json": json.dumps({"name": "shop", "scripts": {"test": "jest"}}),
            "AGENTS.md": "# Rules\n\nThe files in src/gen are written by a tool.\nNever edit them by hand.\n",
            # the sender, reached by the screen only through a name on an object (the linker cannot follow it)
            "src/data/notes.ts": ("export async function readNotes(id: string) { return fetch(`/api/notes/${id}`); }\n"
                                  "export async function saveNote(id: string, text: string) { return fetch(`/api/notes/${id}`, { method: 'POST', body: text }); }\n"),
            "src/data/wire.ts": "import { readNotes, saveNote } from './notes';\nexport const service: any = {};\nexport function wire() {\n  service.notes = (id) => readNotes(id);\n  service.save = saveNote;\n}\n",
            "src/model.ts": "import { service } from './data/wire';\nexport class Model {\n  loadNotes(id: string) {\n    return service.notes(id);\n  }\n  hand() { return { showNotes: (id) => this.loadNotes(id) }; }\n}\n",
            "src/screens/NotesScreen.tsx": "export function NotesScreen({ m }) {\n  return <button onClick={m.showNotes}>Notes</button>;\n}\n",
            "src/data/__tests__/notes.test.ts": "import { readNotes } from '../notes';\ntest('n', () => expect(readNotes).toBeTruthy());\n",
        })
        cls.p = cls.tp.project
        cls.f = features(cls.p)

    @classmethod
    def tearDownClass(cls):
        cls.tp.close()

    def notes(self):
        return next(f for f in self.f["features"] if f["id"] == "notes")

    def test_requests_are_grouped_by_what_they_ask_for(self):
        f = self.notes()
        self.assertEqual({(e["method"], e["url"].split("?")[0]) for e in f["endpoints"]} >= {("POST", "/api/notes/:x")}, True)
        self.assertEqual(f["writes"], 1)
        self.assertEqual(f["main"], "src/data/notes.ts")

    def test_a_name_on_an_object_is_followed_to_the_code_and_the_screen(self):
        via = self.notes()["via"]
        load = next(v for v in via if v["to"] == "readNotes")
        self.assertEqual((load["via"], load["path"], load["fn"]), ("service.notes", "src/model.ts", "loadNotes"))
        self.assertEqual(load["set"], "src/data/wire.ts:4")
        self.assertIn("src/screens/NotesScreen.tsx", load["shown"])     # through the key `showNotes` it is handed out under

    def test_the_test_named_after_the_file_comes_first(self):
        self.assertEqual(self.notes()["tests"][0], "src/data/__tests__/notes.test.ts")

    def test_a_rule_keeps_the_sentence_that_says_what_it_is_about(self):
        texts = [r["text"] for r in rules(self.p)["rules"]]
        self.assertTrue(any(t.startswith("The files in src/gen") and "Never edit them" in t for t in texts), texts)

    def test_the_tutor_brief_cites_lines_and_builds_up(self):
        md = tutor(self.p)["markdown"]
        self.assertIn("### notes", md)
        self.assertIn("src/data/wire.ts:4", md)
        self.assertIn("Smallest version", md)
        self.assertIn("What if", md)
        self.assertEqual(json.loads(api.answer(self.p.id, "tutor", {}))["markdown"], md)
        self.assertEqual(json.loads(api.answer(self.p.id, "features", {}))["count"], self.f["count"])


if __name__ == "__main__":
    unittest.main()
