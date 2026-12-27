#!/usr/bin/env bash
# The Werkstatt follows Claude Code (laib#1568, owner 2026-12-14 „Weg C“), run
# daily by .github/workflows/claude-code.yml. When npm's newest
# @anthropic-ai/claude-code of at least three days is newer than the version werkstatt/Containerfile
# pins (ARG CLAUDE_VERSION), it opens one pull request from the fixed branch
# bot/claude-code (main plus that one line), lets the checks main requires run
# on it (scripts/pr-checks.sh, ADR 0037 §8), squash-merges exactly that head
# once every one is green and starts werkstatt-image.yml on main: a merge made
# with GITHUB_TOKEN starts no push workflow. A red check leaves the PR open.
# The nightly Laib update brings the new image to the box, where laib measures
# Remote Control before and after (templates/werkstatt measure:) and takes an
# image back that loses it.
#
#   scripts/claude-code-pr.sh            the run
#   scripts/claude-code-pr.sh neuer <pinned> <latest>   exit 0 when latest is a newer x.y.z
#   scripts/claude-code-pr.sh reif <time>   npm's times on stdin: the newest version from before <time>
#
# Needs git, gh, npm and GH_TOKEN with contents, pull-requests and actions: write.
set -euo pipefail
cd "$(dirname "$0")/.."
FILE=werkstatt/Containerfile
branch=bot/claude-code

neuer() { # neuer <pinned> <latest>: latest is an x.y.z and newer than pinned
  [[ "$2" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || return 1
  [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -1)" = "$2" ]
}
if [ "${1:-}" = neuer ]; then neuer "$2" "$3"; exit; fi
if [ "${1:-}" = reif ]; then
  jq -r --arg before "$2" 'def v: split(".") | map(tonumber); .["dist-tags.latest"] as $l | .time | to_entries
    | map(select((.key | test("^[0-9]+\\.[0-9]+\\.[0-9]+$")) and .value < $before) | .key | select(v <= ($l | v))) | max_by(v) // empty'
  exit
fi

pinned=$(sed -n 's/^ARG CLAUDE_VERSION=//p' "$FILE")
# the newest x.y.z that has stood on npm for three days, up to the one npm
# calls latest: a taken-over release is found and pulled in that time (#1591)
latest=$(npm view @anthropic-ai/claude-code time dist-tags.latest --json 2>/dev/null | "$0" reif "$(date -u -d '3 days ago' +%FT%TZ)" || true)
[ -n "$pinned" ] || { echo "claude-code-pr: no ARG CLAUDE_VERSION in $FILE" >&2; exit 1; }
[ -n "${GH_REPO:-}" ] || export GH_REPO="${GITHUB_REPOSITORY:?}"
open=$(gh pr list --head "$branch" --state open --json number --jq '.[0].number // empty')
if ! neuer "$pinned" "$latest"; then
  echo "claude-code-pr: the Werkstatt pins $pinned, npm says ${latest:-nothing}: nothing to do"
  [ -z "$open" ] || gh pr close "$open" --delete-branch --comment "main pins Claude Code $pinned, npm's latest is ${latest:-unknown}: nothing to bump."
  exit 0
fi
title="chore(werkstatt): Claude Code $latest"
if [ -n "$open" ] && git fetch -q origin "$branch" && grep -qx "ARG CLAUDE_VERSION=$latest" <<<"$(git show "origin/$branch:$FILE")"; then
  echo "claude-code-pr: #$open already brings $latest"
else
  git config user.name "github-actions[bot]"
  git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
  git switch -C "$branch"
  sed -i "s/^ARG CLAUDE_VERSION=.*/ARG CLAUDE_VERSION=$latest/" "$FILE"
  git commit -qam "$title" -m "npm's latest @anthropic-ai/claude-code; the Werkstatt pinned $pinned (scripts/claude-code-pr.sh, laib#1568)."
  git push -q --force origin "$branch"
  if [ -n "$open" ]; then
    gh pr edit "$open" --title "$title"
  else
    gh pr create --base main --head "$branch" --title "$title" --body "The daily run of \`scripts/claude-code-pr.sh\` (\`.github/workflows/claude-code.yml\`, laib#1568) found Claude Code $latest on npm; the Werkstatt image pins $pinned. This branch is main plus that one line. It merges itself once every check main requires is green and starts the Werkstatt's image build; the nightly Laib update brings the image, and laib takes it back when a Claude session no longer reaches Remote Control."
    open=$(gh pr list --head "$branch" --state open --json number --jq '.[0].number // empty')
  fi
fi
# GitHub holds the pull request's own runs back, and main's ruleset counts only these (2026-12-22): they
# are started once the diff is read and is nothing but the pinned version (ADR 0037 §8)
git switch -q --detach origin/main   # main's scripts, not the branch's
sha=$(scripts/release-pr.py "$open")
scripts/pr-checks.sh wait "$sha" || { echo "claude-code-pr: a required check of #$open ($sha) is not green: not merged" >&2; exit 1; }
gh pr merge "$open" --squash --match-head-commit "$sha" --delete-branch
gh workflow run werkstatt-image.yml --ref main
echo "claude-code-pr: merged #$open (Claude Code $latest) and started werkstatt-image"
