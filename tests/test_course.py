"""The Course pass: generated files, the authors' rules, to-do tasks, and the modules built from them."""
from __future__ import annotations

import json
import unittest

from codelens import api
from codelens.passes.course import course, generated, generated_groups, rules, tasks
from codelens.passes.tour import is_test, reading_list
from tests.helpers import TempProject


class CourseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tp = TempProject({
            "package.json": json.dumps({"name": "shop", "scripts": {"gen": "python tools/make_screens.py", "test": "jest"}}),
            "README.md": "# Shop\n\nA small shop.\n\n    npm install\n    npm test\n",
            "AGENTS.md": "# Rules\n\n- Never edit `src/screens/` by hand: run **npm run gen**.\n- Always run the tests before you push.\n- This line is just a note.\n",
            "TODO.md": "# Now\n\n- [ ] Add a refund button to the cart page\n- [x] Already finished thing here\n\n# Done\n\n- An old item that is finished\n",
            "tools/make_screens.py": "def main():\n    pass\n\nif __name__ == '__main__':\n    main()\n",
            "src/screens/cart.ts": "// Generated from design/cart.html by tools/make_screens.py. Do not edit.\nexport function Cart() { return 1; }\n",
            "design/cart.html": "<div>cart</div>\n",
            "src/price.ts": "import { Cart } from './screens/cart';\n// TODO: round to cents before adding tax\nexport function total(a: number) { return a + Cart(); }\n",
            "src/__tests__/price.test.ts": "import { total } from '../price';\ntest('t', () => expect(total(1)).toBe(2));\n",
            "__mocks__/expo-audio.ts": "export const AudioModule = {};\n",
        })
        cls.p = cls.tp.project

    @classmethod
    def tearDownClass(cls):
        cls.tp.close()

    def test_generated_files_are_found_with_their_source_and_command(self):
        self.assertIn("src/screens/cart.ts", generated(self.p))
        g = generated_groups(self.p)[0]
        self.assertEqual(g["sources"], ["design/cart.html"])
        self.assertEqual(g["tools"], ["tools/make_screens.py"])
        self.assertEqual(g["remake"], "npm run gen")

    def test_generated_and_mock_files_leave_the_reading_list(self):
        paths = [r["path"] for r in reading_list(self.p)]
        self.assertNotIn("src/screens/cart.ts", paths)
        self.assertTrue(is_test("__mocks__/expo-audio.ts"))
        self.assertIn("src/price.ts", paths)

    def test_rules_come_from_the_guide_files(self):
        r = rules(self.p)
        texts = [x["text"] for x in r["rules"]]
        self.assertTrue(any(t.startswith("Never edit") and "**" not in t for t in texts))
        self.assertTrue(any(t.startswith("Always run the tests") for t in texts))
        self.assertFalse(any("just a note" in t for t in texts))

    def test_tasks_carry_their_tests_and_open_items_skip_done_ones(self):
        t = tasks(self.p)
        code = t["code"][0]
        self.assertEqual((code["path"], code["kind"]), ("src/price.ts", "TODO"))
        self.assertIn("src/__tests__/price.test.ts", code["tests"])
        self.assertEqual(code["fn"], "total")
        notes = [n["text"] for n in t["notes"]]
        self.assertIn("Add a refund button to the cart page", notes)
        self.assertFalse(any("finished" in n for n in notes))

    def test_course_has_modules_in_order_with_days_and_goals(self):
        c = course(self.p)
        ids = [m["id"] for m in c["modules"]]
        self.assertEqual(ids, ["rules", "doors", "shapes", "layers", "flows", "edges", "change", "capstone"])
        self.assertTrue(all(m["goal"] and m["recall"] and m["check"] and m["minutes"] > 0 for m in c["modules"]))
        self.assertGreaterEqual(c["days"], 1)
        self.assertEqual(json.loads(api.answer(self.p.id, "course", {}))["ngenerated"], 1)


if __name__ == "__main__":
    unittest.main()
