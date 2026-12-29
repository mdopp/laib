"""#254: immich's post-deploy re-sets Immich's OAuth settings from Laib's
secret on every apply, against a fake Immich API.

ServiceBay PUT /api/system-config with an admin login on every deploy and
repaired a secret that drifted in the database (#1556 there). Here the hook
needs the admin's password once: it mints an API key limited to the system
config and hands it back (`laib-secret:`), so a later password change in the
app does not lock it out. A secret left in Immich's database by ServiceBay
is simply overwritten: no carry-over of the old OIDC secret."""
import json, os, subprocess, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "post-deploy"
OIDC = "laib-oidc-Zt7"
PW = "-admin-pw-4k"
IMMICH = {}


def fresh():
    IMMICH.clear()
    IMMICH.update(admin=None, keys={}, puts=0, config={"oauth": {"enabled": False, "issuerUrl": "", "clientId": "", "clientSecret": "",
                  "timeout": 30000, "buttonText": "Login with OAuth", "autoRegister": True, "autoLaunch": False,
                  "tokenEndpointAuthMethod": "client_secret_post", "profileSigningAlgorithm": "none", "signingAlgorithm": "RS256",
                  "scope": "openid email profile", "mobileOverrideEnabled": False, "mobileRedirectUri": ""},
                  "storageTemplate": {"enabled": True, "template": "{{y}}/{{MM}}"},
                  "server": {"externalDomain": "", "loginPageMessage": "Willkommen"}}, proxy="ok")


class FakeImmich(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body=None):
        data = json.dumps(body).encode() if body is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        return json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")

    def who(self):
        """the permissions of the caller: an admin session has all, a key its own"""
        if self.headers.get("x-api-key") in IMMICH["keys"]:
            return IMMICH["keys"][self.headers["x-api-key"]]
        if self.headers.get("Authorization") == "Bearer session-1":
            return ["all"]
        return None

    def do_GET(self):
        if self.path == "/share/healthcheck":   # immich-public-proxy, on the same fake for the test
            if IMMICH["proxy"] is None:
                return self.reply(503)
            data = IMMICH["proxy"].encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            return self.wfile.write(data)
        if self.path == "/api/server/ping":
            return self.reply(200, {"res": "pong"})
        if self.path == "/api/server/config":
            return self.reply(200, {"isInitialized": IMMICH["admin"] is not None, "isOnboarded": False})
        if self.path == "/api/system-config":
            p = self.who()
            if p is None or not ({"all", "systemConfig.read"} & set(p)):
                return self.reply(401, {"message": "Invalid API key"})
            return self.reply(200, IMMICH["config"])
        self.reply(404)

    def do_POST(self):
        b = self.body()
        if self.path == "/api/auth/admin-sign-up":
            if IMMICH["admin"]:
                return self.reply(400, {"message": "The server already has an admin"})
            IMMICH["admin"] = (b["email"], b["password"])
            return self.reply(201, {"id": "u1", "email": b["email"]})
        if self.path == "/api/auth/login":
            if IMMICH["admin"] != (b.get("email"), b.get("password")):
                return self.reply(401, {"message": "Incorrect email or password"})
            return self.reply(201, {"accessToken": "session-1", "userEmail": b["email"], "isAdmin": True})
        if self.path == "/api/auth/change-password":   # the user's own, with the current one
            if self.who() != ["all"] or IMMICH["admin"][1] != b.get("password"):
                return self.reply(401, {"message": "Wrong password"})
            IMMICH["admin"] = (IMMICH["admin"][0], b["newPassword"])
            return self.reply(200, {"email": IMMICH["admin"][0]})
        if self.path == "/api/api-keys":
            if self.who() != ["all"]:
                return self.reply(401, {})
            secret = f"key-{len(IMMICH['keys']) + 1}"
            IMMICH["keys"][secret] = b["permissions"]
            return self.reply(201, {"secret": secret, "id": secret, "name": b.get("name"), "permissions": b["permissions"]})
        self.reply(404)

    def do_PUT(self):
        b = self.body()
        if self.path == "/api/system-config":
            p = self.who()
            if p is None or not ({"all", "systemConfig.update"} & set(p)):
                return self.reply(401, {"message": "Missing required permission: systemConfig.update"})
            IMMICH["config"], IMMICH["puts"] = b, IMMICH["puts"] + 1
            return self.reply(200, b)
        self.reply(404)


class PostDeploy(unittest.TestCase):
    def setUp(self):
        fresh()
        self.srv = HTTPServer(("127.0.0.1", 0), FakeImmich)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.shutdown)

    def run_hook(self, key="", **extra):
        env = dict(os.environ, IMMICH_URL=f"http://127.0.0.1:{self.srv.server_port}", LAIB_DOMAIN="vm.test", OIDC_SECRET=OIDC,
                   LAIB_SECRET_IMMICH_ADMIN_PASSWORD=PW, LAIB_SECRET_IMMICH_API_KEY=key, **extra)
        return subprocess.run([str(HOOK)], env=env, capture_output=True, text=True, timeout=60)

    def oauth(self):
        return IMMICH["config"]["oauth"]

    def test_a_fresh_immich_gets_an_admin_a_key_and_the_family_login(self):
        p = self.run_hook(ADMIN_EMAIL="admin@vm.test")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(IMMICH["admin"], ("admin@vm.test", PW))
        self.assertIn("laib-secret: IMMICH_API_KEY=key-1", p.stdout.splitlines())
        self.assertEqual(sorted(IMMICH["keys"]["key-1"]), ["systemConfig.read", "systemConfig.update"], "the key may do more than the system config")
        o = self.oauth()
        self.assertTrue(o["enabled"])
        self.assertEqual((o["issuerUrl"], o["clientId"], o["clientSecret"]), ("https://auth.vm.test", "immich", OIDC))
        self.assertEqual(o["tokenEndpointAuthMethod"], "client_secret_basic", "Laib registers the client with client_secret_basic (#251)")
        self.assertTrue(o["autoRegister"])
        self.assertFalse(o["autoLaunch"], "Immich's own login stays visible as the fallback")
        self.assertEqual(o["timeout"], 30000, "a field the hook does not own was not kept")
        self.assertEqual(IMMICH["config"]["storageTemplate"]["template"], "{{y}}/{{MM}}")
        self.assertNotIn(OIDC, p.stdout + p.stderr, "the OIDC secret is in the hook's output, which goes to the journal")
        self.assertNotIn(PW, p.stdout + p.stderr)

    def test_a_migrated_immich_gets_laibs_secret_and_a_second_run_changes_nothing(self):
        IMMICH["admin"] = ("anna@example.org", PW)                 # ServiceBay's admin, its password carried
        IMMICH["config"]["oauth"].update(enabled=True, issuerUrl="https://auth.vm.test", clientId="immich", clientSecret="servicebay-old")
        p = self.run_hook(ADMIN_EMAIL="anna@example.org")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.oauth()["clientSecret"], OIDC, "the secret ServiceBay left in Immich's database is still there")
        key = next(l.split("=", 1)[1] for l in p.stdout.splitlines() if l.startswith("laib-secret: IMMICH_API_KEY="))
        IMMICH["admin"] = ("anna@example.org", "changed-in-the-app")  # the admin changes her password in Immich
        puts = IMMICH["puts"]
        p = self.run_hook(key=key, ADMIN_EMAIL="anna@example.org")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(IMMICH["puts"], puts, "an unchanged config was written again")
        self.assertNotIn("laib-secret:", p.stdout, "a working key was replaced")
        IMMICH["config"]["oauth"]["clientSecret"] = "drifted"          # a restore of an older database
        p = self.run_hook(key=key, ADMIN_EMAIL="anna@example.org")
        self.assertEqual((p.returncode, self.oauth()["clientSecret"]), (0, OIDC), p.stdout + p.stderr)

    def test_a_rotation_changes_the_admin_password_in_immich_and_hands_it_back(self):
        # #665: the admin password carried from ServiceBay, rotated through Immich's own change-password
        IMMICH["admin"] = ("anna@example.org", PW)
        new = "-admin-rotated-665"
        p = self.run_hook(ADMIN_EMAIL="anna@example.org", LAIB_ROTATE_IMMICH_ADMIN_PASSWORD=new)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(IMMICH["admin"][1], new)
        self.assertIn("laib-secret: IMMICH_ADMIN_PASSWORD=" + new, p.stdout.splitlines())
        p = self.run_hook(ADMIN_EMAIL="anna@example.org", LAIB_ROTATE_IMMICH_ADMIN_PASSWORD=new)   # taken already: handed back
        self.assertIn("laib-secret: IMMICH_ADMIN_PASSWORD=" + new, p.stdout.splitlines())
        IMMICH["admin"] = ("anna@example.org", "changed-in-the-app")
        p = self.run_hook(ADMIN_EMAIL="anna@example.org", LAIB_ROTATE_IMMICH_ADMIN_PASSWORD=new)
        self.assertNotEqual(p.returncode, 0)
        self.assertNotIn("laib-secret: IMMICH_ADMIN_PASSWORD", p.stdout)

    def test_a_rotation_of_the_database_password_goes_through_psql_from_a_file(self):
        # #665: ALTER ROLE in immich-db; the value in a 0600 file in pgdata, never on argv (#214),
        # the hand-back after the psql that must run through and before the file goes
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "immich", "pgdata"))
            IMMICH["admin"] = ("anna@example.org", PW)
            new = "db-rotated-665"
            p = self.run_hook(ADMIN_EMAIL="anna@example.org", LAIB_DATA_DIR=d, LAIB_SECRET_IMMICH_DB_PASSWORD="db-carried",
                              LAIB_ROTATE_IMMICH_DB_PASSWORD=new)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            lines = [l for l in p.stdout.splitlines() if l.startswith(("laib-exec: ", "laib-secret: IMMICH_DB"))]
            self.assertEqual([l.split()[0] + " " + l.split()[2] if l.startswith("laib-exec") else l for l in lines],
                             ["laib-exec: psql", "laib-secret: IMMICH_DB_PASSWORD=" + new, "laib-exec: rm"])
            self.assertTrue(all(new not in l for l in lines if l.startswith("laib-exec")), "the password on argv")
            f = os.path.join(d, "immich", "pgdata", ".laib-rotate.sql")
            self.assertEqual(open(f).read(), f"ALTER ROLE postgres PASSWORD '{new}';\n")
            self.assertEqual(os.stat(f).st_mode & 0o777, 0o600)

    def test_no_key_and_a_refused_login_is_red_and_says_what_to_set(self):
        IMMICH["admin"] = ("anna@example.org", "something-else")
        p = self.run_hook(ADMIN_EMAIL="anna@example.org")
        self.assertNotEqual(p.returncode, 0, "the family login was not configured, yet the hook is green")
        self.assertIn("IMMICH_ADMIN_PASSWORD", p.stderr)
        self.assertIn("ADMIN_EMAIL", p.stderr)
        self.assertEqual(IMMICH["puts"], 0)


    # owner 2026-11-07: Immich's share links point at the domain itself (until 2026-12-29 fotos.<domain>), set by Laib, never before the proxy answers
    def test_the_share_links_move_to_the_proxy_once_it_answers_and_stay_there(self):
        share = f"http://127.0.0.1:{self.srv.server_port}"
        p = self.run_hook(ADMIN_EMAIL="admin@vm.test", SHARE_URL=share + "/")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(IMMICH["config"]["server"], {"externalDomain": share, "loginPageMessage": "Willkommen"})
        key = next(l.split("=", 1)[1] for l in p.stdout.splitlines() if l.startswith("laib-secret: IMMICH_API_KEY="))
        puts, IMMICH["proxy"] = IMMICH["puts"], None       # the proxy is down later: nothing to do, not red
        p = self.run_hook(key=key, ADMIN_EMAIL="admin@vm.test", SHARE_URL=share)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(IMMICH["puts"], puts, "an unchanged External domain was written again")

    def test_the_share_links_stay_while_the_proxy_does_not_answer(self):
        IMMICH["proxy"] = None
        p = self.run_hook(ADMIN_EMAIL="admin@vm.test", SHARE_URL=f"http://127.0.0.1:{self.srv.server_port}")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("NOT moved", p.stderr)
        self.assertEqual(IMMICH["config"]["server"]["externalDomain"], "")
        self.assertTrue(IMMICH["config"]["oauth"]["enabled"], "the family login waited for the share links")

    def test_without_a_share_url_the_admins_external_domain_stays(self):
        IMMICH["config"]["server"]["externalDomain"] = "https://set-by-the-admin.example"
        p = self.run_hook(ADMIN_EMAIL="admin@vm.test")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(IMMICH["config"]["server"]["externalDomain"], "https://set-by-the-admin.example")


if __name__ == "__main__":
    unittest.main()
