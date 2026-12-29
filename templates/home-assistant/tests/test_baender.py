"""„Spiele Musik von Air“ heard as „Er“ (owner 2026-12-29): the band that sounds so, never another. The macro is
rendered as Home Assistant renders it (jinja2, its filter regex_replace); CI has jinja2, elsewhere the test says so."""
import importlib.util, json, os, re, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

try:
    import jinja2
except ImportError:
    jinja2 = None
    if os.environ.get("CI"):
        raise

T = Path(__file__).resolve().parent.parent
BANDS = ["3 Feet Smaller", "Air", "Era", "Queen", "Die Ärzte", "The Smiths", "Abba", "U2", "Coldplay", "Rage Against the Machine", "Simon & Garfunkel", "Wir sind Helden",
         "Slayer", "Muse", "Björk", "AC/DC", "Phil Collins", "Knocked Loose", "O'Death", "Mo {% x %} {{ y }}", "Seeed", "Kraftwerk"]


def sender(**env):
    alt = dict(os.environ)
    os.environ.update({"RADIO": "/nirgends", "SAETZE": "/nirgends", **env})
    try:
        spec = importlib.util.spec_from_file_location("sender", T / "home-assistant-sender.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    finally:
        os.environ.clear()
        os.environ.update(alt)


def umgebung():
    e = jinja2.Environment(extensions=["jinja2.ext.loopcontrols"])
    e.filters["regex_replace"] = lambda v, find="", replace="", ignorecase=False: re.sub(find, replace, str(v), flags=re.I if ignorecase else 0)
    return e


@unittest.skipIf(jinja2 is None, "no jinja2 here; CI has it")
class Klang(unittest.TestCase):
    def band(self, gesagt, alle=None):
        text = sender().baender({n: f"library://artist/{i}" for i, n in enumerate(BANDS)} if alle is None else alle)
        return umgebung().from_string(text).module.laib_band(gesagt).strip()

    def test_the_band_that_sounds_so(self):   # Ablauf L-228
        for gesagt, band in {"Er": "Air", "Ähr": "Air", "Air": "Air", "air": "Air", "Ära": "Era", "Kwien": "Queen", "Quin": "Queen", "Ärzte": "Die Ärzte", "die Ärzte": "Die Ärzte", "Erzte": "Die Ärzte",
                             "Smiss": "The Smiths", "Aber": "Abba", "You 2": "U2", "Kohlplay": "Coldplay", "Cold Play": "Coldplay", "Reidsch Agenst se Maschien": "Rage Against the Machine",
                             "Simon und Garfunkel": "Simon & Garfunkel", "Wir sind Helden": "Wir sind Helden", "Släja": "Slayer", "Mjuhs": "Muse", "Björg": "Björk", "ACDC": "AC/DC", "Fil Kollins": "Phil Collins",
                             "Nockt Luhs": "Knocked Loose", "O'Death": "O'Death", "Drei Feet Smaller": "3 Feet Smaller", "3 Feet Smaller": "3 Feet Smaller", "Sied": "Seeed", "Graftwerk": "Kraftwerk"}.items():
            self.assertEqual(self.band(gesagt).rsplit("|", 1)[0], band, gesagt)

    def test_none_sounds_so(self):
        for gesagt in ("Taylor Swift", "Metallica", "etwas", ""):
            self.assertEqual(self.band(gesagt), "", gesagt)

    def test_no_bands_known_says_what_was_said(self):
        self.assertEqual(self.band("Queen", {}), "Queen|Queen")


@unittest.skipIf(jinja2 is None, "no jinja2 here; CI has it")
class Antwort(unittest.TestCase):
    """what is said, from the package pre-start writes"""

    def setUp(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "c").mkdir()
            src = (T / "pre-start").read_text()
            ns = {"write": lambda p, s: None, "json": json}
            exec(src[src.index('STANDARD = "Standard-Lautsprecher"'):src.index("def each(of, service, data):")], ns)
        self.musik, self.wetter = ns["MUSIK"], ns["WETTER"]

    def sagt(self, text, **v):
        return " ".join(umgebung().from_string(text).render(**v).split())

    def test_music(self):
        self.assertIn("from 'laib_baender.jinja' import laib_band", self.musik)
        media = self.musik.split('media_id: "', 1)[1].split('"\n', 1)[0]
        self.assertEqual(self.sagt(media, band="Air|library://artist/7"), "library://artist/7")
        text = self.musik.rsplit('text: "', 1)[1].rsplit('"', 1)[0]
        for player, band, will in (("p", "Air|library://artist/7", "Ich spiele Musik von Air."), ("p", "", "Ich finde keine Band, die wie Er klingt."), ("", "Air|x", "Ich finde hier keinen Lautsprecher.")):
            self.assertEqual(self.sagt(text, laib_kuenstler="Er", action_response={"player": player, "band": band}), will)
        wenn = self.musik.split('- if: "', 1)[1].split('"\n', 1)[0]
        self.assertEqual([self.sagt(wenn, player=p, band=b) for p, b in (("p", "Air|x"), ("p", ""), ("", "Air|x"))], ["True", "False", "False"], "no band, nothing plays")

    def test_the_weather(self):   # Ablauf L-229
        text = self.wetter.rsplit("text: >-", 1)[1]
        tage = [{"condition": "rainy", "temperature": 7.4, "templow": 3.6}, {"condition": "neu", "temperature": -0.4}]
        for wann, heute, will in ((None, tage, "Heute wird es mit Regen, 4 bis 7 Grad. Morgen wird es wechselhaft, 0 Grad."), ("morgen", tage, "Morgen wird es wechselhaft, 0 Grad."),
                                  (None, [], "Ich weiß gerade nicht, wie das Wetter wird.")):
            self.assertEqual(self.sagt(text, action_response={"tage": heute}, **({"laib_wann": wann} if wann else {})), will)


class Lesen(unittest.TestCase):
    """Music Assistant's artists in pages; away, the last bands stay; Home Assistant reads the file again once it changed"""

    def test_reads_writes_and_keeps(self):
        weg, rufe = [False], []

        class Haus(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                rufe.append(self.path if "command" not in b else b["args"]["offset"])
                alle = [{"name": f"Band {i:03}", "item_id": str(i)} for i in range(503)]
                out = json.dumps([] if "command" not in b else alle[b["args"]["offset"]:][:500]).encode()
                self.send_response(503 if weg[0] else 200)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        srv = HTTPServer(("127.0.0.1", 0), Haus)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        with tempfile.TemporaryDirectory() as d:
            url = f"http://127.0.0.1:{srv.server_port}"
            env = {"PATH": os.environ["PATH"], "RADIO": d + "/radio", "SAETZE": d + "/saetze", "VORLAGEN": d + "/vorlagen", "MA_URL": url, "HA_URL": url}
            lauf = lambda **e: subprocess.run([sys.executable, str(T / "home-assistant-sender.py")], capture_output=True, text=True, env={**env, **e})
            datei = Path(d, "vorlagen", "laib_baender.jinja")
            self.assertEqual(lauf().returncode, 0)   # pre-start, before Home Assistant runs: an empty file, so the import never fails
            self.assertIn("BAENDER = {}", datei.read_text())
            p = lauf(MA_TOKEN="m", HA_TOKEN="h")
            self.assertEqual((p.returncode, rufe), (0, [0, 500, "/api/services/homeassistant/reload_custom_templates"]), p.stderr)
            self.assertIn("Bands: 503", p.stdout)
            self.assertIn('["Band 502", "library://artist/502"]', datei.read_text())
            rufe.clear()
            self.assertEqual((lauf(MA_TOKEN="m", HA_TOKEN="h").stdout, rufe), ("", [0, 500]), "nothing new, nothing read again")
            weg[0], vorher = True, datei.read_text()
            self.assertEqual(lauf(MA_TOKEN="m", HA_TOKEN="h").returncode, 0)
            self.assertEqual(datei.read_text(), vorher, "Music Assistant away: the last bands stay")


if __name__ == "__main__":
    unittest.main()
