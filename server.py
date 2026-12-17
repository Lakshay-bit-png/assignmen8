"""HTTP front for the tool layer. Standard library only: `python3 server.py`.

  GET  /tools               -> {"tools": [{name, description, input_schema}, ...]}
  POST /tools/<tool_name>   -> {"ok": true, "data": ...} | {"ok": false, "error": {code, message}}
  POST /reset               -> restores the dataset and clears actions_log.jsonl
"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.store import Store
from app.tools import call_tool, list_tools

MAX_BODY = 64 * 1024


def make_handler(store: Store):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _error(self, status, code, message):
            self._send(status, {"ok": False, "error": {"code": code, "message": message}})

        def do_GET(self):
            if self.path.rstrip("/") == "/tools":
                return self._send(200, {"tools": list_tools()})
            self._error(404, "not_found", "Unknown path.")

        def do_POST(self):
            path = self.path.rstrip("/")
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                return self._error(413, "invalid_request", "Request body too large.")
            raw = self.rfile.read(length) if length else b""

            if path == "/reset":
                store.reset()
                return self._send(200, {"ok": True, "data": {"reset": True}})
            if not path.startswith("/tools/"):
                return self._error(404, "not_found", "Unknown path.")
            try:
                body = json.loads(raw or b"{}")
            except (json.JSONDecodeError, UnicodeDecodeError):
                return self._error(400, "invalid_request", "Body must be valid JSON.")
            # Tool outcomes, refusals included, are HTTP 200: the envelope's `ok` carries the result.
            self._send(200, call_tool(store, path[len("/tools/"):], body))

        def log_message(self, fmt, *args):
            if os.environ.get("QUIET") != "1":
                super().log_message(fmt, *args)

    return Handler


def main():
    port = int(os.environ.get("PORT", "8000"))
    store = Store()
    for w in store.warnings:
        print("data warning:", w)
    host = os.environ.get("HOST", "127.0.0.1")
    server = ThreadingHTTPServer((host, port), make_handler(store))
    print(f"Tool service on http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
