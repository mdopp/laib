"""#1560, #1561: the Werkstatt's Claude login ended on 2026-12-11 without a word,
the check said „Remote Control nicht verbunden“, and logging in again needed a
computer. Now the status names the login's end and, once it ended, says so as
its own red finding with no restart; the owner gets a Signal message three days
and one day before; and Homes' Box page logs the Werkstatt in again through the
door: the link to the admin's page, his code into the waiting login, taken only
for the Werkstatt's own account. Real tmux, a fake claude, a fake bote-notify."""
import getpass, importlib.util, json, os, shutil, socket, subprocess, tempfile, threading, time, unittest, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
SCRIPT = HERE / "sitzungen.py"
CANARY = "sk-ant-oat01-canary1560canary1560"
IDLE = "❯ \n  ⏵⏵ bypass permissions on (shift+tab to cycle)         /rc\n"
GONE = "Remote Control disconnected — OAuth token unavailable — run /login\n"
DAY = 86400


def load():
    spec = importlib.util.spec_from_file_location("werkstatt_anmeldung", HERE / "anmeldung.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def credentials(home, bis, konto="konto-A", ended=False):
    d = {"claudeAiOauth": {"accessToken": "" if ended else CANARY, "refreshToken": "" if ended else CANARY + "r",
                           "expiresAt": int(bis * 1000), "refreshTokenExpiresAt": int(bis * 1000), "accountUuid": konto}}
    if ended:
        d["loginEnded"] = "time_limit"
    p = Path(home) / ".claude" / ".credentials.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d))
    return p


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Notify:
    """bote-notify: POST /mitteilung, records what it got; fail=True answers 503"""
    def __init__(self, test):
        self.got, self.fail = [], False
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if outer.fail:
                    self.send_response(503)
                else:
                    outer.got.append((self.path, self.headers.get("Authorization"), body))
                    self.send_response(200)
                self.end_headers()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        test.addCleanup(self.srv.shutdown)
        self.url = "http://127.0.0.1:%d" % self.srv.server_port


class Ende(unittest.TestCase):
    """#1560: the login's end in the status, as its own finding, and on Signal before it comes"""
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        self.konf = self.home / "anmeldung.json"
        self.old = {k: os.environ.get(k) for k in ("HOME", "WERKSTATT_ANMELDUNG_KONFIG")}
        os.environ.update(HOME=str(self.home), WERKSTATT_ANMELDUNG_KONFIG=str(self.konf))
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in self.old.items()])
        self.konf.write_text(json.dumps({"homes": "https://www.example.home", "tz": "Europe/Berlin"}))
        self.a = load()
        self.now = 1797000000   # 2026-12-11

    SESSION = {"severity": "rot", "detail": "2 Claude-Sitzungen sind nicht erreichbar: Remote Control nicht verbunden", "repair": ["restart", "werkstatt"]}

    def test_far_off_is_a_date_in_the_line_and_no_finding(self):
        credentials(self.home, self.now + 28 * DAY)
        line, findings = self.a.befunde([], self.now)
        self.assertRegex(line, r"^Claude-Anmeldung bis \d\d\.\d\d\.\d{4} \d\d:\d\d$")
        self.assertEqual(findings, [])

    def test_under_three_days_is_yellow_with_the_way_back(self):
        credentials(self.home, self.now + 2 * DAY)
        _, findings = self.a.befunde([], self.now)
        self.assertEqual([f["severity"] for f in findings], ["gelb"])
        self.assertIn("läuft am ", findings[0]["detail"])
        self.assertIn("https://www.example.home/box/claude", findings[0]["fix"])

    def test_ended_is_one_red_finding_instead_of_the_sessions_and_no_restart(self):
        for ended, bis in ((False, self.now - 60), (True, self.now - 3600), (True, self.now + DAY)):
            credentials(self.home, bis, ended=ended)
            line, findings = self.a.befunde([dict(self.SESSION)], self.now)
            self.assertTrue(line.startswith("Claude-Anmeldung abgelaufen"), line)
            self.assertEqual(len(findings), 1, findings)
            self.assertEqual(findings[0]["severity"], "rot")
            self.assertTrue(findings[0]["detail"].startswith("Claude-Anmeldung abgelaufen"))
            self.assertNotIn("Remote Control", json.dumps(findings, ensure_ascii=False))
            self.assertNotIn("repair", findings[0], "a restart does not log in")
            self.assertIn("Ein Neustart hilft nicht", findings[0]["fix"])

    def test_no_login_stored_leaves_the_sessions_findings_alone(self):
        line, findings = self.a.befunde([dict(self.SESSION)], self.now)
        self.assertEqual(line, "keine Claude-Anmeldung gespeichert")
        self.assertEqual(findings, [self.SESSION])

    def test_three_days_and_one_day_before_one_message_each(self):
        n = Notify(self)
        self.konf.write_text(json.dumps({"notify_url": n.url, "notify_token": "bote-1560", "an": "martin",
                                         "homes": "https://www.example.home", "tz": "Europe/Berlin"}))
        bis = 1799632849   # Monday, 11 January 2027 03:00:49 in Berlin
        credentials(self.home, bis)
        self.assertEqual(self.a.warnen(bis - 4 * DAY), "")
        self.assertEqual(n.got, [], "four days before is not yet")
        self.assertTrue(self.a.warnen(bis - 60 * 3600))
        self.assertEqual(self.a.warnen(bis - 50 * 3600), "", "the three-day message comes once")
        self.assertEqual(len(n.got), 1)
        path, auth, body = n.got[0]
        self.assertEqual((path, auth, body["an"]), ("/mitteilung", "Bearer bote-1560", "martin"))
        self.assertIn("am Montag, 11. Januar um 03:00", body["text"])
        self.assertIn("https://www.example.home/box/claude", body["text"])
        self.assertIn("einen Tag vorher noch einmal", body["text"])
        self.assertLessEqual(len(body["text"].splitlines()), 4)
        self.assertNotIn(CANARY, json.dumps(n.got))
        self.assertTrue(self.a.warnen(bis - 20 * 3600))
        self.assertEqual(self.a.warnen(bis - 2 * 3600), "")
        self.assertEqual(len(n.got), 2)
        self.assertIn("ab dann nicht mehr", n.got[1][2]["text"])
        self.assertEqual(self.a.warnen(bis + 60), "", "after the end the red finding speaks, laib-notify tells it")
        credentials(self.home, bis + 30 * DAY)
        self.assertTrue(self.a.warnen(bis + 28 * DAY), "a new login is warned about again")

    def test_a_late_first_look_sends_only_the_one_day_message_and_a_failed_send_is_tried_again(self):
        n = Notify(self)
        self.konf.write_text(json.dumps({"notify_url": n.url, "notify_token": "t", "an": "martin"}))
        credentials(self.home, self.now + 20 * 3600)
        n.fail = True
        self.assertEqual(self.a.warnen(self.now), "")
        n.fail = False
        self.assertTrue(self.a.warnen(self.now + 300))
        self.assertEqual(self.a.warnen(self.now + 600), "")
        self.assertEqual(len(n.got), 1)

    def test_without_the_bote_nothing_is_sent_and_nothing_breaks(self):
        credentials(self.home, self.now + DAY)
        self.assertEqual(self.a.warnen(self.now), "")

    def test_stand_writes_it_and_never_a_token(self):
        # Ablauf L-170
        ws, status = self.home / "ws", self.home / "status"
        ws.mkdir()
        status.mkdir()
        credentials(self.home, self.now - 3600, ended=True)
        env = dict(os.environ, HOME=str(self.home), WERKSTATT_WORKSPACE=str(ws), WERKSTATT_STATUS=str(status / "s.json"),
                   WERKSTATT_FAEHIG="true", TMUX_TMPDIR=str(self.home))
        subprocess.run(["python3", "-I", str(SCRIPT), "stand"], env=env, check=True, capture_output=True, timeout=30)
        text = (status / "s.json").read_text()
        st = json.loads(text)
        self.assertIn("Claude-Anmeldung abgelaufen am", st["detail"])
        red = [f["detail"] for f in st["findings"] if f["severity"] == "rot"]
        self.assertEqual(len(red), 1, red)
        self.assertTrue(red[0].startswith("Claude-Anmeldung abgelaufen am 11.12.2026 14:40: "), red)
        self.assertNotIn("canary1560", text)


@unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
class VomHandy(unittest.TestCase):
    """#1561: Homes asks the door; the link goes back to the admin's page, his code into the waiting login"""
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.ws, self.home, sock, self.screens = (self.root / n for n in ("workspace", "home", "tmux", "screens"))
        for d in (self.ws, self.home, sock, self.screens):
            d.mkdir()
        self.log = self.root / "starts.log"
        self.fake = self.root / "bin" / "claude"
        self.fake.parent.mkdir()
        self.bis = int(time.time()) + 30 * DAY
        # claude auth login: the link, then the code on stdin; a session: logs its start, draws its screen
        self.fake.write_text('#!/bin/sh\nif [ "$1 $2" = "auth login" ]; then\n'
                             '  echo "Opening browser to sign in…"; echo "If the browser didn\'t open, visit:"\n'
                             '  echo "https://claude.ai/oauth/authorize?fake1561link"; printf "Paste code here if prompted > "\n'
                             '  read c\n  case "$c" in gut-1561-code\\#*) k=konto-A;; fremd-1561-code\\#*) k=konto-B;; *) echo "Couldn\'t log in"; exit 1;; esac\n'
                             '  [ -z "$CLAUDE_CODE_OAUTH_TOKEN" ] || exit 7\n  mkdir -p "$HOME/.claude"\n'
                             '  printf \'{"claudeAiOauth":{"accessToken":"sk-ant-oat01-neu1561neu1561","refreshToken":"x","refreshTokenExpiresAt":%s000,"accountUuid":"%s"}}\' "$BIS" "$k" > "$HOME/.claude/.credentials.json"\n'
                             '  printf \'{"oauthAccount":{"accountUuid":"%s"}}\' "$k" > "$HOME/.claude.json"\n  exit 0\nfi\n'
                             'n=$(basename "$PWD")\necho "$n" >> "$STARTS"\ncat "$SCREENS/$n"\nsleep 60\n')
        self.fake.chmod(0o755)
        self.creds = credentials(self.home, time.time() - 3600, konto="konto-A", ended=True)
        self.before = self.creds.read_text()
        self.token, self.bote = "anmeldung-1561-" + "y" * 20, "tuer-1421-" + "x" * 20
        (self.root / "t-anm").write_text(self.token)
        (self.root / "t-bote").write_text(self.bote)
        self.port = free_port()
        self.env = dict(os.environ, HOME=str(self.home), TMUX_TMPDIR=str(sock), WERKSTATT_WORKSPACE=str(self.ws),
                        WERKSTATT_CLAUDE=str(self.fake), WERKSTATT_STATUS=str(self.root / "nostatus" / "s.json"), SCREENS=str(self.screens),
                        STARTS=str(self.log), WERKSTATT_SITZUNGEN_GNADE="0", WERKSTATT_USER=getpass.getuser(), BIS=str(self.bis),
                        WERKSTATT_SITZUNGEN_TOKEN_FILE=str(self.root / "t-bote"), WERKSTATT_ANMELDUNG_TOKEN_FILE=str(self.root / "t-anm"),
                        WERKSTATT_SITZUNGEN_LISTEN="127.0.0.1:%d" % self.port, WERKSTATT_FAEHIG="true",
                        WERKSTATT_ANMELDUNG_KONFIG=str(self.root / "none.json"), CLAUDE_CODE_OAUTH_TOKEN="sk-ant-oat01-setup1561setup")
        self.env.pop("TMUX", None)
        self.addCleanup(lambda: subprocess.run(["tmux", "kill-server"], env=self.env, capture_output=True))
        self.session("homes")
        self.door_log = open(self.root / "door.log", "wb")
        self.addCleanup(self.door_log.close)
        self.door = subprocess.Popen(["python3", "-I", str(SCRIPT), "dienen"], env=self.env, stdout=self.door_log, stderr=subprocess.STDOUT)
        self.addCleanup(self.door.wait)
        self.addCleanup(self.door.kill)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.2).close()
                return
            except OSError:
                time.sleep(0.1)
        self.fail("the door did not open")

    def session(self, name):
        d = self.ws / name
        (d / ".git").mkdir(parents=True)
        (d / "CLAUDE.md").write_text("# rules\n")
        (self.screens / name).write_text(GONE)
        subprocess.run(["tmux", "-f", str(HERE / "tmux.conf"), "new-session", "-d", "-s", "claude", "-x", "100", "-y", "30",
                        "-n", name, "-c", str(d), str(self.fake)], env=self.env, check=True)

    def call(self, method, path, body=None, token=None):
        data = json.dumps(body).encode() if body is not None else (b"" if method == "POST" else None)
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), method=method, data=data,
                                     headers={"Authorization": "Bearer " + (token or self.token), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def starts(self):
        time.sleep(0.6)
        return self.log.read_text().split().count("homes") if self.log.exists() else 0

    def flow(self):
        return (self.home / ".werkstatt" / "anmeldung").exists() or subprocess.run(
            ["tmux", "has-session", "-t", "=claude-anmeldung"], env=self.env, capture_output=True).returncode == 0

    def test_each_bearer_opens_only_its_own_routes(self):
        self.assertEqual(self.call("GET", "/anmeldung", token=self.bote)[0], 404, "the Bote's bearer starts no login")
        self.assertEqual(self.call("POST", "/anmeldung", token=self.bote)[0], 404)
        self.assertEqual(self.call("GET", "/sitzungen", token=self.token)[0], 404, "Homes' bearer restarts no session")
        self.assertEqual(self.call("POST", "/sitzungen/homes/neu", token=self.token)[0], 404)
        self.assertEqual(self.call("GET", "/anmeldung", token="falsch")[0], 401)
        self.assertEqual(self.call("GET", "/anmeldung/code")[0], 405)

    def test_the_owner_logs_the_werkstatt_in_again_from_his_phone(self):
        # Ablauf L-171
        code, z = self.call("GET", "/anmeldung")
        self.assertEqual(code, 200)
        self.assertEqual((z["abgelaufen"], z["angemeldet"], z["wartet"]), (True, False, False))
        code, body = self.call("POST", "/anmeldung")
        self.assertEqual((code, body.get("link")), (200, "https://claude.ai/oauth/authorize?fake1561link"), body)
        self.assertTrue(self.call("GET", "/anmeldung")[1]["wartet"])
        self.assertEqual(self.creds.read_text(), self.before, "nothing of the Werkstatt's login is touched before the code")
        self.assertEqual(self.starts(), 1)
        code, body = self.call("POST", "/anmeldung/code", {"code": "gut-1561-code#state1561"})
        self.assertEqual(code, 200, body)
        self.assertTrue(body["ok"])
        self.assertIn("wieder bei Claude angemeldet", body["satz"])
        self.assertEqual(json.loads(self.creds.read_text())["claudeAiOauth"]["accountUuid"], "konto-A")
        self.assertEqual(oct(self.creds.stat().st_mode & 0o777), "0o600")
        self.assertEqual(self.starts(), 2, "the session restarts to pick the login up")
        self.assertFalse(self.flow(), "the login's window and its home are gone")
        code, z = self.call("GET", "/anmeldung")
        self.assertEqual((z["abgelaufen"], z["angemeldet"], z["wartet"]), (False, True, False))
        self.door.kill()
        self.door.wait()
        self.assertNotIn(b"1561", (self.root / "door.log").read_bytes(), "the door logged the link or the code")

    def test_a_wrong_code_or_another_account_leaves_the_login_as_it_was(self):
        for c, says in (("gut 1561; rm -rf /", "sieht nicht aus"), ("falsch-1561-code#s", "nicht angenommen"),
                        ("fremd-1561-code#s", "anderes Claude-Konto")):
            self.assertEqual(self.call("POST", "/anmeldung")[0], 200)
            code, body = self.call("POST", "/anmeldung/code", {"code": c})
            self.assertEqual(code, 409, c)
            self.assertIn(says, body["satz"], c)
            self.assertEqual(self.creds.read_text(), self.before, c)
            if says != "sieht nicht aus":
                self.assertFalse(self.flow(), c)
        self.assertEqual(self.starts(), 1, "nothing restarted")

    def test_a_code_without_a_waiting_login_is_refused(self):
        code, body = self.call("POST", "/anmeldung/code", {"code": "gut-1561-code#s"})
        self.assertEqual(code, 409)
        self.assertIn("wartet keine Anmeldung", body["satz"])
        self.assertEqual(self.creds.read_text(), self.before)


class Wiring(unittest.TestCase):
    def test_the_door_gets_homes_bearer_and_the_message_its_settings_in_files(self):
        entry = (HERE / "entrypoint.sh").read_text()
        self.assertIn("> /run/laib/anmeldung-token && chmod 600 /run/laib/anmeldung-token", entry)
        self.assertIn("> /run/laib/anmeldung.json && chmod 600 /run/laib/anmeldung.json", entry)
        self.assertIn("COPY anmeldung.py /opt/werkstatt/anmeldung.py", (HERE / "Containerfile").read_text())
        tpl = HERE.parent / "templates"
        self.assertIn("Environment=WERKSTATT_ANMELDUNG_TOKEN=${ANMELDUNG_TOKEN}", (tpl / "werkstatt" / "werkstatt.container").read_text())
        self.assertIn("ANMELDUNG_TOKEN: !secret WERKSTATT_ANMELDUNG_TOKEN", (tpl / "homes" / "values.example.yml").read_text())


if __name__ == "__main__":
    unittest.main()
