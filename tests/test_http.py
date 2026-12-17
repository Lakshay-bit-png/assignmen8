"""The HTTP contract: routes, envelope, and the tool catalogue a model reads."""

import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from app.store import Store
from server import make_handler


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = Store(log_path=Path(cls.tmp.name) / "log.jsonl")
        handler = make_handler(cls.store)
        handler.log_message = lambda *a: None
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.tmp.cleanup()

    def request(self, method, path, body=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def test_tool_catalogue(self):
        status, body = self.request("GET", "/tools")
        self.assertEqual(status, 200)
        names = [t["name"] for t in body["tools"]]
        self.assertEqual(sorted(names), sorted([
            "list_students", "get_roadmap", "list_sessions", "get_progress", "search_faqs",
            "reschedule_session", "escalate_to_coach", "log_feedback"]))
        for t in body["tools"]:
            self.assertGreater(len(t["description"]), 100, t["name"])
            self.assertEqual(t["input_schema"]["type"], "object")
            self.assertFalse(t["input_schema"]["additionalProperties"])

    def test_call_refusal_and_reset(self):
        call = {"caller_id": "P014", "role": "parent",
                "args": {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00+05:30"}}
        status, body = self.request("POST", "/tools/reschedule_session", call)
        self.assertEqual((status, body["ok"]), (200, True))

        status, body = self.request("POST", "/tools/get_roadmap",
                                    {"caller_id": "P001", "role": "parent", "args": {"student_id": "ST003"}})
        self.assertEqual(body, {"ok": False, "error": {"code": "forbidden", "message": body["error"]["message"]}})

        status, body = self.request("POST", "/reset", {})
        self.assertTrue(body["ok"])
        _, body = self.request("POST", "/tools/list_sessions",
                               {"caller_id": "P014", "role": "parent", "args": {"status": "upcoming"}})
        s005 = next(s for s in body["data"]["sessions"] if s["session_id"] == "S005")
        self.assertEqual(s005["start"], "2026-12-29T16:30:00+05:30")

    def test_malformed_requests(self):
        status, body = self.request("POST", "/tools/list_students", raw=b"{not json")
        self.assertEqual(body["error"]["code"], "invalid_request")
        _, body = self.request("POST", "/tools/list_students", ["not", "an", "object"])
        self.assertEqual(body["error"]["code"], "invalid_request")
        _, body = self.request("POST", "/tools/delete_student", {"caller_id": "C01", "role": "coach", "args": {}})
        self.assertEqual(body["error"]["code"], "not_found")
        _, body = self.request("POST", "/tools/list_students", {"caller_id": "P001", "role": "parent", "args": "x"})
        self.assertEqual(body["error"]["code"], "invalid_request")


if __name__ == "__main__":
    unittest.main()
