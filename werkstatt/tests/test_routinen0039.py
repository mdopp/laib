"""ADR 0039 §5: the Werkstatt's routines run on the loop's every pass, as dev, on the box's clock.

The runner itself is Go (werkstatt/routinen, its tests beside it); this holds
the wiring that only the image and the entrypoint show: every image build
makes the binary first, the image copies it, the loop calls it with the
board guarded and the box's zone, and the template hands the zone in.
"""
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
ROOT = HERE.parent


class Routinen(unittest.TestCase):
    def test_every_pass_of_the_loop_runs_the_routines_on_the_boxs_clock(self):
        entry = (HERE / "entrypoint.sh").read_text()
        fn = re.search(r"\nroutinen\(\) \{\n(.*?)\n\}\n", entry, re.S)
        self.assertIsNotNone(fn, "no routinen() in the entrypoint")
        self.assertIn("[ -d /auftragsbrett ] || return 0", fn.group(1))
        self.assertIn("TZ=${WERKSTATT_TZ:-UTC}", fn.group(1))
        self.assertIn("werkstatt-routinen", fn.group(1))
        loop = entry[entry.index('every="${WERKSTATT_SESSIONS_EVERY:-300}"'):]
        self.assertIn("    routinen\n", loop[:loop.index("done)")], "the five-minute loop does not call the routines")
        self.assertIn("Environment=WERKSTATT_TZ=${TZ}", (ROOT / "templates/werkstatt/werkstatt.container").read_text())

    def test_every_image_build_makes_the_runner_first(self):
        self.assertIn("COPY werkstatt-routinen /usr/local/bin/werkstatt-routinen", (HERE / "Containerfile").read_text())
        sites = [(str(f.relative_to(ROOT)), '"$ROOT/werkstatt" >/dev/null') for f in sorted((ROOT / "scripts").glob("*.sh"))
                 if re.search(r'podman build [^\n]*"\$ROOT/werkstatt"', f.read_text())]
        self.assertGreaterEqual(len(sites), 2, sites)   # boot-werkstatt.sh, werkstatt-app.sh (werkstatt-model.sh went with pi, ADR 0038 §3)
        for f, image in sites + [(".github/workflows/werkstatt-image.yml", "file: werkstatt/Containerfile")]:
            text = (ROOT / f).read_text()
            self.assertIn("-o werkstatt/werkstatt-routinen ./werkstatt/routinen", text, f)
            self.assertLess(text.index("./werkstatt/routinen"), text.index(image), f + ": the binary after the image")


if __name__ == "__main__":
    unittest.main()
