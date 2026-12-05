"""#44: the Werkstatt's wiring — tokens per container, in each container's
own tmpfs, never on a process's argv. (The autoloop's provider id, retries
and work_ticket went with pi, ADR 0038 §3.)"""
import os, stat, subprocess, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
ROOT = HERE.parent


class TokensPerContainer(unittest.TestCase):
    def test_tokens_live_in_the_containers_own_tmpfs_not_on_the_shared_volume(self):
        entry = (HERE / "entrypoint.sh").read_text()
        self.assertNotIn("/workspace/.laib", entry, "a token on the shared volume is the other container's token")
        self.assertIn("/run/laib/werkstatt-token", entry)
        self.assertIn("/run/laib/git-credentials", entry)
        laibctl = (HERE / "laibctl.py").read_text()
        self.assertIn('"/run/laib"', laibctl)
        for unit in ("werkstatt.container", "werkstatt-claudelane.container"):
            text = (ROOT / "templates" / "werkstatt" / unit).read_text()
            self.assertRegex(text, r"(?m)^Tmpfs=/run/laib", unit + " needs its own tmpfs for the tokens")
        contract = (ROOT / "templates" / "werkstatt" / "laib.yml").read_text()
        self.assertNotIn("--ttl 0", contract, "the claude token keeps the TTL policy.yml declares")

    def test_no_compiled_python_is_tracked(self):
        res = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual([l for l in res.stdout.splitlines() if l.endswith(".pyc")], [])

    def test_laibs_token_is_on_no_processs_argv(self):
        # #217: the container's processes show in the host's ps, argv and all.
        # entrypoint.sh runs with its absolute paths moved into a temp root and
        # su, claude, chown, git and python3 as fakes that record their argv.
        # #380: the dev container and the Claude lane hold the werkstatt hand.
        tok = "lb_argv217secret"
        with tempfile.TemporaryDirectory() as root:
            r, bin_, log = Path(root), Path(root) / "bin", Path(root) / "argv.log"
            bin_.mkdir()
            for name, body in {"su": 'shift 2; exec bash -c "$1"', "claude": "", "chown": "", "git": "", "python3": ""}.items():
                (bin_ / name).write_text(f'#!/bin/bash\nprintf "%s\\n" "{name} $*" >> "$ARGV_LOG"\n{body}\n')
                (bin_ / name).chmod(0o755)
            script = (HERE / "entrypoint.sh").read_text()
            for p in ("/home/dev", "/run/laib", "/etc/profile.d"):
                script = script.replace(p, root + p)
            (r / "etc" / "profile.d").mkdir(parents=True)
            (r / "entrypoint.sh").write_text(script)
            env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}", ARGV_LOG=str(log), LAIB_WERKSTATT_TOKEN=tok,
                       LAIB_MCP_URL="http://host.containers.internal:5900/mcp", WERKSTATT_ROLE="claudelane")
            env.pop("WERKSTATT_GIT_TOKEN", None)
            p = subprocess.run(["bash", str(r / "entrypoint.sh")], env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            argv = log.read_text()
            self.assertNotIn(tok, argv, "a Laib token is on a process's argv, where ps shows it")
            add = [l for l in argv.splitlines() if l.startswith("claude mcp add")]
            self.assertEqual(len(add), 1, argv)
            # every session of dev, wherever it starts: user scope; the header comes from laib --headers per connection
            self.assertRegex(add[0], r" (-s|--scope) user ")
            self.assertIn('"headersHelper":"laib --headers"', add[0])
            for f in (r / "etc" / "profile.d").iterdir():
                self.assertNotIn(tok, f.read_text(), f"{f.name} is world-readable and carries a token")
            f = r / "run" / "laib" / "werkstatt-token"
            self.assertEqual(f.read_text(), tok)
            self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
