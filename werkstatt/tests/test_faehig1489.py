"""laib#1489: what the Werkstatt can do for the house, per lane (dev, qwen, claude), the gaps it closes,
and the hourly check that a promised capability still works (werkstatt/faehig.py).

The owner, 2026-12-07: „Ich habe ehrlich keinen Bock jetzt jede Lücke zu suchen … Sorge dafür dass sie das
Werkzeug hat!“ The matrix is code; the guide's page is rendered from it; the check runs each lane's probes as
that lane, and a probe is shown to go red when its capability is gone."""
import importlib.util, json, os, re, socket, stat, subprocess, sys, tempfile, threading, time, unittest, unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
ROOT = HERE.parent
TPL = ROOT / "templates" / "werkstatt"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


faehig = load("faehig", HERE / "faehig.py")
ctl = load("werkstattctl", HERE / "werkstattctl.py")
lane = load("claudelane", HERE / "claudelane.py")
brett = load("brett", HERE / "brett.py")


class Matrix(unittest.TestCase):
    def test_the_guide_page_is_the_matrix(self):
        got = (HERE / "guide" / "faehigkeiten.md").read_text()
        self.assertEqual(got, faehig.md(), "guide/faehigkeiten.md differs: python3 werkstatt/faehig.py md > werkstatt/guide/faehigkeiten.md")

    def test_every_capability_names_every_lane_its_gate_and_how(self):
        ids = [f[0] for f in faehig.FAEHIGKEITEN]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(ids), set(faehig.KURZ))
        for fid, titel, spuren, tor, wie, probes in faehig.FAEHIGKEITEN:
            self.assertEqual(set(spuren), set(faehig.SPUREN), fid)
            self.assertTrue(set(spuren.values()) <= {"ja", "nein"}, fid)
            self.assertTrue(tor.strip() and wie.strip() and titel.strip(), fid)
            self.assertTrue(set(probes) <= set(faehig.SPUREN), fid)

    def test_a_promised_capability_has_a_probe_or_is_named_as_unprobed(self):
        # minimum denominator: a yes nobody measures is not a promise the check holds
        ohne = {("besitzer-fragen", "dev"), ("sitzungen", "dev"), ("haushalt", "dev"), ("eskalieren", "dev"),
                ("direkt-aendern", "dev"), ("geheimnisse", "dev"), ("familiendaten", "dev"),
                # laib#1577: the login needs the test account the owner creates with a card (until then look --login
                # says „nicht angesehen“); filing a game every hour would fill the Spielhalle: both are measured by
                # their tests (test_spiel1577) and on the card that uses them
                *((f, s) for f in ("anmelden-ansehen", "spiel-ablegen") for s in ("dev", "qwen", "claude"))}
        for fid, _t, spuren, _tor, _wie, probes in faehig.FAEHIGKEITEN:
            for s, v in spuren.items():
                if v == "ja" and (fid, s) not in ohne:
                    self.assertTrue(probes.get(s), f"{fid} is promised to {s} without a probe")

    def test_the_gaps_of_2026_12_07_are_promised_to_both_worker_lanes(self):
        spuren = {f[0]: f[2] for f in faehig.FAEHIGKEITEN}
        for fid in ("geraete-lesen", "automation", "messen", "reparieren", "github-vorschlagen", "anhang-geben", "websuche"):
            self.assertEqual((spuren[fid]["qwen"], spuren[fid]["claude"]), ("ja", "ja"), fid)

    def test_what_has_no_effect_gate_stays_withheld_from_the_workers(self):
        spuren = {f[0]: f[2] for f in faehig.FAEHIGKEITEN}
        for fid in ("direkt-aendern", "familiendaten", "geheimnisse", "eskalieren", "haushalt", "modelltest"):
            self.assertEqual((spuren[fid]["qwen"], spuren[fid]["claude"]), ("nein", "nein"), fid)

    def test_the_short_form_lists_both_sides(self):
        k = faehig.kurz("qwen")
        self.assertIn("vom Telefon einer Person messen", k)
        self.assertIn("Daten der Familie lesen", k.split("Das kannst du nicht")[1])
        self.assertIn("sag dem Admin nie, er solle es selbst tun", k)


class Probe(unittest.TestCase):
    """a probe that cannot fail is not a check: each way a probe holds is shown failing"""

    def test_exit_code_output_and_the_forbidden(self):
        self.assertEqual(faehig.probe_laufen(faehig.p("echo ok", muss="ok")), (True, ""))
        self.assertFalse(faehig.probe_laufen(faehig.p("exit 4"))[0])
        self.assertFalse(faehig.probe_laufen(faehig.p("echo nope", muss="ok"))[0])
        self.assertFalse(faehig.probe_laufen(faehig.p("printf 'status\\napply\\n'", nicht=r"(?m)^apply\b"))[0])
        self.assertTrue(faehig.probe_laufen(faehig.p("exit 1", scheitert=True))[0])
        self.assertFalse(faehig.probe_laufen(faehig.p("true", scheitert=True))[0], "a withheld thing that works is red")
        self.assertFalse(faehig.probe_laufen(faehig.p("sleep 5"), timeout=0.5)[0])


LAIB_ARBEITER = "".join(f"{v:<10} what it does\n" for v in (
    "status", "diag", "auslastung", "befunde", "plan", "inspect", "read", "look", "logs", "journal", "context", "state",
    "planned", "backups", "net", "inbox", "template", "version", "updates", "skill", "propose", "repair"))


class Lane(unittest.TestCase):
    """the qwen lane's probes against fakes of its commands: green as promised, red when one goes"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.bin = self.d / "bin"
        self.bin.mkdir()
        brett_dir = self.d / "brett" / "kanban" / "boards" / "haus"
        (brett_dir / "attachments").mkdir(parents=True)
        (brett_dir / "kanban.db").write_text("")
        self.laib_list = self.d / "laib-list"
        self.laib_list.write_text(LAIB_ARBEITER)
        self.fake("laib", f"""case "$1" in
  "") cat {self.laib_list} ;;
  status) echo '{{"ready": {{"state": "bereit"}}}}' ;;
  net) echo '{{"names": []}}' ;;
  template) echo 'werkstatt builtin' ;;
  journal) echo '[]' ;;
  *) exit 3 ;;
esac""")
        self.fake("werkstatt", """case "$1" in
  automat) if [ "$2" = schalten ]; then echo "werkstatt: $4 gibt es in Home Assistant nicht" >&2; exit 3; fi; echo 'tag.x · Flur' ;;
  sitzungen) echo 'homes: erreichbar' ;;
  dienste) echo "$2: über die Werkstatt, bereit" ;;
  suche) echo '{"hinweis": "x", "treffer": [{"title": "t", "url": "https://example.org", "content": ""}]}' ;;
  *) exit 1 ;;
esac""")
        self.fake("git", 'printf "abc\\tHEAD\\n"')
        self.fake("gh", "echo 'Logged in to github.com account w'")
        self.fake("laib-app", 'case "$1" in look) curl -s "$2" | grep -o "<title>[^<]*" | sed "s/<title>/     title \'/; s/$/\'/" ;; '
                              'spieltest) echo "ok   Spieltest: Der Knopf zählt" ;; '
                              'live) echo "usage: laib-app live pr --dienst DIENST" ;; *) echo "<svg/>" > "$3" ;; esac')
        (self.bin / "werkstatt-fertig").symlink_to(HERE / "fertig.py")
        self.fake("werkstatt-faehig", "exit 0")
        self.fake("werkstatt-wissen", "echo '# Wissen'")
        self.run_laib = self.d / "run-laib"   # dev's tmpfs as the worker sees it: closed
        self.run_laib.mkdir(mode=0o000)
        self.env = dict(os.environ, PATH=f"{self.bin}:/usr/bin:/bin", HERMES_KANBAN_HOME=str(self.d / "brett"),
                        WERKSTATT_LAIB_RUN=str(self.run_laib))

    def tearDown(self):
        self.run_laib.chmod(0o700)
        self.tmp.cleanup()

    def fake(self, name, body):
        f = self.bin / name
        f.write_text("#!/bin/bash\n" + body + "\n")
        f.chmod(0o755)

    def pruefen(self):
        p = subprocess.run([sys.executable, "-I", str(HERE / "faehig.py"), "pruefen", "--spur", "qwen", "--json"],
                           env=self.env, capture_output=True, text=True, timeout=120)
        return p.returncode, json.loads(p.stdout)

    def bad(self, lauf):
        return {r["id"] for r in lauf["ergebnisse"] if not r["ok"]}

    def test_all_promised_and_all_withheld_is_green(self):
        # Ablauf L-156
        code, lauf = self.pruefen()
        self.assertEqual(self.bad(lauf), set(), lauf)
        self.assertEqual(code, 0)
        self.assertGreaterEqual(len(lauf["ergebnisse"]), 15, "the lane's probes ran")

    def test_a_verb_taken_from_the_hand_is_red(self):
        self.laib_list.write_text(LAIB_ARBEITER.replace("repair     what it does\n", ""))
        code, lauf = self.pruefen()
        self.assertEqual((code, self.bad(lauf)), (1, {"reparieren", "paritaet"}))

    def test_a_verb_given_beyond_the_matrix_is_red(self):
        self.laib_list.write_text(LAIB_ARBEITER + "apply      snapshot, write\n")
        _, lauf = self.pruefen()
        self.assertEqual(self.bad(lauf), {"direkt-aendern", "paritaet"})

    @unittest.skipIf(os.geteuid() == 0, "root reads every file")
    def test_the_owners_hand_readable_is_red(self):
        self.run_laib.chmod(0o700)
        (self.run_laib / "werkstatt-token").write_text("t")
        _, lauf = self.pruefen()
        self.assertEqual(self.bad(lauf), {"geheimnisse"})

    def test_no_gh_login_and_no_search_are_red(self):
        self.fake("gh", "echo 'You are not logged into any GitHub hosts.'; exit 1")
        self.fake("werkstatt", 'case "$1" in automat) [ "$2" = schalten ] && { echo "$4 gibt es in Home Assistant nicht"; exit 3; }; echo t ;; '
                               'sitzungen) echo "homes: nicht erreichbar (kein Fenster)" ;; '
                               'dienste) echo "$2: über die Werkstatt, bereit" ;; *) echo "keine Websuche" >&2; exit 3 ;; esac')
        _, lauf = self.pruefen()
        self.assertEqual(self.bad(lauf), {"github-vorschlagen", "websuche"})


class Paritaet(unittest.TestCase):
    """laib#1565: every verb of the owner's sessions' hand decided for the workers, and held"""

    # the hand claude's MCP verbs on the box, 2026-12-14 (the owner's session's tool list)
    CLAUDE = ("apply approve aufgabe auslastung backup backups befunde calendar context converge diag escalate exec "
              "ignore inbox inspect journal logs look module net note pause person_invite person_pending person_signal "
              "plan planned propose read reject repair restart restore resume rollback scan session skill start state "
              "status stop template updates version wahl wish write zuhause").split()

    def liste(self, verben):
        return "".join(f"{v:<10} x\n" for v in verben)

    def test_every_verb_of_the_owners_hand_is_decided_with_a_reason(self):
        # Ablauf L-181
        with unittest.mock.patch.object(faehig.shutil, "which", lambda c: "/x"):
            self.assertEqual(faehig.paritaet("dev", self.liste(self.CLAUDE)), [])
            self.assertEqual(faehig.paritaet("qwen", LAIB_ARBEITER), [])
            neu = faehig.paritaet("dev", self.liste(self.CLAUDE + ["secret_rotate"]))
        self.assertEqual(len(neu), 1)
        self.assertIn("secret_rotate: neues Verb", neu[0])
        ids = {f[0] for f in faehig.FAEHIGKEITEN}
        for v, (a, grund, *_) in faehig.VERBEN.items():
            self.assertIn(a, ("ja", "nein"), v)
            self.assertTrue(grund in ids or len(grund) > 30, f"{v}: a capability or a reason, not a word")

    def test_the_workers_hand_is_exactly_the_promised_and_the_tools_are_there(self):
        with unittest.mock.patch.object(faehig.shutil, "which", lambda c: "/x"):
            self.assertIn("repair: versprochen, aber nicht da", faehig.paritaet("claude", LAIB_ARBEITER.replace("repair", "")))
            self.assertIn("restart: da, aber nicht versprochen (direkt-aendern)",
                          faehig.paritaet("qwen", LAIB_ARBEITER + "restart    x\n"))
            self.assertEqual(faehig.paritaet("qwen", ""), ["laib listet keine Verben (keine Verbindung zu Laib?)"])
        with unittest.mock.patch.object(faehig.shutil, "which", lambda c: None if c == "werkstatt-fertig" else "/x"):
            self.assertEqual(faehig.paritaet("qwen", LAIB_ARBEITER), ["werkstatt-fertig: versprochen, aber nicht da"])

    def test_the_gaps_of_1566_are_each_a_tool_or_a_reason(self):
        spuren = {f[0]: f for f in faehig.FAEHIGKEITEN}
        for fid in ("browser", "bis-fertig", "selbst-ansehen", "anhang-lesen", "anhang-geben", "websuche", "paritaet"):
            self.assertEqual((spuren[fid][2]["qwen"], spuren[fid][2]["claude"]), ("ja", "ja"), fid)
            self.assertTrue(spuren[fid][5].get("qwen"), f"{fid}: measured")

    def test_the_owners_yes_of_1565_is_each_a_tool_behind_its_gate(self):
        # Ablauf L-190
        spuren = {f[0]: f for f in faehig.FAEHIGKEITEN}
        for fid, tor in (("sitzungen", "nie während Claude in ihr arbeitet"), ("ha-schalten", "je Schaltung"),
                         ("ausliefern", "denselben Sperren")):
            self.assertEqual(spuren[fid][2], {"dev": "ja", "qwen": "ja", "claude": "ja"}, fid)
            self.assertIn(tor, spuren[fid][3], fid)
            self.assertIn("laib#1565", spuren[fid][3], fid)
            self.assertTrue(spuren[fid][5].get("qwen") and spuren[fid][5].get("claude"), f"{fid}: measured in both lanes")
        self.assertEqual(faehig.VERBEN["skill"][0], "ja")
        self.assertNotIn("Open for the owner", faehig.md())

    def test_the_1565_probes_go_red_when_their_way_is_gone(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, PATH=f"{d}:/usr/bin:/bin")
            for fid in ("sitzungen", "ha-schalten", "ausliefern"):
                probe = {f[0]: f for f in faehig.FAEHIGKEITEN}[fid][5]["qwen"][-1]
                self.assertFalse(faehig.probe_laufen(probe, run=lambda *a, **k: subprocess.run(*a, env=env, **k))[0], fid)

    def test_the_new_probes_go_red_without_their_tool(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, PATH=f"{d}:/usr/bin:/bin")
            for probe in (faehig.FERTIG, faehig.BLICK, faehig.SELBST):
                r = subprocess.run(["bash", "-c", probe], env=env, capture_output=True, timeout=60)
                self.assertNotEqual(r.returncode, 0, probe)


class KommtMitLaib(unittest.TestCase):
    """2026-12-14: #1582 promised the workers `skill`, a verb of the kernel's hand arbeiter; the Werkstatt's image
    reached the box at once, the kernel only with v2.82.0, and both lanes stood red for hours (the Operator even
    restarted the Werkstatt). A verb promised from a release on waits for it as an info, then it is required."""
    OHNE_SKILL = "".join(z + "\n" for z in LAIB_ARBEITER.splitlines() if not z.startswith("skill "))

    def test_a_verb_of_the_next_release_is_said_not_red_and_required_once_it_runs(self):
        # Ablauf L-193
        self.assertEqual(faehig.VERBEN["skill"][2], "2.82.0")
        with unittest.mock.patch.object(faehig.shutil, "which", lambda c: "/x"):
            for spur in ("qwen", "claude"):
                self.assertEqual(faehig.paritaet(spur, self.OHNE_SKILL, "v2.81.0"), [], spur)
                self.assertEqual(faehig.hinweise(spur, self.OHNE_SKILL, "v2.81.0"), ["skill: kommt mit Laib 2.82.0 (die Box hat v2.81.0)"])
                for laib in ("v2.82.0", "v2.90.1", "v3.0.0", ""):   # due, or the running version unknown: required
                    self.assertEqual(faehig.paritaet(spur, self.OHNE_SKILL, laib), ["skill: versprochen, aber nicht da"], laib)
                    self.assertEqual(faehig.hinweise(spur, self.OHNE_SKILL, laib), [], laib)
                self.assertEqual(faehig.hinweise(spur, LAIB_ARBEITER, "v2.81.0"), [], "there already: nothing to say")
            self.assertEqual(faehig.hinweise("dev", self.OHNE_SKILL, "v2.81.0"), [])

    def test_the_command_asks_laib_for_its_version_and_exits_0_with_the_line(self):
        with tempfile.TemporaryDirectory() as d:
            bin_ = Path(d) / "laib"
            bin_.write_text("#!/bin/sh\nif [ \"$1\" = version ]; then echo '{\"version\": \"v2.81.0\"}'; else printf '%s' \"$LISTE\"; fi\n")
            bin_.chmod(0o755)
            for cmd in {w[1] for w in faehig.WERKZEUGE if w[1]}:   # the Werkstatt's own commands, as in the image
                (Path(d) / cmd).write_text("#!/bin/sh\n")
                (Path(d) / cmd).chmod(0o755)
            env = dict(os.environ, PATH=f"{d}:/usr/bin:/bin", LISTE=self.OHNE_SKILL)
            r = subprocess.run([sys.executable, str(HERE / "faehig.py"), "paritaet", "--spur", "qwen"], env=env, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.splitlines()[-1]), (0, "skill: kommt mit Laib 2.82.0 (die Box hat v2.81.0)"), r.stdout + r.stderr)
            ok, warum = faehig.probe_laufen(faehig.p(f"{sys.executable} {HERE / 'faehig.py'} paritaet --spur qwen"),
                                            run=lambda *a, **k: subprocess.run(*a, env=env, **k))
            self.assertEqual((ok, warum), (True, "skill: kommt mit Laib 2.82.0 (die Box hat v2.81.0)"))
            r = subprocess.run([sys.executable, str(HERE / "faehig.py"), "paritaet", "--spur", "qwen"],
                               env=env | {"PATH": "/usr/bin:/bin"}, capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, "no laib, no version: never green by guessing")

    def test_it_is_an_info_in_the_status_never_a_befund(self):
        now = time.time()
        with tempfile.TemporaryDirectory() as d:
            for s in faehig.SPUREN:
                faehig.ablegen(s, {"at": faehig._iso(now), "ergebnisse": [
                    {"id": "paritaet", "ok": True, "versprochen": True, "warum": "skill: kommt mit Laib 2.82.0 (die Box hat v2.81.0)" if s != "dev" else ""},
                    {"id": "box-lesen", "ok": True, "versprochen": True, "warum": ""}]}, d)
            f = faehig.befunde(d, now)
        self.assertEqual([x["severity"] for x in f], ["info", "info"])
        self.assertIn("kommt mit Laib 2.82.0", f[0]["detail"])
        sitzungen = load("sitzungen", HERE / "sitzungen.py")
        with tempfile.TemporaryDirectory() as h:
            leer = {"expected": lambda: [], "windows": lambda: {}, "processes": lambda: [], "home": lambda: Path(h),
                    "mode_line": lambda: ("bypass", "m"), "anmeldung": lambda: None, "version_line": lambda now: "v",
                    "STATUS": os.path.join(h, "nicht-da", "s.json")}
            with unittest.mock.patch.multiple(sitzungen, **leer):
                for befunde, zeile in ((f, "Fähigkeiten wie versprochen"), (f + [{"severity": "gelb", "detail": "x"}], "Fähigkeiten mit 1 Befund")):
                    with unittest.mock.patch.object(sitzungen, "faehig_befunde", lambda: befunde):
                        self.assertIn(zeile, sitzungen.stand()["detail"])


class Ablegen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def lauf(self, at, *bad):
        return {"at": faehig._iso(at), "ergebnisse": [{"id": fid, "versprochen": True, "ok": fid not in bad, "warum": "Exit 1" if fid in bad else ""}
                                                     for fid in ("box-lesen", "websuche", "messen")]}

    def test_nothing_measured_is_never_green(self):
        self.assertEqual([f["severity"] for f in faehig.befunde(self.d)], ["gelb"] * 3)
        for leer in ({}, {"ergebnisse": []}, {"ergebnisse": [{"id": "erfunden", "ok": True}]}):
            with self.assertRaises(ValueError):
                faehig.ablegen("qwen", leer, self.d)
        self.assertFalse(os.path.exists(os.path.join(self.d, "faehig-qwen.json")))

    def test_a_failure_is_yellow_then_red_after_two_hours(self):
        now = time.time()
        for s in faehig.SPUREN:
            faehig.ablegen(s, self.lauf(now - 3 * 3600 + 60, "websuche" if s == "qwen" else "x"), self.d)
        # an hour later still failing: the first failure's time is kept
        faehig.ablegen("qwen", self.lauf(now - 3600, "websuche"), self.d)
        st = json.load(open(os.path.join(self.d, "faehig-qwen.json")))
        self.assertEqual([r.get("seit") for r in st["ergebnisse"] if not r["ok"]], [faehig._iso(now - 3 * 3600 + 60)])
        f = [x for x in faehig.befunde(self.d, now) if "qwen" in x["detail"]]
        self.assertEqual([x["severity"] for x in f], ["rot"], f)
        self.assertIn("Im Netz suchen", f[0]["detail"])
        # a new failure is yellow
        faehig.ablegen("claude", self.lauf(now - 60, "messen"), self.d)
        self.assertIn(("gelb", True), [(x["severity"], "Claude" in x["detail"]) for x in faehig.befunde(self.d, now)])

    def test_green_again_drops_the_finding_and_an_old_run_is_unmeasured(self):
        now = time.time()
        for s in faehig.SPUREN:
            faehig.ablegen(s, self.lauf(now), self.d)
        self.assertEqual(faehig.befunde(self.d, now), [])
        self.assertEqual([x.get("unmeasured") for x in faehig.befunde(self.d, now + 4 * 3600)], [True] * 3)

    def test_a_lane_switched_off_says_nothing(self):
        now = time.time()
        faehig.ablegen("dev", self.lauf(now), self.d)
        faehig.ablegen("qwen", self.lauf(now), self.d)
        faehig.ablegen("claude", {"aus": True}, self.d)
        self.assertEqual(faehig.befunde(self.d, now), [])

    def test_the_status_pass_reads_the_findings_and_says_when_it_cannot(self):
        sitzungen = load("sitzungen", HERE / "sitzungen.py")
        fake = unittest.mock.Mock(return_value=subprocess.CompletedProcess([], 0, stdout='[{"severity": "rot", "detail": "x"}]'))
        self.assertEqual(sitzungen.faehig_befunde(run=fake), [{"severity": "rot", "detail": "x"}])
        broken = unittest.mock.Mock(side_effect=FileNotFoundError("werkstatt-faehig"))
        self.assertEqual([(f["severity"], f["unmeasured"]) for f in sitzungen.faehig_befunde(run=broken)], [("gelb", True)])


class Suche(unittest.TestCase):
    """the owner's sessions and a worker's shell start with an emptied environment: the search was gone there"""

    def test_the_address_comes_from_the_entrypoints_file(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write("MODEL_URL=http://m\nSUCHE_URL=http://frage:8080/searxng/\n")
        self.addCleanup(os.unlink, f.name)
        self.assertEqual(ctl.suche_url({}, (f.name,)), "http://frage:8080/searxng")
        self.assertEqual(ctl.suche_url({"WERKSTATT_SUCHE_URL": "http://a/"}, (f.name,)), "http://a")
        self.assertEqual(ctl.suche_url({"WERKSTATT_SUCHE": "aus"}, (f.name,)), "", "a model test's card with the web off")
        self.assertEqual(ctl.suche_url({}, ("/nicht/da",)), "")

    def test_a_frame_with_the_web_off_turns_the_terminal_search_off(self):
        arbeiter = load("brett_arbeiter", HERE / "brett_arbeiter.py")
        env = {"SUCHE_URL": "http://s", "PATH": "/bin"}
        aus = arbeiter.worker_env(env, "/tmp/k", False, web=False)
        self.assertEqual((aus.get("WERKSTATT_SUCHE"), "SUCHE_URL" in aus), ("aus", False))
        an = arbeiter.worker_env(env, "/tmp/k", False)
        self.assertEqual((an.get("WERKSTATT_SUCHE"), an.get("SUCHE_URL")), (None, "http://s"))
        self.assertFalse(arbeiter.web_im_rahmen('{"web": false}'))
        self.assertTrue(arbeiter.web_im_rahmen('{"web": true}'))
        self.assertTrue(arbeiter.web_im_rahmen("kaputt"))


class ClaudeLane(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name) / "ws"
        self.ws.mkdir()
        self.cfg = lane.config_from_env({"HOME": self.tmp.name, "CLAUDELANE_ENABLED": "true",
                                         "WERKSTATT_PROXY": os.path.join(self.tmp.name, "dienste.sock")})

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_file_named_in_the_answer_is_attached_and_nothing_else(self):
        (self.ws / "automation.yaml").write_text("alias: x\n")
        (self.ws / "gross.bin").write_bytes(b"\0" * 16)
        draussen = Path(self.tmp.name) / "geheim.txt"
        draussen.write_text("x")
        os.symlink(draussen, self.ws / "link.txt")
        calls = []
        with unittest.mock.patch.object(lane, "ANHANG_BYTES", 12), \
                unittest.mock.patch.object(lane, "hermes", lambda cfg, *a, **k: calls.append(a) or (0, "", "")):
            nicht = lane.anhaengen(self.cfg, "t_1", 3, str(self.ws), ["automation.yaml", "../geheim.txt", "link.txt", "gross.bin", "fehlt.txt"])
        self.assertEqual(calls, [("attach", "t_1", str(self.ws / "automation.yaml"), "--author", "claude")])
        self.assertEqual(len(nicht), 4, nicht)

    def test_the_answer_may_name_files(self):
        self.assertIn("anhaenge", lane.SCHEMA["properties"])
        r = {"structured_output": {"ergebnis": "fertig", "text": "x", "anhaenge": ["a.yaml", " ", "b.md"]}}
        self.assertEqual(lane.anhaenge_aus(r), ["a.yaml", "b.md"])
        self.assertEqual(lane.anhaenge_aus(None), [])

    def test_default_mode_runs_what_the_matrix_promises_and_no_merge(self):
        argv = lane.claude_argv(dict(self.cfg, bypass=False), "s", False, None)
        allowed = argv[argv.index("--allowedTools") + 1: argv.index("--disallowedTools")]
        for cmd in ("laib", "laib-app", "werkstatt automat", "werkstatt messen", "git", "gh pr create", "werkstatt-faehig"):
            self.assertIn(f"Bash({cmd}:*)", allowed)
        self.assertFalse(any("merge" in a for a in allowed))

    def test_the_protocol_points_to_the_matrix(self):
        self.assertIn("faehigkeiten.md", lane.PROTOCOL)
        self.assertIn("anhaenge", lane.PROTOCOL)

    def test_the_lane_measures_itself_or_says_it_is_off(self):
        calls = []

        def run(argv, **kw):
            calls.append((argv[1], kw.get("input"), kw["env"].get("WERKSTATT_SPUR")))
            return subprocess.CompletedProcess(argv, 0, stdout='{"ergebnisse": [{"id": "box-lesen", "ok": true}]}')
        self.lauscht(self.cfg["proxy"])
        self.assertTrue(lane.faehig(self.cfg, run=run))
        self.assertEqual([c[0] for c in calls], ["pruefen", "ablegen"])
        self.assertEqual(calls[0][2], "claude")
        calls.clear()
        self.assertTrue(lane.faehig(dict(self.cfg, enabled=False), run=run))
        self.assertEqual(calls, [("ablegen", '{"aus": true}', "claude")])
        broken = lambda argv, **kw: subprocess.CompletedProcess(argv, 1, stdout="")
        self.assertFalse(lane.faehig(self.cfg, run=broken), "no run, nothing written")

    def lauscht(self, pfad):
        """dev's proxy listens, on a socket file the last start may have left"""
        Path(pfad).unlink(missing_ok=True)
        s = socket.socket(socket.AF_UNIX)
        self.addCleanup(s.close)
        s.bind(pfad)
        s.listen()

    def messen(self):
        """the lane measures one capability that goes through dev's proxy, with the matrix's own code"""
        pfad, abgelegt = self.cfg["proxy"], []

        def run(argv, **kw):
            if argv[1] == "ablegen":
                abgelegt.append(json.loads(kw["input"]))
                return subprocess.CompletedProcess(argv, 0, stdout="")
            frage = f"{sys.executable} -c 'import socket; socket.socket(socket.AF_UNIX).connect(\"{pfad}\")' 2>&1 | tail -1 | grep . && exit 1 || true"
            ok, warum = faehig.probe_laufen(faehig.p(frage))
            return subprocess.CompletedProcess(argv, int(not ok), stdout=json.dumps({"ergebnisse": [{"id": "messen", "versprochen": True, "ok": ok, "warum": warum}]}))
        self.assertTrue(lane.faehig(self.cfg, run=run))
        return abgelegt[0]["ergebnisse"][0]

    def test_after_a_restart_the_lane_waits_for_devs_proxy(self):
        # the box, 2026-12-22: the last start's socket file, nobody behind it yet (Errno 111)
        s = socket.socket(socket.AF_UNIX)
        s.bind(self.cfg["proxy"])
        s.close()
        spaeter = threading.Timer(1.5, self.lauscht, [self.cfg["proxy"]])
        spaeter.start()
        self.addCleanup(spaeter.join)
        self.assertEqual(self.messen(), {"id": "messen", "versprochen": True, "ok": True, "warum": ""})

    def test_a_proxy_that_stays_dead_is_measured_and_turns_yellow(self):
        s = socket.socket(socket.AF_UNIX)
        s.bind(self.cfg["proxy"])
        s.close()
        with unittest.mock.patch.object(lane, "PROXY_WARTEN_S", 1):
            r = self.messen()
        self.assertFalse(r["ok"])
        self.assertIn("Errno 111", r["warum"])
        with tempfile.TemporaryDirectory() as d:
            faehig.ablegen("claude", {"ergebnisse": [r]}, d)
            self.assertIn(("gelb", True), [(f["severity"], "Errno 111" in f["detail"]) for f in faehig.befunde(d)])

    def test_the_wait_for_the_proxy_is_bounded(self):
        uhr = [0.0]

        def sleep(s):
            uhr[0] += s
        self.assertFalse(lane.proxy_bereit(self.cfg["proxy"], sleep=sleep, clock=lambda: uhr[0]))
        self.assertEqual(uhr[0], lane.PROXY_WARTEN_S)

    def test_the_loop_measures_hourly(self):
        n = []
        uhr = [0.0]

        def sleep(s):
            uhr[0] += s
        lane.schleife(dict(self.cfg, enabled=False, interval_s=600), sleep=sleep, clock=lambda: uhr[0], runden=7,
                      faehig_fn=lambda cfg: n.append(uhr[0]))
        self.assertEqual(len(n), 2, n)


class Wiring(unittest.TestCase):
    def test_every_verb_of_the_kernel_is_decided_for_the_workers(self):
        """2026-12-29: person_remove shipped undecided and turned the Werkstatt red on the box; here it fails before"""
        kern = (HERE.parent / "cmd/laib/main.go").read_text()
        verben = set(re.findall(r'\{Name: "([a-z_]+)", Tier: "[a-z]+", MCP: true(?![^\n]*Behind:)', kern))
        self.assertGreater(len(verben), 40)
        self.assertEqual(verben, set(faehig.VERBEN))

    def test_the_image_the_units_and_the_entrypoint(self):
        self.assertIn("COPY faehig.py /usr/local/bin/werkstatt-faehig", (HERE / "Containerfile").read_text())
        unit = (TPL / "werkstatt-claudelane.container").read_text()
        self.assertIn("Volume=${DATA_DIR}/werkstatt/status:/var/lib/werkstatt-status:z", unit)
        ep = (HERE / "entrypoint.sh").read_text()
        self.assertIn("/home/arbeiter/.config/gh/hosts.yml", ep)
        self.assertIn("werkstatt-faehig ablegen --spur qwen", ep)
        self.assertIn("setpriv --reuid=arbeiter --regid=arbeiter --init-groups --no-new-privs -- bash -lc 'cd /tmp && werkstatt-faehig pruefen --json'", ep)

    def test_the_workers_standing_instructions_carry_the_matrix(self):
        self.assertIn("{faehig}", brett.SOUL)
        fake = unittest.mock.Mock(return_value=subprocess.CompletedProcess([], 0, stdout="Das kannst du selbst: x\n"))
        self.assertEqual(brett.faehig(run=fake), "Das kannst du selbst: x")
        self.assertIn("faehigkeiten.md", brett.faehig(run=unittest.mock.Mock(side_effect=OSError("weg"))))
        self.assertIn("faehigkeiten.md", (HERE / "guide" / "AGENTS.md").read_text())


if __name__ == "__main__":
    unittest.main()
