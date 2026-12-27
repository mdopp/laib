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
# laib#1562, measured 2026-12-14 in the homes-android window: the auto-update notice takes the footer's
# right side and the pill moves below it, or is gone; the transcript still says what Remote Control did
DISCONNECTED_LOGIN = "∷ Remote Control disconnected — OAuth token unavailable — run /login to restore Remote Control"
ACTIVE = "  /remote-control is active · Continue here, on your phone, or at https://claude.ai/code/session_x"
FOOTER_UPDATE = "  ⏵⏵ bypass permissions on (shift+tab to cycle)     ✘ Auto-update failed: no write permission to npm prefix · Run claude doctor"
PROMPT = "─" * 40 + "\n❯\n" + "─" * 40 + "\n"
UPDATE_PILL_BELOW = "✻ Cogitated for 1s\n\n" + DISCONNECTED_LOGIN + "\n\n" + ACTIVE + "\n\n" + PROMPT + FOOTER_UPDATE + "\n" + " " * 90 + "/rc\n"
UPDATE_NO_PILL = "✻ Cogitated for 1s\n\n" + DISCONNECTED_LOGIN + "\n\n" + ACTIVE + "\n\n" + PROMPT + FOOTER_UPDATE + "\n"
# the active line scrolled into the history above the visible window: forty lines of work after it
ACTIVE_IN_HISTORY = ACTIVE + "\n" + "".join("  ⎿ line %d of the work\n" % i for i in range(40)) + PROMPT + FOOTER_UPDATE + "\n"
LOGIN_LATEST = ACTIVE + "\n\n" + DISCONNECTED_LOGIN + "\n\n" + PROMPT + FOOTER_UPDATE + "\n"
NOT_LOGGED_IN = "✻ Artifact comment monitor didn't resume its automatic replies\n\n" + PROMPT + "  ⏵⏵ bypass permissions on   Not logged in · run /login\n"
DISCONNECTED_LATEST = ACTIVE + "\n\n∷ Remote Control disconnected — connection lost\n\n" + PROMPT + FOOTER_UPDATE + "\n"


class Fenster(unittest.TestCase):
    """real tmux, a fake claude per checkout that draws its screen"""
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
                        WERKSTATT_SITZUNGEN_GNADE="0", WERKSTATT_PERMISSION_MODE="default", WERKSTATT_GESTARTET="1", WERKSTATT_NPM_URL="file:///nonexistent", WERKSTATT_USER=getpass.getuser())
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


@unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
class Stand(Fenster):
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

    def test_the_auto_update_notice_pushing_the_pill_below_is_still_reachable(self):
        # laib#1562: red for two days while the owner reached both sessions from his phone
        self.session("homes", UPDATE_PILL_BELOW)
        self.session("homes-android", UPDATE_NO_PILL)
        st = self.stand()
        self.assertEqual(self.red(st), [], st)
        self.assertIn("2 von 2 Claude-Sitzungen erreichbar", st["detail"])

    def test_active_after_an_earlier_disconnect_is_reachable_also_from_the_history(self):
        self.session("homes", ACTIVE_IN_HISTORY)
        st = self.stand()
        self.assertEqual(self.red(st), [], st)

    def test_a_disconnect_for_the_login_as_latest_line_is_its_own_finding_without_restart(self):
        # Ablauf L-130; laib#1562: the Operator restarted the Werkstatt six times for a missing login
        self.session("homes", LOGIN_LATEST)
        self.session("laib", NOT_LOGGED_IN)
        st = self.stand()
        red = self.red(st)
        self.assertEqual(len(red), 1, st)
        self.assertIn("2 Claude-Sitzungen sind nicht erreichbar: Claude-Anmeldung fehlt (homes, laib)", red[0]["detail"])
        self.assertIn("OAuth token unavailable", red[0]["detail"], "it quotes the line that names the state")
        self.assertNotIn("Artifact comment", red[0]["detail"], "not the window's last lines")
        self.assertNotIn("repair", red[0], "every session down, but a restart logs nobody in")
        self.assertIn("neu anmelden", red[0]["fix"])
        self.assertIn("/login", red[0]["fix"])

    def test_a_disconnect_after_the_active_line_is_unreachable_and_restartable(self):
        self.session("homes", DISCONNECTED_LATEST)
        red = self.red(self.stand())
        self.assertEqual(len(red), 1, red)
        self.assertIn("homes ist nicht erreichbar: Remote Control: getrennt", red[0]["detail"])
        self.assertIn("connection lost", red[0]["detail"])
        self.assertEqual(red[0].get("repair"), ["restart", "werkstatt"])

    def test_no_second_werkstatt_restart_for_the_same_outage(self):
        # laib#1562: once the Werkstatt started while its sessions were already unreachable, a restart did
        # not help; the finding stays red, without the repair that would loop
        self.session("homes", DISCONNECTED_LATEST)
        self.assertEqual(self.red(self.stand())[0].get("repair"), ["restart", "werkstatt"])
        later = str(time.time())                                  # the Werkstatt restarted after the first red
        red = self.red(self.stand(WERKSTATT_GESTARTET=later))
        self.assertEqual(len(red), 1, red)
        self.assertNotIn("repair", red[0])
        self.assertIn("schon neu gestartet, ohne Wirkung", red[0]["fix"])

    def test_after_a_start_a_session_has_its_grace_again(self):
        self.session("homes", DISCONNECTED_LATEST)
        self.stand()
        st = self.stand(WERKSTATT_SITZUNGEN_GNADE="240", WERKSTATT_GESTARTET=str(time.time()))
        self.assertEqual(self.red(st), [], "the memo of before the start does not skip the grace")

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
        self.session("homes", NO_RC + "export CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat01-canary1420canary1420\nAuthorization: Bearer abcdefghijklmnop1420\nverbunden mit geheim-1420-wert\n")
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


@unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
class Messen(Fenster):
    """laib#1568: laib measures Remote Control before and after an apply (ADR 0037 §9) and takes a new
    image back that loses it; the Werkstatt tells the owner once it runs on the older Claude Code again."""

    def setUp(self):
        super().setUp()
        self.paket = self.root / "package.json"
        self.npm = self.root / "npm.json"
        self.npm.write_text('{"version": "2.1.350"}')
        self.env.update(WERKSTATT_CLAUDE_PAKET=str(self.paket), WERKSTATT_NPM_URL=self.npm.as_uri())

    def messen(self, version):
        self.paket.write_text(json.dumps({"name": "@anthropic-ai/claude-code", "version": version}))
        time.sleep(0.6)
        p = subprocess.run(["python3", "-I", str(SCRIPT), "messen"], env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return json.loads((self.root / "status" / "messung.json").read_text())

    def meldungen(self):
        d = self.root / "status" / "meldungen"
        return [json.loads(f.read_text()) for f in sorted(d.glob("*.json"))] if d.is_dir() else []

    def test_each_session_is_a_part_laib_compares_reachable_or_not_without_grace(self):
        self.session("homes", IDLE)
        self.session("laib", LOGIN_LATEST)
        m = self.messen("2.1.346")
        self.assertEqual(m["version"], "Claude Code 2.1.346")
        self.assertEqual(m["teile"]["homes"], {"name": "Claude-Sitzung homes (Remote Control)", "gesamt": 1, "kaputt": 0})
        self.assertEqual(m["teile"]["laib"]["kaputt"], 1)
        self.assertIn("Claude-Anmeldung fehlt", m["teile"]["laib"]["beispiel"])
        self.assertTrue(m["at"].endswith("Z"))

    def test_back_on_the_older_claude_code_that_reaches_the_app_the_owner_hears_once(self):
        # Ablauf L-170
        self.session("homes", IDLE)
        self.messen("2.1.346")                                   # before the update: reachable
        (self.screens / "homes").write_text(NO_RC)
        subprocess.run(["tmux", "respawn-window", "-k", "-t", "=claude:homes"], env=self.env, check=True)
        self.messen("2.1.347")                                   # after: lost Remote Control; laib goes back
        self.assertEqual(self.meldungen(), [], "a step back alone is laib's to judge, no message yet")
        (self.screens / "homes").write_text(IDLE)
        subprocess.run(["tmux", "respawn-window", "-k", "-t", "=claude:homes"], env=self.env, check=True)
        self.messen("2.1.346")                                   # the rollback's measurement
        got = self.meldungen()
        self.assertEqual(len(got), 1, got)
        self.assertEqual(got[0]["betreff"], "Werkstatt: Claude Code 2.1.347 zurückgenommen")
        self.assertIn("homes", got[0]["text"])
        self.assertIn("2.1.346", got[0]["text"])
        self.assertIn("Du musst nichts tun", got[0]["text"])
        self.assertEqual(got[0]["an"], "")
        self.messen("2.1.346")
        self.assertEqual(len(self.meldungen()), 1, "once")

    def test_an_update_that_keeps_every_session_tells_nobody(self):
        self.session("homes", IDLE)
        self.messen("2.1.346")
        self.messen("2.1.347")
        self.messen("2.1.347")
        self.assertEqual(self.meldungen(), [])

    def test_the_status_line_says_the_version_and_npms(self):
        self.session("homes", IDLE)
        self.paket.write_text('{"version": "2.1.346"}')
        self.assertIn("Claude Code 2.1.346, auf npm 2.1.350", self.stand()["detail"])
        self.npm.write_text('{"version": "2.1.346"}')
        (self.home / ".werkstatt" / "claude-npm.json").unlink()   # the hourly cache
        self.assertIn("Claude Code 2.1.346 (aktuell)", self.stand()["detail"])


class Wiring(unittest.TestCase):
    def test_the_entrypoint_measures_after_every_pass_as_dev(self):
        entry = (HERE / "entrypoint.sh").read_text()
        body = entry[entry.index("sessions() {"):]
        body = body[:body.index("\n}\n")]
        self.assertLess(body.index("werkstatt-sessions"), body.index("werkstatt-sitzungen stand"))
        self.assertIn("chown dev:dev /var/lib/werkstatt-status", entry)
        self.assertNotIn('> /var/lib/werkstatt-status/laib-status.json', entry, "a second writer would paint the old green over it")

    def test_claude_codes_auto_updater_is_off_for_every_claude_here(self):
        # laib#1562: dev cannot write npm's prefix; the failed update's notice pushed the pill off the footer
        image = (HERE / "Containerfile").read_text()
        self.assertIn("ENV DISABLE_AUTOUPDATER=1", image, "what the entrypoint starts")
        self.assertIn("export DISABLE_AUTOUPDATER=1\\n' > /etc/profile.d/", image, "the sessions' and workers' login shells (env -i)")
        self.assertIn('"DISABLE_AUTOUPDATER": "1"', (HERE / "claudelane.py").read_text(), "the Claude lane's cards")

    def test_claude_code_is_one_pinned_version_a_daily_job_bumps(self):
        # laib#1568: a version laib can measure and take back, never „latest“ at build time
        image = (HERE / "Containerfile").read_text()
        self.assertRegex(image, r"(?m)^ARG CLAUDE_VERSION=\d+\.\d+\.\d+$")
        self.assertIn("@anthropic-ai/claude-code@${CLAUDE_VERSION}", image)
        repo = HERE.parent
        wf = (repo / ".github" / "workflows" / "claude-code.yml").read_text()
        self.assertIn("schedule:", wf)
        self.assertIn("scripts/claude-code-pr.sh", wf)
        script = (repo / "scripts" / "claude-code-pr.sh").read_text()
        for step in ("scripts/release-pr.py", "pr-checks.sh wait", "--match-head-commit", "gh workflow run werkstatt-image.yml"):
            self.assertIn(step, script)
        neuer = lambda a, b: subprocess.run([str(repo / "scripts" / "claude-code-pr.sh"), "neuer", a, b]).returncode == 0
        self.assertTrue(neuer("2.1.346", "2.1.347"))
        self.assertTrue(neuer("2.1.9", "2.1.10"), "by version, not by text")
        self.assertFalse(neuer("2.1.346", "2.1.346"))
        self.assertFalse(neuer("2.1.346", "2.1.345"), "never down")
        self.assertFalse(neuer("2.1.346", "2.1.347/; rm"), "npm's answer only as x.y.z reaches sed")
        self.assertFalse(neuer("2.1.346", ""))
        # laib#1591: only a version that stood on npm for three days, never above npm's own latest
        times = {"dist-tags.latest": "2.1.10", "time": {"created": "2026-01-01T00:00:00Z", "2.1.9": "2026-12-01T00:00:00Z", "2.1.10": "2026-12-05T00:00:00Z",
                 "2.1.11": "2026-12-02T00:00:00Z", "2.2.0-beta.1": "2026-12-01T00:00:00Z"}}
        reif = lambda vor: subprocess.run([str(repo / "scripts" / "claude-code-pr.sh"), "reif", vor], input=json.dumps(times), capture_output=True, text=True).stdout.strip()
        self.assertEqual(reif("2026-12-04T00:00:00Z"), "2.1.9", "yesterday's release waits")
        self.assertEqual(reif("2026-12-06T00:00:00Z"), "2.1.10", "by version, not by text")
        self.assertEqual(reif("2025-01-01T00:00:00Z"), "")

    def test_laib_measures_remote_control_around_an_apply_and_hands_the_message_to_notify(self):
        tpl = HERE.parent / "templates" / "werkstatt"
        yml = (tpl / "laib.yml").read_text()
        self.assertIn("measure:", yml)
        self.assertIn("unit: werkstatt-messung.service", yml)
        self.assertIn("file: ${DATA_DIR}/werkstatt/status/messung.json", yml)
        unit = (tpl / "werkstatt-messung.service").read_text()
        self.assertIn("podman exec --user dev -e HOME=/home/dev systemd-werkstatt werkstatt-sitzungen messen", unit)
        self.assertIn("${DATA_DIR}/werkstatt/status/meldungen/", unit)
        self.assertIn("/mnt/data/laib/notify/eingang", unit)
        self.assertNotIn("[Install]", unit, "laib's measure is a oneshot without [Install]")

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
