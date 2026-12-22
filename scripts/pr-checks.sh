#!/usr/bin/env bash
# The checks main requires, for a pull request a bot opened with GITHUB_TOKEN
# (ADR 0037 §8, owner 2026-12-07: main only when every check is green, for
# every author). GitHub starts no workflow for such a push, so release-please's
# PR and the architektur PR would never get a check and could never merge.
# GITHUB_TOKEN may dispatch workflows, and a dispatched run's check runs land
# on the branch's head commit under the same names as a pull_request run's:
# real runs, no status written by hand. Main's ruleset does not count them for
# the merge while the pull request's own runs are held back
# („action_required“, 2026-12-22): release-merge.yml starts those instead
# (scripts/release-pr.py) and only waits here.
#
#   scripts/pr-checks.sh dispatch <branch>   dispatch the workflows whose checks
#                                            the head of <branch> lacks; prints the sha
#   scripts/pr-checks.sh wait <sha>          wait until no run of those workflows is left
#                                            on <sha>, and every required check of it
#                                            passed (exit 0) or one failed (exit 1)
#
# The required checks are the ruleset "main nur bei grün" on mdopp/laib; a
# check added there is added here, with the workflow that runs it.
set -euo pipefail
: "${GH_REPO:?GH_REPO, owner/name}"

# workflow file : the check runs (job names) it reports
REQUIRED="ci.yml:test,ratchet boot.yml:quadlet werkstatt-boot.yml:home werkstatt-e2e.yml:app"

# "<status> <conclusion>" of the latest check run named $2 on commit $1, or nothing
latest() {
  gh api "repos/$GH_REPO/commits/$1/check-runs?check_name=$2&filter=latest" \
    --jq '.check_runs | max_by(.id) // empty | "\(.status) \(.conclusion)"'
}

# running: the runs of the required workflows still at work on commit $1, "<file> <status>" each. A
# second attempt keeps the first one's green check until its last job (`test`) starts, and main's
# ruleset refuses the merge meanwhile (v2.89.1, 2026-12-22)
running() {
  gh api "repos/$GH_REPO/actions/runs?head_sha=$1&per_page=100" \
    --jq '.workflow_runs[] | select(.status != "completed") | "\(.path | split("/") | last) \(.status)"' |
    while read -r file status; do case " $REQUIRED " in *" $file:"*) echo "$file $status" ;; esac; done
}

case "${1:-}" in
dispatch)
  branch=${2:?branch}
  sha=$(gh api "repos/$GH_REPO/git/ref/heads/$branch" --jq .object.sha)
  for w in $REQUIRED; do
    file=${w%%:*} names=${w#*:} have=1
    for n in ${names//,/ }; do [ -n "$(latest "$sha" "$n")" ] || have=0; done
    if [ "$have" = 1 ]; then echo "pr-checks: $file already reported on $sha" >&2; continue; fi
    extra=()
    case "$file" in werkstatt-*) extra=(-f changed-only=true) ;; esac   # the Werkstatt's runs cost minutes: only when it changed
    gh workflow run "$file" --ref "$branch" "${extra[@]}" >&2   # gh prints the run's URL; stdout is the sha alone
    echo "pr-checks: dispatched $file on $branch ($sha)" >&2
  done
  echo "$sha"
  ;;
wait)
  sha=${2:?sha}
  for _ in $(seq 1 120); do   # 60 minutes: app, the slowest, has 45
    left=$(running "$sha")
    [ -z "$left" ] || { echo "pr-checks: still at work on $sha: ${left//$'\n'/, }" >&2; sleep 30; continue; }
    pending=0
    for w in $REQUIRED; do
      for n in $(tr , ' ' <<<"${w#*:}"); do
        read -r status conclusion <<<"$(latest "$sha" "$n")" || true
        case "${status:-none} ${conclusion:-}" in
        "completed success" | "completed skipped" | "completed neutral") ;;
        completed*) echo "pr-checks: $n on $sha is ${conclusion}: red" >&2; exit 1 ;;
        *) pending=1; echo "pr-checks: $n on $sha: ${status:-not started}" >&2 ;;
        esac
      done
    done
    [ "$pending" = 0 ] && { echo "pr-checks: every required check of $sha passed" >&2; exit 0; }
    sleep 30
  done
  echo "pr-checks: the checks of $sha did not finish in 60 minutes" >&2
  exit 1
  ;;
*)
  echo "usage: scripts/pr-checks.sh dispatch <branch> | wait <sha>" >&2
  exit 2
  ;;
esac
