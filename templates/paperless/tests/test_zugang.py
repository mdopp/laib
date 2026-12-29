"""zugang.py against a fake Paperless: whose access ended is signed out, the app's token too (owner 2026-12-29)."""
import base64, json, os, subprocess, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOOL = Path(__file__).resolve().parent.parent / "zugang.py"


class Zugang(unittest.TestCase):
    def setUp(self):
        self.calls = calls = []
        answer = self.answer

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def any(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                calls.append((self.command, self.path, json.loads(raw) if raw else None, self.headers.get("Authorization", "")))
                code, obj = answer(*calls[-1])
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = any

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.url = f"http://127.0.0.1:{srv.server_port}"

    def run_tool(self, *who, code=0):
        p = subprocess.run([sys.executable, str(TOOL), *who], env=dict(os.environ, **self.env()), capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        self.assertNotIn("geheim", p.stdout + p.stderr)
        return json.loads(p.stdout.strip().splitlines()[-1])

    def did(self):
        return [f"{m} {p}" for m, p, _, _ in self.calls]

    def env(self):
        return {"PAPERLESS_API": self.url, "LAIB_SECRET_PAPERLESS_ADMIN_PASSWORD": "geheim"}

    def answer(self, method, path, body, auth):
        who, pw = base64.b64decode(auth.split()[1]).decode().split(":", 1)
        if who == "admin" and pw != "geheim" or who != "admin" and pw != getattr(self, "neu", None):
            return 401, {}
        if method == "PATCH":
            self.neu = body["password"]
        return 200, {"results": [{"id": 1, "username": "admin"}, {"id": 4, "username": "anna"}, {"id": 5, "username": "ben"}]}

    def test_a_new_password_and_a_new_token(self):
        self.assertEqual(self.run_tool("anna", "anna@box.test", "Anna"), {"ok": True})
        self.assertEqual(self.did()[1:], ["PATCH /api/users/4/", "POST /api/profile/generate_auth_token/"])
        self.assertEqual(list(self.calls[1][2]), ["password"], "still active, for an invitation under the name")

    def test_nobody_there_changes_nothing(self):
        for who in ("carla", "admin"):
            self.calls.clear()
            self.assertEqual(self.run_tool(who, "x@box.test", "X"), {"ok": True})
            self.assertEqual(len(self.calls), 1)

    def test_a_refusal_is_said(self):
        self.answer = None
        env = self.env()
        self.env = lambda: {**env, "LAIB_SECRET_PAPERLESS_ADMIN_PASSWORD": "falsch"}
        self.assertIn("401", self.run_tool("anna", "anna@box.test", "Anna", code=3)["error"])


if __name__ == "__main__":
    unittest.main()
