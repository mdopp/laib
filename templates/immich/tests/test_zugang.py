"""zugang.py against a fake Immich: whose access ended is signed out everywhere, nobody else (owner 2026-12-29)."""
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

    alt = True   # the box's Immich takes PUT, version 4 PATCH

    def env(self):
        return {"IMMICH_URL": self.url, "LAIB_DOMAIN": "box.test", "LAIB_SECRET_IMMICH_ADMIN_PASSWORD": "geheim"}

    def answer(self, method, path, body, auth):
        if path == "/api/auth/login":
            if body["email"] == "admin@box.test":
                return (201, {"accessToken": "admin"}) if body["password"] == "geheim" else (401, {})
            return (201, {"accessToken": "anna"}) if body["password"] == getattr(self, "neu", None) else (401, {})
        if path == "/api/admin/users":
            return 200, [{"id": "a", "email": "admin@box.test"}, {"id": "u1", "email": "Anna@box.test"}, {"id": "u2", "email": "ben@box.test"}]
        if path.startswith("/api/admin/users/"):
            if method != ("PUT" if self.alt else "PATCH"):
                return 404, {}
            self.neu = body["password"]
        if path == "/api/api-keys":
            return 200, [{"id": "k1"}, {"id": "k2"}]
        return 200, {}

    def test_sessions_and_keys_go_as_the_person(self):
        for self.alt in (True, False):
            self.calls.clear()
            self.assertEqual(self.run_tool("anna", "anna@box.test", "Anna"), {"ok": True})
            own = [f"{m} {p}" for m, p, _, a in self.calls if a == "Bearer anna"]
            self.assertEqual(own, ["GET /api/api-keys", "DELETE /api/api-keys/k1", "DELETE /api/api-keys/k2", "DELETE /api/sessions", "POST /api/auth/logout"])
            self.assertFalse([c for c in self.did() if "/u2" in c or c == "DELETE /api/admin/users/u1"], "nobody else, and the account stays")
            self.assertEqual(self.calls[-1][1:2] + self.calls[-1][3:], ("/api/auth/logout", "Bearer admin"))

    def test_nobody_there_and_the_admin_change_nothing(self):
        for who in ("carla@box.test", "admin@box.test"):
            self.calls.clear()
            self.assertEqual(self.run_tool("x", who, "X"), {"ok": True})
            self.assertEqual(self.did(), ["POST /api/auth/login", "GET /api/admin/users", "POST /api/auth/logout"])

    def test_a_refusal_is_said(self):
        self.answer_ = self.env
        self.env = lambda: {**self.answer_(), "LAIB_SECRET_IMMICH_ADMIN_PASSWORD": "falsch"}
        self.assertIn("Immich", self.run_tool("anna", "anna@box.test", "Anna", code=3)["error"])


if __name__ == "__main__":
    unittest.main()
