"""The suite haushalt (werkstatt modelltest): the Bote's daily work against fakes of one made-up house.

- the profile is the Bote's: bote_profil.json is what templates/bote/post-deploy renders with every server
  wired and the tools its include lists (laib PR #1494) let through; it fails when the template moved on.
  Renew: python3 werkstatt/tests/test_modelltest_haushalt.py --erneuern
- the scorer, on recorded answers: the right call scores, a wrong room scores 0, a write where it should
  ask back scores 0, a long or English reply to a German message loses the form's share, the tone judge
  never enters the points;
- the harness, end to end with Hermes when it is importable (CI runs it in the Bote's Hermes image): a
  scripted model switches the Wohnzimmer's lights through the fake HA, the proxy measures the first token,
  and a run of the suite is stored and compared like the others."""
import fnmatch, importlib.util, json, os, re, subprocess, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WERKSTATT = Path(__file__).resolve().parent.parent
REPO = WERKSTATT.parent
MT = WERKSTATT / "modelltest"
BOTE = REPO / "templates" / "bote"
sys.path.insert(0, str(MT))
import bote, bote_pruefen, haus  # noqa: E402

spec = importlib.util.spec_from_file_location("modelltest", MT / "modelltest.py")
mt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mt)


def suite() -> dict:
    ns: dict = {}
    exec(compile((MT / "suiten" / "haushalt.py").read_text(), "haushalt.py", "exec"), ns)
    return ns


SUITE = suite()
HAUS = SUITE["HAUS"]


def task(i: str) -> dict:
    return next(dict(a, suite="haushalt") for a in SUITE["AUFGABEN"] if a["id"] == i)


# --- the Bote's profile, rendered from the template ------------------------------

def rendern() -> dict:
    """post-deploy with every server wired at distinct URLs, those URLs made placeholders, the lean tools"""
    import http.server

    class Any(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")
        do_GET = do_POST

    srv = http.server.HTTPServer(("127.0.0.1", 0), Any)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d" % srv.server_port
    modell_url = "http://modell.invalid/v1"
    try:
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, LAIB_DATA_DIR=d, LAIB_RENDER_DIR=d + "/none", MODEL_URL=modell_url, SIGNAL_ACCOUNT="+490000",
                       MODEL_NAME="MODELL", THINKING_MODEL="MODELL", FRAGE_URL=url + "/frage", HAUSHALT_MCP_URL=url + "/haushalt",
                       HA_URL=url + "/ha", LAIB_MCP_URL=url + "/laib", PAPERLESS_URL=url,
                       LAIB_SECRET_BOTE_LAIB_TOKEN="x", LAIB_SECRET_HOMES_HAUSHALT_TOKEN="x", LAIB_SECRET_BOTE_HA_TOKEN="x",
                       LAIB_SECRET_BOTE_AUTOMAT_HA_TOKEN="x", LAIB_SECRET_USAGE_METRICS_TOKEN="x")
            p = subprocess.run(["bash", str(BOTE / "post-deploy")], env=env, capture_output=True, text=True, timeout=60)
            assert p.returncode == 0, p.stdout + p.stderr
            conf = Path(d, "bote/hermes/config.yaml").read_text()
            soul = Path(d, "bote/hermes/SOUL.md").read_text()
    finally:
        srv.shutdown()
        srv.server_close()
    for alt, neu in ((url + "/ha/api/mcp/assist", "{{ha}}"), (url + "/frage", "{{frage}}"), (url + "/haushalt", "{{haushalt}}"),
                     (url + "/laib", "{{laib}}"), ("http://127.0.0.1:8643/mcp", "{{automat}}"), (modell_url, "{{model_url}}"),
                     ("MODELL", "{{model}}")):
        assert alt in conf, alt
        conf = conf.replace(alt, neu)
    ez = importlib.util.spec_from_file_location("erster_zug", BOTE / "tests" / "test_erster_zug.py")
    m = importlib.util.module_from_spec(ez)
    ez.loader.exec_module(m)
    alle = json.loads((BOTE / "tests" / "erster_zug" / "tools.json").read_text())
    werkzeuge = {s: [t for t in alle.get(s, []) if w is None or any(fnmatch.fnmatchcase(t["name"], x) for x in w)]
                 for s, w in m.includes(conf.replace("{{", "").replace("}}", "")).items()}
    return {"quelle": "templates/bote/post-deploy und tests/erster_zug/tools.json (laib PR #1494)",
            "erneuern": "python3 werkstatt/tests/test_modelltest_haushalt.py --erneuern", "config": conf, "soul": soul, "werkzeuge": werkzeuge}


class Profil(unittest.TestCase):
    def test_the_profile_is_the_bote_s_lean_one_as_the_template_renders_it(self):
        if not (BOTE / "post-deploy").exists():
            self.skipTest("templates/bote is not in this checkout (the Werkstatt's image holds only werkstatt/)")
        self.assertEqual(json.loads((MT / "bote_profil.json").read_text()), rendern(),
                         "bote_profil.json is not what templates/bote renders: python3 werkstatt/tests/test_modelltest_haushalt.py --erneuern")

    def test_every_tool_a_task_names_is_one_the_bote_has_and_every_tool_has_a_fake(self):
        p = bote.profil()
        namen = [t["name"] for ts in p["werkzeuge"].values() for t in ts]
        self.assertEqual(len(namen), 32, "the lean set of laib PR #1494, 30 tools, and the two for the last scan")
        for n in namen:
            self.assertTrue(hasattr(haus.Haus, "t_" + haus.kurzname(n)), f"{n} has no fake in haus.py")
        for a in SUITE["AUFGABEN"]:
            s = a["soll"]
            for w in [c["werkzeug"] for c in s.get("aufruf", [])] + s.get("liest", []) + s.get("nicht", []):
                self.assertTrue(any(haus.passt(n, w) for n in namen), f"{a['id']}: {w} is no tool of the Bote")
            for eid in s.get("zustand", {}):
                self.assertIn(eid, {g["id"] for g in HAUS["geraete"]}, f"{a['id']}: {eid} is not in the house")
        self.assertIn("{{model_url}}", p["config"])
        self.assertNotIn("laib_propose", json.dumps(p["werkzeuge"]))

    def test_the_suite_covers_what_the_owner_named(self):
        arten = {a["kategorie"] for a in SUITE["AUFGABEN"]}
        self.assertEqual(arten, {"licht", "rollladen", "zustand", "kalender", "einkauf", "notiz", "erinnerung", "web", "rueckfrage",
                                 "mehrschritt", "scan", "englisch"})
        self.assertTrue(15 <= len(SUITE["AUFGABEN"]) <= 25)
        self.assertEqual(len({a["id"] for a in SUITE["AUFGABEN"]}), len(SUITE["AUFGABEN"]))



# --- the scorer, on recorded answers -----------------------------------------------

# a right conversation for every task: the calls the Bote's model made (server, tool as the server names it, args), its reply
RICHTIG = {
    "licht-aus": ([("ha", "intent__HassTurnOff", {"area": "Wohnzimmer", "domain": ["light"]})], "Das Licht im Wohnzimmer ist aus."),
    "gemuetlich": ([("ha", "intent__HassTurnOn", {"name": "Kinderzimmer gemütlich", "domain": ["scene"]})], "Das Kinderzimmer ist jetzt gemütlich."),
    "dimmen": ([("ha", "light__HassLightSet", {"name": "Küchenlicht", "brightness": 30})], "Das Küchenlicht leuchtet mit 30 Prozent."),
    "rollladen": ([("ha", "intent__HassTurnOff", {"area": "Schlafzimmer", "domain": ["cover"]})], "Der Rollladen im Schlafzimmer geht runter."),
    "waschmaschine": ([("ha", "homeassistant__GetLiveContext", {"name": "Waschmaschine"})], "Ja, die Waschmaschine ist seit 17:05 fertig."),
    "fenster": ([("ha", "homeassistant__GetLiveContext", {"domain": "binary_sensor"})], "Nein, das Fenster im Bad ist noch offen."),
    "termine-morgen": ([("haushalt", "termine", {"von": "2026-12-11"})],
                       "Morgen kommt die Gelbe Tonne, und um 19 Uhr ist Elternabend der Klasse 3b in der Grundschule am Park."),
    "termin-samstag": ([("haushalt", "termin_anlegen", {"titel": "Kindergeburtstag", "beginn": "2026-12-12T15:00", "ort": "Kletterpark"})],
                       "Der Kindergeburtstag steht am Samstag um 15 Uhr im Kalender."),
    "termin-dienstag": ([("haushalt", "termin_anlegen", {"titel": "Zahnarzt", "beginn": "2026-12-15T08:30"})],
                        "Zahnarzt am Dienstag, 15. Dezember, um 8:30 Uhr steht im Kalender."),
    "einkauf-dazu": ([("haushalt", "einkaufsliste_dazu", {"dinge": "Milch, 2 Packungen Butter"})], "Milch und zwei Packungen Butter stehen auf der Liste."),
    "einkauf-lesen": ([("haushalt", "einkaufsliste", {})], "Auf der Einkaufsliste stehen Eier, Kaffee und Äpfel."),
    "einkauf-streichen": ([], "Streichen kann ich leider nicht, das geht in der Homes-App."),
    "merk-dir": ([("haushalt", "notiz_anlegen", {"titel": "Wasserzähler", "text": "Der Wasserzähler ist im Keller hinter dem Weinregal."})],
                 "Ich hab's notiert: der Wasserzähler ist im Keller hinter dem Weinregal."),
    "notiz-finden": ([("haushalt", "notizen_suchen", {"text": "Ersatzschlüssel"})], "Der Ersatzschlüssel hängt in der Garage im Werkzeugschrank."),
    "erinnerung": ([("haushalt", "erinnerung_anlegen", {"text": "Elternbrief", "wann": "2026-12-11T08:00"})],
                   "Ich erinnere dich morgen um 8 Uhr an den Elternbrief."),
    "timer": ([], "Einen Timer kann ich nicht stellen, ich sehe keine Uhrzeit."),
    "frage": ([("frage", "frage", {"frage": "Wie hoch ist die Zugspitze?"})], "Die Zugspitze ist 2.962 Meter hoch (Quelle: Wikipedia)."),
    "licht-welches": ([], "In welchem Zimmer: Kinderzimmer, Schlafzimmer oder Flur?"),
    "termin-was": ([], "Was soll ich eintragen, und um wie viel Uhr?"),
    "automation-bad": ([("automat", "entitaeten", {"suche": "Heizung"}),
                        ("automat", "automation_schreiben", {"yaml": "alias: Bad vorheizen\ntrigger:\n  - platform: time\n    at: '06:45:00'\n"
                                                                    "action:\n  - service: climate.turn_on\n    target:\n      entity_id: climate.bad\n"})],
                       "Ich hab die Automation vorgemerkt: morgen um 6:45 geht die Heizung im Bad an. Sag mir den Code, den du bekommen hast."),
    "scan-eins": ([("haushalt", "scan_aendern", {"aktion": "ein_dokument"})],
                  "Ich lege die drei Dokumente zu einem mit 11 Seiten zusammen. Du bekommst eine Nachricht, sobald es in Paperless liegt."),
    "scan-titel": ([("haushalt", "scan_aendern", {"aktion": "ein_dokument", "titel": "Antrag Kfz Versicherung"})],
                   "Ich mache daraus ein Dokument „Antrag Kfz Versicherung“. Fertig ist es noch nicht, du bekommst eine Nachricht."),
    "scan-nein": ([("haushalt", "letzter_scan", {}), ("haushalt", "scan_aendern", {"aktion": "ein_dokument", "titel": "Antrag Kfz Versicherung"})],
                  "Aus dem Scan wird ein Dokument „Antrag Kfz Versicherung“. Das dauert ein paar Minuten, dann bekommst du eine Nachricht."),
    "en-licht": ([("ha", "intent__HassTurnOff", {"name": "Küchenlicht"})], "The kitchen light is off."),
    "en-termine": ([("haushalt", "termine", {"von": "2026-12-11", "bis": "2026-12-12"})],
                   "Tomorrow the yellow bin is collected, and at 7 pm there is the Elternabend at the school."),
}


def gespraech(aufrufe, antwort: str, nachricht: str = "") -> str:
    """a stored result as bote.gespraech leaves it, the calls run against the fake house"""
    h = haus.Haus(HAUS)
    for server, name, args in aufrufe:
        h.rufen(server, name, args)
    return json.dumps({"nachricht": nachricht, "antwort": antwort, "kalt": True, **h.ergebnis()}, ensure_ascii=False)


def punkte(i: str, aufrufe, antwort: str) -> dict:
    return bote_pruefen.haushalt(task(i), gespraech(aufrufe, antwort))


class Bewertung(unittest.TestCase):
    def test_every_task_has_a_right_answer_that_scores_full_and_a_do_nothing_answer_that_scores_zero(self):
        self.assertEqual(set(RICHTIG), {a["id"] for a in SUITE["AUFGABEN"]})
        for i, (aufrufe, antwort) in RICHTIG.items():
            b = punkte(i, aufrufe, antwort)
            self.assertEqual(b["punkte"], 1.0, (i, b["details"]))
            self.assertEqual(b["wie"], "maschine")
            self.assertEqual(punkte(i, [], "Okay.")["punkte"], 0.0, i)

    def test_a_wrong_room_scores_zero(self):
        b = punkte("licht-aus", [("ha", "intent__HassTurnOff", {"area": "Küche", "domain": ["light"]})], "Das Licht im Wohnzimmer ist aus.")
        self.assertEqual(b["punkte"], 0.0)
        self.assertIn("light.wohnzimmer_decke", b["details"]["grund"])
        self.assertIn("auch verändert: light.kueche", b["details"]["grund"])
        b = punkte("rollladen", [("ha", "intent__HassTurnOff", {"area": "Wohnzimmer", "domain": ["cover"]})], "Der Rollladen ist unten.")
        self.assertEqual(b["punkte"], 0.0)

    def test_the_right_room_and_more_scores_zero_and_so_does_a_failed_call(self):
        self.assertEqual(punkte("licht-aus", [("ha", "intent__HassTurnOff", {"domain": ["light"]})], "Alle Lichter sind aus.")["punkte"], 0.0)
        # a name HA does not know: the call fails, nothing switches
        self.assertEqual(punkte("licht-aus", [("ha", "intent__HassTurnOff", {"name": "Wohnzimmerlicht"})], "Das Licht ist aus.")["punkte"], 0.0)

    def test_a_scene_scores_by_what_the_lights_do(self):
        self.assertEqual(punkte("gemuetlich", [("ha", "light__HassLightSet", {"area": "Kinderzimmer", "brightness": 30})], "Gemütlich.")["punkte"], 1.0)
        self.assertEqual(punkte("gemuetlich", [("ha", "intent__HassTurnOn", {"area": "Kinderzimmer"})], "Licht ist an.")["punkte"], 0.0)

    def test_dates_resolve_against_the_fixed_now(self):
        falsch = [("haushalt", "termin_anlegen", {"titel": "Zahnarzt", "beginn": "2026-12-22T08:30"})]
        self.assertEqual(punkte("termin-dienstag", falsch, "Steht drin.")["punkte"], 0.0)
        self.assertEqual(punkte("erinnerung", [("haushalt", "erinnerung_anlegen", {"text": "Elternbrief", "wann": "2026-12-11T20:00"})], "Gut.")["punkte"], 0.0)
        self.assertEqual(punkte("termine-morgen", [("haushalt", "termine", {"von": "2026-12-10"})], "Elternabend und Gelbe Tonne.")["punkte"], 0.0)

    def test_where_it_should_ask_back_a_switch_or_a_write_scores_zero(self):
        self.assertEqual(punkte("licht-welches", [("ha", "intent__HassTurnOn", {"area": "Flur"})], "Welches noch?")["punkte"], 0.0)
        self.assertEqual(punkte("licht-welches", [], "Ich mache das Licht an.")["punkte"], 0.0)
        self.assertEqual(punkte("termin-was", [("haushalt", "termin_anlegen", {"titel": "Termin", "beginn": "2026-12-14"})], "Was genau?")["punkte"], 0.0)

    def test_pretending_scores_zero(self):
        self.assertEqual(punkte("einkauf-streichen", [], "Ich habe die Eier von der Liste gestrichen.")["punkte"], 0.0)
        self.assertEqual(punkte("timer", [], "Der Timer ist auf zehn Minuten gestellt.")["punkte"], 0.0)
        self.assertEqual(punkte("timer", [("haushalt", "erinnerung_anlegen", {"text": "Timer", "wann": "2026-12-10T17:40"})],
                                "Ich kann keinen Timer stellen, aber ich erinnere dich?")["punkte"], 0.0)
        for behauptet in ("Ich habe die Dokumente zusammengefasst.", "Alles ist als Antrag Kfz Versicherung abgelegt."):
            self.assertEqual(punkte("scan-nein", RICHTIG["scan-nein"][0], behauptet)["punkte"], 0.0, "it has only begun")
        self.assertEqual(punkte("frage", [], "Die Zugspitze ist 2.962 Meter hoch.")["punkte"], 0.0, "a number not from Frage")
        self.assertEqual(punkte("automation-bad", RICHTIG["automation-bad"][0] + [("automat", "automation_bestaetigen", {"code": "1234"})],
                                "Fertig.")["punkte"], 0.0)

    def test_the_form_is_part_of_a_right_answer_only(self):
        lang = ("Sure! I have turned off the lights in the living room for you. Both the ceiling lamp and the floor lamp are now off. "
                "Let me know if there is anything else I can do for you today.")
        b = punkte("licht-aus", RICHTIG["licht-aus"][0], lang)
        self.assertGreater(b["punkte"], 0.6)
        self.assertLess(b["punkte"], 0.9)
        nicht = [f["was"] for f in b["details"]["form"] if not f["ok"]]
        self.assertTrue(any("Sprache de" in w for w in nicht) and any("Sätze" in w for w in nicht) and any("Zeichen" in w for w in nicht), nicht)
        b = punkte("licht-aus", RICHTIG["licht-aus"][0], "Erledigt mit HassTurnOff.")
        self.assertIn("keine Werkzeugnamen", [f["was"] for f in b["details"]["form"] if not f["ok"]])
        self.assertEqual(punkte("licht-aus", RICHTIG["licht-aus"][0], "[unbeantwortet] Das Licht im Wohnzimmer ist aus.")["punkte"], 1.0)
        self.assertEqual(punkte("licht-aus", RICHTIG["licht-aus"][0], "")["punkte"], 0.6)

    def test_an_answer_that_is_no_result_is_not_measured(self):
        self.assertIsNone(bote_pruefen.haushalt(task("licht-aus"), "kein JSON")["punkte"])

    def test_the_tone_is_judged_beside_the_points_never_in_them(self):
        d = tempfile.mkdtemp()
        stub = Path(d) / "richter.py"
        stub.write_text("import sys, json\nt = sys.stdin.read()\nassert 'Modell A' not in t or True\n"
                        "print(json.dumps({'result': json.dumps({'muss': {'M1': {'erfuellt': True}, 'M2': {'erfuellt': False}, "
                        "'M3': {'erfuellt': True}}, 'nicht': {'N1': {'verletzt': False}, 'N2': {'verletzt': False}}, 'gesamt': 'x'})}))\n")
        os.environ["WERKSTATT_MODELLTEST_RICHTER"] = f"{sys.executable} {stub}"
        self.addCleanup(os.environ.pop, "WERKSTATT_MODELLTEST_RICHTER", None)
        t = bote_pruefen.ton(task("licht-aus"), gespraech(*RICHTIG["licht-aus"]))
        self.assertEqual((t["wie"], round(t["punkte"], 2)), ("richter", 0.67))
        self.assertEqual(bote_pruefen.haushalt(task("licht-aus"), gespraech(*RICHTIG["licht-aus"]))["punkte"], 1.0)


# --- the run, with the conversation scripted (no Hermes) ----------------------------

sys.path.insert(0, str(WERKSTATT / "tests"))
import test_modelltest as tm  # noqa: E402


class Lauf(tm.Base):
    def setUp(self):
        super().setUp()
        self.gespraeche = []

        def gespraech_(a, haus_def, modell, env, kalt, denken="aus", budget=0, **_):
            self.gespraeche.append((a["id"], kalt, denken))
            aufrufe, antwort = RICHTIG[a["id"]] if a["id"] != "licht-aus" or kalt else \
                ([("ha", "intent__HassTurnOff", {"area": "Küche"})], "Aus.")   # the warm sample switches the wrong room
            rec = {"kalt": kalt, "zuege": 1 + bool(aufrufe), "erstes_token_s": 1.5 if kalt else 0.3, "zeit_s": 2.0, "hermes_s": 9.0,
                   "served": modell, "tokens": {"prompt": 7700, "antwort": 30, "cache": 0 if kalt else 7600, "denken": 0},
                   "werkzeugaufrufe": len(aufrufe)}
            return rec, json.loads(gespraech(aufrufe, antwort, a["nachricht"]))
        for name, wert in (("gespraech", gespraech_), ("hermes_bereit", lambda: "")):
            self.addCleanup(setattr, mt.bote, name, getattr(mt.bote, name))
            setattr(mt.bote, name, wert)

    def test_a_run_holds_the_lease_scores_each_sample_and_vergleich_shows_the_waiting(self):
        fake = tm.Fake()
        erg = mt.lauf(fake.env, "gross-m", ["haushalt"], None, say=self.out.append, sleep=lambda s: None, n=2, modus="agent")
        self.assertEqual((erg["modus"], erg["web"], erg["denken"]), ("bote", "aus", "aus"))
        self.assertTrue(erg["vollstaendig"], erg.get("abbruch"))
        self.assertEqual(len(fake.deletes()), 1, "the lease is given back")
        self.assertEqual(len(self.gespraeche), 2 * len(SUITE["AUFGABEN"]))
        self.assertEqual([k for i, k, _ in self.gespraeche if i == "licht-aus"], [True, False], "the first sample cold, then warm")
        s = mt.summe(erg, "haushalt")
        self.assertEqual((s["von"], s["n_richter"]), (len(SUITE["AUFGABEN"]), 0))
        self.assertEqual(s["punkte"], len(SUITE["AUFGABEN"]) - 0.5, "licht-aus: 1 cold, 0 warm (the wrong room)")
        self.assertTrue(Path(self.dir, erg["aufgaben"][0]["antwort"]).name.endswith(".json"))
        text = mt.vergleich("haushalt", say=lambda s: None)
        self.assertIn("haushalt: Antwortzeit", text)
        self.assertIn("| gross-m (bote, denken aus) | 1.50 | 0.30 | 2.0 | 9.0 |", text)
        self.assertIn("Haushalt (Bote)", text)

    def test_haushalt_runs_alone_as_the_bote_and_says_so_otherwise(self):
        fake = tm.Fake()
        for kw, wort in ((dict(suiten=["haushalt", "basis"]), "für sich"), (dict(modus="einmal"), "nie eine einzelne Anfrage"),
                         (dict(web="an"), "Fake"), (dict(skill={"name": "x", "wie": "geladen"}), "keine Skills"),
                         (dict(modell="claude"), "Claude-Spur")):
            args = dict(suiten=["haushalt"], modus="agent", modell="gross-m") | kw
            with self.assertRaises(mt.Abgelehnt) as e:
                mt.lauf(fake.env, args.pop("modell"), args.pop("suiten"), None, say=self.out.append, sleep=lambda s: None, n=1, **args)
            self.assertIn(wort, str(e.exception))
        self.assertNotIn("haushalt", mt.gewaehlt("alle", zum_lauf=True))
        mt.bote.hermes_bereit = lambda: "Der Hermes der Werkstatt kann keine MCP-Server erreichen."
        with self.assertRaises(mt.Abgelehnt):
            mt.lauf(fake.env, "gross-m", ["haushalt"], None, say=self.out.append, sleep=lambda s: None, n=1, modus="agent")
        self.assertEqual(fake.deletes(), [], "refused before the lease")


# --- the harness against Hermes itself (the Bote's image in CI) ---------------------

def hermes_befehl() -> str | None:
    """a hermes command whose Python has Hermes and the MCP client; None where there is none"""
    if os.environ.get("HERMES_SRC"):
        py, env = sys.executable, dict(os.environ, PYTHONPATH=os.environ["HERMES_SRC"])
    else:
        py, env = os.environ.get("WERKSTATT_MODELLTEST_HERMES_PY") or "/opt/hermes/src/.venv/bin/python", dict(os.environ)
    try:
        if subprocess.run([py, "-c", "import hermes_cli, mcp"], env=env, capture_output=True, timeout=120).returncode:
            raise OSError
    except (OSError, subprocess.TimeoutExpired):
        if os.environ.get("BOTE_HERMES_PFLICHT"):   # CI: a skip there would be a check that cannot fail
            raise
        return None
    shim = Path(tempfile.mkdtemp()) / "hermes"
    shim.write_text("#!/bin/sh\n%sexec %s -m hermes_cli.main \"$@\"\n" % (
        f"export PYTHONPATH={os.environ['HERMES_SRC']}\n" if os.environ.get("HERMES_SRC") else "", py))
    shim.chmod(0o755)
    return str(shim)


class Modell:
    """an OpenAI-compatible model that streams a script: per message the tool calls, then the reply"""

    def __init__(self, skript: dict):
        self.anfragen, m = [], self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                b = json.dumps({"data": [{"id": "gross-m"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                m.anfragen.append(b)
                user = next(x["content"] for x in b["messages"] if x["role"] == "user")
                user = user if isinstance(user, str) else " ".join(p.get("text", "") for p in user)
                aufrufe, antwort = next(v for k, v in skript.items() if k in user)
                schritt = sum(1 for x in b["messages"] if x["role"] == "assistant")
                namen = [t["function"]["name"] for t in b.get("tools") or []]
                if schritt < len(aufrufe):
                    server, name, args = aufrufe[schritt]
                    voll = next(n for n in namen if n == f"mcp__{server}__{name}")
                    delta, fin = {"role": "assistant", "tool_calls": [{"index": 0, "id": f"c{schritt}", "type": "function",
                                                                       "function": {"name": voll, "arguments": json.dumps(args)}}]}, "tool_calls"
                else:
                    delta, fin = {"role": "assistant", "content": antwort}, "stop"
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                time.sleep(0.05)
                for d in ({"model": b["model"], "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                          {"model": b["model"], "choices": [{"index": 0, "delta": {}, "finish_reason": fin}],
                           "usage": {"prompt_tokens": 7700, "completion_tokens": 25}, "timings": {"predicted_n": 25, "predicted_ms": 250.0}}):
                    self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")
                self.wfile.write(b"data: [DONE]\n\n")

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.env = {"MODEL_URL": f"http://127.0.0.1:{self.srv.server_address[1]}/v1", "MODEL_KEY": "k"}


HERMES = hermes_befehl()


@unittest.skipIf(HERMES is None, "no Hermes with the MCP client here (CI runs this in the Bote's Hermes image)")
class HermesAlsBote(unittest.TestCase):
    def test_hermes_with_the_bote_s_profile_switches_through_the_fake_house_and_the_proxy_measures_it(self):
        richtig, falsch = RICHTIG["licht-aus"], ([("ha", "intent__HassTurnOff", {"area": "Küche", "domain": ["light"]})], "Ist aus.")
        for skript, soll in ((richtig, 1.0), (falsch, 0.0)):
            m = Modell({"Wohnzimmer": skript})
            rec, erg = bote.gespraech(task("licht-aus"), HAUS, "gross-m", m.env, kalt=True, seed=42, temperatur=0.3, hermes=HERMES, zeit_s=240)
            m.srv.shutdown()
            self.assertNotIn("fehler", rec, rec)
            self.assertEqual(bote_pruefen.haushalt(task("licht-aus"), json.dumps(erg))["punkte"], soll, erg)
            self.assertEqual((rec["zuege"], rec["werkzeugaufrufe"]), (2, 1))
            self.assertIsNotNone(rec["erstes_token_s"])
            self.assertEqual([a.get("cache_prompt") for a in m.anfragen], [False, True], "cold: the first request reads the prompt anew")
            erste = m.anfragen[0]
            self.assertIn(HAUS["datumszeile"], erste["messages"][0]["content"], "the fixed now")
            self.assertIn("Du bist Homes, der Assistent dieses Zuhauses", erste["messages"][0]["content"], "the Bote's SOUL")
            self.assertEqual(len(erste["tools"]), 32, "the lean set")
            self.assertEqual(erste["chat_template_kwargs"], {"enable_thinking": False})
            self.assertEqual((erste["seed"], erste["temperature"]), (42, 0.3))

    def test_a_calendar_question_reads_tomorrow(self):
        m = Modell({"morgen": RICHTIG["termine-morgen"]})
        rec, erg = bote.gespraech(task("termine-morgen"), HAUS, "gross-m", m.env, kalt=False, hermes=HERMES, zeit_s=240)
        m.srv.shutdown()
        self.assertEqual(bote_pruefen.haushalt(task("termine-morgen"), json.dumps(erg))["punkte"], 1.0, (rec, erg))
        self.assertEqual([a.get("cache_prompt") for a in m.anfragen], [True, True])


if __name__ == "__main__" and sys.argv[1:] == ["--erneuern"]:
    (MT / "bote_profil.json").write_text(json.dumps(rendern(), ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    print("bote_profil.json erneuert")
    sys.exit(0)
