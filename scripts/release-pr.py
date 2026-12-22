#!/usr/bin/env python3
"""Start the checks of release-please's pull request that GitHub holds back, and print the head they run on.

GitHub creates the runs of a pull request a bot opened and leaves them at „action_required“. Main's ruleset
counts these runs, not runs dispatched on the branch: with every dispatched check green the merge was refused
(run 51172728056, 2026-12-22), and somebody had to re-run them by hand for every release since 2.89.1. The
workflow's own GITHUB_TOKEN may re-run them (actions: write), so .github/workflows/release-merge.yml does.
No check is written, skipped or bypassed: the ruleset judges the same runs as for any other pull request.

  scripts/release-pr.py <pull request>      GH_REPO and GH_TOKEN in the environment, from main's checkout

It re-runs nothing (exit 1, the reason on stderr) unless all of this holds:
  - the pull request is open, from this repository's branch release-please--branches--main onto main, opened by
    the Actions bot (or, with PR_BOT_TOKEN, by the repository's owner)
  - its diff holds only release-please's own files: new lines in CHANGELOG.md, and in the others (version.txt, the
    manifest, the extra-files of release-please-config.json) lines where nothing but the version differs
The runs re-run and the sha printed are those of the very commit whose diff was read; the caller merges that one.
"""
import json
import os
import re
import subprocess
import sys
import time

BRANCH = "release-please--branches--main"
VERSION = re.compile(r"\d+\.\d+\.\d+")
VERSUCHE, PAUSE_S = 20, 15   # GitHub creates the runs seconds after the pull request: 5 minutes at most


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, stdout=subprocess.PIPE, text=True).stdout


def version_files(config: dict) -> set[str]:
    extra = [e if isinstance(e, str) else e["path"] for e in config["packages"]["."].get("extra-files", [])]
    return {"version.txt", ".release-please-manifest.json", *extra}


def foreign(diff: str, versions: set[str]) -> str:
    """what of a git diff is not release-please's, "" when nothing; what it cannot read is foreign"""
    files = re.split(r"(?m)^diff --git ", diff)
    if files[0].strip() or len(files) < 2:
        return "no diff"
    for part in files[1:]:
        head, _, body = part.partition("\n@@ ")
        lines = head.splitlines()
        name = re.fullmatch(r"a/(\S+) b/\1", lines[0])
        if not name:
            return f"renamed or unreadable: {lines[0]}"
        name = name[1]
        if name != "CHANGELOG.md" and name not in versions:
            return f"another file: {name}"
        # an edit of a plain file has these three lines and no more: no mode, new, deleted, rename, Binary
        if not body or [z.split(" ")[0] for z in lines[1:]] != ["index", "---", "+++"]:
            return f"not an edit of its lines: {name}"
        changed = [z for z in body.splitlines()[1:] if z[:1] in "+-"]
        minus, plus = ([z[1:] for z in changed if z[0] == c] for c in "-+")
        if name == "CHANGELOG.md":
            if minus:
                return "CHANGELOG.md loses lines"
        elif not all(map(VERSION.search, minus)) or [VERSION.sub("X", z) for z in minus] != [VERSION.sub("X", z) for z in plus]:
            return f"more than the version in {name}"
    return ""


def held(repo: str, sha: str, sleep=time.sleep) -> list[dict]:
    """the commit's pull_request runs GitHub holds back, once it has created them"""
    for _ in range(VERSUCHE):
        runs = json.loads(gh("api", f"repos/{repo}/actions/runs?head_sha={sha}&event=pull_request&per_page=100"))["workflow_runs"]
        if runs:
            return [r for r in runs if r["conclusion"] == "action_required"]
        sleep(PAUSE_S)
    raise SystemExit(f"release-pr: GitHub created no run for {sha}")


def main(number: str) -> int:
    repo = os.environ["GH_REPO"]
    pr = json.loads(gh("api", f"repos/{repo}/pulls/{number}"))
    sha, owner = pr["head"]["sha"], repo.split("/")[0]
    if (pr["state"], pr["base"]["ref"], pr["head"]["ref"], (pr["head"]["repo"] or {}).get("full_name")) != ("open", "main", BRANCH, repo) \
            or pr["user"]["login"] not in ("github-actions[bot]", owner):
        raise SystemExit(f"release-pr: #{number} is not release-please's open pull request")
    with open("release-please-config.json") as f:
        versions = version_files(json.load(f))
    diff = gh("api", "-H", "Accept: application/vnd.github.diff", f"repos/{repo}/compare/main...{sha}")
    if grund := foreign(diff, versions):
        raise SystemExit(f"release-pr: #{number} ({sha}) is not only versions and changelog, nothing started: {grund}")
    for r in held(repo, sha):
        gh("api", "-X", "POST", f"repos/{repo}/actions/runs/{r['id']}/rerun")
        print(f"release-pr: started {r['name']} ({r['id']}) on {sha}", file=sys.stderr)
    print(sha)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
