"""#1421: the owner sees and restarts one Werkstatt session from Signal. The
Werkstatt's door (werkstatt-sitzungen dienen) answers the Bote's laib-werkstatt-sitzung
with its own bearer, never through Laib: every session's state, one session's
window (redacted), and a restart of exactly that one — never its sibling by
tmux's prefix match. Real tmux, a fake claude that logs each start, the door as
the image runs it, and the Bote's plugin driving it."""
import getpass, importlib.util, json, os, shutil, socket, subprocess, tempfile, time, unittest, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
SCRIPT = HERE / "sitzungen.py"
PLUGIN = HERE.parent / "templates" / "bote" / "werkstatt_sitzung_plugin.py"

IDLE = "❯ \n  ⏵⏵ bypass permissions on (shift+tab to cycle)         /rc\n"
DIALOG = "│ Allow external CLAUDE.md file imports? │\n│ ❯ 1. Yes, allow external imports │\n│ Enter to confirm · Esc to cancel │\nexport X_TOKEN=sk-ant-oat01-canary1421canary1421\n"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
class Tuer(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.ws, self.home, sock, self.screens = (self.root / n for n in ("workspace", "home", "tmux", "screens"))
        for d in (self.ws, self.home, sock, self.screens):
            d.mkdir()
        self.log = self.root / "starts.log"
        self.fake = self.root / "bin" / "claude"
        self.fake.parent.mkdir()
        # logs each start, draws its screen (the second screen after a restart, if there is one), waits
        self.fake.write_text('#!/bin/sh\nn=$(basename "$PWD")\necho "$n" >> "$STARTS"\n'
                             'if [ -e "$SCREENS/$n.danach" ] && [ "$(grep -cx "$n" "$STARTS")" -gt 1 ]; then cat "$SCREENS/$n.danach"; else cat "$SCREENS/$n"; fi\nsleep 60\n')
        self.fake.chmod(0o755)
        self.sessions_cmd = self.root / "bin" / "werkstatt-sessions"
        self.sessions_cmd.write_text('#!/bin/sh\necho pass >> "$STARTS"\n')
        self.sessions_cmd.chmod(0o755)
        self.token = "tuer-1421-" + "x" * 20
        tf = self.root / "token"
        tf.write_text(self.token + "\n")
        self.port = free_port()
        self.env = dict(os.environ, HOME=str(self.home), TMUX_TMPDIR=str(sock), WERKSTATT_WORKSPACE=str(self.ws),
                        WERKSTATT_CLAUDE=str(self.fake), WERKSTATT_STATUS=str(self.root / "nostatus" / "s.json"), SCREENS=str(self.screens),
                        STARTS=str(self.log), WERKSTATT_SITZUNGEN_GNADE="0", WERKSTATT_USER=getpass.getuser(),
                        WERKSTATT_SITZUNGEN_TOKEN_FILE=str(tf), WERKSTATT_SITZUNGEN_LISTEN="127.0.0.1:%d" % self.port,
                        WERKSTATT_SESSIONS_CMD=str(self.sessions_cmd))
        self.env.pop("TMUX", None)
        self.addCleanup(lambda: subprocess.run(["tmux", "kill-server"], env=self.env, capture_output=True))

    def serve(self):
        door = subprocess.Popen(["python3", "-I", str(SCRIPT), "dienen"], env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.addCleanup(door.wait)
        self.addCleanup(door.kill)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.2).close()
                return
            except OSError:
                time.sleep(0.1)
        self.fail("the door did not open: %s" % door.stderr.read())

    def session(self, name, screen, after=None, start=True):
        d = self.ws / name
        (d / ".git").mkdir(parents=True)
        (d / "CLAUDE.md").write_text("# rules\n")
        (self.screens / name).write_text(screen)
        if after:
            (self.screens / (name + ".danach")).write_text(after)
        if not start:
            return
        has = subprocess.run(["tmux", "has-session", "-t", "=claude"], env=self.env, capture_output=True).returncode == 0
        args = ["new-window", "-d", "-t", "=claude:"] if has else ["new-session", "-d", "-s", "claude", "-x", "100", "-y", "30"]
        subprocess.run(["tmux", "-f", str(HERE / "tmux.conf"), *args, "-n", name, "-c", str(d), str(self.fake)], env=self.env, check=True)

    def call(self, method, path, token=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), method=method, data=b"" if method == "POST" else None,
                                     headers={"Authorization": "Bearer " + (self.token if token is None else token)})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def starts(self, name):
        time.sleep(0.6)
        return self.log.read_text().split().count(name) if self.log.exists() else 0

    def test_only_the_bearer_gets_an_answer(self):
        self.session("homes", IDLE)
        self.serve()
        for tok in ("", "falsch", self.token + "x"):
            self.assertEqual(self.call("GET", "/sitzungen", token=tok)[0], 401, tok)
        self.assertEqual(self.call("GET", "/sitzungen")[0], 200)

    def test_every_session_and_one_with_its_window_redacted(self):
        self.session("homes", DIALOG)
        self.session("laib", IDLE)
        self.serve()
        time.sleep(0.6)
        code, body = self.call("GET", "/sitzungen")
        self.assertEqual(code, 200)
        self.assertEqual({s["name"]: s["zustand"] for s in body["sitzungen"]}, {"homes": "nicht erreichbar", "laib": "erreichbar"})
        code, body = self.call("GET", "/sitzungen/homes")
        self.assertEqual(code, 200)
        self.assertIn("Allow external CLAUDE.md file imports?", body["warum"])
        self.assertIn("Yes, allow external imports", body["fenster"])
        self.assertNotIn("canary1421", json.dumps(body))

    def test_a_restart_restarts_that_one_session_and_not_its_sibling(self):
        self.session("homes", DIALOG, after=IDLE)
        self.session("homes-android", IDLE)
        self.serve()
        self.assertEqual((self.starts("homes"), self.starts("homes-android")), (1, 1))
        code, body = self.call("POST", "/sitzungen/homes/neu")
        self.assertEqual(code, 200, body)
        self.assertTrue(body["ok"])
        self.assertEqual((self.starts("homes"), self.starts("homes-android")), (2, 1), "the sibling was restarted, or homes was not")
        self.assertEqual(self.call("GET", "/sitzungen/homes")[1]["zustand"], "erreichbar")
        code, body = self.call("POST", "/sitzungen/homes/neu")
        self.assertEqual(code, 409, "a second restart within its rest keeps it from connecting")
        self.assertIn("startet gerade neu", body["satz"])
        self.assertEqual(self.starts("homes"), 2)

    def test_names_only_from_the_expected_sessions_exactly(self):
        self.session("homes", IDLE)
        self.session("flut", IDLE)
        off = self.home / ".werkstatt" / "no-autostart"
        off.mkdir(parents=True)
        (off / "flut").write_text("")
        self.serve()
        for path in ("/sitzungen/hom", "/sitzungen/hom/neu", "/sitzungen/flut/neu", "/sitzungen/..%2Fhomes/neu", "/sitzungen/-x/neu", "/sitzungen/a:b/neu"):
            method = "POST" if path.endswith("/neu") else "GET"
            self.assertIn(self.call(method, path)[0], (404, 409), path)
        self.assertEqual(self.starts("homes"), 1)
        self.assertEqual(self.starts("flut"), 1)
        self.assertEqual(self.call("GET", "/sitzungen/homes/neu")[0], 405, "a restart is a POST")
        self.assertEqual(self.call("POST", "/sitzungen/homes")[0], 405)

    def test_a_session_without_a_window_is_started_by_a_pass(self):
        self.session("homes", IDLE, start=False)
        subprocess.run(["tmux", "new-session", "-d", "-s", "claude", "-n", ".werkstatt"], env=self.env, check=True)
        self.serve()
        code, body = self.call("POST", "/sitzungen/homes/neu")
        self.assertEqual(code, 200, body)
        self.assertIn("pass", self.log.read_text().split())

    def test_the_owner_heals_a_session_from_signal(self):
        # Ablauf L-131
        self.session("homes", DIALOG, after=IDLE)
        self.serve()
        spec = importlib.util.spec_from_file_location("werkstatt_sitzung_plugin", PLUGIN)
        plugin = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plugin)
        hermes = self.root / "hermes"
        hermes.mkdir()
        (hermes / "auftrag-admins.json").write_text(json.dumps({"admins": ["signal:+4917600000001"]}))
        owner = {"platform": "signal", "chat_type": "dm", "user_id": "+4917600000001"}
        os.environ.update(HERMES_HOME=str(hermes), WERKSTATT_SITZUNGEN_URL="http://127.0.0.1:%d" % self.port, WERKSTATT_SITZUNGEN_TOKEN=self.token)
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in ("HERMES_HOME", "WERKSTATT_SITZUNGEN_URL", "WERKSTATT_SITZUNGEN_TOKEN")])
        time.sleep(0.6)
        said = plugin.handle("Werkstatt-Sitzung homes hängt", owner)
        self.assertIn("homes: nicht erreichbar – wartet auf „Allow external CLAUDE.md file imports?“", said)
        self.assertIn("„Werkstatt-Sitzung homes neu“", said)
        said = plugin.handle("Werkstatt-Sitzung homes neu", owner, sleep=lambda _: time.sleep(0.3))
        self.assertEqual(said, "homes ist neu gestartet und wieder in der Claude-App erreichbar.")
        self.assertIn("homes: erreichbar", plugin.handle("Werkstatt-Sitzungen", owner))
        other = dict(owner, user_id="+4917600000002")
        self.assertEqual(plugin.handle("Werkstatt-Sitzung homes neu", other), "Nach den Werkstatt-Sitzungen fragen nur die Admins der Box.")
        self.assertEqual(self.starts("homes"), 2, "a refused sender restarted it")


class Wiring(unittest.TestCase):
    def test_the_door_runs_as_dev_with_its_token_in_a_file(self):
        entry = (HERE / "entrypoint.sh").read_text()
        self.assertIn("werkstatt-sitzungen dienen", entry)
        self.assertIn('> /run/laib/sitzungen-token && chmod 600 /run/laib/sitzungen-token', entry)
        tpl = HERE.parent / "templates"
        self.assertIn("PublishPort=8792:8792", (tpl / "werkstatt" / "werkstatt.container").read_text())
        self.assertIn("{port: 8792, lan: false}", (tpl / "werkstatt" / "laib.yml").read_text())

    def test_the_door_stays_shut_without_a_token(self):
        p = subprocess.run(["python3", "-I", str(SCRIPT), "dienen"], env=dict(os.environ, WERKSTATT_SITZUNGEN_TOKEN_FILE="/nonexistent"),
                           capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, 1)
        self.assertIn("door stays shut", p.stderr)


if __name__ == "__main__":
    unittest.main()
