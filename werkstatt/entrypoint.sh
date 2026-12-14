#!/usr/bin/env bash
# Keys from the mounted secret dir, sshd in the foreground. The ServiceBay
# habit of a config UI inside the dev container is gone: configuration is
# the service's values.yml, applied by laib.
set -euo pipefail
# The home is a data path (${DATA_DIR}/werkstatt/home, #241): Claude's
# sessions, the dotfiles and the history survive a restart and an image
# update. laib makes the folder as the container's root; dev gets it here.
# The image's dotfiles go into an empty home once (~/.cache is the cache
# data path's mount point), never over the person's files.
mkdir -p /home/dev
chown dev:dev /home/dev
if [ -d /home/dev/.cache ]; then chown dev:dev /home/dev/.cache; fi
# Claude Code's own tree is dev's: a ~/.claude/projects a root restore left
# behind (2026-10-20) kept every checkout without a folder yet from saving its
# conversation, so `claude --continue` after a restart started it empty
if [ -d /home/dev/.claude ]; then find /home/dev/.claude -xdev ! -user dev -exec chown dev:dev {} + || echo "werkstatt: WARNING: ~/.claude is not all dev's; a checkout may not save its conversation" >&2; fi
if [ -d /opt/werkstatt/home-seed ] && [ -z "$(ls -A /home/dev | grep -vx .cache || true)" ]; then
  su dev -c "cp -a /opt/werkstatt/home-seed/. /home/dev/"
fi
# dev's home is dev's alone (#1402): the Auftragsbrett's workers run as another user here (arbeiter) and read
# nothing of the owner's sessions, logins or dotfiles; a file dev runs is never one they could write
chmod 700 /home/dev
# laib creates the workspace data path as core, which is root in here; dev
# works in it (#262). The folder itself only, never -R over the checkouts.
chown dev:dev /workspace
mkdir -p /home/dev/.ssh
if [ -n "${WERKSTATT_AUTHORIZED_KEY:-}" ]; then
  echo "$WERKSTATT_AUTHORIZED_KEY" > /home/dev/.ssh/authorized_keys
  chmod 600 /home/dev/.ssh/authorized_keys
fi
chown -R dev:dev /home/dev/.ssh
if [ -n "${WERKSTATT_SSH_PASSWORD:-}" ]; then
  echo "dev:${WERKSTATT_SSH_PASSWORD}" | chpasswd
fi
# Tokens live in this container's own tmpfs (/run/laib, Tmpfs= in the unit),
# never on the shared /workspace volume: the dev container and the autoloop
# each keep their own hand and their own GitHub token (#44).
mkdir -p /run/laib && chmod 700 /run/laib && chown dev:dev /run/laib
if [ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}" ]; then
  # Claude Code reads it from the login shell's environment; profile.d is
  # readable by every user here, so it names the 0600 file, never the token (#224)
  printf '%s' "$CLAUDE_CODE_OAUTH_TOKEN" > /run/laib/claude-token && chmod 600 /run/laib/claude-token && chown dev:dev /run/laib/claude-token
  # Only while dev has no claude.ai login of its own (#498): the token outranks
  # the login, and it can only make model requests, no Remote Control
  # (Claude Code's docs, "Generate a long-lived token"). With a login in the
  # kept home the sessions use it; the token is the fallback before /login.
  echo 'if [ -r /run/laib/claude-token ] && [ ! -s "$HOME/.claude/.credentials.json" ]; then export CLAUDE_CODE_OAUTH_TOKEN="$(cat /run/laib/claude-token)"; fi' > /etc/profile.d/claude.sh
fi
# The logins dev made itself live in the kept home (#498): Claude Code's
# (~/.claude/.credentials.json) and gh's (~/.config/gh/hosts.yml), carried
# from claude-dev by the move or made with `claude /login` and `gh auth
# login`. dev's alone, whoever wrote them (a root shell, the move), as
# claude-dev's entrypoint held them.
for f in /home/dev/.claude/.credentials.json /home/dev/.config/gh/hosts.yml; do
  if [ -f "$f" ]; then chown dev:dev "$f" "$(dirname "$f")" && chmod 600 "$f" && chmod 700 "$(dirname "$f")"; fi
done
if [ -n "${LAIB_TOKEN:-}" ]; then
  # the autoloop's pi hand as a 0600 file: `laib` (laibctl) and pi read it from there, never from argv
  printf '%s' "$LAIB_TOKEN" > /run/laib/token && chmod 600 /run/laib/token && chown dev:dev /run/laib/token
fi
# The Auftragsbrett's workers (#1402, owner 2026-12-06: „wer ins Netz schaut, kann höchstens
# vorschlagen“) reach Laib only as the hand arbeiter (read and propose). Its token goes to a tmpfs of
# its own, /run/arbeiter, the worker's: arbeiter's (uid 1001) in this container, where the lane qwen
# runs as arbeiter beside dev, and dev's in the Claude lane's container, which holds no other hand.
# /run/laib (the werkstatt hand, the sessions' claude tokens) is dev's 0700: arbeiter cannot open it.
worker=arbeiter
[ "${WERKSTATT_ROLE:-ssh}" = claudelane ] && worker=dev
mkdir -p /run/arbeiter && chown "$worker:$worker" /run/arbeiter && chmod 700 /run/arbeiter
if [ -n "${LAIB_ARBEITER_TOKEN:-}" ]; then
  printf '%s' "$LAIB_ARBEITER_TOKEN" > /run/arbeiter/laib-token && chmod 600 /run/arbeiter/laib-token && chown "$worker:$worker" /run/arbeiter/laib-token
fi
if [ -n "${LAIB_WERKSTATT_TOKEN:-}" ] && [ "${WERKSTATT_ROLE:-ssh}" = ssh ]; then
  # The werkstatt hand is the owner's sessions' alone (#1402): never in the Claude lane's or the
  # autoloop's container, whatever their unit hands them (an older template did).
  # The dev container holds no claude token (#380): only the werkstatt hand's,
  # which can get one claude token per session. Every Claude session of dev
  # gets Laib as an MCP server whose header comes from `laib --headers`
  # (Claude Code's headersHelper, run on each connection): that session's
  # token from /run/laib/sessions, or a new one when it runs out. Nothing
  # with a token lands on argv (#217) or in ~/.claude.json.
  printf '%s' "$LAIB_WERKSTATT_TOKEN" > /run/laib/werkstatt-token && chmod 600 /run/laib/werkstatt-token && chown dev:dev /run/laib/werkstatt-token
  rm -f /etc/profile.d/laib.sh
fi
# Laib as Claude Code's MCP server: the owner's sessions with the werkstatt hand, the Claude lane's
# runs with the arbeiter hand (#1402); `laib --headers` picks the token this user may read. The home
# is kept: drop the entry a previous start wrote, so a new URL or form takes, and a lane without its
# token keeps none.
case "${WERKSTATT_ROLE:-ssh}" in
  ssh) mcp_token=/run/laib/werkstatt-token ;;
  claudelane) mcp_token=/run/arbeiter/laib-token ;;
  *) mcp_token= ;;
esac
if [ -n "$mcp_token" ]; then
  su dev -c "claude mcp remove -s user laib >/dev/null 2>&1 || true"
  if [ -s "$mcp_token" ]; then
    su dev -c "claude mcp add-json -s user laib '{\"type\":\"http\",\"url\":\"${LAIB_MCP_URL:-http://host.containers.internal:5900/mcp}\",\"headersHelper\":\"laib --headers\"}' >/dev/null 2>&1 || true"
  fi
fi
# werkstatt messen and werkstatt automat (laib#1359, #1358): Homes' /intern/messen and the Bote's
# Automat with this container's own keys, never through Laib; a 0600 file in this tmpfs, never on argv
# or in the sessions' environment. Empty without Homes or the Bote: the command says so. modelltest: the
# page of werkstatt modelltest (laib-apps' app, its own port), where each run goes; empty without it. pruefer: the
# test account's password (laib#1577), which laib-app look --login signs in with; dev's alone, as every key here.
python3 -c 'import json, os, sys; e = os.environ; json.dump({n: {"url": e.get("WERKSTATT_%s_URL" % n.upper(), ""), "token": e.get("WERKSTATT_%s_TOKEN" % n.upper(), "")} for n in ("messen", "automat", "modelltest", "spielhalle", "pruefer")}, sys.stdout)' > /run/laib/dienste.json
chmod 600 /run/laib/dienste.json && chown dev:dev /run/laib/dienste.json
if [ -n "${WERKSTATT_GIT_TOKEN:-}" ]; then
  printf 'https://x-access-token:%s@github.com\n' "$WERKSTATT_GIT_TOKEN" > /run/laib/git-credentials
  chmod 600 /run/laib/git-credentials; chown dev:dev /run/laib/git-credentials
  su dev -c "git config --global credential.helper 'store --file /run/laib/git-credentials'"
elif [ -s /home/dev/.config/gh/hosts.yml ]; then
  # no PAT for this container: git pushes with gh's own login, as claude-dev did (#498)
  su dev -c "gh auth setup-git" || echo "werkstatt: WARNING: gh auth setup-git failed, git push asks for a user" >&2
fi
# the guide's skills where pi and Claude Code look, from this image (#394)
su dev -c "werkstatt-skills" || echo "werkstatt-skills failed: the agents start without the guide's skills"
if [ "${WERKSTATT_ROLE:-ssh}" = "autoloop" ]; then
  # the second container of the pod: pi works tickets, same /workspace
  exec su dev -c "python3 /opt/werkstatt/autoloop.py"
fi
if [ "${WERKSTATT_ROLE:-ssh}" = "claudelane" ]; then
  # ADR 0038: Claude Code works the Auftragsbrett's claude cards, one at a time
  # the board is shared with Hermes' uid 10000 through the group brett (ADR 0038, werkstatt-brett):
  # what this lane writes there (comments, workspaces, the -wal) stays the group's
  werkstatt-brett teilen >/dev/null || echo "werkstatt: the Auftragsbrett's folder is not all the group's" >&2
  exec su dev -c "umask 002; exec python3 /opt/werkstatt/claudelane.py"
fi
# pi in the browser (#384, werkstatt-pi-web), on pi.<domain> behind Authelia.
# Its values go to a 0600 file in this tmpfs, never on argv or into the
# home: the domain, the model, and the pi hand (also for `laib` in pi's
# shell). Kept running: a pi-web-ui that died must not leave pi.<domain> dark.
if [ -n "${WERKSTATT_DOMAIN:-}" ] && [ -n "${LAIB_PI_TOKEN:-}" ]; then
  printf '%s' "$LAIB_PI_TOKEN" > /run/laib/pi-token
  printf 'WERKSTATT_DOMAIN=%q\nMODEL_URL=%q\nMODEL_KEY=%q\nLAIB_TOKEN=%q\n' "$WERKSTATT_DOMAIN" "${MODEL_URL:-}" "${MODEL_KEY:-}" "$LAIB_PI_TOKEN" > /run/laib/pi-web.env
  chmod 600 /run/laib/pi-token /run/laib/pi-web.env && chown dev:dev /run/laib/pi-token /run/laib/pi-web.env
  (while true; do
    su dev -c "env -i HOME=/home/dev USER=dev LOGNAME=dev SHELL=/bin/bash PATH=/usr/local/bin:/usr/bin:/bin bash -lc werkstatt-pi-web" \
      || echo "werkstatt: WARNING: pi-web-ui ended, starting it again in 5s" >&2
    sleep 5
  done) &
fi
# The Auftragsbrett (ADR 0038, werkstatt-brett): the board folder shared with the Bote's Hermes
# (uid 10000) made the group 10000's again (dev and arbeiter are members), then this container's
# Hermes gateway, which owns the board's dispatcher and starts the lane qwen's workers. Since #1402
# the gateway and its workers run as arbeiter (uid 1001), not dev: a worker reads cards, repos and
# the web, and the user it runs as reaches Laib only as the hand arbeiter (read and propose). It
# cannot open /run/laib (the werkstatt hand, the sessions' claude tokens, the GitHub login, the keys
# of werkstatt messen and automat) nor dev's home, and it writes nothing dev runs: not /workspace
# (it clones from there), not dev's dotfiles or caches. Its values go to 0600 files in its own tmpfs
# (/run/arbeiter), never on argv; the environment is emptied as root before the switch (setpriv), so
# no process of arbeiter ever held this container's variables. Kept running like pi-web.
if [ -d /auftragsbrett ]; then
  werkstatt-brett teilen >/dev/null || echo "werkstatt: WARNING: the Auftragsbrett's folder is not shared with the Bote (werkstatt-brett teilen)" >&2
  printf 'MODEL_URL=%s\nMODEL_KEY=%s\nMODEL_LEASE=%s\nBRETT_PRESET=%s\nSUCHE_URL=%s\n' "${MODEL_URL:-}" "${MODEL_KEY:-}" "${MODEL_LEASE:-}" "${BRETT_PRESET:-}" "${WERKSTATT_SUCHE_URL:-}" > /run/arbeiter/brett.env
  # routing and escalation (laib ADR 0040): off unless the owner set BRETT_ROUTING=an; empty is the default
  printf 'BRETT_ROUTING=%s\nBRETT_ROUTING_LEITER=%s\nBRETT_ROUTING_TABELLE=%s\nBRETT_ROUTING_CLAUDE=%s\n' "${BRETT_ROUTING:-}" "${BRETT_ROUTING_LEITER:-}" "${BRETT_ROUTING_TABELLE:-}" "${BRETT_ROUTING_CLAUDE:-}" >> /run/arbeiter/brett.env
  chmod 600 /run/arbeiter/brett.env && chown arbeiter:arbeiter /run/arbeiter/brett.env
  # the same values for dev's own `werkstatt modelltest` (its one-shot mode asks the model itself)
  cp /run/arbeiter/brett.env /run/laib/brett.env && chmod 600 /run/laib/brett.env && chown dev:dev /run/laib/brett.env
  # arbeiter's home: the gateway's Hermes (its profile, the workers' sessions: arbeiter's; the model
  # test gets a card's facts from the run, werkstatt-brett-arbeiter sums them up), rebuilt at every start; git pushes with the Werkstatt's GitHub
  # token when the template hands one, as the Claude lane does, and trusts dev's checkouts to clone
  mkdir -p /home/arbeiter && chown arbeiter:arbeiter /home/arbeiter && chmod 2750 /home/arbeiter
  : > /run/arbeiter/git-credentials
  if [ -n "${WERKSTATT_ARBEITER_GIT_TOKEN:-}" ]; then
    printf 'https://x-access-token:%s@github.com\n' "$WERKSTATT_ARBEITER_GIT_TOKEN" > /run/arbeiter/git-credentials
  fi
  chmod 600 /run/arbeiter/git-credentials && chown arbeiter:arbeiter /run/arbeiter/git-credentials
  {
    printf '[credential]\n\thelper = store --file /run/arbeiter/git-credentials\n[safe]\n\tdirectory = *\n'
    printf '[user]\n\tname = %s\n\temail = %s\n' "$(git config -f /home/dev/.gitconfig user.name 2>/dev/null || echo Werkstatt)" \
      "$(git config -f /home/dev/.gitconfig user.email 2>/dev/null || echo werkstatt@localhost)"
  } > /home/arbeiter/.gitconfig
  chown arbeiter:arbeiter /home/arbeiter/.gitconfig
  # gh with the same token (laib#1489): a worker opens its pull request and files an issue as the Claude lane
  # does (gh reads GH_TOKEN there; Hermes' worker environment drops what looks like a secret, so here gh's own
  # file, 0600 in a 0700 folder of arbeiter's). Without the token: no file, and gh says it is not logged in.
  rm -rf /home/arbeiter/.config/gh
  if [ -n "${WERKSTATT_ARBEITER_GIT_TOKEN:-}" ]; then
    mkdir -p /home/arbeiter/.config/gh && chmod 700 /home/arbeiter/.config/gh
    printf 'github.com:\n    oauth_token: %s\n    git_protocol: https\n' "$WERKSTATT_ARBEITER_GIT_TOKEN" > /home/arbeiter/.config/gh/hosts.yml
    chmod 600 /home/arbeiter/.config/gh/hosts.yml
    chown -R arbeiter:arbeiter /home/arbeiter/.config
  fi
  (while true; do
    env -i HOME=/home/arbeiter USER=arbeiter LOGNAME=arbeiter SHELL=/bin/bash PATH=/usr/local/bin:/usr/bin:/bin \
      setpriv --reuid=arbeiter --regid=arbeiter --init-groups --no-new-privs -- bash -lc 'umask 002; exec werkstatt-brett gateway' \
      || echo "werkstatt: WARNING: the Auftragsbrett's gateway ended, starting it again in 10s" >&2
    sleep 10
  done) &
fi
# dev's proxy for the workers (field reports 2026-12-07: a worker asked the owner for device names it
# could have looked up, then handed him a YAML file to install himself; laib#1489: neither worker lane
# could ask a phone): the workers (arbeiter, and the Claude lane in its own container) cannot read dev's
# keys in /run/laib and must not hold them. dev serves the tools of `werkstatt automat`, the Claude
# sessions' view and guarded restart (`werkstatt sitzungen`, laib#1565) and a measurement's filing and reading, their arguments checked (werkstatt dienste-proxy), on a socket in a
# folder of dev's with the group arbeiter (2750: the socket, 0660, is the group's). The folder is a data
# path both containers mount (/run/werkstatt-proxy), so the Claude lane's commands reach it too (its
# processes are dev's uid). Each effect keeps its own gate: a change to an automation waits for the code
# the Automat sends the owner on Signal, a measurement for the person's yes on her phone; reading
# answers at once. Without a key the proxy answers with the sentence why.
if [ "${WERKSTATT_ROLE:-ssh}" = ssh ] && [ -d /auftragsbrett ]; then
  mkdir -p /run/werkstatt-proxy && chown dev:arbeiter /run/werkstatt-proxy && chmod 2750 /run/werkstatt-proxy
  (while true; do
    su dev -c "env -i HOME=/home/dev USER=dev LOGNAME=dev PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 werkstatt dienste-proxy" \
      || echo "werkstatt: WARNING: the workers' proxy to Homes and the Automat ended, starting it again in 10s" >&2
    sleep 10
  done) &
fi
# A card that waits for the owner's tap in the Inbox goes back to work once he decided (owner's audit 2026-12-14,
# werkstatt-wecken): dev's pass every minute reads the blocked cards of both lanes, the Inbox cards each filed
# (its folder's .vorschlaege.jsonl) and laib inbox; a card whose Inbox card was decided gets one sentence and is
# unblocked, and its worker measures again. As dev, with a laib session of its own; it runs nothing of a worker's.
if [ "${WERKSTATT_ROLE:-ssh}" = ssh ] && [ -d /auftragsbrett ]; then
  (while sleep 60; do
    su dev -c "env -i HOME=/home/dev USER=dev LOGNAME=dev SHELL=/bin/bash PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 LAIB_SESSION=wecken bash -lc 'umask 002; werkstatt-wecken'" >/dev/null \
      || echo "werkstatt: WARNING: werkstatt-wecken did not finish, the next minute tries again" >&2
  done) &
fi
# The Werkstatt's knowledge (laib#1347, werkstatt-wissen): dev's folder and dev's alone to write
# (#1402: the workers, arbeiter and the Claude lane, read it and propose on the card „Wissen“; a hook
# they wrote into the repository would run when dev commits). dev's pass, now and every few minutes:
# the card, the workers' proposals numbered, the owner's „ja“ applied, and Claude's memory entries
# once as proposals, since Claude keeps no memory of its own here any more.
wissen() {
  [ -d /werkstatt-wissen ] && [ -d /auftragsbrett ] || return 0
  su dev -c "env -i HOME=/home/dev USER=dev LOGNAME=dev SHELL=/bin/bash PATH=/usr/local/bin:/usr/bin:/bin bash -lc 'umask 022; werkstatt-wissen entscheiden && werkstatt-wissen aus-claude'" >/dev/null \
    || echo "werkstatt: WARNING: the card Wissen is not up to date (werkstatt-wissen entscheiden), the next pass tries again" >&2
}
if [ -d /werkstatt-wissen ]; then
  chown dev:dev /werkstatt-wissen && chmod 755 /werkstatt-wissen
fi
wissen
# The model test's sandbox (werkstatt-sandkasten, #1402's open point): what a worker wrote (its Python,
# its SQL, its game page in Chromium) is scored there, as arbeiter, never as dev, who holds /run/laib.
# Started as arbeiter like the gateway, its environment emptied and no supplementary group (not the
# board's): each job then gets a cell of its own (no network, no /home, /workspace or /run, a time
# limit). dev reaches it on a socket in arbeiter's 0750 folder (dev is in the group arbeiter); without
# it the test says „nicht gemessen“ and runs nothing as dev.
if [ "${WERKSTATT_ROLE:-ssh}" = ssh ] && [ -f /opt/werkstatt/modelltest/sandkasten.py ]; then
  mkdir -p /run/sandkasten && chown arbeiter:arbeiter /run/sandkasten && chmod 750 /run/sandkasten
  (while true; do
    env -i HOME=/tmp USER=arbeiter LOGNAME=arbeiter PATH=/usr/sbin:/usr/bin:/sbin:/bin LANG=C.UTF-8 \
      setpriv --reuid=arbeiter --regid=arbeiter --clear-groups --no-new-privs -- python3 -I /opt/werkstatt/modelltest/sandkasten.py dienen \
      || echo "werkstatt: WARNING: the model test's sandbox ended, starting it again in 10s" >&2
    sleep 10
  done) &
fi
# „Jetzt starten“ on the page Modelltest (owner 2026-12-11: „Ich kann im Interface leider nicht sagen, dass ein Modell
# alle Tests JETZT durchführen soll.“): the page cannot start anything, the Werkstatt pulls. werkstatt modelltest
# sofort asks the page every minute and runs the items marked sofort at once, in their order, as soon as no other
# test holds the lock (run, plan and it share one) and nobody holds the GPU. As dev in a login shell, as the night's
# plan runs; its output beside plan.log. Kept running like the sandbox. Its „Entfernen“ files one Laib card per model
# the owner took off the page (laib propose as this session, LAIB_SESSION=modelltest): the card is the gate.
if [ "${WERKSTATT_ROLE:-ssh}" = ssh ] && [ -f /opt/werkstatt/modelltest/modelltest.py ]; then
  (while true; do
    su dev -c "env -i HOME=/home/dev USER=dev LOGNAME=dev SHELL=/bin/bash PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 TZ=${WERKSTATT_TZ:-UTC} LAIB_SESSION=modelltest bash -lc 'mkdir -p /workspace/modelltest && exec werkstatt modelltest sofort >> /workspace/modelltest/sofort.log 2>&1'" \
      || echo "werkstatt: WARNING: the model test's „Jetzt starten“ ended, starting it again in 30s" >&2
    sleep 30
  done) &
fi
# Claude Code's Remote Control sessions, one per checkout with a CLAUDE.md
# (#383, werkstatt-sessions): a pass now, then every WERKSTATT_SESSIONS_EVERY
# seconds (0: only now), so a new checkout gets its session without a
# restart. As dev in a clean login shell: profile.d gives it the Claude and
# Laib tokens from /run/laib, and none of the container's other variables
# (the SSH password, the git token) reach a session.
# The permission mode (#898, PERMISSION_MODE default|bypass) is the one
# variable passed on, and laib status werkstatt shows it.
case "${WERKSTATT_PERMISSION_MODE:-default}" in bypass) mode=bypass ;; *) mode=default ;; esac
# The Claude login's end and a new one from the phone (laib#1560, #1561, werkstatt/anmeldung.py): whom
# to tell, through which bote-notify, where Homes is and the box's clock, in dev's 0600 file in
# /run/laib, never in a session's environment; stand reads it on every pass, so before the first one
python3 -c 'import json, os; print(json.dumps({"notify_url": os.environ.get("WERKSTATT_NOTIFY_URL", ""), "notify_token": os.environ.get("WERKSTATT_NOTIFY_TOKEN", ""),
  "an": os.environ.get("WERKSTATT_NOTIFY_PERSON", ""), "homes": os.environ.get("WERKSTATT_HOMES_URL", ""), "tz": os.environ.get("WERKSTATT_TZ", "")}))' \
  > /run/laib/anmeldung.json && chmod 600 /run/laib/anmeldung.json && chown dev:dev /run/laib/anmeldung.json
# laib status werkstatt (#1420): after each pass werkstatt-sitzungen stand measures every expected
# session (window, claude process, Remote Control connected, a dialog waiting) and writes the
# status file, red for a session unreachable past its grace; the mode is in its line too. dev's
# folder: the measuring runs as dev, whose tmux runs the windows.
[ -d /var/lib/werkstatt-status ] && chown dev:dev /var/lib/werkstatt-status
sessions() {
  su dev -c "env -i HOME=/home/dev USER=dev LOGNAME=dev SHELL=/bin/bash TERM=xterm-256color PATH=/usr/local/bin:/usr/bin:/bin WERKSTATT_PERMISSION_MODE=$mode bash -lc werkstatt-sessions" \
    || echo "werkstatt: WARNING: the Claude sessions did not start (werkstatt-sessions)" >&2
  su dev -c "env -i HOME=/home/dev USER=dev LOGNAME=dev SHELL=/bin/bash PATH=/usr/local/bin:/usr/bin:/bin WERKSTATT_PERMISSION_MODE=$mode bash -lc 'werkstatt-sitzungen stand'" >/dev/null \
    || echo "werkstatt: WARNING: the sessions were not measured (werkstatt-sitzungen stand); laib status werkstatt shows the last measurement" >&2
}
# #867: once the box runs a newer release, the issues it closed that name a
# box probe are checked and commented (werkstatt-boxcheck), about hourly on
# the sessions' timer, as dev with gh's login or the git token and the laib
# MCP's read verbs
boxcheck() {
  su dev -c "env -i HOME=/home/dev USER=dev LOGNAME=dev SHELL=/bin/bash PATH=/usr/local/bin:/usr/bin:/bin LAIB_SESSION=boxcheck bash -lc werkstatt-boxcheck" \
    || echo "werkstatt: WARNING: werkstatt-boxcheck did not finish, the next hour tries again" >&2
  # #1169: the docs' box probes, one pass a week (the script keeps the date)
  su dev -c "env -i HOME=/home/dev USER=dev LOGNAME=dev SHELL=/bin/bash PATH=/usr/local/bin:/usr/bin:/bin LAIB_SESSION=boxcheck bash -lc werkstatt-docprobe" \
    || echo "werkstatt: WARNING: werkstatt-docprobe did not finish, the next hour tries again" >&2
  if [ -d /auftragsbrett ]; then
    # laib#1357: a Laib review card for each new release and kernel PR, for the Claude lane
    su dev -c "env -i HOME=/home/dev USER=dev LOGNAME=dev SHELL=/bin/bash PATH=/usr/local/bin:/usr/bin:/bin bash -lc 'umask 002; werkstatt-laib-pruefung'" \
      || echo "werkstatt: WARNING: werkstatt-laib-pruefung did not finish, the next hour tries again" >&2
  fi
}
# ADR 0039 §5: the Werkstatt's routines — a SKILL.md whose metadata.trigger
# (cron, the box's clock: WERKSTATT_TZ) has come lays one card on the
# Auftragsbrett (werkstatt-routinen, the leaf trigger's parser, no model),
# on every pass of the loop below: a slot fires within five minutes of its time
routinen() {
  [ -d /auftragsbrett ] || return 0
  su dev -c "env -i HOME=/home/dev USER=dev LOGNAME=dev SHELL=/bin/bash PATH=/usr/local/bin:/usr/bin:/bin TZ=${WERKSTATT_TZ:-UTC} LAIB_SESSION=routinen bash -lc 'umask 002; werkstatt-routinen'" >/dev/null \
    || echo "werkstatt: WARNING: werkstatt-routinen did not finish, the next pass tries the same slot again" >&2
}
# What each lane can do of what guide/faehigkeiten.md promises it (werkstatt-faehig, laib#1489): the matrix's
# read-only probes, as dev and as arbeiter (the user the lane qwen's workers are, its environment emptied as the
# gateway's), hourly; the Claude lane measures itself in its own container. The runs go beside the status file,
# where werkstatt-sitzungen stand turns a promised capability that stopped working yellow, after two hours red.
# A run that measured nothing is not written: the status then says „nicht gemessen“.
faehig() {
  [ -d /var/lib/werkstatt-status ] || return 0
  # (pruefen exits 1 when a capability fails: the run is written all the same, so its exit is not the pipe's)
  { su dev -c "env -i HOME=/home/dev USER=dev LOGNAME=dev SHELL=/bin/bash PATH=/usr/local/bin:/usr/bin:/bin WERKSTATT_SPUR=dev LAIB_SESSION=faehig bash -lc 'cd /tmp && werkstatt-faehig pruefen --json'" 2>/dev/null || true; } \
    | werkstatt-faehig ablegen --spur dev || echo "werkstatt: WARNING: the owner's sessions' capabilities were not measured" >&2
  if [ -d /auftragsbrett ]; then
    { env -i HOME=/home/arbeiter USER=arbeiter LOGNAME=arbeiter SHELL=/bin/bash PATH=/usr/local/bin:/usr/bin:/bin WERKSTATT_SPUR=qwen \
      setpriv --reuid=arbeiter --regid=arbeiter --init-groups --no-new-privs -- bash -lc 'cd /tmp && werkstatt-faehig pruefen --json' 2>/dev/null || true; } \
      | werkstatt-faehig ablegen --spur qwen || echo "werkstatt: WARNING: the workers' capabilities were not measured" >&2
  fi
}
sessions
every="${WERKSTATT_SESSIONS_EVERY:-300}"
if [ "$every" -gt 0 ] 2>/dev/null; then
  (waited=0; gemessen=; while sleep "$every"; do
    sessions
    wissen
    routinen
    if [ -z "$gemessen" ]; then gemessen=1; faehig; fi
    waited=$((waited + every))
    if [ "$waited" -ge 3600 ]; then waited=0; boxcheck; faehig; fi
  done) &
fi
# The Bote's door to the sessions (#1421, werkstatt-sitzungen dienen): the owner sees and restarts one
# from Signal, the Bote's plugin laib-werkstatt-sitzung asks with WERKSTATT_SITZUNGEN_TOKEN; never through Laib.
# As dev (whose tmux runs the windows), in a login shell as the sessions, its token a 0600 file in
# dev's /run/laib, never in its environment. No token: no door.
# Homes' way to a new Claude login (laib#1561) is the same door with its own bearer, WERKSTATT_ANMELDUNG_TOKEN.
if [ -n "${WERKSTATT_ANMELDUNG_TOKEN:-}" ]; then
  printf '%s' "$WERKSTATT_ANMELDUNG_TOKEN" > /run/laib/anmeldung-token && chmod 600 /run/laib/anmeldung-token && chown dev:dev /run/laib/anmeldung-token
fi
if [ -n "${WERKSTATT_SITZUNGEN_TOKEN:-}" ] || [ -n "${WERKSTATT_ANMELDUNG_TOKEN:-}" ]; then
  if [ -n "${WERKSTATT_SITZUNGEN_TOKEN:-}" ]; then
    printf '%s' "$WERKSTATT_SITZUNGEN_TOKEN" > /run/laib/sitzungen-token && chmod 600 /run/laib/sitzungen-token && chown dev:dev /run/laib/sitzungen-token
  fi
  (while true; do
    su dev -c "env -i HOME=/home/dev USER=dev LOGNAME=dev SHELL=/bin/bash TERM=xterm-256color PATH=/usr/local/bin:/usr/bin:/bin WERKSTATT_PERMISSION_MODE=$mode bash -lc 'werkstatt-sitzungen dienen'" \
      || echo "werkstatt: WARNING: the sessions' door for the Bote ended, starting it again in 10s" >&2
    sleep 10
  done) &
fi
# sshd's host keys live in their own data path (${DATA_DIR}/werkstatt/ssh-host-keys),
# root's and 0600: made on the first start, then kept — the app trusts this key
mkdir -p /etc/ssh/keys && chmod 700 /etc/ssh/keys
hostkeys=()
for t in ed25519 ecdsa rsa; do
  k=/etc/ssh/keys/ssh_host_${t}_key
  if [ ! -s "$k" ]; then rm -f "$k" "$k.pub"; ssh-keygen -q -t "$t" -N '' -C "werkstatt" -f "$k"; fi
  hostkeys+=(-h "$k")
done
exec /usr/sbin/sshd -D -e -p 22 "${hostkeys[@]}"
