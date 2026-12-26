"""Focus on one named part, request wrappers, and the folder tie-break between two servers."""
from __future__ import annotations

import json
import unittest

from codelens import api
from codelens.passes.focus import focus, focus_brief
from codelens.passes.practice import practice
from tests.helpers import TempProject


class FocusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tp = TempProject({
            # the main backend and a second service, both answering /api/sessions under their own prefix
            "backend/main.py": ('from fastapi import FastAPI\napp = FastAPI()\n\n@app.get("/api/sessions")\ndef list_main_sessions():\n    return []\n'),
            "atlas/app/server.py": ('"""FastAPI app for the Atlas service: one job per request, streamed to the browser."""\n'
                                    'from fastapi import FastAPI, APIRouter\nfrom .store import save\napp = FastAPI()\nr = APIRouter(prefix="/atlas")\n\n'
                                    '@r.get("/api/sessions")\ndef list_sessions():\n    return save([])\n\n@r.post("/api/sessions")\ndef create_session():\n    return save({})\n\napp.include_router(r)\n'),
            "atlas/app/store.py": '"""SQLite persistence: the session index and the event log."""\ndef save(x):\n    return x\n\ndef load(x):\n    return save(x)\n',
            # the client sends through a wrapper that adds the prefix the code cannot see
            "frontend/src/lib/atlas/api.ts": ('const BASE = process.env.NEXT_PUBLIC_ATLAS_API_URL;\n'
                                              'async function req(path: string, init?: any) {\n  const r = await fetch(`${BASE}${path}`, init);\n  return r.json();\n}\n'
                                              'export const atlasApi = {\n  sessions: () => req("/api/sessions"),\n  create: (b: any) => req("/api/sessions", { method: "POST", body: JSON.stringify(b) }),\n};\n'),
            "frontend/src/components/atlas/Desk.tsx": 'import { atlasApi } from "../../lib/atlas/api";\nexport function Desk() {\n  return <button onClick={() => atlasApi.create({})}>New</button>;\n}\n',
            "atlas/tests/test_server.py": "from atlas.app.server import list_sessions\n\ndef test_list():\n    assert list_sessions() == []\n",
        })
        cls.p = cls.tp.project

    @classmethod
    def tearDownClass(cls):
        cls.tp.close()

    def test_requests_sent_through_a_wrapper_are_found_and_go_to_the_right_server(self):
        calls = [c for c in self.p.web.calls if c["path"] == "frontend/src/lib/atlas/api.ts"]
        self.assertEqual(sorted(c["method"] for c in calls), ["GET", "POST"])
        for c in calls:
            self.assertIsNotNone(c["route"])
            self.assertEqual(self.p.web.routes[c["route"]].file, "atlas/app/server.py")

    def test_focus_finds_every_side_and_quotes_its_authors(self):
        o = focus(self.p, "atlas")
        self.assertTrue(o["found"])
        self.assertEqual({x["path"] for x in o["parts"]}, {"atlas", "frontend/src/lib/atlas", "frontend/src/components/atlas"})
        self.assertEqual(o["said"][0]["path"], "atlas/app/server.py")         # the file answering its addresses explains it first
        self.assertIn("frontend/src/lib/atlas", {x["from"] for x in o["between"]})
        self.assertIn("atlas/tests/test_server.py", o["tests"])
        self.assertEqual(o["steps"][-1]["do"].split(":")[0], "Check yourself")
        self.assertIn("## In its authors' words", focus_brief(self.p, "atlas"))

    def test_an_unknown_word_suggests_parts(self):
        o = focus(self.p, "nothinghere")
        self.assertFalse(o["found"])
        self.assertIn("atlas", o["suggest"])

    def test_the_check_stays_inside_the_part(self):
        r = practice(self.p, 3, (), ("atlas",), 6)
        for q in r["questions"]:
            sid = q.get("sid") or ""
            self.assertFalse(sid.startswith("backend/"), q["ask"])
        self.assertEqual(json.loads(api.answer(self.p.id, "focus", {"q": "atlas"}))["q"], "atlas")


if __name__ == "__main__":
    unittest.main()
