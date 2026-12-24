"""Tests for Walk it interpreter (walkit.py + evaluator.py) across supported languages and edge cases."""
from __future__ import annotations

import json
import unittest

from codelens import api
from codelens.passes.walkit import walk as walk_it
from tests.helpers import TempProject


class WalkItTests(unittest.TestCase):
    def test_python_methods_kwonly_loops_recursion_env_and_notebook(self):
        nb = json.dumps({
            "cells": [
                {"cell_type": "code", "source": ["def cell_fn(n):\n", "    return n + 10\n"]},
            ]
        })
        tp = TempProject({
            "py_walk.py": (
                "import os\n\n"
                "class Box:\n"
                "    kind = 'box'\n"
                "    def __init__(self, size: int):\n"
                "        self.size = size\n"
                "    def scaled(self, factor: int) -> int:\n"
                "        return self.size * factor\n"
                "    @classmethod\n"
                "    def make_kind(cls):\n"
                "        return cls.kind\n"
                "    @staticmethod\n"
                "    def tag(name: str) -> str:\n"
                "        return name.upper()\n\n"
                "def kw_and_loops(xs, *, loud=False):\n"
                "    key = os.environ['API_KEY']\n"
                "    total = 0\n"
                "    for x in xs:\n"
                "        total += 1\n"
                "    i = 0\n"
                "    while i < 4:\n"
                "        i += 1\n"
                "    return [key, loud, len(xs), total]\n\n"
                "class Node:\n"
                "    pass\n\n"
                "def rec_walk(n):\n"
                "    if isinstance(n, Node):\n"
                "        return rec_walk(n.next)\n"
                "    return 1\n"
            ),
            "nb.ipynb": nb,
        })
        self.addCleanup(tp.close)
        p = tp.project

        # __init__ runs directly with user input (no setup instantiation noise)
        r_init = walk_it(p, tp.sid_of("__init__", "py_walk.py"), {"size": "7"})
        self.assertIsNone(r_init["stopped"])
        self.assertEqual(r_init["calls"], [])
        self.assertIn("Box {size: 7}", r_init["self"] or "")
        steps_line = [st["line"] for st in r_init["steps"]]
        self.assertEqual(len(steps_line), len(set(steps_line)), "__init__ should not run twice")

        # Instance method gets object made by __init__ with setup calls segregated
        r_scaled = walk_it(p, tp.sid_of("scaled", "py_walk.py"), {"factor": "3"})
        self.assertIsNotNone(r_scaled["self"])
        self.assertIsNone(r_scaled["stopped"])

        # @classmethod receives class (Cls) and @staticmethod runs without instantiating self
        r_cls = walk_it(p, tp.sid_of("make_kind", "py_walk.py"))
        self.assertEqual(r_cls["returns"], '"box"')
        r_static = walk_it(p, tp.sid_of("tag", "py_walk.py"), {"name": '"ok"'})
        self.assertEqual(r_static["returns"], '"OK"')
        self.assertIsNone(r_static["self"])

        # kwonly argument binding + os.environ['API_KEY'] + for/while loop took/again
        r_kw = walk_it(p, tp.sid_of("kw_and_loops", "py_walk.py"), {"loud": "true"})
        self.assertIn("env", {c["group"] for c in r_kw["calls"]})
        self.assertIn("true", r_kw["returns"].lower())
        loop_steps = [st for st in r_kw["steps"] if st["kind"] == "loop"]
        self.assertEqual(len(loop_steps), 2)
        self.assertTrue(all(st.get("took") is True for st in loop_steps))
        self.assertTrue(any(st.get("again", 0) > 0 for st in r_kw["steps"]), "while loop should record 'again' repetitions")

        # isinstance(stub, Node) recursion guard prevents hitting MAX_DEPTH
        r_rec = walk_it(p, tp.sid_of("rec_walk", "py_walk.py"))
        self.assertIsNone(r_rec["stopped"])
        self.assertEqual(r_rec["returns"], "1")

        # Notebook function reads converted Python source rather than JSON
        r_nb = walk_it(p, tp.sid_of("cell_fn", "nb.ipynb"), {"n": "5"})
        self.assertEqual(r_nb["returns"], "15")
        self.assertIn("return n + 10", [st["text"] for st in r_nb["steps"]])

    def test_js_shapes_callbacks_jsx_and_go_rust(self):
        tp = TempProject({
            "mod.js": (
                "export function cleanLines(text, users, db) {\n"
                "  const helper = () => 1;\n"
                "  const tok = process.env.API_TOKEN;\n"
                "  const dyn = process.env['DYN_FLAG'];\n"
                "  const lines = text.split('\\n');\n"
                "  const names = users.map(u => u.name);\n"
                "  db.transaction(tx => { tx.save(tok); });\n"
                "  return [lines, names, dyn];\n"
                "}\n"
            ),
            "comp.jsx": (
                "export function Panel({ user, items }) {\n"
                "  return <section title={user.title}>{items.map(it => <span key={it.id} />)}</section>;\n"
                "}\n"
            ),
            "go.mod": "module example.com/app\n",
            "main.go": (
                "package main\n"
                "import \"os\"\n"
                "type Store struct{}\n"
                "func (s *Store) Get(key string) string {\n"
                "    addr := os.Getenv(\"ADDR\")\n"
                "    return addr\n"
                "}\n"
            ),
            "Cargo.toml": "[package]\nname = \"app\"\nversion = \"0.1.0\"\n",
            "src/lib.rs": (
                "use std::env;\n"
                "pub struct Cfg{}\n"
                "impl Cfg {\n"
                "    pub fn port() -> String { env::var(\"PORT\").unwrap() }\n"
                "}\n"
            ),
        })
        self.addCleanup(tp.close)
        p = tp.project

        r_js = walk_it(p, tp.sid_of("cleanLines", "mod.js"))
        self.assertIsNone(r_js["stopped"])
        # No empty function decl steps emitted
        self.assertFalse(any(st["kind"] == "function" for st in r_js["steps"]))
        # Env reads
        env_calls = [c["name"] for c in r_js["calls"] if c["group"] == "env"]
        self.assertTrue(any("API_TOKEN" in n for n in env_calls))
        self.assertTrue(any("DYN_FLAG" in n or "process.env" in n for n in env_calls))
        # Callback tx.save inside db.transaction was walked and noted
        self.assertTrue(any("save" in c["name"] for c in r_js["calls"]))
        # Shape accuracy: text stayed text (not list!), users got [].name
        shapes = {s["label"]: s["fields"] for s in r_js["shapes"]}
        text_fields = shapes.get("text", [])
        self.assertTrue(text_fields and text_fields[0]["is"] == "text")
        users_fields = shapes.get("users", [])
        self.assertTrue(any(f["at"].endswith("name") and "[]" in f["at"] for f in users_fields))

        # JSX expressions evaluated inside Panel
        r_jsx = walk_it(p, tp.sid_of("Panel", "comp.jsx"))
        self.assertIn("<section>", r_jsx["returns"])
        jsx_shapes = {f["at"] for s in r_jsx["shapes"] for f in s["fields"]}
        self.assertTrue(any("title" in a for a in jsx_shapes))
        self.assertTrue(any("id" in a for a in jsx_shapes))

        # Go receiver param s does NOT consume positional arg 'key'
        r_go = walk_it(p, tp.sid_of("Get", "main.go"), {"key": '"abc"'})
        self.assertEqual(len(r_go["params"]), 1)
        self.assertEqual(r_go["params"][0]["name"], "key")
        self.assertTrue(r_go["params"][0]["given"])
        self.assertIn("env", {c["group"] for c in r_go["calls"]})

        # Rust static method works and classifies env::var under env
        r_rs = walk_it(p, tp.sid_of("port", "src/lib.rs"))
        self.assertIsNone(r_rs["stopped"])
        self.assertIn("env", {c["group"] for c in r_rs["calls"]})

    def test_budget_reasons_and_api_validation(self):
        tp = TempProject({
            "limits.py": (
                "def deep(n):\n"
                "    return deep(n)\n\n"
                "def big_list(x):\n"
                "    xs = [1]\n"
                "    for _ in range(25):\n"
                "        xs.extend(xs)\n"
                "    return xs\n\n"
                "def fine(x):\n"
                "    return x\n"
            ),
        })
        self.addCleanup(tp.close)
        p = tp.project

        r_deep = walk_it(p, tp.sid_of("deep", "limits.py"))
        self.assertIn("too deep", r_deep["stopped"])

        r_big = walk_it(p, tp.sid_of("big_list", "limits.py"))
        self.assertIn("list grew larger", r_big["stopped"])

        # api.answer rejects malformed inputs/flips with Stop(422)
        with self.assertRaises(api.Stop) as ctx:
            api.answer(p.id, "walk", {}, {"sid": tp.sid_of("fine", "limits.py"), "inputs": "bad"})
        self.assertEqual(ctx.exception.status, 422)

    def test_while_true_unknown_read_loop_exits_cleanly(self):
        tp = TempProject({
            "stream.py": (
                "def hash_file(sock, hasher):\n"
                "    total = 0\n"
                "    while True:\n"
                "        chunk = sock.recv(4096)\n"
                "        if not chunk:\n"
                "            break\n"
                "        hasher.update(chunk)\n"
                "        total += len(chunk)\n"
                "    return total\n"
            ),
        })
        self.addCleanup(tp.close)
        r = walk_it(tp.project, tp.sid_of("hash_file", "stream.py"))
        self.assertIsNone(r["stopped"])
        self.assertIn("recv", [c["name"].split(".")[-1] for c in r["calls"]])


if __name__ == "__main__":
    unittest.main()
