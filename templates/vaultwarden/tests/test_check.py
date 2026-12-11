"""#785: vaultwarden-check.py writes Vaultwarden's detail line for the Box
page: how many accounts, how many with a second factor, from the admin API
(POST /admin with the admin token, then GET /admin/users). A fake Vaultwarden
(the routes and shapes of src/api/admin.rs) stands in; a refused token or a
silent Vaultwarden gives "nicht gemessen" and why, never a number."""
import json, os, sqlite3, subprocess, sys, tempfile, threading, unittest, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import shutil
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "vaultwarden-check.py"
TOKEN = "-admin-token-Vw"


class Fake:
    def __init__(self, users=None, refuse=False, redirect=False):
        self.users = users if users is not None else [
            {"email": "a@x", "userEnabled": True, "twoFactorEnabled": True},
            {"email": "b@x", "userEnabled": True, "twoFactorEnabled": False},
            {"email": "c@x", "userEnabled": True, "twoFactorEnabled": True},
            {"email": "d@x", "userEnabled": False, "twoFactorEnabled": False},
        ]
        self.refuse, self.redirect = refuse, redirect
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def reply(self, code, body=None, cookie=None):
                b = json.dumps(body).encode() if body is not None else b"<html></html>"
                self.send_response(code); self.send_header("Content-Type", "application/json" if body is not None else "text/html")
                if cookie:
                    self.send_header("Set-Cookie", cookie)
                self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

            def do_POST(self):
                form = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()))
                if self.path == "/admin":
                    if outer.refuse or form.get("token") != TOKEN:
                        return self.reply(401)
                    if outer.redirect:  # Vaultwarden's own answer: 303 to the admin page, the cookie on it
                        self.send_response(303); self.send_header("Location", "/admin"); self.send_header("Content-Length", "0")
                        self.send_header("Set-Cookie", "VW_ADMIN=jwt-1; Path=/admin; HttpOnly"); self.end_headers(); return
                    return self.reply(200, cookie="VW_ADMIN=jwt-1; Path=/admin; HttpOnly; SameSite=Strict")
                self.reply(404)

            def do_GET(self):
                if "VW_ADMIN=jwt-1" not in (self.headers.get("Cookie") or ""):
                    return self.reply(401)
                if self.path == "/admin/users":
                    return self.reply(200, outer.users)
                self.reply(404)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"


LDAP_PW = "-vw-ro-pw"


class FakeLLDAP:
    """LLDAP's simple login and GraphQL as samba-members.py and this check use them"""
    def __init__(self, users, refuse=False):
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                if self.path == "/auth/simple/login" and not refuse and body == {"username": "vaultwarden", "password": LDAP_PW}:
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


def vault_db(devices, wal=False):
    """Vaultwarden's tables as far as the check reads them (src/db/schema.rs): users and devices.
    wal: the last device stays in the -wal file, not yet checkpointed, as on a running Vaultwarden"""
    d = tempfile.mkdtemp()
    path = os.path.join(d, "db.sqlite3")
    con = sqlite3.connect(path)
    if wal:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA wal_autocheckpoint=0")
    con.execute("CREATE TABLE users (uuid TEXT PRIMARY KEY, email TEXT)")
    con.execute("CREATE TABLE devices (uuid TEXT, created_at DATETIME, updated_at DATETIME, user_uuid TEXT, name TEXT, atype INTEGER, refresh_token TEXT)")
    con.executemany("INSERT INTO users VALUES (?, ?)", [("u-a", "a@x"), ("u-b", "b@x"), ("u-c", "c@x"), ("u-d", "d@x")])
    con.commit()
    for i, (user, at, atype) in enumerate(devices):
        con.execute("INSERT INTO devices VALUES (?, ?, ?, ?, ?, ?, ?)", (f"d{i}", at, at, user, f"Pixel von {user}", atype, "-refresh-"))
        con.commit()
    if wal:
        shutil.copyfile(path, path + ".kept")
        shutil.copyfile(path + "-wal", path + "-wal.kept")
    con.close()
    if wal:   # close checkpoints: put back the files as a running Vaultwarden leaves them
        os.replace(path + ".kept", path)
        os.replace(path + "-wal.kept", path + "-wal")
    return path


DEVICES = [("u-b", "2026-11-04 09:12:00", 0),   # anna's Android
           ("u-b", "2026-10-01 08:00:00", 9),   # and Chrome earlier: no phone app
           ("u-c", "2026-11-20 18:00:00", 8),   # carl: Linux desktop only
           ("u-d", "2026-12-01 07:00:00", 1)]   # dora's iPhone (her account is disabled, the app signed in all the same)


def run(url, lldap=None, db=None):
    d = tempfile.mkdtemp()
    env = {"PATH": os.environ["PATH"], "VAULTWARDEN_URL": url, "ADMIN_TOKEN": TOKEN, "STATUS_DIR": d, "VW_DB": db or vault_db([])}
    if lldap:
        env.update(LLDAP_URL=lldap, LDAP_PASSWORD=LDAP_PW)
    r = subprocess.run([sys.executable, "-"], input=SCRIPT.read_text(), text=True, capture_output=True, env=env, timeout=60)
    with open(os.path.join(d, "laib-status.json")) as f:
        return r, json.load(f)


class Check(unittest.TestCase):
    def test_accounts_and_second_factor(self):
        r, st = run(Fake().url)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(st["detail"], "3 Konten, 2 mit zweitem Faktor · 1 gesperrt")
        self.assertEqual(st["findings"], [])
        self.assertNotIn(TOKEN, r.stdout + r.stderr + json.dumps(st))

    def test_login_redirect(self):
        _, st = run(Fake(redirect=True).url)
        self.assertEqual(st["detail"], "3 Konten, 2 mit zweitem Faktor · 1 gesperrt")

    def test_one_account(self):
        _, st = run(Fake(users=[{"email": "a@x", "userEnabled": True, "twoFactorEnabled": False}]).url)
        self.assertEqual(st["detail"], "1 Konto, 0 mit zweitem Faktor")

    def test_refused_token_is_not_measured(self):
        _, st = run(Fake(refuse=True).url)
        self.assertTrue(st["detail"].startswith("nicht gemessen: Vaultwarden nimmt das Admin-Token nicht an"), st["detail"])
        self.assertNotIn("Konten", st["detail"])
        self.assertTrue(st["findings"][0]["unmeasured"])

    def test_an_account_without_second_factor_asks_for_its_persons_task(self):
        # #1168: b@x is anna's address in LLDAP (case aside): her task, the way to Homes' vault page;
        # d@x is disabled and c@x has one: nothing; the finding's words name nobody
        lldap = FakeLLDAP([{"id": "anna", "email": "B@X"}, {"id": "carl", "email": "c@x"}, {"id": "dora", "email": "d@x"}]).url
        r, st = run(Fake().url, lldap)
        self.assertEqual(st["detail"], "3 Konten, 2 mit zweitem Faktor · 1 gesperrt")
        self.assertEqual(len(st["findings"]), 1, st["findings"])
        f = st["findings"][0]
        self.assertEqual((f["severity"], f["topic"], f["neue_aufgabe"]["fuer"], f["neue_aufgabe"]["weg"]),
                         ("info", "zweiter-faktor.anna", "person:anna", {"seite": "/einrichten/passwoerter"}))
        self.assertNotIn("anna", f["detail"])
        self.assertNotIn("b@x", json.dumps(st).lower())
        self.assertNotIn(LDAP_PW, r.stdout + r.stderr + json.dumps(st))

    def test_an_account_no_login_has_asks_for_nothing(self):
        _, st = run(Fake().url, FakeLLDAP([{"id": "carl", "email": "c@x"}]).url)
        self.assertEqual(st["findings"], [])

    def test_lldap_refusing_is_not_measured_so_no_task_closes(self):
        _, st = run(Fake().url, FakeLLDAP([], refuse=True).url)
        self.assertEqual(st["detail"], "3 Konten, 2 mit zweitem Faktor · 1 gesperrt")
        self.assertTrue(st["findings"][0]["unmeasured"], st["findings"])
        self.assertNotIn("neue_aufgabe", st["findings"][0])

    def test_whose_phone_app_is_signed_in(self):
        # owner 2026-12-11: per login only the day its first Android or iOS app registered; a browser or a
        # desktop app is none; no device name, no address, no refresh token leaves
        lldap = FakeLLDAP([{"id": "anna", "email": "B@X"}, {"id": "carl", "email": "c@x"}, {"id": "dora", "email": "d@x"}]).url
        r, st = run(Fake().url, lldap, vault_db(DEVICES))
        self.assertEqual(st["gesehen"], {"anna": "2026-11-04", "dora": "2026-12-01"})
        self.assertEqual(st["detail"], "3 Konten, 2 mit zweitem Faktor · 1 gesperrt")
        out = json.dumps(st)
        for word in ("Pixel", "b@x", "-refresh-", LDAP_PW):
            self.assertNotIn(word, out + r.stdout + r.stderr)

    def test_a_device_still_in_the_wal_counts(self):
        db = vault_db(DEVICES[:1] + [("u-c", "2026-12-10 20:00:00", 1)], wal=True)
        self.assertTrue(os.path.getsize(db + "-wal") > 0)
        _, st = run(Fake().url, FakeLLDAP([{"id": "anna", "email": "b@x"}, {"id": "carl", "email": "c@x"}]).url, db)
        self.assertEqual(st["gesehen"], {"anna": "2026-11-04", "carl": "2026-12-10"})

    def test_an_address_no_login_has_is_nobodys(self):
        _, st = run(Fake().url, FakeLLDAP([{"id": "carl", "email": "c@x"}]).url, vault_db(DEVICES))
        self.assertEqual(st["gesehen"], {})

    def test_without_the_database_the_phones_are_not_measured(self):
        # the field is left out, never empty: Homes must not read „no app“ from a check that did not look
        _, st = run(Fake().url, FakeLLDAP([{"id": "anna", "email": "b@x"}]).url, "/nonexistent/db.sqlite3")
        self.assertNotIn("gesehen", st)
        self.assertEqual([f["detail"] for f in st["findings"] if f.get("unmeasured")], ["Wessen Handy-App angemeldet ist, nicht gemessen (OSError)"])

    def test_without_lldap_no_phones(self):
        _, st = run(Fake().url, FakeLLDAP([], refuse=True).url, vault_db(DEVICES))
        self.assertNotIn("gesehen", st)
        _, st = run(Fake().url, None, vault_db(DEVICES))
        self.assertNotIn("gesehen", st)

    def test_down_is_not_measured(self):
        _, st = run("http://127.0.0.1:9")
        self.assertTrue(st["detail"].startswith("nicht gemessen: Vaultwarden antwortet nicht"), st["detail"])


if __name__ == "__main__":
    unittest.main()
