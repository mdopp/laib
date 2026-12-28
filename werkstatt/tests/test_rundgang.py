"""The walk through every page (owner 2026-12-28): all pictures on one card, nothing twice, only GitHub."""
import importlib.util, io, json, tempfile, unittest, zipfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
ORDNER = HERE / "routinen" / "eingebaut" / "rundgang"
spec = importlib.util.spec_from_file_location("rundgang", ORDNER / "run.py")
rg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rg)
JETZT = datetime(2027, 1, 1, 8, 0, tzinfo=timezone.utc)


def paket(n, dazu=()):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for name in [f"seite-{i:02d}.png" for i in range(n)] + list(dazu):
            z.writestr(name, b"png")
    return b.getvalue()


class Brett:
    def __init__(self):
        self.karten, self.dran = [], []

    def __call__(self, *a):
        if a[0] == "create":
            self.karten.append(a)
            return '{"id": "t_1"}'
        if a[0] == "attach":
            self.dran.append(Path(a[2]).name)
        return "[]"


class Rundgang(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        rg.STATE = Path(d.name) / "s" / "rundgang.json"
        self.version, self.zip, self.gemalt, self.notizen = "v4.2.0-dev.7", paket(19), [], []

    def holen(self, url):
        if url == rg.RELEASES:
            return json.dumps([{"tag_name": "v4.2.0-dev.8", "assets": [{"name": "app-release.apk"}]},
                               {"tag_name": self.version, "assets": [{"name": "bilder.zip", "browser_download_url": "https://github.com/mdopp/b.zip"}]}]).encode()
        return self.zip if url.endswith("b.zip") else b"<!doctype html>"

    def malen(self, seite, bild, *groesse):
        self.gemalt.append(seite.read_text())
        bild.write_bytes(b"png")

    def gang(self):
        b = Brett()
        return rg.durchgang(JETZT, self.holen, self.malen, b, self.notizen.append), b

    # Ablauf L-223
    def test_every_page_is_on_the_card(self):
        out, b = self.gang()
        self.assertEqual((out["seiten"], out["version"]), (19, "v4.2.0-dev.7"))
        self.assertEqual(b.dran, ["bogen-01.png", "bogen-02.png", "bogen-03.png", "laib-status.png", "laib-inbox.png"])
        for i in range(19):
            self.assertEqual(sum(f'src="seite-{i:02d}.png"' in s for s in self.gemalt), 1, i)
        self.assertIn("19 Seiten der App, Version v4.2.0-dev.7", b.karten[0][3])
        self.assertIn("Skill „rundgang“", b.karten[0][3])

    def test_no_card_while_the_app_is_the_same(self):
        self.gang()
        out, b = self.gang()
        self.assertEqual((out["karte"], b.karten, len(self.notizen)), ("", [], 1))
        self.version = "v4.2.0-dev.9"
        self.assertIn("der letzte Rundgang sah v4.2.0-dev.7", self.gang()[1].karten[0][3])

    def test_a_failed_walk_is_tried_again(self):
        self.zip = paket(0)
        with self.assertRaises(RuntimeError):
            self.gang()
        self.zip = paket(1)
        self.assertEqual(self.gang()[0]["karte"], "t_1")

    def test_only_plain_pictures_and_only_from_github(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "x").mkdir()
            self.assertEqual(rg.auspacken(paket(1, ["../../boese.png", "skript.sh"]), Path(d) / "x"), ["boese.png", "seite-00.png"])
            self.assertFalse((Path(d) / "boese.png").exists())
        with self.assertRaises(ValueError):
            rg.holen("https://example.org/bilder.zip")


if __name__ == "__main__":
    unittest.main()
