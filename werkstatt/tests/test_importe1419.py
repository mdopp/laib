"""#1419: after the image update of 2026-12-06 every Werkstatt session waited at
Claude Code's „Allow external CLAUDE.md file imports? … /werkstatt-wissen/WISSEN.md“
and never reached Remote Control. werkstatt-sitzungen importe answers it before a
start: yes only when the one import outside the checkout is the Werkstatt's own
knowledge, else no (the session starts without them); never a yes for anything
else, and a yes it gave is taken back once something else appears."""
import getpass, importlib.util, json, os, shutil, subprocess, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
SCRIPT = HERE / "sitzungen.py"
spec = importlib.util.spec_from_file_location("sitzungen", SCRIPT)


class Importe(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.home, self.ws, self.wissen_dir, self.etc = (self.root / n for n in ("home", "workspace", "werkstatt-wissen", "etc"))
        for d in (self.home, self.ws, self.wissen_dir, self.etc):
            d.mkdir()
        self.wissen = self.wissen_dir / "WISSEN.md"
        self.wissen.write_text("# Wissen der Werkstatt\n")
        self.managed = self.etc / "CLAUDE.md"
        self.managed.write_text("# The Werkstatt\n\nSee `@not/an/import.md` here.\n\n@%s\n" % self.wissen)
        self.env = dict(os.environ, HOME=str(self.home), WERKSTATT_WISSEN=str(self.wissen),
                        WERKSTATT_MANAGED_CLAUDE_MD=str(self.managed))

    def checkout(self, name, claude_md="All guidance is in AGENTS.md: @AGENTS.md\n", **files):
        d = self.ws / name
        d.mkdir()
        (d / "CLAUDE.md").write_text(claude_md)
        (d / "AGENTS.md").write_text("# rules\n")
        for rel, text in files.items():
            (d / rel.replace("__", "/")).parent.mkdir(parents=True, exist_ok=True)
            (d / rel.replace("__", "/")).write_text(text)
        return d

    def run_(self, d):
        p = subprocess.run(["python3", "-I", str(SCRIPT), "importe", str(d)], env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def project(self, d):
        f = self.home / ".claude.json"
        return json.loads(f.read_text()).get("projects", {}).get(str(d), {}) if f.exists() else {}

    def test_the_werkstatts_knowledge_alone_is_approved_before_the_start(self):
        d = self.checkout("homes")
        self.run_(d)
        p = self.project(d)
        self.assertIs(p.get("hasClaudeMdExternalIncludesApproved"), True, "the session would wait at the dialog")
        self.assertIs(p.get("hasClaudeMdExternalIncludesWarningShown"), True)

    def test_the_rest_of_claude_json_stays_and_its_mode_is_kept(self):
        d = self.checkout("homes")
        f = self.home / ".claude.json"
        f.write_text(json.dumps({"oauthAccount": {"x": 1}, "projects": {str(d): {"hasTrustDialogAccepted": True, "allowedTools": ["a"]}}}))
        f.chmod(0o600)
        self.run_(d)
        data = json.loads(f.read_text())
        self.assertEqual(data["oauthAccount"], {"x": 1})
        self.assertEqual(data["projects"][str(d)]["allowedTools"], ["a"])
        self.assertIs(data["projects"][str(d)]["hasTrustDialogAccepted"], True)
        self.assertEqual(f.stat().st_mode & 0o777, 0o600)

    def test_a_checkout_with_no_external_import_is_not_touched(self):
        self.managed.write_text("# no import\n")
        d = self.checkout("homes")
        self.run_(d)
        self.assertEqual(self.project(d), {})

    def foreign(self, d):
        p = self.project(d)
        self.assertIs(p.get("hasClaudeMdExternalIncludesApproved"), False, "a yes covered a foreign import: %s" % p)
        self.assertIs(p.get("hasClaudeMdExternalIncludesWarningShown"), True, "the session would wait at the dialog")

    def test_never_a_yes_for_another_file_outside_the_checkout(self):
        secret = self.root / "secret.md"
        secret.write_text("secret\n")
        (self.home / "notes.md").write_text("notes\n")
        cases = {
            "relativ": "@../../secret.md\n",
            "absolut": "@%s\n" % secret,
            "home": "@~/notes.md\n",
            "tief": "@AGENTS.md\n",            # AGENTS.md imports it in turn
        }
        for name, text in cases.items():
            with self.subTest(name):
                d = self.checkout(name, claude_md=text)
                if name == "tief":
                    (d / "AGENTS.md").write_text("more: @%s\n" % secret)
                out = self.run_(d)
                self.foreign(d)
                self.assertIn("WARNING", out)

    def test_a_rules_file_or_the_local_claude_md_counts_too(self):
        secret = self.root / "secret.md"
        secret.write_text("x\n")
        for rel in ("CLAUDE.local.md", ".claude__rules__deep__a.md", ".claude__CLAUDE.md"):
            with self.subTest(rel):
                d = self.checkout("c" + str(abs(hash(rel))), **{rel: "@%s\n" % secret})
                self.run_(d)
                self.foreign(d)

    def test_what_the_knowledge_itself_imports_is_foreign(self):
        secret = self.root / "secret.md"
        secret.write_text("x\n")
        self.wissen.write_text("# Wissen\n@%s\n" % secret)
        d = self.checkout("homes")
        self.run_(d)
        self.foreign(d)

    def test_code_is_not_an_import(self):
        secret = self.root / "secret.md"
        secret.write_text("x\n")
        d = self.checkout("homes", claude_md="`@%s` and\n\n```\n@%s\n```\n@AGENTS.md\n" % (secret, secret))
        self.run_(d)
        self.assertIs(self.project(d).get("hasClaudeMdExternalIncludesApproved"), True)

    def test_its_own_yes_is_taken_back_once_a_foreign_import_appears(self):
        d = self.checkout("homes")
        self.run_(d)
        self.assertIs(self.project(d)["hasClaudeMdExternalIncludesApproved"], True)
        secret = self.root / "secret.md"
        secret.write_text("x\n")
        (d / "CLAUDE.md").write_text("@AGENTS.md @%s\n" % secret)
        self.run_(d)
        self.foreign(d)
        self.assertFalse((self.home / ".werkstatt" / "importe-ja" / "homes").exists())

    def test_the_owners_own_answer_stands(self):
        secret = self.root / "secret.md"
        secret.write_text("x\n")
        d = self.checkout("laib", claude_md="@%s\n" % secret)
        f = self.home / ".claude.json"
        f.write_text(json.dumps({"projects": {str(d): {"hasClaudeMdExternalIncludesApproved": True, "hasClaudeMdExternalIncludesWarningShown": True}}}))
        self.run_(d)
        self.assertIs(self.project(d)["hasClaudeMdExternalIncludesApproved"], True, "his yes, given in the window, was taken back")

    def test_a_claude_json_that_is_not_json_is_left_alone(self):
        d = self.checkout("homes")
        f = self.home / ".claude.json"
        f.write_text("{broken")
        out = self.run_(d)
        self.assertEqual(f.read_text(), "{broken")
        self.assertIn("not JSON", out)


@unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
class Pass(unittest.TestCase):
    """werkstatt-sessions answers it before the start, through the image's script"""

    def test_a_pass_approves_the_knowledge_before_the_session_starts(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        ws, home, sock = root / "workspace", root / "home", root / "tmux"
        for d in (ws, home, sock):
            d.mkdir()
        wissen = root / "WISSEN.md"
        wissen.write_text("# Wissen\n")
        managed = root / "CLAUDE.md"
        managed.write_text("@%s\n" % wissen)
        (ws / "homes" / ".git").mkdir(parents=True)
        (ws / "homes" / "CLAUDE.md").write_text("# rules\n")
        log = root / "claude.log"
        fake = root / "claude"
        # the fake records what ~/.claude.json said when it started
        fake.write_text('#!/bin/sh\ncat "$HOME/.claude.json" > "$CLAUDE_LOG"\nsleep 30\n')
        fake.chmod(0o755)
        env = dict(os.environ, HOME=str(home), TMUX_TMPDIR=str(sock), WERKSTATT_WORKSPACE=str(ws), WERKSTATT_CLAUDE=str(fake),
                   WERKSTATT_TMUX_CONF=str(HERE / "tmux.conf"), CLAUDE_LOG=str(log), WERKSTATT_USER=getpass.getuser(),
                   GIT_CONFIG_GLOBAL=str(root / "gitconfig"), WERKSTATT_SITZUNGEN=str(SCRIPT), WERKSTATT_WISSEN=str(wissen),
                   WERKSTATT_MANAGED_CLAUDE_MD=str(managed))
        env.pop("TMUX", None)
        self.addCleanup(lambda: subprocess.run(["tmux", "kill-server"], env=env, capture_output=True))
        p = subprocess.run(["bash", str(HERE / "sessions.sh")], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        for _ in range(50):
            if log.exists() and log.stat().st_size:
                break
            time.sleep(0.1)
        seen = json.loads(log.read_text())["projects"][str(ws / "homes")]
        self.assertIs(seen.get("hasClaudeMdExternalIncludesApproved"), True, "the session started before the answer")
        self.assertIs(seen.get("hasTrustDialogAccepted"), True)


class Wiring(unittest.TestCase):
    def test_the_image_carries_the_script_where_sessions_calls_it(self):
        cf = (HERE / "Containerfile").read_text()
        self.assertRegex(cf, r"COPY sitzungen\.py /usr/local/bin/werkstatt-sitzungen\b")
        self.assertIn("/usr/local/bin/werkstatt-sitzungen", (HERE / "sessions.sh").read_text())

    def test_the_managed_claude_md_imports_exactly_the_path_approved(self):
        guide = (HERE / "guide" / "AGENTS.md").read_text()
        spec.loader.exec_module(m := importlib.util.module_from_spec(spec))
        self.assertIn(m.WISSEN, set(m.targets(guide)), "the guide no longer imports what the script approves")


if __name__ == "__main__":
    unittest.main()
