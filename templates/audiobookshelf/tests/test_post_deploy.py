"""Audiobookshelf's library, accounts and keys, set on every apply, against a fake ABS; no family login (owner 2026-12-29)."""
import json, os, re, subprocess, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "post-deploy"
ROOT = "-root-pw-Zt"
ABS = {}


def fresh(**over):
    ABS.clear()
    ABS.update(init=False, libraries=[], patches=0, server={"storeMetadataWithItem": False}, users=[], keys=[], n=0, settings={"authActiveAuthMethods": ["local"]})
    ABS["settings"].update(over)


class FakeABS(BaseHTTPRequestHandler):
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

    def authed(self):
        return self.headers.get("Authorization") == "Bearer access-1"

    def key(self):
        return next((k for k in ABS["keys"] if self.headers.get("Authorization") == "Bearer " + k["apiKey"]), None)

    def do_DELETE(self):
        if self.authed() and self.path.startswith("/api/libraries/"):
            ABS["libraries"] = [l for l in ABS["libraries"] if l["id"] != self.path.rsplit("/", 1)[1]]
            return self.reply(200, {})
        if not self.authed() or not self.path.startswith("/api/api-keys/"):
            return self.reply(404)
        ABS["keys"] = [k for k in ABS["keys"] if k["id"] != self.path.rsplit("/", 1)[1]]
        self.reply(200, {})

    def do_GET(self):
        if self.path == "/status":
            return self.reply(200, {"isInit": ABS["init"]})
        if self.path == "/api/me" and self.key():
            u = next(u for u in ABS["users"] if u["id"] == self.key()["userId"])
            return self.reply(200, {"id": u["id"], "username": u["username"], "type": u["type"]})
        if not self.authed():
            return self.reply(401)
        if self.path == "/api/libraries":
            return self.reply(200, {"libraries": ABS["libraries"]})
        if self.path == "/api/users":
            return self.reply(200, {"users": ABS["users"]})
        if self.path == "/api/api-keys":
            return self.reply(200, {"apiKeys": [{k: v for k, v in x.items() if k != "apiKey"} for x in ABS["keys"]]})
        if self.path == "/api/auth-settings":
            return self.reply(200, ABS["settings"])
        self.reply(404)

    def do_POST(self):
        b = self.body()
        if self.path == "/init":
            ABS["init"] = True
            self.send_response(200)                      # real ABS answers "OK", text, not JSON (vm-install run 38897720430)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", "2")
            self.end_headers()
            return self.wfile.write(b"OK")
        if self.path == "/login":
            if (b.get("username"), b.get("password")) != ("root", ROOT):
                return self.reply(401)
            return self.reply(200, {"user": {"token": "legacy-1", "accessToken": "access-1"}, "serverSettings": dict(ABS["server"])})
        if not self.authed():
            return self.reply(401)
        if self.path == "/api/libraries":
            ABS["libraries"].append({"id": f"lib-{len(ABS['libraries'])}", "name": b["name"], "mediaType": b["mediaType"],
                                     "provider": b.get("provider", "google"), "folders": [{"id": "fo-x", "fullPath": f["fullPath"]} for f in b["folders"]]})
            return self.reply(200, ABS["libraries"][-1])
        if self.path == "/api/users":
            if any(u["username"] == b["username"] for u in ABS["users"]):
                return self.reply(400)
            ABS["users"].append({"id": f"usr-{b['username']}", "username": b["username"], "type": b.get("type", "user"), "permissions": b.get("permissions", {})})
            return self.reply(200, {"user": ABS["users"][-1]})
        if self.path == "/api/api-keys":
            ABS["n"] += 1
            k = {"id": f"key-{ABS['n']}", "name": b["name"], "userId": b["userId"], "isActive": b.get("isActive"), "apiKey": f"abs-api-key-{ABS['n']}"}
            ABS["keys"].append(k)
            return self.reply(200, {"apiKey": k})
        self.reply(404)

    def do_PATCH(self):
        b = self.body()
        if self.authed() and (m := re.fullmatch(r"/api/users/([^/]+)", self.path)):
            u = next(u for u in ABS["users"] if u["id"] == m.group(1))
            if "username" in b and any(x["username"] == b["username"] for x in ABS["users"] if x is not u):
                return self.reply(500, {"error": "Username already taken"})   # UserController.update
            u.update({k: v for k, v in b.items() if k in ("type", "isActive", "permissions", "username")})
            return self.reply(200, {"success": True, "user": u})
        if self.path == "/api/settings" and self.authed():
            ABS["server"].update(b)
            return self.reply(200, {"success": True, "serverSettings": ABS["server"]})
        if self.path != "/api/auth-settings" or not self.authed():
            return self.reply(404)
        ABS["patches"] += 1
        ABS["settings"].update(b)
        self.reply(200, {"updated": True})


class PostDeploy(unittest.TestCase):
    def setUp(self):
        self.srv = HTTPServer(("127.0.0.1", 0), FakeABS)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.shutdown)

    def run_hook(self, ma_key="", homes_key=""):
        env = dict(os.environ, ABS_URL=f"http://127.0.0.1:{self.srv.server_port}", LAIB_DOMAIN="vm.test",
                   LAIB_SECRET_ABS_ROOT_PASSWORD=ROOT, LAIB_SECRET_ABS_MA_TOKEN=ma_key,
                   LAIB_SECRET_HOMES_ABS_TOKEN=homes_key)
        p = subprocess.run([sys.executable, str(HOOK)], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.handed = dict(l[len("laib-secret: "):].split("=", 1) for l in p.stdout.splitlines() if l.startswith("laib-secret: "))
        rest = "\n".join(l for l in (p.stdout + p.stderr).splitlines() if not l.startswith("laib-secret: "))
        for v in (ROOT, *self.handed.values()):
            self.assertNotIn(v, rest, "a secret is in the hook's output, which goes to the journal")
        return p

    def test_a_fresh_abs_gets_the_library_and_no_family_login(self):
        fresh()
        self.run_hook()
        self.assertEqual((ABS["settings"]["authActiveAuthMethods"], ABS["patches"]), (["local"], 0))
        libs = {l["name"]: l for l in ABS["libraries"]}
        self.assertEqual(sorted(libs), ["Hörbücher & Hörspiele"])
        self.assertEqual((libs["Hörbücher & Hörspiele"]["mediaType"], libs["Hörbücher & Hörspiele"]["folders"][0]["fullPath"],
                          libs["Hörbücher & Hörspiele"]["provider"]), ("book", "/audiobooks", "audible.de"))
        # #646: metadata.json and the cover go next to the files, the audio files stay as they are
        self.assertTrue(ABS["server"]["storeMetadataWithItem"])

    def test_the_login_an_earlier_version_set_up_goes_once_and_the_accounts_stay(self):
        # owner 2026-12-29: nobody uses ABS's page or app
        fresh(authActiveAuthMethods=["local", "openid"])
        ABS["init"] = True
        ABS["users"] = [{"id": "usr-anna", "username": "anna", "type": "user", "permissions": {}}]
        self.run_hook()
        self.run_hook()
        self.assertEqual((ABS["settings"]["authActiveAuthMethods"], ABS["patches"]), (["local"], 1))
        self.assertIn("anna", [u["username"] for u in ABS["users"]])

    def test_music_assistant_gets_an_account_and_a_key_of_its_own(self):
        # #646: Music Assistant plays the books on the speakers. Its own ABS user, no admin,
        # and an API key handed back to Laib (music-assistant declares it: the same apply connects MA)
        fresh()
        self.run_hook()
        (u,) = [u for u in ABS["users"] if u["username"] == "musicassistant"]
        self.assertEqual(u["type"], "user")
        self.assertFalse(u["permissions"].get("update") or u["permissions"].get("delete") or u["permissions"].get("upload"))
        key = self.handed.get("ABS_MA_TOKEN")
        self.assertTrue(key, "no key for Music Assistant")
        self.assertEqual([k["isActive"] for k in ABS["keys"] if k["userId"] == u["id"]], [True])
        homes = self.handed["HOMES_ABS_TOKEN"]
        self.run_hook(ma_key=key, homes_key=homes)
        self.assertEqual((self.handed, len(ABS["keys"])), ({}, 2), "a working key was replaced")
        self.run_hook(ma_key="a-key-abs-does-not-know", homes_key=homes)
        self.assertEqual(list(self.handed), ["ABS_MA_TOKEN"])
        self.assertEqual([k["apiKey"] for k in ABS["keys"] if k["userId"] == u["id"]], [self.handed["ABS_MA_TOKEN"]], "the old key of that name still works")
        self.assertIn(homes, [k["apiKey"] for k in ABS["keys"]], "replacing Music Assistant's key took Homes' with it")
        self.assertEqual(len([u for u in ABS["users"] if u["username"] == "musicassistant"]), 1)

    def test_homes_gets_an_administrator_and_a_key_of_its_own(self):
        # #676 (haus#123): Homes keeps each person's place in a book with a key of that person's, which ABS
        # allows administrators only to make (isAdminOrUp). Its own account `homes` and an API key, handed back as
        # HOMES_ABS_TOKEN; the homes template declares it, so the same apply gives Homes the audiobooks
        fresh()
        self.run_hook()
        (u,) = [u for u in ABS["users"] if u["username"] == "homes"]
        self.assertEqual(u["type"], "admin")
        key = self.handed.get("HOMES_ABS_TOKEN")
        self.assertTrue(key, "no key for Homes")
        self.assertEqual([(k["name"], k["isActive"]) for k in ABS["keys"] if k["userId"] == u["id"]], [("Homes (laib)", True)])
        self.run_hook(ma_key=self.handed["ABS_MA_TOKEN"], homes_key=key)
        self.assertEqual(self.handed, {}, "a working key was replaced")
        self.run_hook(ma_key="", homes_key="a-key-abs-does-not-know")
        self.assertIn("HOMES_ABS_TOKEN", self.handed)
        self.assertEqual([k["apiKey"] for k in ABS["keys"] if k["userId"] == u["id"]], [self.handed["HOMES_ABS_TOKEN"]])

    def test_an_account_homes_that_is_no_administrator_becomes_one(self):
        fresh()
        ABS["init"] = True
        ABS["users"] = [{"id": "usr-homes", "username": "homes", "type": "user", "permissions": {}}]
        self.run_hook()
        self.assertEqual([u["type"] for u in ABS["users"] if u["username"] == "homes"], ["admin"])
        self.assertTrue(self.handed.get("HOMES_ABS_TOKEN"))

    def test_libraries_the_owner_made_are_kept_by_their_folder(self):
        fresh()
        ABS["init"] = True
        ABS["libraries"] = [{"id": "own", "name": "Meine Bücher", "mediaType": "book", "provider": "google", "folders": [{"fullPath": "/audiobooks"}]}]
        self.run_hook()
        self.assertEqual(sorted(l["name"] for l in ABS["libraries"]), ["Meine Bücher"])

    def test_the_podcast_library_goes_because_podcasts_are_homes(self):
        # owner 2026-12-27: „Podcasts ganz von Audiobookshelf lösen, Hörbücher bleiben dort“
        fresh()
        ABS["init"] = True
        lib = lambda i, kind, *folders: {"id": i, "name": i, "mediaType": kind, "folders": [{"fullPath": f} for f in folders]}
        ABS["libraries"] = [lib("books", "book", "/audiobooks"), lib("ours", "podcast", "/podcasts"), lib("own", "podcast", "/audiobooks/lesungen")]
        self.run_hook()
        self.assertEqual([l["id"] for l in ABS["libraries"]], ["books", "own"])


if __name__ == "__main__":
    unittest.main()
