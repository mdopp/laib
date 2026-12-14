"""#1402 (owner 2026-12-06, „wer ins Netz schaut, kann höchstens vorschlagen“):
the Auftragsbrett's workers reach Laib only as the hand arbeiter (read and
propose). The lane qwen runs as the user arbeiter in the dev container and
cannot open /run/laib (the werkstatt hand) or dev's home; the Claude lane's
container holds no werkstatt token and shares neither dev's /workspace nor
its caches. The kernel side (arbeiter's tools/list, its refusals) is
cmd/laib/arbeiter1402_test.go; the real image under systemd, where a worker's
uid is really refused the big token, is scripts/boot-werkstatt.sh."""
import json, os, re, stat, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
ROOT = HERE.parent
TPL = ROOT / "templates" / "werkstatt"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_home241 import Box  # noqa: E402  the entrypoint in a temp root

# arbeiter's tools/list as the kernel answers it (state.ArbeiterHand): reading verbs and propose
ARBEITER_TOOLS = ["status", "context", "net", "inbox", "logs", "propose"]


class FakeLaib:
    """laib serve's /mcp: the werkstatt token gets claude session tokens, the arbeiter token its tools"""

    def __init__(self):
        self.calls, fake = [], self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                bearer = self.headers.get("Authorization", "")
                fake.calls.append((bearer, req["method"], (req.get("params") or {}).get("name")))
                result = {}
                if req["method"] == "tools/list":
                    names = ARBEITER_TOOLS if bearer == "Bearer arbeiter-1402" else ARBEITER_TOOLS + ["apply", "exec", "approve"]
                    result = {"tools": [{"name": "laib_" + n, "description": n, "inputSchema": {"type": "object", "properties": {}}} for n in names]}
                elif req["method"] == "tools/call":
                    name = req["params"]["name"]
                    if name == "laib_session":
                        result = {"content": [{"type": "text", "text": json.dumps({"token": "claude-1402", "expires": "2999-01-01T00:00:00+00:00"})}]}
                    else:
                        result = {"content": [{"type": "text", "text": f"{name} as {bearer}"}]}
                body = json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": result}).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/mcp"


class TheWrapperPicksTheTokenItMayRead(unittest.TestCase):
    def setUp(self):
        self.fake = FakeLaib()
        self.addCleanup(self.fake.srv.shutdown)
        self.run_dir, self.arbeiter = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp()) / "laib-token"
        (self.run_dir / "werkstatt-token").write_text("werkstatt-1402")
        self.arbeiter.write_text("arbeiter-1402")

    def laib(self, *args, code=0):
        env = {k: v for k, v in os.environ.items() if not k.startswith("LAIB_")}
        env.update(LAIB_MCP_URL=self.fake.url, LAIB_RUN_DIR=str(self.run_dir), LAIB_ARBEITER_FILE=str(self.arbeiter))
        p = subprocess.run([sys.executable, str(HERE / "laibctl.py"), *args], env=env, capture_output=True, text=True, timeout=30,
                           stdin=subprocess.DEVNULL)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return p.stdout, p.stderr

    def as_worker(self):
        """the worker's view: /run/laib is dev's 0700, so nothing in it can be read"""
        if os.geteuid() == 0:
            self.skipTest("root reads every file; the image's real uids are scripts/boot-werkstatt.sh's")
        os.chmod(self.run_dir, 0)
        self.addCleanup(os.chmod, self.run_dir, 0o700)

    def test_a_worker_speaks_as_arbeiter_and_never_asks_for_a_claude_token(self):
        self.as_worker()
        self.assertEqual(json.loads(self.laib("--headers")[0]), {"Authorization": "Bearer arbeiter-1402"})
        out, _ = self.laib("status")
        self.assertIn("laib_status as Bearer arbeiter-1402", out)
        self.assertNotIn("laib_session", [c[2] for c in self.fake.calls], "a worker got a claude token")

    def test_a_verb_above_proposing_is_refused_in_german_and_never_called(self):
        # Ablauf L-104
        self.as_worker()
        for verb in ("apply", "exec", "approve", "restart", "session"):
            _, err = self.laib(verb, "werkstatt", code=3)
            self.assertIn(f"„{verb}“ darf ein Arbeiter vom Auftragsbrett nicht", err)
            self.assertIn("laib propose", err)
        self.assertNotIn("tools/call", [c[1] for c in self.fake.calls], "a refused verb reached the kernel")
        out, _ = self.laib("propose", "--set", "services/x/values.yml:A=1", "weil")
        self.assertIn("laib_propose as Bearer arbeiter-1402", out)

    def test_the_owners_session_keeps_its_hand(self):
        # dev reads /run/laib: the werkstatt hand's claude session token, never the workers'
        out, _ = self.laib("apply", "--reason", "x")
        self.assertIn("laib_apply as Bearer claude-1402", out)


class TheUnits(unittest.TestCase):
    def unit(self, name):
        return (TPL / name).read_text()

    def volumes(self, name):
        return [l.split("=", 1)[1].split(":")[0] for l in self.unit(name).splitlines() if l.startswith("Volume=")]

    def test_the_claude_lane_mounts_no_big_token_and_nothing_dev_runs(self):
        lane = self.unit("werkstatt-claudelane.container")
        env = [l for l in lane.splitlines() if l.startswith("Environment=")]
        self.assertIn("Environment=LAIB_ARBEITER_TOKEN=${ARBEITER_TOKEN}", env)
        for big in ("WERKSTATT_TOKEN", "LAIB_PI_TOKEN", "LAIB_TOKEN=", "MESSEN_TOKEN", "AUTOMAT_TOKEN"):
            self.assertFalse([l for l in env if big in l], f"the Claude lane gets {big}")
        vols = self.volumes("werkstatt-claudelane.container")
        for dev in ("${DATA_DIR}/werkstatt/home", "${DATA_DIR}/werkstatt/workspace", "${DATA_DIR}/werkstatt/cache"):
            self.assertNotIn(dev, vols, f"the Claude lane writes {dev}, which dev runs with the werkstatt hand")
        self.assertRegex(lane, r"(?m)^Tmpfs=/run/arbeiter$")

    def test_the_dev_container_hands_the_workers_their_own_token(self):
        unit = self.unit("werkstatt.container")
        self.assertIn("Environment=LAIB_ARBEITER_TOKEN=${ARBEITER_TOKEN}", unit)
        self.assertRegex(unit, r"(?m)^Tmpfs=/run/arbeiter$")
        contract = self.unit("laib.yml")
        self.assertRegex(contract, r"- name: LAIB_ARBEITER_TOKEN\b[^\n]*\n    external: true\n    mint: arbeiter\n")
        self.assertIn("ARBEITER_TOKEN: !secret LAIB_ARBEITER_TOKEN", self.unit("values.example.yml"))

    def test_the_image_has_a_worker_user_outside_devs_group(self):
        cf = (HERE / "Containerfile").read_text()
        m = re.search(r"useradd -m -u (\d+) -s /bin/bash -G (\S+) arbeiter", cf)
        self.assertIsNotNone(m, "no user arbeiter in the image")
        self.assertNotEqual(m.group(1), "1000", "arbeiter is dev's uid")
        self.assertNotIn("dev", m.group(2).split(","), "arbeiter is in dev's group")
        self.assertIn("usermod -aG arbeiter dev", cf, "dev reads the worker's sessions (the model test)")
        # the profile's caches are the user's own: arbeiter never writes dev's ~/.cache
        self.assertIn('NPM_CONFIG_CACHE="$HOME/.cache/npm"', cf)


class TheEntrypoint(unittest.TestCase):
    def box(self):
        return Box(self)   # /run/arbeiter, /home/arbeiter and the board under its temp root: the gateway is not started

    def test_the_owners_container_keeps_both_hands_apart(self):
        b = self.box()
        argv = b.start(LAIB_WERKSTATT_TOKEN="werkstatt-1402", LAIB_ARBEITER_TOKEN="arbeiter-1402")
        self.assertEqual((b.root / "run/laib/werkstatt-token").read_text(), "werkstatt-1402")
        tok = b.root / "run/arbeiter/laib-token"
        self.assertEqual(tok.read_text(), "arbeiter-1402")
        self.assertEqual(stat.S_IMODE(tok.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((b.root / "run/arbeiter").stat().st_mode), 0o700)
        self.assertIn(f"chown arbeiter:arbeiter {b.root}/run/arbeiter/laib-token", argv, "the worker's token is not the worker's")
        self.assertEqual(stat.S_IMODE(b.home.stat().st_mode), 0o700, "dev's home is readable by the workers")

    def test_the_claude_lane_never_writes_the_werkstatt_hand(self):
        # an older template still hands the lane LAIB_WERKSTATT_TOKEN: the new image does not take it
        b = self.box()
        argv = b.start(WERKSTATT_ROLE="claudelane", LAIB_WERKSTATT_TOKEN="werkstatt-1402", LAIB_ARBEITER_TOKEN="arbeiter-1402")
        self.assertFalse((b.root / "run/laib/werkstatt-token").exists(), "the Claude lane holds the werkstatt hand")
        self.assertEqual((b.root / "run/arbeiter/laib-token").read_text(), "arbeiter-1402")
        self.assertIn(f"chown dev:dev {b.root}/run/arbeiter/laib-token", argv, "in the lane the worker is dev")
        self.assertIn('"headersHelper":"laib --headers"', argv, "the lane's Claude gets Laib as the arbeiter hand")
        b2 = self.box()
        argv = b2.start(WERKSTATT_ROLE="claudelane", LAIB_WERKSTATT_TOKEN="werkstatt-1402")
        self.assertFalse((b2.root / "run/laib/werkstatt-token").exists())
        self.assertNotIn("claude mcp add-json", argv, "a lane without the arbeiter token keeps a laib entry")

    def test_the_gateway_runs_as_arbeiter_with_an_empty_environment(self):
        entry = (HERE / "entrypoint.sh").read_text()
        start = [l for l in entry.splitlines() if "werkstatt-brett gateway" in l and not l.lstrip().startswith("#")]
        self.assertEqual(len(start), 1, start)
        self.assertIn("setpriv --reuid=arbeiter --regid=arbeiter --init-groups --no-new-privs", start[0])
        launch = entry[entry.index("env -i HOME=/home/arbeiter"):entry.index("werkstatt-brett gateway")]
        self.assertNotIn("su ", launch, "the environment is emptied after the switch: arbeiter held it for a moment")
        self.assertIn("/run/arbeiter/brett.env", entry)
        self.assertIn('"/run/arbeiter/brett.env"', (HERE / "brett.py").read_text(), "the gateway reads dev's copy")
        self.assertIn('"/run/arbeiter/brett.env"', (HERE / "brett_arbeiter.py").read_text(), "a worker reads dev's copy")

    def test_the_model_test_s_sandbox_runs_as_arbeiter_with_an_empty_environment(self):
        # #1402's open point: a worker's answer is scored in the sandbox, which runs as arbeiter, never as dev
        entry = (HERE / "entrypoint.sh").read_text()
        start = [l for l in entry.splitlines() if "sandkasten.py dienen" in l and not l.lstrip().startswith("#")]
        self.assertEqual(len(start), 1, start)
        self.assertIn("setpriv --reuid=arbeiter --regid=arbeiter --clear-groups --no-new-privs", start[0])
        launch = entry[entry.rindex("env -i", 0, entry.index("sandkasten.py dienen")):entry.index("sandkasten.py dienen")]
        self.assertNotIn("su ", launch)
        self.assertIn("chown arbeiter:arbeiter /run/sandkasten && chmod 750 /run/sandkasten", entry)
        pruefen = (HERE / "modelltest" / "pruefen.py").read_text()
        self.assertNotIn("sys.executable", pruefen, "the scorer starts an interpreter of its own, as dev")
        self.assertNotIn("sqlite3.connect", pruefen.split('SQL_LAUF = """')[0] + pruefen.split('SQL_LAUF = """')[1].split('"""', 1)[1],
                         "the model's SQL runs in dev's process")

    def test_jetzt_starten_s_poller_runs_as_dev_in_the_owners_container_only(self):
        # owner 2026-12-11: „Jetzt starten“ on the page Modelltest; the Werkstatt pulls the queue, as dev (the test's user)
        entry = (HERE / "entrypoint.sh").read_text()
        start = [l for l in entry.splitlines() if "werkstatt modelltest sofort" in l and not l.lstrip().startswith("#")]
        self.assertEqual(len(start), 1, start)
        self.assertTrue(start[0].lstrip().startswith('su dev -c "env -i HOME=/home/dev'), start[0])
        block = entry[:entry.index("werkstatt modelltest sofort")]
        self.assertIn('if [ "${WERKSTATT_ROLE:-ssh}" = ssh ] && [ -f /opt/werkstatt/modelltest/modelltest.py ]', block[block.rindex("if ["):])


if __name__ == "__main__":
    unittest.main()
