"""#1332, #1336: `laib-app ship` turns a finished page into ONE Inbox card.
The preview is looked at first (a fake browser here, as in test_look1334),
the branch is pushed to a local remote, the pull request is a fake `gh`,
and `laib` a fake that keeps the cards in a file."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
APP = HERE / "laibapp.py"

BROWSER = """
import { writeFileSync } from "node:fs";
const [mode, arg] = process.argv.slice(2);
writeFileSync(process.env.FAKE_ARGS, arg);
console.log(process.env.FAKE_ANSWER);
"""

# laib: inbox lists the cards file, propose appends one (and records its argv), state answers box.yml and a service
LAIB = r"""#!/usr/bin/env python3
import json, os, sys
f = os.environ["FAKE_CARDS"]
cards = json.load(open(f)) if os.path.exists(f) else []
a = sys.argv[1:]
open(os.environ["FAKE_CALLS"], "a").write(json.dumps(a) + "\n")
if a[0] == "inbox":
    print(json.dumps(cards))
elif a[0] == "propose":
    pr = a[a.index("--pr") + 1] if "--pr" in a else ""
    if "--patch" in a:
        open(os.environ["FAKE_PATCH"], "w").write(sys.stdin.read())
    cards.append({"id": 40 + len(cards), "status": "open", "pr": pr})
    json.dump(cards, open(f, "w"))
    print(f"Vorschlag #{cards[-1]['id']} angelegt")
elif a[0] == "state" and a[1].startswith("services/"):
    print(json.dumps({"content": "name: spiel\nkind: site\nroutes:\n  - path: spiel\n    exposure: internal\n    auth: none\n"}))
"""

GH = r"""#!/usr/bin/env python3
import json, os, subprocess, sys
f = os.environ["FAKE_PR"]
a = sys.argv[1:]
if a[:2] == ["pr", "view"]:
    if not os.path.exists(f):
        sys.exit(1)
    print(open(f).read())
elif a[:2] == ["pr", "create"]:
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    open(f, "w").write(json.dumps({"number": 7, "headRefOid": head, "state": "OPEN", "url": "https://github.com/mdopp/laib-apps/pull/7"}))
"""

SITE = "name: spiel\nkind: site\ntemplate: {registry: laib-apps, name: spiel, version: 1}\nroutes:\n  - path: spiel\n    exposure: %s\n    auth: none\n"
CLEAN = {"ok": True, "status": 200, "title": "Weltraum", "console": [], "pageErrors": [], "failed": [], "screenshot": "/x.png"}


def sh(*a, cwd):
    subprocess.run(a, cwd=cwd, check=True, capture_output=True)


class Ship(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        remote, self.repo = self.d / "remote.git", self.d / "laib-apps"
        sh("git", "init", "-q", "--bare", str(remote), cwd=self.d)
        sh("git", "init", "-q", "-b", "main", str(self.repo), cwd=self.d)
        sh("git", "remote", "add", "origin", str(remote), cwd=self.repo)
        site = self.repo / "sites" / "spiel"
        site.mkdir(parents=True)
        (site / "index.html").write_text("<!doctype html><title>Weltraum</title>\n")
        self.exposure("internal")
        for f, body in (("laib", LAIB), ("gh", GH)):
            (self.d / f).write_text(body)
            (self.d / f).chmod(0o755)
        b = self.d / "browser"
        b.mkdir()
        (b / "browser.mjs").write_text(BROWSER)
        self.env = dict(os.environ, LAIB_APP_LAIB=str(self.d / "laib"), LAIB_APP_GH=str(self.d / "gh"), LAIB_APP_BROWSER=str(b),
                        FAKE_CARDS=str(self.d / "cards.json"), FAKE_CALLS=str(self.d / "calls"), FAKE_PR=str(self.d / "pr.json"),
                        FAKE_PATCH=str(self.d / "patch"), FAKE_ARGS=str(self.d / "args.json"), FAKE_ANSWER=json.dumps(CLEAN),
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")

    def exposure(self, e):
        (self.repo / "sites" / "spiel" / "laib.yml").write_text(SITE % e)
        sh("git", "add", "-A", cwd=self.repo)
        sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "feat(spiel): a game", "--allow-empty", cwd=self.repo)

    def ship(self, *a, answer=None):
        env = dict(self.env, FAKE_ANSWER=json.dumps(answer or CLEAN))
        p = subprocess.run([sys.executable, str(APP), "ship", "spiel", *a, "--repo", str(self.repo), "--out", str(self.d / "v.png")],
                           env=env, capture_output=True, text=True, timeout=120, cwd=self.d)
        calls = [json.loads(l) for l in (self.d / "calls").read_text().splitlines()] if (self.d / "calls").exists() else []
        return p.returncode, p.stdout + p.stderr, [c for c in calls if c[0] == "propose"]

    def test_ablauf_L102_a_finished_page_becomes_one_card_and_a_second_run_files_none(self):
        # Ablauf L-103
        sh("git", "switch", "-q", "-c", "feat/spiel", cwd=self.repo)
        code, out, proposes = self.ship("Ein Weltraumspiel")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(proposes), 1, out)
        argv = proposes[0]
        self.assertEqual(argv[1:5], ["--add", "spiel", "--pr", "laib-apps#7"])
        ev = argv[argv.index("--evidence") + 1]
        self.assertIn("Vorschau auf dem Telefon", ev)
        self.assertIn("Weltraum", ev)
        self.assertIn("wartet auf den Tipp", out)
        browsed = json.loads((self.d / "args.json").read_text())
        self.assertTrue(browsed["url"].startswith("http://127.0.0.1:") and browsed["mobile"], browsed)
        remote = subprocess.run(["git", "--git-dir", str(self.d / "remote.git"), "branch"], capture_output=True, text=True).stdout
        self.assertIn("feat/spiel", remote)
        code, out, proposes = self.ship()
        self.assertEqual((code, len(proposes)), (0, 1), out)   # resumed: the card is there, no second one

    def test_a_preview_with_a_script_error_files_nothing(self):
        sh("git", "switch", "-q", "-c", "feat/spiel", cwd=self.repo)
        code, out, proposes = self.ship(answer={**CLEAN, "pageErrors": ["ReferenceError: ship is not defined"]})
        self.assertEqual(code, 8, out)
        self.assertEqual(proposes, [])
        self.assertFalse((self.d / "pr.json").exists(), "a pull request was opened for a broken page")

    def test_ablauf_L103_a_page_meant_for_the_internet_goes_home_first(self):
        # Ablauf L-105: exposure public in the first card is refused, the second card changes only the exposure
        sh("git", "switch", "-q", "-c", "feat/spiel", cwd=self.repo)
        self.exposure("public")
        code, out, proposes = self.ship("--public")
        self.assertNotEqual(code, 0)
        self.assertIn("exposure: internal", out)
        self.assertEqual(proposes, [])
        sys.path.insert(0, str(HERE))
        import importlib.util
        spec = importlib.util.spec_from_file_location("laibapp", APP)
        la = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(la)
        os.environ.update({k: v for k, v in self.env.items() if k.startswith("FAKE_")})
        la.LAIB = str(self.d / "laib")
        self.assertEqual(la.public_card("spiel", ""), 0)
        patch = (self.d / "patch").read_text()
        self.assertIn("-    exposure: internal", patch)
        self.assertIn("+    exposure: public", patch)
        self.assertEqual(sum(l.startswith(("+ ", "- ", "+\t", "-\t")) or (l[:1] in "+-" and not l.startswith(("+++", "---"))) for l in patch.splitlines()), 2, patch)


if __name__ == "__main__":
    unittest.main()
