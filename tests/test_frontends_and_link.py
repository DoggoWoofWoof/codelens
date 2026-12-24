"""Tests for tree-sitter frontends, linking, .ipynb conversion, and .gitignore filtering."""
from __future__ import annotations

import json
import unittest

from codelens import ingest
from codelens.frontends import FRONTENDS, frontend_for
from tests.helpers import TempProject


class FrontendAndLinkTests(unittest.TestCase):
    def test_all_registered_frontends_load(self):
        for ext in FRONTENDS:
            with self.subTest(ext=ext):
                fe = frontend_for(ext)
                self.assertIsNotNone(fe, f"Missing parser/frontend for {ext}")

    def test_multilanguage_parse_and_link(self):
        nb = json.dumps({
            "cells": [
                {"cell_type": "markdown", "source": ["# Heading"]},
                {"cell_type": "code", "source": ["def nb_add(a, b):\n", "    return a + b\n"]},
            ]
        })
        tp = TempProject({
            "pypkg/math_ops.py": (
                "def mul(a: int, b: int) -> int:\n"
                "    \"\"\"Multiply two integers cleanly.\"\"\"\n"
                "    return a * b\n"
            ),
            "pypkg/app.py": (
                "from .math_ops import mul\n"
                "def run_calc(x: int) -> int:\n"
                "    return mul(x, 2)\n"
            ),
            "js/util.ts": "export function fmt(v: string): string { return v.trim(); }\n",
            "js/view.tsx": (
                "import { fmt } from './util';\n"
                "export function Card({ title }: { title: string }) {\n"
                "  return <div>{fmt(title)}</div>;\n"
                "}\n"
            ),
            "Main.java": "public class Main { public static int twice(int x) { return x * 2; } }\n",
            "calc.c": "int add_c(int a, int b) { return a + b; }\n",
            "go.mod": "module example.com/demo\n",
            "pkg/srv.go": (
                "package pkg\n"
                "type Srv struct{ Port int }\n"
                "func (s *Srv) Addr() int { return s.Port }\n"
            ),
            "Cargo.toml": "[package]\nname = \"demo_crate\"\nversion = \"0.1.0\"\n",
            "src/lib.rs": (
                "pub struct Boxed { n: i32 }\n"
                "impl Boxed { pub fn val(&self) -> i32 { self.n } }\n"
            ),
            "page.html": "<html><script>function initPage() { return 1; }</script></html>\n",
            "analysis.ipynb": nb,
        })
        self.addCleanup(tp.close)

        p = tp.project
        for rel in ("pypkg/app.py", "js/util.ts", "js/view.tsx", "Main.java", "calc.c", "pkg/srv.go", "src/lib.rs", "page.html", "analysis.ipynb"):
            self.assertIn(rel, p.facts, f"{rel} should be analysed")
        self.assertEqual(p.skipped, {})

        # Cross-file Python call link
        run_sid = tp.sid_of("run_calc", "pypkg/app.py")
        mul_sid = tp.sid_of("mul", "pypkg/math_ops.py")
        callees = {e.dst for e in p.linker.out[run_sid] if e.conf > 0}
        self.assertIn(mul_sid, callees)

        # Cross-file TS -> TSX call link and JSX component detection
        card_sid = tp.sid_of("Card", "js/view.tsx")
        fmt_sid = tp.sid_of("fmt", "js/util.ts")
        self.assertIn(fmt_sid, {e.dst for e in p.linker.out[card_sid]})
        self.assertEqual(p.symbol(card_sid).kind, "component")

        # Go receiver param and Rust self param parsed properly
        addr_fn = p.function(tp.sid_of("Addr", "pkg/srv.go"))[1]
        self.assertEqual(addr_fn.params[0].kind, "self")
        val_fn = p.function(tp.sid_of("val", "src/lib.rs"))[1]
        self.assertEqual(val_fn.params[0].kind, "self")

        # Notebook cell converted cleanly to Python symbols
        nb_sid = tp.sid_of("nb_add", "analysis.ipynb")
        self.assertEqual(p.symbol(nb_sid).lang, "python")
        converted = ingest.read_source(tp.root, "analysis.ipynb")
        self.assertIn("# %% [cell 1]", converted)
        self.assertIn("def nb_add", converted)

    def test_gitignore_filtering(self):
        names = [
            "app.py",
            "secret.log",
            "sub/build.log",
            "sub/keep.py",
            "sub/tmp.py",
            ".gitignore",
            "sub/.gitignore",
        ]
        ignores = {
            ".gitignore": "*.log\n",
            "sub/.gitignore": "*.py\n!keep.py\n",
        }
        kept = ingest.unignored(names, ignores)
        self.assertIn("app.py", kept)
        self.assertIn("sub/keep.py", kept)
        self.assertNotIn("secret.log", kept)
        self.assertNotIn("sub/build.log", kept)
        self.assertNotIn("sub/tmp.py", kept)

    def test_heavy_dump_dir_filtered_and_small_kept(self):
        small = ["src/a.py", "src/b.py", "src/c.py", "outputs/helper.py"]
        out_small, more_small = ingest.choose(small, lambda _: 10)
        self.assertIn("outputs/helper.py", [p for p, _ in out_small])
        self.assertNotIn("outputs", more_small)

        heavy = ["src/a.py", "src/b.py", "src/c.py"] + [f"outputs/run_{i}/snap.py" for i in range(ingest.DUMP_THRESHOLD + 5)]
        out_heavy, more_heavy = ingest.choose(heavy, lambda _: 10)
        kept_paths = [p for p, _ in out_heavy]
        self.assertIn("src/a.py", kept_paths)
        self.assertFalse(any(p.startswith("outputs/") for p in kept_paths))
        self.assertEqual(more_heavy.get("outputs"), ingest.DUMP_THRESHOLD + 5)

        tp = TempProject({"index.html": "<html><script>function boot() { return 1; }</script></html>\n"})
        self.addCleanup(tp.close)
        from codelens.passes.tour import entry_points
        doors = entry_points(tp.project)
        self.assertTrue(any(d["path"] == "index.html" for d in doors))

    def test_sibling_duplicate_subtrees_and_new_dispatch_links(self):
        snap_names = [f"v1/mod_{i}.py" for i in range(12)] + [f"v1/doc_{i}.md" for i in range(10)]
        dup_names = [f"v2/mod_{i}.py" for i in range(12)] + [f"v2/doc_{i}.md" for i in range(10)]
        real_names = ["src/core.py", "src/api.py", "src/utils.py"]
        out, more = ingest.choose(real_names + snap_names + dup_names, lambda _: 10)
        kept = [p for p, _ in out]
        self.assertIn("src/core.py", kept)
        self.assertTrue(any(p.startswith("v1/") for p in kept))
        self.assertFalse(any(p.startswith("v2/") for p in kept))
        self.assertEqual(more.get("v2"), 22)

        from codelens import api
        tp = TempProject({
            "tables.py": (
                "def op_a(x): return x + 1\n"
                "def op_b(x): return x + 2\n"
                "OPS = {'a': op_a, 'b': op_b}\n"
                "def dispatch_op(k, x): return OPS[k](x)\n"
            ),
            "bus.js": (
                "function onDone(d) { return d; }\n"
                "export function setup(b) { b.on('done', onDone); }\n"
                "export function finish(b, v) { b.emit('done', v); }\n"
            ),
            "deps.py": (
                "from fastapi import FastAPI, Depends\n"
                "app = FastAPI()\n"
                "def get_db(): return 'db'\n"
                "@app.get('/x')\n"
                "def endpoint(db=Depends(get_db)): return [db]\n"
            ),
        })
        self.addCleanup(tp.close)
        p = tp.project

        # Dispatch table targets resolve cleanly
        disp_sym = json.loads(api.answer(p.id, "symbol", {"sid": tp.sid_of("dispatch_op", "tables.py")}))
        self.assertTrue(any({"op_a", "op_b"} <= {m["name"] for m in c.get("impls", [])} for c in disp_sym["callees"]))
        disp_jrn = json.loads(api.answer(p.id, "journey", {"from": tp.sid_of("dispatch_op", "tables.py")}))
        self.assertTrue(any({"op_a", "op_b"} <= {c["name"] for c in st.get("candidates", [])} for st in disp_jrn["journey"]["steps"]))

        # Event emitter links emit('done') -> onDone
        fin_sid = tp.sid_of("finish", "bus.js")
        self.assertIn("onDone", [p.linker.symbols[e.dst].name for e in p.linker.out.get(fin_sid, ())])

        # FastAPI Depends links endpoint -> get_db
        ep_sid = tp.sid_of("endpoint", "deps.py")
        self.assertIn("get_db", [p.linker.symbols[e.dst].name for e in p.linker.out.get(ep_sid, ())])


if __name__ == "__main__":
    unittest.main()
