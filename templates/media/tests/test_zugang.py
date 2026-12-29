"""zugang.py against a fake Jellyfin: whose access ended is signed out everywhere (owner 2026-12-29)."""
import json, os, subprocess, sys, threading, unittest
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
        return {"JELLYFIN_URL": self.url, "LAIB_SECRET_JELLYFIN_ADMIN_PASSWORD": "geheim"}

    def answer(self, method, path, body, auth):
        if path == "/Users/AuthenticateByName":
            return (200, {"AccessToken": "t"}) if body["Pw"] == "geheim" else (401, {})
        if 'Token="t"' not in auth:
            return 401, {}
        if path.endswith("/Policy") and body["IsDisabled"] and body["IsAdministrator"]:
            return 403, {}
        own = {"IsAdministrator": True, "IsDisabled": False, "EnabledFolders": ["f"]}
        return 200, [{"Id": "a", "Name": "admin", "Policy": own}, {"Id": "u1", "Name": "Anna", "Policy": {**own, "AuthenticationProviderId": "x.LdapAuthenticationProviderPlugin"}},
                     {"Id": "u2", "Name": "ben", "Policy": {**own, "AuthenticationProviderId": "y.DefaultAuthenticationProvider"}}]

    def test_an_admin_is_signed_out_and_the_account_stays_as_it_was(self):
        self.assertEqual(self.run_tool("anna", "anna@box.test", "Anna"), {"ok": True})
        policies = [b for _, p, b, _ in self.calls if p == "/Users/u1/Policy"]
        self.assertEqual([(b["IsAdministrator"], b["IsDisabled"]) for b in policies], [(False, False), (False, True), (False, False)])
        self.assertTrue(all(b["EnabledFolders"] == ["f"] for b in policies))
        self.assertFalse([p for p in self.did() if "/Users/Password" in p])
        self.assertEqual(self.did()[-1], "POST /Sessions/Logout")

    def test_a_password_of_jellyfins_own_goes_too(self):
        self.run_tool("ben", "ben@box.test", "Ben")
        self.assertIn("POST /Users/Password?userId=u2", self.did())

    def test_nobody_there_changes_nothing(self):
        for who in ("carla", "admin"):
            self.calls.clear()
            self.run_tool(who, "x@box.test", "X")
            self.assertFalse([c for c in self.did() if "Policy" in c])


if __name__ == "__main__":
    unittest.main()
