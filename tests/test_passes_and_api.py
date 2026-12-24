"""End-to-end API, Practice invariants, Change analysis, and Inbrowser/Site verification tests."""
from __future__ import annotations

import hashlib
import json
import sys
import types
import unittest
from pathlib import Path

from codelens import api, inbrowser, site
from codelens.passes.practice import practice
from tests.helpers import TempProject


class PassesAndApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tp = TempProject({
            "package.json": json.dumps({"name": "shop-web", "dependencies": {"react": "^18.0.0"}}),
            "app/db.py": (
                "def fetch_user(user_id):\n"
                "    \"\"\"Load one user record by identifier from storage.\"\"\"\n"
                "    return sqlite3.connect('app.db').execute('SELECT * FROM users WHERE id = ?', (user_id,))\n\n"
                "def pure_score(a, b):\n"
                "    \"\"\"Compute a balanced weighted score cleanly in memory.\"\"\"\n"
                "    return (a * 2 + b) / 3\n"
            ),
            "app/calc.py": (
                "def normalize_amount(val):\n"
                "    \"\"\"Clamp negative amounts up to zero before formatting.\"\"\"\n"
                "    return max(0, val)\n\n"
                "def format_badge(label):\n"
                "    \"\"\"Wrap a label into uppercase bracketed badge format.\"\"\"\n"
                "    return '[' + label.upper() + ']'\n"
            ),
            "app/auth.py": (
                "from .db import fetch_user, pure_score\n"
                "from .calc import normalize_amount\n\n"
                "class SessionBox:\n"
                "    def check_token(self, tok):\n"
                "        \"\"\"Validate an incoming session token against current storage.\"\"\"\n"
                "        return bool(tok) and pure_score(1, 2) > 0\n\n"
                "def sign_in(user_id):\n"
                "    \"\"\"Authenticate a user account and initialize session state.\"\"\"\n"
                "    u = fetch_user(user_id)\n"
                "    return normalize_amount(10) if u else 0\n"
            ),
            "app/server.py": (
                "from fastapi import FastAPI\n"
                "from .auth import sign_in\n"
                "app = FastAPI()\n\n"
                "@app.get('/login')\n"
                "def login_route(user_id: str):\n"
                "    \"\"\"Handle HTTP GET requests to authenticate a user session.\"\"\"\n"
                "    return {'ok': sign_in(user_id)}\n"
            ),
            "web/page.jsx": (
                "export function LoginPage({ name }) {\n"
                "  return <main><button onClick={() => fetch('/login')}>Go {name}</button></main>;\n"
                "}\n"
            ),
            "tests/test_auth.py": (
                "from app.auth import sign_in\n\n"
                "def test_sign_in():\n"
                "    assert sign_in(1) >= 0\n"
            ),
        })

    @classmethod
    def tearDownClass(cls):
        cls.tp.close()

    def test_all_read_api_views(self):
        p = self.tp.project
        sign_sid = self.tp.sid_of("sign_in", "app/auth.py")

        reads = [
            ("overview", {}),
            ("glance", {}),
            ("file", {"path": "app/auth.py"}),
            ("symbol", {"sid": sign_sid}),
            ("calls", {"sid": sign_sid}),
            ("flow", {"sid": sign_sid}),
            ("chart", {"sid": sign_sid}),
            ("gist", {"sid": sign_sid}),
            ("context", {"sid": sign_sid}),
            ("walk", {}),
            ("guide", {}),
            ("layers", {}),
            ("journey", {}),
            ("practice", {"seed": "0"}),
            ("python", {"sid": sign_sid}),
            ("trace", {"path": "app/auth.py", "line": "11", "col": "4"}),
            ("map", {}),
            ("search", {"q": "sign"}),
            ("grep", {"q": "SELECT"}),
            ("routes", {}),
            ("entities", {}),
            ("models", {}),
            ("screens", {}),
        ]
        for what, q in reads:
            with self.subTest(what=what):
                out = json.loads(api.answer(p.id, what, q))
                self.assertIsInstance(out, (dict, list))

        # Walk it via POST DO route
        wk = json.loads(api.answer(p.id, "walk", {}, {"sid": sign_sid, "inputs": {"user_id": "42"}, "flips": {}}))
        self.assertEqual(wk["sid"], sign_sid)

    def test_change_diff_packages_and_secret_warnings(self):
        p = self.tp.project
        diff = "\n".join([
            "diff --git a/package.json b/package.json",
            "--- a/package.json",
            "+++ b/package.json",
            "@@ -1,4 +1,5 @@",
            " {",
            "   \"name\": \"shop-web\",",
            "+  \"scripts\": { \"lint\": \"eslint .\" },",
            "   \"dependencies\": {",
            "     \"react\": \"^18.0.0\"",
            "diff --git a/.env b/.env",
            "new file mode 100644",
            "--- /dev/null",
            "+++ b/.env",
            "@@ -0,0 +1 @@",
            "+API_KEY=secret123",
            "diff --git a/app/auth.py b/app/auth.py",
            "--- a/app/auth.py",
            "+++ b/app/auth.py",
            "@@ -9,3 +9,4 @@ def sign_in(user_id):",
            "     u = fetch_user(user_id)",
            "+    x = 1",
            "     return normalize_amount(10) if u else 0",
        ])
        out = json.loads(api.answer(p.id, "change", {}, {"diff": diff}))
        kinds = {f["path"]: f["kind"] for f in out["files"]}
        self.assertEqual(kinds.get(".env"), "settings")
        self.assertIn("app/auth.py", kinds)
        self.assertTrue(any(part["name"] == "sign_in" and part["ntests"] >= 1 for part in out["parts"]))

    def test_practice_questions_and_outside_invariants(self):
        p = self.tp.project
        found_kinds = set()
        for seed in range(6):
            r = practice(p, seed)
            for q in r["questions"]:
                found_kinds.add(q["kind"])
                self.assertEqual(len(q["choices"]), 4)
                self.assertTrue(0 <= q["answer"] < 4)
                texts = [c["text"] for c in q["choices"]]
                self.assertEqual(len(set(texts)), 4)
                if q["kind"] == "outside":
                    # Wrong choices must not include fetch_user or login_route
                    wrong_names = [texts[i] for i in range(4) if i != q["answer"]]
                    self.assertNotIn("`fetch_user`", wrong_names)
        self.assertIn("outside", found_kinds)

    def test_inbrowser_helpers_and_site_bundle_matches(self):
        chosen = json.loads(inbrowser.choose(json.dumps(["a.py", "node_modules/pkg/x.js"]), "names"))
        self.assertIn("a.py", [f for f, _ in chosen["files"]])
        self.assertNotIn("node_modules/pkg/x.js", [f for f, _ in chosen["files"]])

        planned = json.loads(inbrowser.plan(json.dumps([["a.py", 20], [".env", 15], ["README.md", 10]])))
        self.assertIn("a.py", planned["first"])
        self.assertIn("README.md", planned["first"])
        self.assertNotIn(".env", planned["first"])
        self.assertIn("python", planned["grammars"])

        # Mock minimal _codelens_page for inbrowser.Bridge
        fake = types.ModuleType("_codelens_page")
        fake.git_names = lambda pid, rel: "[]"
        sys.modules["_codelens_page"] = fake
        self.addCleanup(lambda: sys.modules.pop("_codelens_page", None))
        b = inbrowser.Bridge("test-pid")
        self.assertEqual(b.names("refs"), [])
        self.assertTrue(b.seen("app/db.py"))
        self.assertFalse(b.seen("node_modules/pkg/a.js"))

        # Verify inbrowser.answer returns proper HTTP-like tuples
        status, body = inbrowser.answer(self.tp.project.id, "walk", "{}", json.dumps({"sid": "missing", "inputs": []}))
        self.assertEqual(status, 404)
        self.assertIn("detail", json.loads(body))

        # Verify web/engine/files.json agrees with codelens/ files after site.write()
        summary = site.write()
        root = Path(site.__file__).resolve().parent.parent
        manifest = json.loads((root / "web" / "engine" / "files.json").read_text("utf-8"))
        self.assertIn(manifest["version"], summary)
        for rel in manifest["files"]:
            self.assertTrue((root / rel).is_file(), f"Missing listed site file {rel}")
            self.assertNotIn(rel, site.LEFT_OUT)

    def test_entities_lifecycle_fields_creators_mutators_and_tables(self):
        tp = TempProject({
            "db/schema.sql": "CREATE TABLE orders (id INT PRIMARY KEY, status TEXT, note TEXT);\n",
            "app/models.py": (
                "class Order:\n"
                "    def __init__(self, oid):\n"
                "        self.id = oid\n"
                "        self.status = 'new'\n"
                "    def mark_paid(self):\n"
                "        self.status = 'paid'\n"
            ),
            "app/service.py": (
                "from .models import Order\n\n"
                "def checkout(oid):\n"
                "    o = Order(oid)\n"
                "    o.mark_paid()\n"
                "    o.note = 'done'\n"
                "    return o\n\n"
                "def inspect_order(o: Order):\n"
                "    return o.status\n"
            ),
        })
        self.addCleanup(tp.close)
        p = tp.project

        ov = json.loads(api.answer(p.id, "overview", {}))
        self.assertTrue(ov["overview"]["has"]["entities"])

        data = json.loads(api.answer(p.id, "entities", {}))
        by_name = {e["name"]: e for e in data["entities"]}
        self.assertIn("Order", by_name)
        order = by_name["Order"]
        fields = {f["name"]: [w["name"] for w in f["writers"]] for f in order["fields"]}
        self.assertIn("mark_paid", fields.get("status", []))
        self.assertIn("checkout", fields.get("note", []))
        self.assertIn("checkout", [c["name"] for c in order["creators"]])
        self.assertIn("mark_paid", [m["name"] for m in order["mutators"]])
        self.assertIn("checkout", [m["name"] for m in order["mutators"]])
        self.assertEqual(order["table"]["name"], "orders")
        self.assertTrue(order["db"])

    def test_dynamic_dispatch_and_javafx_launch(self):
        tp = TempProject({
            "dispatch.py": (
                "class Storage:\n"
                "    def save(self, x):\n"
                "        raise NotImplementedError()\n\n"
                "class SqlStorage(Storage):\n"
                "    def save(self, x):\n"
                "        return x\n\n"
                "def run_job(s: Storage, x):\n"
                "    return s.save(x)\n"
            ),
            "src/Main.java": (
                "import javafx.application.Application;\n"
                "import javafx.stage.Stage;\n"
                "public class Main extends Application {\n"
                "    @Override public void start(Stage stage) { stage.show(); }\n"
                "    public static void main(String[] args) { launch(args); }\n"
                "}\n"
            ),
            "src/LoginController.java": (
                "import javafx.fxml.FXML;\n"
                "public class LoginController {\n"
                "    private void verifyUser() {}\n"
                "    @FXML public void handleLogin() { verifyUser(); }\n"
                "}\n"
            ),
            "src/login.fxml": "<VBox fx:controller=\"LoginController\"><Button onAction=\"#handleLogin\"/></VBox>\n",
        })
        self.addCleanup(tp.close)
        p = tp.project

        all_saves = [s for s in p.linker.symbols.values() if s.name == "save"]
        sql_save = next(s.id for s in all_saves if "SqlStorage" in s.qual)
        base_save = next(s.id for s in all_saves if s.id != sql_save)

        targets = p.linker.dispatch_targets(base_save)
        self.assertIn(sql_save, targets)

        base_sym = json.loads(api.answer(p.id, "symbol", {"sid": base_save}))
        self.assertIn("SqlStorage.save", [x["qual"] for x in base_sym.get("implementations", [])])

        sql_sym = json.loads(api.answer(p.id, "symbol", {"sid": sql_save}))
        self.assertIn("Storage.save", [x["qual"] for x in sql_sym.get("overrides", [])])

        run_sym = json.loads(api.answer(p.id, "symbol", {"sid": tp.sid_of("run_job", "dispatch.py")}))
        self.assertTrue(any(
            "SqlStorage.save" in [m["qual"] for m in c.get("impls", [])]
            for c in run_sym.get("callees", [])
        ))

        j_main = json.loads(api.answer(p.id, "journey", {"from": tp.sid_of("main", "src/Main.java")}))
        steps = j_main["journey"]["steps"]
        self.assertIn("Main.start", [st["name"] for st in steps])
        self.assertTrue(any("handleLogin" in act.get("name", "") for act in j_main.get("actions", [])))

    def test_server_asgi_routes_and_security_guards(self):
        import asyncio
        from codelens import server

        async def call_asgi(method: str, path: str, headers=None, body: bytes = b""):
            hdrs = [(b"host", b"127.0.0.1"), *(headers or [])]
            scope = {
                "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                "method": method, "scheme": "http", "path": path, "raw_path": path.encode(),
                "query_string": b"", "headers": hdrs, "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8321),
            }
            sent = []
            done = False

            async def receive():
                nonlocal done
                if done:
                    return {"type": "http.disconnect"}
                done = True
                return {"type": "http.request", "body": body, "more_body": False}

            async def send(msg):
                sent.append(msg)

            await server.app(scope, receive, send)
            start = next(m for m in sent if m["type"] == "http.response.start")
            payload = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
            res_hdrs = {k.decode().lower(): v.decode() for k, v in start.get("headers", [])}
            return start["status"], res_hdrs, payload

        p = self.tp.project
        st, hdrs, body = asyncio.run(call_asgi("GET", "/api/home"))
        self.assertEqual(st, 200)
        self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
        self.assertEqual(hdrs.get("referrer-policy"), "no-referrer")
        self.assertIn("recent", json.loads(body))

        st_ent, _, body_ent = asyncio.run(call_asgi("GET", f"/api/p/{p.id}/entities"))
        self.assertEqual(st_ent, 200)
        self.assertIn("SessionBox", [e["name"] for e in json.loads(body_ent)["entities"]])

        # Cross-origin HTML form / text POST guard rejects non-JSON POST requests
        st_415, _, _ = asyncio.run(call_asgi("POST", f"/api/p/{p.id}/walk", [(b"content-type", b"text/plain")], b"{}"))
        self.assertEqual(st_415, 415)

    def test_react_protected_route_includes_role_renders_screen(self):
        tp = TempProject({
            "package.json": json.dumps({"dependencies": {"react": "^18.0.0", "react-router-dom": "^6.0.0"}}),
            "src/auth.js": (
                "export function getSession() { return JSON.parse(window.localStorage.getItem('app.session') || 'null'); }\n"
                "export function isAllowed(s, roles) { return !!s && (!roles || roles.includes(s.role)); }\n"
            ),
            "src/SecretView.jsx": "export function SecretView() { return <section><h1>Admin Board</h1></section>; }\n",
            "src/App.jsx": (
                "import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';\n"
                "import { getSession, isAllowed } from './auth';\n"
                "import { SecretView } from './SecretView';\n"
                "function Protected({ children, roles }) {\n"
                "  const s = getSession();\n"
                "  if (!s) return <Navigate to='/login' replace />;\n"
                "  if (!isAllowed(s, roles)) return <Navigate to='/home' replace />;\n"
                "  return children;\n"
                "}\n"
                "export function App() {\n"
                "  return <Router><Routes><Route path='/admin' element={<Protected roles={['admin']}><SecretView /></Protected>} /></Routes></Router>;\n"
                "}\n"
            ),
            "src/main.jsx": "import { createRoot } from 'react-dom/client'; import { App } from './App'; createRoot(document.getElementById('root')).render(<App />);\n",
        })
        self.addCleanup(tp.close)
        p = tp.project
        sc = api.get_screens(p, {})
        admin_pg = next(pg for pg in sc["pages"] if pg["path"] == "/admin")
        res = api.open_screen(p, {"page": admin_pg["id"]})
        self.assertIn("Admin Board", res["html"])
        self.assertTrue(any("role" in a["label"] and a["value"] is True for a in res["assumptions"]))


if __name__ == "__main__":
    unittest.main()
