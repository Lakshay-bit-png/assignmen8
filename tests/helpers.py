import json
import tempfile
import unittest
from pathlib import Path

from app.store import ROOT, Store
from app.tools import call_tool


class ToolTestCase(unittest.TestCase):
    """Every test gets a fresh store and its own empty action log."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self.tmp.name) / "actions_log.jsonl"
        self.store = Store(log_path=self.log_path)

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, tool, caller_id, role, **args):
        return call_tool(self.store, tool, {"caller_id": caller_id, "role": role, "args": args})

    def ok(self, tool, caller_id, role, **args):
        r = self.call(tool, caller_id, role, **args)
        self.assertTrue(r["ok"], r)
        return r["data"]

    def err(self, tool, caller_id, role, code, **args):
        r = self.call(tool, caller_id, role, **args)
        self.assertFalse(r["ok"], r)
        self.assertEqual(r["error"]["code"], code, r)
        return r["error"]["message"]

    def start_of(self, student_id, session_id):
        for s in self.ok("list_sessions", student_id, "teen", student_id=student_id)["sessions"]:
            if s["session_id"] == session_id:
                return s["start"]

    def log_lines(self):
        if not self.log_path.exists():
            return []
        return [json.loads(l) for l in self.log_path.read_text().splitlines() if l.strip()]


def raw(name):
    return json.loads((ROOT / "data" / f"{name}.json").read_text())
