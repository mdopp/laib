"""laib#1565, the owner's answers of 2026-12-14 („1 ja / 2 ja / 3 ja / 4 ja / 5) 3“): what a worker of the
Auftragsbrett may now do, each behind its gate, and each said on its card.

1. It sees the Werkstatt's Claude sessions and restarts one, through dev's proxy, only when the measurement
   has it unreachable past its grace: never a connected one, never at a missing login or a question in its
   window, never while Claude works in it; every restart and every refusal is a line on its card.
2. It switches a light, a switch or a cover with `werkstatt automat schalten`: a draft, as every change,
   whose code goes to the owner (automat/schalten_test.go holds the Automat's side).
4. It measures when a merged change runs on the box (`laib-app live`): merge, image, the container.
The card's logbook (werkstatt-fertig) carries those lines to the card in both lanes.

Real tmux, a fake claude, the proxy as the image runs it, fakes of gh, laib and the registry."""
import getpass, importlib.util, json, os, shutil, socket, subprocess, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
SITZUNGEN = HERE / "sitzungen.py"
CTL = HERE / "werkstattctl.py"
LAIBAPP = HERE / "laibapp.py"

VERBUNDEN = "❯ \n  ⏵⏵ bypass permissions on (shift+tab to cycle)         /rc\n"
GETRENNT = "❯ \n  Remote Control disconnected — retrying in 30s\n"
ARBEITET = "✻ Thinking… (12s · esc to interrupt)\n  Remote Control disconnected — retrying in 30s\n"
ABGEMELDET = "❯ \n  Not logged in · Please run /login\n"
FRAGE = "│ Do you want to proceed? │\n│ ❯ 1. Yes │\n│ Enter to confirm · Esc to cancel │\n"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
class Sitzungen(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.ws, self.home, sock, self.screens, self.card = (self.root / n for n in ("workspace", "home", "tmux", "screens", "karte"))
        for d in (self.ws, self.home, sock, self.screens, self.card):
            d.mkdir()
        self.log = self.root / "starts.log"
        self.fake = self.root / "bin" / "claude"
        self.fake.parent.mkdir()
        self.fake.write_text('#!/bin/sh\nn=$(basename "$PWD")\necho "$n" >> "$STARTS"\ncat "$SCREENS/$n"\nsleep 60\n')
        self.fake.chmod(0o755)
        self.env = dict(os.environ, HOME=str(self.home), TMUX_TMPDIR=str(sock), WERKSTATT_WORKSPACE=str(self.ws),
                        WERKSTATT_CLAUDE=str(self.fake), WERKSTATT_STATUS=str(self.root / "nostatus" / "s.json"),
                        SCREENS=str(self.screens), STARTS=str(self.log), WERKSTATT_SITZUNGEN_GNADE="300",
                        WERKSTATT_USER=getpass.getuser(), WERKSTATT_SITZUNGEN_RUHE="0",
                        WERKSTATT_SESSIONS_CMD="/bin/true", WERKSTATT_SITZUNGEN_BIN=str(SITZUNGEN))
        self.env.pop("TMUX", None)
        self.addCleanup(lambda: subprocess.run(["tmux", "kill-server"], env=self.env, capture_output=True))

    def session(self, name, screen):
        d = self.ws / name
        (d / ".git").mkdir(parents=True)
        (d / "CLAUDE.md").write_text("# rules\n")
        (self.screens / name).write_text(screen)
        has = subprocess.run(["tmux", "has-session", "-t", "=claude"], env=self.env, capture_output=True).returncode == 0
        args = ["new-window", "-d", "-t", "=claude:"] if has else ["new-session", "-d", "-s", "claude", "-x", "100", "-y", "30"]
        subprocess.run(["tmux", "-f", str(HERE / "tmux.conf"), *args, "-n", name, "-c", str(d), str(self.fake)], env=self.env, check=True)

    def gemessen(self, **seit):
        """the passes' memo (werkstatt-sitzungen stand): each name unreachable since that many seconds"""
        (self.home / ".werkstatt").mkdir(exist_ok=True)
        now = time.time()
        (self.home / ".werkstatt" / "sitzungen-stand.json").write_text(json.dumps(
            {n: {"warum": "x", "seit": now - s, "erst": now - s} for n, s in seit.items()}))

    def starts(self, name):
        time.sleep(0.6)
        return self.log.read_text().split().count(name) if self.log.exists() else 0

    def arbeiter(self, *args):
        p = subprocess.run([sys.executable, "-I", str(SITZUNGEN), "arbeiter", *args], env=self.env, capture_output=True, text=True, timeout=60)
        return p.returncode, json.loads(p.stdout)

    def test_only_an_unreachable_session_past_its_grace_and_idle_is_restarted(self):
        # Ablauf L-191
        for name, screen in (("homes", VERBUNDEN), ("laib", GETRENNT), ("gestalt", ARBEITET), ("app", ABGEMELDET), ("frage", FRAGE)):
            self.session(name, screen)
        self.gemessen(laib=600, gestalt=600, app=600, frage=600)
        time.sleep(0.8)
        for name, sagt in (("homes", "verbunden; ein Neustart bräche ein Gespräch ab"), ("gestalt", "arbeitet gerade"),
                           ("app", "ein Neustart meldet niemanden an"), ("frage", "beantwortet der Besitzer"),
                           ("weg", "gibt es nicht")):
            code, out = self.arbeiter("neu", name)
            self.assertEqual(code, 1, (name, out))
            self.assertIn(sagt, out["satz"], name)
            self.assertIn("Nichts getan" if name != "weg" else "", out["satz"])
        for name in ("homes", "gestalt", "app", "frage"):
            self.assertEqual(self.starts(name), 1, f"{name} was restarted")
        self.gemessen(laib=30)
        code, out = self.arbeiter("neu", "laib")
        self.assertEqual(code, 1)
        self.assertIn("erst seit einer Minute nicht erreichbar", out["satz"])
        (self.home / ".werkstatt" / "sitzungen-stand.json").unlink()
        self.assertIn("noch nicht als nicht erreichbar gemessen", self.arbeiter("neu", "laib")[1]["satz"])
        self.assertEqual(self.starts("laib"), 1)
        self.gemessen(laib=600)
        code, out = self.arbeiter("neu", "laib")
        self.assertEqual(code, 0, out)
        self.assertIn("laib war seit 10 Minuten nicht erreichbar (Remote Control: getrennt). laib startet neu", out["satz"])
        self.assertEqual(self.starts("laib"), 2)
        code, out = self.arbeiter("liste")
        self.assertEqual({s["name"]: s["zustand"] for s in out["sitzungen"]}["homes"], "erreichbar")

    def test_a_worker_asks_through_devs_proxy_and_each_restart_is_on_its_card(self):
        self.session("laib", GETRENNT)
        self.session("homes", VERBUNDEN)
        self.gemessen(laib=600)
        time.sleep(0.8)
        proxy_sock = self.root / "proxy" / "dienste.sock"
        proxy_sock.parent.mkdir()
        proxy = subprocess.Popen([sys.executable, "-I", str(CTL), "dienste-proxy", str(proxy_sock)], env=self.env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        self.addCleanup(proxy.wait)
        self.addCleanup(proxy.kill)
        for _ in range(50):
            if proxy_sock.exists():
                break
            time.sleep(0.1)
        # the worker: no tmux of its own, no key, only the proxy's socket and its card's folder
        wenv = dict(self.env, TMUX_TMPDIR=str(self.root / "kein-tmux"), WERKSTATT_PROXY=str(proxy_sock),
                    HERMES_KANBAN_WORKSPACE=str(self.card), WERKSTATT_SITZUNGEN_BIN="/nicht/da")

        def werkstatt(*args):
            return subprocess.run([sys.executable, "-I", str(CTL), "sitzungen", *args], env=wenv, capture_output=True, text=True, timeout=60)

        p = werkstatt()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("homes: erreichbar", p.stdout)
        self.assertIn("laib: nicht erreichbar (Remote Control: getrennt)", p.stdout)
        p = werkstatt("zeigen", "laib")
        self.assertIn("Remote Control disconnected", p.stdout)
        p = werkstatt("neu", "homes")
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        p = werkstatt("neu", "laib")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.starts("laib"), 2)
        self.assertEqual(self.starts("homes"), 1)
        p = werkstatt("neu", "laib; rm -rf /")
        self.assertEqual(p.returncode, 3)
        zeilen = [json.loads(z)["text"] for z in (self.card / ".karte.jsonl").read_text().splitlines()]
        self.assertEqual(len(zeilen), 2, zeilen)   # the refused name never reached the sessions
        self.assertTrue(zeilen[0].startswith("Kein Neustart: homes ist mit der Claude-App verbunden"), zeilen[0])
        self.assertTrue(zeilen[1].startswith("Neustart: laib war seit 10 Minuten nicht erreichbar"), zeilen[1])
        # the runner's Melder hands both to the card at once (werkstatt-fertig's logbook)
        F = load("werkstatt_fertig", HERE / "fertig.py")
        m = F.Melder(str(self.card), time.time() - 60)
        self.assertEqual(m.neu(), "\n".join(zeilen))
        self.assertIsNone(m.neu(time.time() + 1000), "each line once")
        proxy.kill()
        self.assertIn("bat um den Neustart von laib", proxy.stderr.read())


class Logbuch(unittest.TestCase):
    def test_outside_a_card_nothing_is_written_and_only_this_runs_lines_are_said(self):
        F = load("werkstatt_fertig", HERE / "fertig.py")
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(F.eintragen("x", env={}))
            self.assertTrue(F.eintragen("alt", env={"HERMES_KANBAN_WORKSPACE": d}, now=time.time() - 3600))
            self.assertTrue(F.eintragen("neu", env={"HERMES_KANBAN_WORKSPACE": d}))
            self.assertEqual(F.Melder(d, time.time() - 60).neu(), "neu")


class SchaltenUeberProxy(unittest.TestCase):
    """`werkstatt automat schalten` as a worker: the arguments reach the Automat typed, odd ones are refused
    before they leave the Werkstatt; the code goes to the owner (EntwurfAutomat, as test_werkstatt1358)"""

    def setUp(self):
        sys.path.insert(0, str(HERE / "tests"))
        sys.path.insert(0, str(HERE))
        import test_werkstatt1358 as t1358
        import werkstattctl
        self.w = werkstattctl
        self.f = t1358.EntwurfAutomat()
        self.addCleanup(self.f.srv.server_close)
        self.addCleanup(self.f.srv.shutdown)
        self.tmp = tempfile.mkdtemp()
        dienste = os.path.join(self.tmp, "dienste.json")
        with open(dienste, "w") as d:
            json.dump({"automat": {"url": self.f.url, "token": "k-automat"}}, d)
        self.sock = os.path.join(self.tmp, "p.sock")
        werkstattctl.DIENSTE = dienste
        ready = threading.Event()

        def bereit(srv):
            self.srv = srv
            ready.set()
        threading.Thread(target=werkstattctl.dienste_proxy, args=([self.sock], bereit), daemon=True).start()
        self.assertTrue(ready.wait(5))
        self.addCleanup(lambda: (self.srv.shutdown(), self.srv.server_close()))

    def als_arbeiter(self, *args, code=0):
        env = dict(os.environ, WERKSTATT_DIENSTE=os.path.join(self.tmp, "nicht-lesbar.json"), WERKSTATT_PROXY=self.sock)
        p = subprocess.run([sys.executable, str(CTL), "automat", *args], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return p

    def test_a_switch_goes_to_the_automat_as_a_draft_with_its_numbers(self):
        self.als_arbeiter("schalten", "--id", "light.flur", "--aktion", "an", "--helligkeit", "40", "--farbe", "255,0,0")
        self.assertEqual(self.f.calls[-1][2]["params"], {"name": "geraet_schalten", "arguments": {
            "id": "light.flur", "aktion": "an", "helligkeit": 40, "farbe": "255,0,0"}})
        self.assertEqual(self.f.calls[-1][3], "Bearer k-automat")
        n = len(self.f.calls)
        self.als_arbeiter("schalten", "--id", "light.flur", "--aktion", "an", "--helligkeit", "viel", code=1)
        for args in ({"id": "light.flur", "aktion": "an", "helligkeit": "40"}, {"id": "light.flur", "aktion": "an", "yaml": "x"},
                     {"id": "light.flur", "aktion": "x" * 21}):
            self.assertTrue(self.w.ueber_proxy("geraet_schalten", args, self.sock)[1]["result"]["isError"], args)
        self.assertEqual(len(self.f.calls), n, "nothing odd reached the Automat")


class Registry(BaseHTTPRequestHandler):
    """ghcr.io as laib-app live asks it: an anonymous token, then a tag's manifest (an index of two platforms)"""
    tags = {}

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/token"):
            body = {"token": "anon"}
        elif self.path.startswith("/v2/") and self.headers.get("Authorization") == "Bearer anon":
            tag = self.path.rsplit("/", 1)[1]
            if tag not in self.tags:
                self.send_response(404)
                self.end_headers()
                return
            body = {"manifests": [{"digest": d} for d in self.tags[tag][1:]]}
            b = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Docker-Content-Digest", self.tags[tag][0])
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        else:
            self.send_response(401)
            self.end_headers()
            return
        b = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class Live(unittest.TestCase):
    SHA = "a" * 40
    INDEX, AMD64, ALT = "sha256:" + "1" * 64, "sha256:" + "2" * 64, "sha256:" + "9" * 64

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        (self.d / "bin").mkdir()
        (self.d / "karte").mkdir()
        self.gh = self.d / "gh.json"
        self.laeuft = self.d / "laeuft"
        self.fake("gh", f'cat {self.gh}')
        self.fake("laib", f'[ "$1" = inspect ] && [ "$2" = homes ] && printf \'{{"containers": {{"systemd-homes": "running exit=0 image=ghcr.io/mdopp/homes@%s started=2026-12-14 10:34:10.5 +0000 UTC mounts=/x"}}}}\' "$(cat {self.laeuft})"')
        Registry.tags = {}
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Registry)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.env = dict(os.environ, LAIB_APP_GH=str(self.d / "bin" / "gh"), LAIB_APP_LAIB=str(self.d / "bin" / "laib"),
                        LAIB_APP_REGISTRY=f"http://127.0.0.1:{self.srv.server_address[1]}", HERMES_KANBAN_WORKSPACE=str(self.d / "karte"))

    def fake(self, name, body):
        f = self.d / "bin" / name
        f.write_text("#!/bin/bash\n" + body + "\n")
        f.chmod(0o755)

    def live(self, *extra):
        p = subprocess.run([sys.executable, "-I", str(LAIBAPP), "live", "mdopp/homes#480", "--dienst", "homes", *extra],
                           env=self.env, capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout + p.stderr

    def karte(self):
        f = self.d / "karte" / ".karte.jsonl"
        return [json.loads(z)["text"] for z in f.read_text().splitlines()] if f.exists() else []

    def test_merge_image_container_each_measured_and_the_minutes_on_the_card(self):
        # Ablauf L-192
        self.gh.write_text(json.dumps({"state": "OPEN", "mergedAt": None, "mergeCommit": None}))
        self.laeuft.write_text(self.ALT)
        self.assertEqual(self.live()[0], 9)
        self.assertEqual(self.karte(), [], "an unmeasured answer is not the card's")
        self.gh.write_text(json.dumps({"state": "MERGED", "mergedAt": "2026-12-14T10:00:00Z", "mergeCommit": {"oid": self.SHA}}))
        code, out = self.live()
        self.assertEqual(code, 8)
        self.assertIn("ist noch nicht gebaut", out)
        Registry.tags[self.SHA] = [self.INDEX, self.AMD64]
        code, out = self.live()
        self.assertEqual(code, 8)
        self.assertIn("gemerged und gebaut, die Box läuft noch mit sha256:999999999999", out)
        self.assertIn("laib updates --now", out)
        self.laeuft.write_text(self.AMD64)   # the platform's manifest, as podman names a pulled image
        code, out = self.live("--json")
        self.assertEqual(code, 0, out)
        d = json.loads(out)
        self.assertEqual((d["minuten"], d["commit"], d["image"]), (34, self.SHA, "ghcr.io/mdopp/homes"))
        self.assertIn("Live nach höchstens 34 Minuten: mdopp/homes#480 gemerged", d["satz"])
        karte = self.karte()
        self.assertEqual(len(karte), 3)
        self.assertTrue(karte[-1].startswith("Live nach höchstens 34 Minuten"), karte)

    def test_a_registry_that_is_not_ghcr_or_does_not_answer_is_not_measured(self):
        self.gh.write_text(json.dumps({"state": "MERGED", "mergedAt": "2026-12-14T10:00:00Z", "mergeCommit": {"oid": self.SHA}}))
        self.laeuft.write_text(self.ALT)
        self.env["LAIB_APP_REGISTRY"] = "http://127.0.0.1:1"
        code, out = self.live()
        self.assertEqual(code, 9, out)
        self.assertIn("die Registry antwortet nicht", out)
        self.assertEqual(self.live("x")[0], 2)   # argparse: one PR


class ClaudeLane(unittest.TestCase):
    def test_the_lane_knows_its_cards_folder_and_may_ask_for_the_sessions(self):
        lane = load("claudelane", HERE / "claudelane.py")
        cfg = {"user_home": "/h", "oauth": "", "git_token": ""}
        self.assertEqual(lane.claude_env(cfg, "t1", workspace="/w/t1")["HERMES_KANBAN_WORKSPACE"], "/w/t1")
        self.assertNotIn("HERMES_KANBAN_WORKSPACE", lane.claude_env(cfg, "t1"))
        self.assertIn("Bash(werkstatt sitzungen:*)", lane.ERLAUBT)


if __name__ == "__main__":
    unittest.main()
