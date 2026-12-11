"""#785: immich-check.py writes Immich's detail line for the Box page: how many
photos and videos, how much space, how many accounts, from
/api/server/statistics as the admin, the session logged out again. A fake
Immich (the routes and shapes of Immich 1.13x/2.x) stands in; a refused login
or a silent Immich gives "nicht gemessen" and why, never a number."""
import json, os, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "immich-check.py"
PW = "-immich-pw-Rk"


# Immich's sessions as its server writes them (server/src/utils/request.ts getUserAgentDetails): the phone app
# sends deviceModel and deviceType headers (or, newer, its own user agent: appVersion); a browser on a phone is
# named by ua-parser-js, deviceOS „Android“, deviceType „Mobile Chrome“
SESSIONS = {
    "u-anna": [{"id": "s1", "createdAt": "2026-11-04T09:12:00.000Z", "deviceType": "Pixel 7", "deviceOS": "android", "appVersion": None},
               {"id": "s2", "createdAt": "2026-10-01T08:00:00.000Z", "deviceType": "Mobile Chrome", "deviceOS": "Android", "appVersion": None}],
    "u-ben": [{"id": "s3", "createdAt": "2026-11-20T18:00:00.000Z", "deviceType": "Firefox", "deviceOS": "Linux", "appVersion": None},
              {"id": "s4", "createdAt": "2026-11-21T18:00:00.000Z", "deviceType": "Mobile Safari", "deviceOS": "iOS", "appVersion": None}],
    "u-clara": [{"id": "s5", "createdAt": "2026-12-01T07:00:00.000Z", "deviceType": "", "deviceOS": "", "appVersion": "2.3.1"},
                {"id": "s6", "createdAt": "2026-12-02T07:00:00.000Z", "deviceType": "Galaxy S7 edge", "deviceOS": "ios", "appVersion": None}],
    "u-admin": [{"id": "s0", "createdAt": "2026-12-11T07:00:00.000Z", "deviceType": "", "deviceOS": "", "appVersion": None, "current": True}],
}
USERS = [{"id": "u-anna", "email": "Anna@X", "name": "Anna"}, {"id": "u-ben", "email": "ben@x", "name": "Ben"},
         {"id": "u-clara", "email": "clara@x", "name": "Clara"}, {"id": "u-admin", "email": "admin@example.org", "name": "Admin"},
         {"id": "u-gone", "email": "gone@x", "name": "Gone", "deletedAt": "2026-12-01T00:00:00.000Z"}]
SESSIONS["u-gone"] = SESSIONS["u-anna"]


class Fake:
    def __init__(self, refuse=False, stats=None, sessions_fail=False):
        self.refuse, self.logged_out, self.sessions_fail = refuse, False, sessions_fail
        self.stats = stats or {"photos": 18300, "videos": 1200, "usage": 412 * 10**9,
                               "usageByUser": [{"userName": n, "photos": 1, "videos": 0, "usage": 1} for n in ("a", "b", "c")]}
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def reply(self, code, body=None):
                b = json.dumps(body).encode() if body is not None else b""
                self.send_response(code); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

            def authed(self):
                return self.headers.get("Authorization") == "Bearer tok-9"

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if self.path == "/api/auth/login":
                    if outer.refuse or body != {"email": "admin@example.org", "password": PW}:
                        return self.reply(401, {"message": "Incorrect email or password"})
                    return self.reply(201, {"accessToken": "tok-9", "isAdmin": True})
                if self.path == "/api/auth/logout" and self.authed():
                    outer.logged_out = True
                    return self.reply(200, {"successful": True})
                self.reply(404)

            def do_GET(self):
                if not self.authed():
                    return self.reply(401)
                if self.path == "/api/server/statistics":
                    return self.reply(200, outer.stats)
                if self.path == "/api/admin/users":
                    return self.reply(200, USERS)
                if self.path.startswith("/api/admin/users/") and self.path.endswith("/sessions"):
                    if outer.sessions_fail:
                        return self.reply(500, {"message": "Internal server error"})
                    return self.reply(200, SESSIONS.get(self.path.split("/")[4], []))
                self.reply(404)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"


LDAP_PW = "-im-ro-pw"


class FakeLLDAP:
    """LLDAP's simple login and GraphQL as vaultwarden-check uses them, for the account immich"""
    def __init__(self, users, refuse=False):
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                if self.path == "/auth/simple/login" and not refuse and body == {"username": "immich", "password": LDAP_PW}:
                    out, code = {"token": "jwt-l"}, 200
                elif self.path == "/api/graphql" and self.headers.get("Authorization") == "Bearer jwt-l":
                    out, code = {"data": {"users": users}}, 200
                else:
                    out, code = {"error": "no"}, 401
                b = json.dumps(out).encode()
                self.send_response(code); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"


FAMILY = [{"id": "anna", "email": "anna@x"}, {"id": "ben", "email": "ben@x"}, {"id": "clara", "email": "clara@x"},
          {"id": "gone", "email": "gone@x"}, {"id": "immich", "email": ""}]


def run(url, email="", lldap=None):
    d = tempfile.mkdtemp()
    env = {"PATH": os.environ["PATH"], "IMMICH_URL": url, "ADMIN_EMAIL": email, "DOMAIN": "example.org",
           "IMMICH_PASSWORD": PW, "STATUS_DIR": d}
    if lldap:
        env.update(LLDAP_URL=lldap, LDAP_PASSWORD=LDAP_PW)
    r = subprocess.run([sys.executable, "-"], input=SCRIPT.read_text(), text=True, capture_output=True, env=env, timeout=60)
    with open(os.path.join(d, "laib-status.json")) as f:
        return r, json.load(f)


class Check(unittest.TestCase):
    def test_statistics(self):
        im = Fake()
        r, st = run(im.url)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(st["detail"], "18.300 Fotos, 1.200 Videos · 412 GB · 3 Konten")
        self.assertEqual(st["findings"], [])
        self.assertRegex(st["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertTrue(im.logged_out, "the check's session is logged out again")
        self.assertNotIn(PW, r.stdout + r.stderr + json.dumps(st))

    def test_small_library_in_mb(self):
        im = Fake(stats={"photos": 3, "videos": 0, "usage": 5 * 10**6, "usageByUser": [{"userName": "a"}]})
        _, st = run(im.url)
        self.assertEqual(st["detail"], "3 Fotos, 0 Videos · 5 MB · 1 Konto")

    def test_refused_login_is_not_measured(self):
        _, st = run(Fake(refuse=True).url)
        self.assertTrue(st["detail"].startswith("nicht gemessen: Immich lässt den Admin admin@example.org nicht herein"), st["detail"])
        self.assertNotIn("Fotos", st["detail"])
        self.assertTrue(st["findings"][0]["unmeasured"])

    def test_whose_phone_app_is_signed_in(self):
        # owner 2026-12-11: per login the day its oldest phone-app session began; anna's Pixel (the app's
        # headers), not her phone's browser; ben only browsers, on a phone too; clara's app by its user agent,
        # and a phone named „… edge“ is no browser; a deleted account and the admin's own session nobody's
        im = Fake()
        r, st = run(im.url, lldap=FakeLLDAP(FAMILY).url)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(st["gesehen"], {"anna": "2026-11-04", "clara": "2026-12-01"})
        self.assertEqual(st["findings"], [])
        self.assertEqual(st["detail"], "18.300 Fotos, 1.200 Videos · 412 GB · 3 Konten")
        self.assertTrue(im.logged_out)
        out = json.dumps(st) + r.stdout + r.stderr
        for word in ("Pixel", "anna@x", "Galaxy", LDAP_PW, PW):
            self.assertNotIn(word, out)

    def test_without_lldap_the_phones_are_not_measured(self):
        # the field is left out, never empty: Homes must not read „no app“ from a check that did not look
        _, st = run(Fake().url, lldap=FakeLLDAP([], refuse=True).url)
        self.assertNotIn("gesehen", st)
        self.assertTrue(st["findings"][0]["unmeasured"], st["findings"])
        self.assertEqual(st["detail"], "18.300 Fotos, 1.200 Videos · 412 GB · 3 Konten")
        _, st = run(Fake().url)
        self.assertNotIn("gesehen", st)
        self.assertEqual(st["findings"], [])

    def test_sessions_refused_are_not_measured(self):
        im = Fake(sessions_fail=True)
        _, st = run(im.url, lldap=FakeLLDAP(FAMILY).url)
        self.assertNotIn("gesehen", st)
        self.assertIn("Immich antwortet nicht (HTTP 500)", st["findings"][0]["detail"])
        self.assertTrue(im.logged_out)

    def test_down_is_not_measured(self):
        _, st = run("http://127.0.0.1:9")
        self.assertTrue(st["detail"].startswith("nicht gemessen: Immich antwortet nicht"), st["detail"])
        self.assertTrue(st["findings"][0]["unmeasured"])


if __name__ == "__main__":
    unittest.main()
