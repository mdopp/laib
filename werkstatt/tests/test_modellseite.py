"""The model tests' page (owner 2026-12-08: „alles … in eine Info-Datei und daraus dann eine HTML rendern“): the
info file ergebnisse.json pinned by its schema, the page rendered from it, the live progress of a running test,
a run that goes on where it stopped (--weiter), and modelle.<domain>: a tiny read-only server in the Werkstatt on
a loopback-published port, Caddy and Authelia (admins, from outside two factors) in front, as pi.<domain>."""
import importlib.util, json, os, re, socket, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
TPL = HERE.parent / "templates" / "werkstatt"
MT = HERE / "modelltest"
sys.path.insert(0, str(MT))
spec = importlib.util.spec_from_file_location("modelltest", MT / "modelltest.py")
mt = importlib.util.module_from_spec(spec); spec.loader.exec_module(mt)
import seite  # noqa: E402


def lauf(modell, suite, punkte, datum, version=None, vollstaendig=True, **extra):
    """a stored run: every task of the suite once, the given score each (the first task's record fully measured)"""
    ts = []
    for i, a in enumerate(mt.aufgaben(suite)):
        b = mt.pruefen.bewertung(punkte, "maschine", pruefungen={"eins": punkte == 1, "zwei": True})
        t = {"suite": suite, "id": a["id"], "art": a["art"], "probe": 0, "bewertung": b, "zeit_s": 60}
        if i == 0:
            t.update(beginn=1796750000, ende=1796750060, zuege=7, websuchen=2, selbst_repariert=True, hops=1,
                     tokens={"prompt": 4000, "antwort": 500}, llama={"prompt_n": 4000, "prompt_ms": 2000, "gen_n": 500, "gen_ms": 10000},
                     wechsel=[{"von": "bonsai-27b", "nach": "qwen4-q4", "signal": "festgefahren", "warten_s": 3, "laden_s": 40,
                               "einlesen_tokens": 9000, "einlesen_s": 6.5}])
        ts.append(t)
    return {"format": 1, "id": f"{datum.replace('-', '').replace(':', '').replace('T', '-')[:15]}-{modell}-agent-arbeiter-web",
            "datum": datum, "modell": modell, "modus": "agent", "web": "an", "skill": None, "think": None, "denken": None,
            "suiten": {suite: {"version": version or mt.version(suite)}}, "anfrage": {"wiederholungen": 1},
            "preset": {"id": modell, "label": f"{modell} (Test)", "datei": f"{modell}-27B-Q4_K_M.gguf", "quant": "Q4_K_M",
                       "ctx": 65536, "draft_max": "3", "hash": "abc" + modell[:4]},
            "vollstaendig": vollstaendig, "aufgaben": ts, **extra}


class Ablage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["WERKSTATT_MODELLTEST_DIR"] = self.tmp.name
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        os.environ.pop("WERKSTATT_MODELLTEST_DIR", None)
        self.tmp.cleanup()

    def ablegen(self, *laeufe):
        for e in laeufe:
            mt.schreiben(self.dir / "laeufe" / f"{e['id']}.json", e)


class Ergebnisse(Ablage):
    def test_the_schema_is_pinned(self):
        self.ablegen(lauf("bonsai", "basis", 1.0, "2026-12-08T10:00:00+00:00"), lauf("qwen", "basis", 0.5, "2026-12-08T11:00:00+00:00"),
                     lauf("qwen", "basis", 0.25, "2026-12-01T11:00:00+00:00", version="alt"),
                     lauf("route:bonsai>qwen", "schwer", 0.5, "2026-12-08T12:00:00+00:00", route=["bonsai", "qwen"]))
        d = mt.ergebnisse()
        self.assertEqual(set(d), {"format", "erzeugt", "suiten", "rangliste", "eintraege"})
        self.assertEqual(d["format"], 1)
        self.assertEqual(set(d["suiten"]["basis"]), {"name", "version", "aufgaben"})
        self.assertEqual(set(d["suiten"]["basis"]["aufgaben"][0]), {"id", "art", "kind"})
        c = next(c for c in d["eintraege"] if c["modell"] == "qwen")
        self.assertEqual(set(c), {"schluessel", "modell", "route", "route_denken", "preset", "bedingungen", "laeufe", "suiten",
                                  "geschwindigkeit"})
        self.assertEqual(set(c["bedingungen"]), {"modus", "denken", "aufwand", "web", "skill", "harness"})
        self.assertEqual(set(c["geschwindigkeit"]), {"decode", "prefill", "vorausgeraten_behalten"})
        self.assertNotIn("args", c["preset"], "the preset's argv stays in the run file; its hash names it")
        r = c["suiten"]["basis"]
        self.assertEqual([x["aktuell"] for x in r], [True, False], "today's version and the older one, each its own")
        self.assertEqual(set(r[0]), {"version", "aktuell", "lauf", "datum", "vollstaendig", "importiert", "abbruch", "punkte",
                                     "streuung", "von", "proben", "maschine", "richter", "fehler", "offen", "tok_s", "decode",
                                     "prefill", "zeit_min", "tokens_je_aufgabe", "tokens_je_punkt", "zuege", "repariert",
                                     "websuchen", "aufgaben", "einzeln", "kalibrierung", "wechsel"})
        n = len(mt.aufgaben("basis"))
        self.assertEqual((r[0]["punkte"], r[1]["punkte"]), (n * 0.5, n * 0.25))
        self.assertEqual(set(next(iter(r[0]["aufgaben"].values()))), {"mittel", "min", "max", "proben", "fehler", "wie"})
        self.assertEqual(r[0]["proben"], 1)
        p = r[0]["einzeln"][0]
        self.assertEqual(set(p), {"suite", "id", "probe", "beginn", "ende", "zeit_s", "tokens_lesen", "tokens_schreiben",
                                  "tokens_denken", "lesen_tok_s", "schreiben_tok_s", "zuege", "websuchen", "selbst_repariert",
                                  "hops", "wechsel", "fehler", "punkte", "wie", "was_fehlte"})
        self.assertEqual((p["tokens_lesen"], p["tokens_schreiben"], p["lesen_tok_s"], p["schreiben_tok_s"]), (4000, 500, 2000.0, 50.0))
        self.assertEqual(p["was_fehlte"], ["eins"], "a failed check is named")
        self.assertEqual(p["wechsel"][0]["signal"], "festgefahren")
        # the ranking: today's version only, best first; the route is an entry of its own with its tables
        self.assertEqual([k.split("|")[0] for k in d["rangliste"]["basis"]], ["bonsai", "qwen"])
        route = next(c for c in d["eintraege"] if c["route"])
        self.assertEqual(route["suiten"]["schwer"][0]["wechsel"]["zeilen"][-1][0], "Summe")
        self.assertIsNotNone(route["suiten"]["schwer"][0]["kalibrierung"])

    def test_nothing_is_entered_by_hand(self):
        """the file is the runs' and nothing else: the same runs give the same file, but for its time"""
        self.ablegen(lauf("qwen", "basis", 0.5, "2026-12-08T11:00:00+00:00"))
        a, b = mt.ergebnisse(), mt.ergebnisse()
        a.pop("erzeugt"), b.pop("erzeugt")
        self.assertEqual(a, b)
        self.assertEqual(mt.ergebnisse([])["eintraege"], [])

    def test_vergleich_writes_the_file_and_the_page_beside_it(self):
        self.ablegen(lauf("bonsai", "basis", 1.0, "2026-12-08T10:00:00+00:00"),
                     lauf("qwen", "basis", 0.25, "2026-12-01T11:00:00+00:00", version="alt"))
        mt.vergleich("basis", say=lambda _: None)
        info = json.loads((self.dir / "ergebnisse.json").read_text())
        self.assertEqual(json.loads((self.dir / "seite" / "ergebnisse.json").read_text()), info)
        page = (self.dir / "seite" / "index.html").read_text()
        self.assertIn("<h2>Rangliste</h2>", page)
        self.assertIn("ältere Version, nicht direkt vergleichbar", page)
        self.assertIn(">bonsai</a>", page, "the short name, without the label's note")
        self.assertIn("Stark:", page)
        self.assertNotRegex(page, r"<script[^>]+src|<link[^>]+href|@import|https?://", "nothing from elsewhere")
        self.assertEqual(oct((self.dir / "seite" / "index.html").stat().st_mode & 0o777), "0o644", "the server is another user")

    def test_a_page_that_cannot_be_written_fails_no_run(self):
        (self.dir / "seite").write_text("a file where the folder should be")
        out = []
        self.assertIsNone(mt.seite_schreiben(say=out.append))
        self.assertIn("ließ sich nicht schreiben", out[-1])


class Fortschritt(Ablage):
    def test_the_progress_says_what_runs_and_what_is_done(self):
        f = seite.Fortschritt(self.dir / "seite", {"lauf": "x", "modell": "qwen", "suiten": ["basis"], "bedingungen": "agent"}, 4,
                              takt=0.05)
        lesen = lambda: json.loads((self.dir / "seite" / "laufend.json").read_text())   # noqa: E731
        self.assertTrue(lesen()["laeuft"])
        a = mt.aufgaben("basis")[0]
        f.beginnt(1, a, 0)
        self.assertEqual((lesen()["n"], lesen()["von"], lesen()["aufgabe"]["id"]), (1, 4, a["id"]))
        t = lauf("qwen", "basis", 0.5, "2026-12-08T11:00:00+00:00")["aufgaben"][0]
        f.fertig(seite.probe(t, "agent"))
        self.assertEqual(lesen()["fertig"][0]["punkte"], 0.5)
        self.assertIn("festgefahren", lesen()["tabelle"])
        vorher = lesen()["aktualisiert"]
        time.sleep(1.2)
        self.assertNotEqual(lesen()["aktualisiert"], vorher, "the heartbeat: a stalled run shows as stalled")
        f.ende()
        j = lesen()
        self.assertFalse(j["laeuft"])
        self.assertIn("ende", j)

    def test_provisional_scores_wait_for_the_judge_and_name_what_failed(self):
        a = next(x for x in mt.aufgaben("basis") if x["id"] == "pal")
        (self.dir / "antworten").mkdir()
        (self.dir / "antworten" / "pal.md").write_text("```python\ndef is_palindrome(s):\n    return True\n```\n")
        x = mt.vorlaeufig({"suite": "basis", "id": "pal", "art": "code", "antwort": "antworten/pal.md"}, a, ["m"], "einmal")
        self.assertLess(x["punkte"], 1.0)
        self.assertTrue(x["was_fehlte"], "a wrong answer names its failed tests")
        rub = {"suite": "real", "id": "drucker", "art": "rubrik"}
        self.assertEqual(mt.vorlaeufig(dict(rub, antwort="x"), rub, ["m"], "agent")["wie"], "am Ende")
        self.assertEqual(mt.vorlaeufig(dict(rub, fehler="kaputt"), rub, ["m"], "agent")["fehler"], "kaputt")


class Weiter(Ablage):
    def test_an_incomplete_run_goes_on_where_it_stopped(self):
        alt = lauf("qwen", "basis", 1.0, "2026-12-08T11:00:00+00:00", vollstaendig=False)
        alt["aufgaben"] = alt["aufgaben"][:3]
        alt["aufgaben"][2]["fehler"] = "die Karte hing"
        self.ablegen(alt)
        neu = dict(lauf("qwen", "basis", 0, "2026-12-09T08:00:00+00:00"), aufgaben=[])
        got = mt.fortsetzen(neu, say=lambda _: None)
        self.assertEqual(got["id"], alt["id"])
        self.assertEqual(len(got["aufgaben"]), 2, "an error is asked again")
        self.assertEqual(got["fortgesetzt"], [neu["datum"]])
        self.assertIsNone(mt.fortsetzen(dict(neu, suiten={"basis": {"version": "anders"}}), say=lambda _: None), "another version")
        self.assertIsNone(mt.fortsetzen(dict(neu, id=neu["id"].replace("-web", "")), say=lambda _: None), "other settings")
        self.ablegen(dict(alt, vollstaendig=True))
        self.assertIsNone(mt.fortsetzen(neu, say=lambda _: None), "a complete run is done")


def frei() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Server(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "seite"
        self.dir.mkdir()
        (self.dir / "index.html").write_text("<h1>Modelltest</h1>")
        (self.dir / "ergebnisse.json").write_text("{}")
        (Path(self.tmp.name) / "geheim").write_text("token")
        os.symlink(Path(self.tmp.name) / "geheim", self.dir / "laufend.json")
        (self.dir / "anderes.html").write_text("nicht von hier")
        self.port = frei()
        self.p = subprocess.Popen([sys.executable, str(HERE / "modellseite.py"), "--ordner", str(self.dir), "--port", str(self.port),
                                   "--domain", "dopp.test"])
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.1).close()
                break
            except OSError:
                time.sleep(0.1)

    def tearDown(self):
        self.p.kill(); self.p.wait()
        self.tmp.cleanup()

    def get(self, weg, host="modelle.dopp.test", method="GET"):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{weg}", headers={"Host": host}, method=method)
        try:
            with urllib.request.urlopen(r, timeout=5) as a:
                return a.status, a.read(), a.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers

    def test_three_files_by_name_and_nothing_else(self):
        code, body, h = self.get("/")
        self.assertEqual((code, body), (200, b"<h1>Modelltest</h1>"))
        self.assertIn("default-src 'none'", h["Content-Security-Policy"])
        self.assertEqual(self.get("/ergebnisse.json")[:2], (200, b"{}"))
        self.assertEqual(self.get("/laufend.json")[0], 404, "a symlink is not followed out of the folder")
        self.assertEqual(self.get("/anderes.html")[0], 404, "only the page's own files")
        self.assertEqual(self.get("/../geheim")[0], 404)
        self.assertEqual(self.get("/%2e%2e/geheim")[0], 404)
        self.assertEqual(self.get("/", host="evil.example")[0], 421, "a rebinding name gets nothing")
        self.assertEqual(self.get("/", method="POST")[0], 405)
        self.assertEqual(self.get("/", method="HEAD")[:2], (200, b""))

    def test_no_page_yet_says_so(self):
        (self.dir / "index.html").unlink()
        code, body, _ = self.get("/")
        self.assertEqual(code, 200)
        self.assertIn("Noch keine Ergebnisse".encode(), body)

    def test_no_domain_no_start(self):
        p = subprocess.run([sys.executable, str(HERE / "modellseite.py"), "--ordner", str(self.dir), "--port", "0", "--domain", ""],
                           capture_output=True, text=True, timeout=10, env=dict(os.environ, WERKSTATT_DOMAIN=""))
        self.assertNotEqual(p.returncode, 0)


class Wiring(unittest.TestCase):
    def test_the_route_is_admins_only_and_two_factors_from_outside(self):
        contract = (TPL / "laib.yml").read_text()
        # owner 2026-12-08: from outside too; admins, the second factor from outside as www's (laib#1131)
        self.assertRegex(contract, r"(?m)^  - host: modelle\n    port: 8793\n    exposure: public\n    auth: one_factor\n"
                                   r"    outside: two_factor\n    group: admins$")
        self.assertRegex(contract, r"\{port: 8793, lan: false\}")
        unit = (TPL / "werkstatt.container").read_text()
        self.assertIn("PublishPort=127.0.0.1:8793:8793", unit, "the page on the LAN or the internet, past Authelia")
        self.assertNotIn("PublishPort=8793", unit)

    def test_the_image_carries_the_server_and_the_entrypoint_runs_it_as_nobody(self):
        cf = (HERE / "Containerfile").read_text()
        self.assertRegex(cf, r"COPY modellseite\.py /usr/local/bin/werkstatt-modellseite\b")
        self.assertRegex(cf, r"RUN chmod \+x .*/usr/local/bin/werkstatt-modellseite")
        entry = (HERE / "entrypoint.sh").read_text()
        i = entry.find("python3 /usr/local/bin/werkstatt-modellseite")
        block = entry[i - 300:i + 100]
        self.assertIn("setpriv --reuid=nobody --regid=nogroup --clear-groups", block, "it can write nothing")
        self.assertIn("env -i", block, "no token of the container's environment reaches it")
        self.assertLess(entry.find("werkstatt-modellseite"), entry.find("exec /usr/sbin/sshd"))


if __name__ == "__main__":
    unittest.main()
