"""#1420: from 21:08 to past 22:00 on 2026-12-06 no Werkstatt session was
reachable (each waited at a start-up dialog), and laib status showed the
Werkstatt green: its status file said only the permission mode. werkstatt-sitzungen
stand measures each expected session — window, claude process, Remote Control's
footer pill, a dialog — and writes a red finding with the window's text for one
unreachable past its grace. Real tmux, a fake claude that draws a screen."""
import getpass, json, os, shutil, subprocess, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
SCRIPT = HERE / "sitzungen.py"

IDLE = """\
✻ Cogitated for 1s

─────────────────────────────────────────────
❯
─────────────────────────────────────────────
  ⏵⏵ bypass permissions on (shift+tab to cycle)         /rc
"""
DIALOG = """\
╭──────────────────────────────────────────────╮
│ Allow external CLAUDE.md file imports?        │
│                                               │
│ External imports:                             │
│   /werkstatt-wissen/WISSEN.md                 │
│                                               │
│ ❯ 1. Yes, allow external imports              │
│   2. No, disable external imports             │
│                                               │
│ Enter to confirm · Esc to cancel              │
╰──────────────────────────────────────────────╯
"""
FAILED = IDLE.replace("/rc", "/rc failed")
NO_RC = IDLE.replace("/rc", "")


@unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
class Stand(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.ws, self.home, sock, self.screens = (self.root / n for n in ("workspace", "home", "tmux", "screens"))
        for d in (self.ws, self.home, sock, self.screens):
            d.mkdir()
        (self.root / "status").mkdir()
        self.status = self.root / "status" / "laib-status.json"
        bin_ = self.root / "bin"
        bin_.mkdir()
        self.fake = bin_ / "claude"
        # draws the screen named after its checkout, then waits as a session does; exits 1 when told to
        self.fake.write_text('#!/bin/sh\ncat "$SCREENS/$(basename "$PWD")"\n[ -e "$SCREENS/$(basename "$PWD").exit" ] && exit 1\nsleep 60\n')
        self.fake.chmod(0o755)
        self.env = dict(os.environ, HOME=str(self.home), TMUX_TMPDIR=str(sock), WERKSTATT_WORKSPACE=str(self.ws),
                        WERKSTATT_CLAUDE=str(self.fake), WERKSTATT_STATUS=str(self.status), SCREENS=str(self.screens),
                        WERKSTATT_SITZUNGEN_GNADE="0", WERKSTATT_PERMISSION_MODE="default", WERKSTATT_USER=getpass.getuser())
        self.env.pop("TMUX", None)
        self.addCleanup(lambda: subprocess.run(["tmux", "kill-server"], env=self.env, capture_output=True))

    def session(self, name, screen, exits=False, start=True):
        d = self.ws / name
        (d / ".git").mkdir(parents=True)
        (d / "CLAUDE.md").write_text("# rules\n")
        (self.screens / name).write_text(screen)
        if exits:
            (self.screens / (name + ".exit")).write_text("")
        if not start:
            return
        has = subprocess.run(["tmux", "has-session", "-t", "=claude"], env=self.env, capture_output=True).returncode == 0
        args = ["new-window", "-d", "-t", "=claude:"] if has else ["new-session", "-d", "-s", "claude", "-x", "100", "-y", "30"]
        subprocess.run(["tmux", "-f", str(HERE / "tmux.conf"), *args, "-n", name, "-c", str(d), str(self.fake)], env=self.env, check=True)

    def stand(self, **env):
        time.sleep(0.6)   # the fake draws its screen
        p = subprocess.run(["python3", "-I", str(SCRIPT), "stand"], env=dict(self.env, **env), capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return json.loads(self.status.read_text())

    def red(self, st):
        return [f for f in st["findings"] if f["severity"] == "rot"]

    def test_a_session_waiting_at_the_import_dialog_is_red_with_the_window_text(self):
        # Ablauf L-130
        self.session("homes", DIALOG)
        st = self.stand()
        red = self.red(st)
        self.assertEqual(len(red), 1, st)
        self.assertIn("homes", red[0]["detail"])
        self.assertIn("Allow external CLAUDE.md file imports?", red[0]["detail"])
        self.assertIn("0 von 1 Claude-Sitzungen erreichbar", st["detail"])
        self.assertEqual(st["sitzungen"][0]["zustand"], "nicht erreichbar")

    def test_a_connected_session_is_green(self):
        self.session("homes", IDLE)
        st = self.stand()
        self.assertEqual(self.red(st), [], st)
        self.assertIn("1 von 1 Claude-Sitzungen erreichbar", st["detail"])
        self.assertTrue(st["at"].endswith("Z"))

    def test_thirteen_stuck_sessions_are_one_finding_naming_them(self):
        self.session("laib", IDLE)
        for i in range(3):
            self.session("c%d" % i, DIALOG)
        st = self.stand()
        red = self.red(st)
        self.assertEqual(len(red), 1, st)
        self.assertIn("3 Claude-Sitzungen sind nicht erreichbar", red[0]["detail"])
        self.assertIn("c0, c1, c2", red[0]["detail"])
        self.assertNotIn("laib", red[0]["detail"])
        self.assertIn("1 von 4", st["detail"])

    def test_remote_control_failed_or_off_is_unreachable(self):
        self.session("a", FAILED)
        self.session("b", NO_RC)
        st = self.stand()
        details = " ".join(f["detail"] for f in self.red(st))
        self.assertIn("Remote Control: fehlgeschlagen", details)
        self.assertIn("Remote Control nicht verbunden", details)

    def test_a_window_without_claude_an_ended_one_and_a_missing_one(self):
        self.session("gone", IDLE, start=False)                  # no window
        self.session("ended", IDLE, exits=True)                  # remain-on-exit failed keeps it, dead
        d = self.ws / "shell"
        (d / ".git").mkdir(parents=True)
        (d / "CLAUDE.md").write_text("# rules\n")
        # a shell that prints the green footer, but no claude runs in the window
        subprocess.run(["tmux", "new-window", "-d", "-t", "=claude:", "-n", "shell", "-c", str(d), "printf '%s' \"$(cat %s)\"; exec sleep 60" % ("%s", self.screens / "gone")], env=self.env, check=True)
        st = self.stand()
        details = " ".join(f["detail"] for f in self.red(st))
        self.assertIn("gone ist nicht erreichbar: kein Fenster", details)
        self.assertIn("ended ist nicht erreichbar: beendet", details)
        self.assertIn("shell ist nicht erreichbar: kein claude im Fenster", details)

    def test_no_tmux_at_all_is_every_session_unreachable(self):
        self.session("homes", IDLE, start=False)
        self.session("laib", IDLE, start=False)
        st = self.stand()
        self.assertIn("2 Claude-Sitzungen sind nicht erreichbar: tmux antwortet nicht", self.red(st)[0]["detail"])

    def test_only_every_session_down_offers_the_werkstatt_restart(self):
        # 2026-12-07: a restart of the whole Werkstatt cuts every session; it is the
        # repair only when all of them are unreachable past the grace, never for one
        self.session("homes", IDLE)
        self.session("laib", DIALOG)
        self.assertEqual([f.get("repair") for f in self.red(self.stand())], [None], "one session down: its own restart, not the Werkstatt's")
        self.session("homes2", IDLE, start=False)
        self.session("laib2", IDLE, start=False)
        subprocess.run(["tmux", "kill-server"], env=self.env, capture_output=True)
        reds = self.red(self.stand())
        self.assertTrue(reds and all(f.get("repair") == ["restart", "werkstatt"] for f in reds), reds)

    def test_the_grace_is_laibs_five_minutes(self):
        self.assertIn('"WERKSTATT_SITZUNGEN_GNADE", "300"', SCRIPT.read_text())

    def test_within_its_grace_a_session_is_not_yet_red_then_it_is(self):
        self.session("homes", DIALOG)
        st = self.stand(WERKSTATT_SITZUNGEN_GNADE="240")
        self.assertEqual(self.red(st), [], "a session just started has a moment to connect")
        self.assertEqual(st["sitzungen"][0]["zustand"], "nicht erreichbar", "the line says it anyway")
        memo = self.home / ".werkstatt" / "sitzungen-stand.json"
        data = json.loads(memo.read_text())
        data["homes"]["seit"] -= 300                              # five minutes later
        memo.write_text(json.dumps(data))
        self.assertEqual(len(self.red(self.stand(WERKSTATT_SITZUNGEN_GNADE="240"))), 1)

    def test_a_session_switched_off_does_not_count(self):
        self.session("homes", IDLE)
        self.session("flut", DIALOG, start=False)
        (self.home / ".werkstatt" / "no-autostart").mkdir(parents=True)
        (self.home / ".werkstatt" / "no-autostart" / "flut").write_text("")
        st = self.stand()
        self.assertEqual(self.red(st), [], st)
        self.assertEqual([r["name"] for r in st["sitzungen"]], ["homes"])

    def test_a_secret_in_the_window_does_not_reach_the_finding(self):
        self.session("homes", DIALOG + "export CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat01-canary1420canary1420\nAuthorization: Bearer abcdefghijklmnop1420\nverbunden mit geheim-1420-wert\n")
        st = self.stand(CANARY_TOKEN="geheim-1420-wert")   # a secret of the container's environment, of no known shape
        text = json.dumps(st, ensure_ascii=False)
        self.assertNotIn("geheim-1420-wert", text)
        self.assertNotIn("canary1420", text)
        self.assertNotIn("abcdefghijklmnop1420", text)
        self.assertIn("geschwärzt", text)

    def test_the_permission_mode_stays_in_the_line(self):
        self.session("homes", IDLE)
        st = self.stand(WERKSTATT_PERMISSION_MODE="bypass")
        self.assertEqual(st["rueckfragen"], "bypass")
        self.assertIn("PERMISSION_MODE bypass", st["detail"])
        self.assertIn("info", [f["severity"] for f in st["findings"]])


class Wiring(unittest.TestCase):
    def test_the_entrypoint_measures_after_every_pass_as_dev(self):
        entry = (HERE / "entrypoint.sh").read_text()
        body = entry[entry.index("sessions() {"):]
        body = body[:body.index("\n}\n")]
        self.assertLess(body.index("werkstatt-sessions"), body.index("werkstatt-sitzungen stand"))
        self.assertIn("chown dev:dev /var/lib/werkstatt-status", entry)
        self.assertNotIn('> /var/lib/werkstatt-status/laib-status.json', entry, "a second writer would paint the old green over it")

    def test_laib_refreshes_a_stale_measurement_through_the_check(self):
        tpl = HERE.parent / "templates" / "werkstatt"
        yml = (tpl / "laib.yml").read_text()
        self.assertIn("check: werkstatt-sitzungen.service", yml)
        self.assertIn("stale: 15m", yml)
        unit = (tpl / "werkstatt-sitzungen.service").read_text()
        self.assertIn("podman exec --user dev -e HOME=/home/dev systemd-werkstatt werkstatt-sitzungen stand", unit)
        self.assertNotIn("[Install]", unit, "laib's check is a oneshot without [Install]")


if __name__ == "__main__":
    unittest.main()
