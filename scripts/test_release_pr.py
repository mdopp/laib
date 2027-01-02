"""scripts/release-pr.py: the release pull request's held runs are started only for release-please's own diff."""
import importlib.util
import io
import json
import os
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("release_pr", ROOT / "scripts" / "release-pr.py")
rp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rp)
SHA = "d" * 40


def edit(name, minus, plus):
    return (f"diff --git a/{name} b/{name}\nindex 111..222 100644\n--- a/{name}\n+++ b/{name}\n@@ -1,3 +1,3 @@ x\n context\n"
            + "".join(f"-{z}\n" for z in minus) + "".join(f"+{z}\n" for z in plus) + " context\n")


GUT = (edit(".release-please-manifest.json", ['{".":"2.96.0"}'], ['{".":"2.97.0"}'])
       + edit("CHANGELOG.md", [], ["## [2.97.0](x) (2026-12-22)", "", "* a feature"])
       + edit("README.md", ["Laib v2.96.0 <!-- x-release-please-version -->; the"], ["Laib v2.97.0 <!-- x-release-please-version -->; the"])
       + edit("version.txt", ["2.96.0"], ["2.97.0"]))


class GitHub:
    """gh api, as main() asks it"""
    def __init__(self, diff=GUT, conclusions=("action_required", "action_required", "success"), leer=0, **pr):
        self.diff, self.leer, self.started = diff, leer, []
        self.runs = [{"id": n, "name": f"w{n}", "conclusion": c} for n, c in enumerate(conclusions, 1)]
        self.pr = {"state": "open", "base": {"ref": "main"}, "user": {"login": "github-actions[bot]"},
                   "head": {"ref": rp.BRANCH, "sha": SHA, "repo": {"full_name": "o/laib"}}, **pr}

    def __call__(self, *args):
        url = args[-1]
        if url == "repos/o/laib/pulls/7":
            return json.dumps(self.pr)
        if url == f"repos/o/laib/compare/main...{SHA}":
            return self.diff
        if f"head_sha={SHA}&event=pull_request" in url:
            self.leer -= 1
            return json.dumps({"workflow_runs": [] if self.leer >= 0 else self.runs})
        assert args[:3] == ("api", "-X", "POST") and url.endswith("/rerun"), args
        self.started.append(int(url.split("/")[-2]))
        return ""


class ReleasePR(unittest.TestCase):
    def run_main(self, g):
        out = io.StringIO()
        with unittest.mock.patch.object(rp, "gh", g), unittest.mock.patch.dict(os.environ, GH_REPO="o/laib"), \
                unittest.mock.patch.object(rp.time, "sleep"), unittest.mock.patch.object(rp, "PAUSE_S", 0), \
                redirect_stdout(out), redirect_stderr(io.StringIO()):
            cwd = os.getcwd()
            os.chdir(ROOT)
            try:
                rp.main("7")
            finally:
                os.chdir(cwd)
        return out.getvalue().strip()

    def test_the_held_runs_are_started_and_the_head_is_printed(self):
        g = GitHub()
        self.assertEqual(self.run_main(g), SHA)
        self.assertEqual(g.started, [1, 2], "the one that ran is left alone")

    def test_a_red_run_gets_another_try_and_is_still_judged_by_the_checks(self):
        g = GitHub(conclusions=("failure", "success", "cancelled"))
        self.assertEqual(self.run_main(g), SHA)
        self.assertEqual(g.started, [1])

    def test_runs_that_appear_late_are_waited_for_and_none_at_all_is_an_error(self):
        g = GitHub(leer=3)
        self.assertEqual(self.run_main(g), SHA)
        self.assertEqual(g.started, [1, 2])
        with self.assertRaises(SystemExit):
            self.run_main(GitHub(leer=10**6))

    def test_nothing_starts_for_another_diff(self):
        schlecht = {
            "code": GUT + edit("cmd/laib/main.go", ["a 1.2.3"], ["a 1.2.4"]),
            "a workflow": GUT + edit(".github/workflows/ci.yml", ["x 1.0.0"], ["x 1.0.1"]),
            "a README line beside the version": GUT + edit("README.md", ["Laib v1.0.0 safe"], ["Laib v1.0.1 changed"]),
            "a new README line": GUT + edit("README.md", [], ["v1.0.0"]),
            "a README line without a version": GUT + edit("README.md", ["a"], ["a"]),
            "a version more on the line": GUT + edit("README.md", ["Laib 1.0.0"], ["Laib 1.0.01.0.0"]),
            "a changelog that loses a line": GUT + edit("CHANGELOG.md", ["## 2.0.0"], []),
            "a new file": GUT + "diff --git a/x.sh b/x.sh\nnew file mode 100755\nindex 0..1\n--- /dev/null\n+++ b/x.sh\n@@ -0,0 +1 @@\n+x\n",
            "a mode": GUT + "diff --git a/version.txt b/version.txt\nold mode 100644\nnew mode 100755\n",
            "a rename": GUT + "diff --git a/version.txt b/v.txt\nsimilarity index 100%\nrename from version.txt\nrename to v.txt\n",
            "a binary": GUT + "diff --git a/version.txt b/version.txt\nindex 1..2 100644\nBinary files a/version.txt and b/version.txt differ\n",
            "a symlink": GUT + "diff --git a/version.txt b/version.txt\ndeleted file mode 100644\nindex 1..0\n--- a/version.txt\n+++ /dev/null\n@@ -1 +0,0 @@\n-2.96.0\n",
            "nothing": "",
        }
        for name, diff in schlecht.items():
            with self.subTest(name):
                g = GitHub(diff)
                with self.assertRaises(SystemExit):
                    self.run_main(g)
                self.assertEqual(g.started, [])

    def test_claude_codes_pull_request_is_one_line(self):
        head = {"ref": rp.CLAUDE, "sha": SHA, "repo": {"full_name": "o/laib"}}
        gut = edit(rp.CLAUDE_FILE, ["ARG CLAUDE_VERSION=2.1.353"], ["ARG CLAUDE_VERSION=2.1.358"])
        g = GitHub(gut, head=head)
        self.assertEqual(self.run_main(g), SHA)
        self.assertEqual(g.started, [1, 2])
        for name, diff in {
            "another pin": edit(rp.CLAUDE_FILE, ["ARG GO_VERSION=1.27.0"], ["ARG GO_VERSION=1.27.1"]),
            "a second line": edit(rp.CLAUDE_FILE, ["ARG CLAUDE_VERSION=2.1.353", "ARG UV_VERSION=1.0.0"], ["ARG CLAUDE_VERSION=2.1.358", "ARG UV_VERSION=1.0.1"]),
            "a command": edit(rp.CLAUDE_FILE, ["ARG CLAUDE_VERSION=2.1.353"], ["ARG CLAUDE_VERSION=2.1.358 && x"]),
            "a changelog": gut + edit("CHANGELOG.md", [], ["x"]),
            "release-please's files": GUT,
        }.items():
            with self.subTest(name):
                g = GitHub(diff, head=head)
                with self.assertRaises(SystemExit):
                    self.run_main(g)
                self.assertEqual(g.started, [])

    def test_nothing_starts_for_another_pull_request(self):
        head = {"ref": rp.BRANCH, "sha": SHA, "repo": {"full_name": "o/laib"}}
        for anders in ({"head": dict(head, repo={"full_name": "fork/laib"})}, {"head": dict(head, repo=None)}, {"head": dict(head, ref="feat/x")},
                       {"base": {"ref": "train/1"}}, {"state": "closed"}, {"user": {"login": "somebody"}}):
            with self.subTest(anders):
                g = GitHub(**anders)
                with self.assertRaises(SystemExit):
                    self.run_main(g)
                self.assertEqual(g.started, [])

    def test_the_versions_files_are_release_pleases(self):
        got = rp.version_files(json.loads((ROOT / "release-please-config.json").read_text()))
        self.assertEqual(got, {"version.txt", ".release-please-manifest.json", "README.md", "docs/ZIELBILD.md"})

    def test_the_workflow_starts_waits_and_merges_that_head(self):
        w = (ROOT / ".github/workflows/release-merge.yml").read_text()
        steps = ['sha=$(scripts/release-pr.py "$pr")', 'scripts/pr-checks.sh wait "$sha"', '--match-head-commit "$sha"']
        self.assertEqual(sorted(steps, key=w.index), steps)
        self.assertNotIn("--admin", w)


if __name__ == "__main__":
    unittest.main()
