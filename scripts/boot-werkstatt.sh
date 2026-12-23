#!/usr/bin/env bash
# Real-start test of the Werkstatt's home (#241), the boot job's way: no
# shims, a user systemd with Podman's Quadlet generator. The image is built
# from this commit and served from a registry on the runner (apply pulls it,
# as a box pulls ghcr), the template goes in with `laib add`. A session file
# in ~/.claude, an edited dotfile and sshd's host key — checked over SSH with
# the first known_hosts line — must survive a restart by apply, a
# `systemctl --user restart` and an image update; no token is in the home.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${LAIB_BIN:-$ROOT/laib}"
WORK="$(mktemp -d)"
export LAIB_HOME="$WORK/home"
export LAIB_QUADLET="${LAIB_QUADLET:-$HOME/.config/containers/systemd}"
export LAIB_SYSTEMD="${LAIB_SYSTEMD:-$HOME/.config/systemd/user}"
REG=127.0.0.1:5055
IMG="$REG/laib-werkstatt"
DATA="$WORK/data"
REGCONF="$HOME/.config/containers/registries.conf.d/laib-boot-werkstatt.conf"
cleanup() {
  systemctl --user stop werkstatt.service werkstatt-claudelane.service 2>/dev/null || true
  podman rm -f laib-boot-registry >/dev/null 2>&1 || true
  for s in $(podman secret ls --format '{{.Name}}' 2>/dev/null | grep '^laib\.werkstatt\.' || true); do podman secret rm "$s" >/dev/null || true; done
  rm -rf "$LAIB_QUADLET/werkstatt" "$REGCONF"
  podman unshare rm -rf "$WORK" 2>/dev/null || rm -rf "$WORK"
  systemctl --user daemon-reload 2>/dev/null || true
}
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; journalctl --user -u werkstatt.service --no-pager | tail -30 >&2; exit 1; }

systemctl --user --version >/dev/null
podman --version
mkdir -p "$LAIB_QUADLET" "$(dirname "$REGCONF")"
printf '[[registry]]\nlocation = "%s"\ninsecure = true\n' "$REG" > "$REGCONF"
podman run -d --name laib-boot-registry -p "$REG:5000" docker.io/library/registry:2 >/dev/null
(cd "$ROOT" && CGO_ENABLED=0 go build -o werkstatt/werkstatt-routinen ./werkstatt/routinen)   # the routines' runner the image copies (ADR 0039 §5)
podman build -q -t "$IMG:1" "$ROOT/werkstatt" >/dev/null
mkdir -p "$WORK/v2"
# a rebuilt image is a new filesystem: here also new host keys in /etc/ssh, as a fresh build of the old image had
printf 'FROM %s:1\nRUN echo v2 > /etc/werkstatt-image && rm -f /etc/ssh/ssh_host_* && ssh-keygen -A\n' "$IMG" > "$WORK/v2/Containerfile"
podman build -q -t "$IMG:2" "$WORK/v2" >/dev/null
for t in 1 2; do podman push -q "$IMG:$t"; done
podman rmi "$IMG:2" >/dev/null   # the update is pulled, as on a box

LAIB_ACTOR=human:boot "$BIN" init --domain boot.test --data-dir "$DATA" >/dev/null
cat > "$LAIB_HOME/state/box.yml" <<YML
domain: boot.test
dataDir: $DATA
gpu: {present: false}
laib: {listen: 0.0.0.0}
YML
# the external secrets, each a canary the home must never contain
for s in CLAUDE_CODE_OAUTH_TOKEN WERKSTATT_GIT_TOKEN; do
  printf 'canary241-%s' "$s" | LAIB_ACTOR=human:boot "$BIN" secret set "$s" >/dev/null
done
LAIB_ACTOR=human:boot "$BIN" add werkstatt IMAGE="$IMG:1" "boot test #241" || fail "laib add exit $?"

ssh-keygen -q -t ed25519 -N '' -f "$WORK/id"
sed -i "s|^AUTHORIZED_KEY:.*|AUTHORIZED_KEY: \"$(cat "$WORK/id.pub")\"|" "$LAIB_HOME/state/services/werkstatt/values.yml"
SSHO=(-p 2222 -i "$WORK/id" -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$WORK/known_hosts" -o ConnectTimeout=5)
waitSSH() {
  for _ in $(seq 60); do grep -q ssh-ed25519 <<<"$(ssh-keyscan -p 2222 -t ed25519 127.0.0.1 2>/dev/null)" && return 0; sleep 2; done
  fail "sshd did not answer on 2222"
}
waitSSH
ssh-keyscan -p 2222 -t ed25519 127.0.0.1 2>/dev/null > "$WORK/known_hosts"
podman exec -u dev systemd-werkstatt bash -c 'test -f ~/.bashrc' || fail "the image's dotfiles were not seeded into the empty home"
podman exec -u dev systemd-werkstatt bash -c 'mkdir -p ~/.claude/projects/-workspace && echo "{\"session\":241}" > ~/.claude/projects/-workspace/s.jsonl && echo "# mine 241" >> ~/.bashrc && mkdir -p ~/.cache && echo x > ~/.cache/scratch'

# #383: one Claude Remote Control session per checkout with a CLAUDE.md, a
# switched-off one stays off, a content repo gets none — after every restart
podman exec -u dev systemd-werkstatt bash -c 'for r in laib flut content; do mkdir -p /workspace/$r/.git; done; echo "# rules" > /workspace/laib/CLAUDE.md; echo "# rules" > /workspace/flut/CLAUDE.md'
podman exec -u dev systemd-werkstatt bash -lc 'werkstatt-sessions off flut && werkstatt-sessions' || fail "werkstatt-sessions exit $?"
sessions() {   # $1: when
  local w
  w="$(podman exec -u dev systemd-werkstatt tmux list-windows -t claude -F '#{window_name}' 2>&1 | sort | paste -sd' ')"
  [ "$w" = laib ] || fail "$1: tmux session claude has windows '$w', want 'laib' ($(podman exec -u dev systemd-werkstatt tmux list-windows -a -F '#{window_name} dead=#{pane_dead} #{pane_current_command}' 2>&1))"
  [[ "$(podman exec -u dev systemd-werkstatt tmux list-panes -t claude:laib -F '#{pane_start_command}')" == *"--remote-control laib"* ]] || fail "$1: the laib window does not run claude --remote-control laib"
  echo "sessions ok after $1: $w"
}
sessions "the first pass"
# #1334: the headless browser starts as dev, in the image as it runs: a clean
# page is 0 with its screenshot, a page with a console error 8, a diagram SVG
podman image inspect "$IMG:1" --format 'werkstatt image size: {{.Size}} bytes' || true
podman exec -u dev systemd-werkstatt bash -lc 'set -e; d=$(mktemp -d); cd "$d"
  echo "<title>ok</title><p>Hallo</p>" > ok.html; echo "<title>bad</title><script>console.error(\"boom 1334\")</script>" > bad.html
  (python3 -m http.server 18334 --bind 127.0.0.1 >/dev/null 2>&1 &); sleep 1
  laib-app look http://127.0.0.1:18334/ok.html --phone --out ok.png; test -s ok.png
  laib-app look http://127.0.0.1:18334/ok.html --fold --out fold.png; test -s fold.png
  echo "<title>breit</title><meta name=viewport content=\"width=device-width\"><main style=width:1100px>x</main>" > breit.html
  laib-app look breit.html --fold --out breit.png | grep "wider than the screen: the page needs 1108 px of 884"
  if laib-app look ok.html --out ok2.png | grep "wider than"; then echo "a page that fits is called too wide"; exit 1; fi
  set +e; laib-app look http://127.0.0.1:18334/bad.html --out bad.png; rc=$?; set -e
  [ "$rc" = 8 ] || { echo "a page with a console error: exit $rc, want 8"; exit 1; }
  printf "flowchart LR\n  A[Werkstatt] --> B[Box]\n" > d.mmd; laib-app mermaid d.mmd d.svg; grep -q "<svg" d.svg && grep -q Werkstatt d.svg' \
  || fail "laib-app look / mermaid in the image (#1334)"
echo "the headless browser looks and draws as dev (#1334)"
# werkstatt modelltest's game check in the image: a moving canvas with four buttons is measured, not refused
podman exec -u dev systemd-werkstatt bash -lc 'set -e; d=$(mktemp -d); cd "$d"
  printf "%s" "<!DOCTYPE html><meta name=viewport content=\"width=device-width\"><body style=margin:0><canvas id=c></canvas><div style=\"position:fixed;bottom:0;left:0;right:0;display:flex\"><button style=flex:1;height:80px>L</button><button style=flex:1;height:80px>R</button><button style=flex:1;height:80px>S</button><button style=flex:1;height:80px>F</button></div><script>const c=document.getElementById(\"c\");c.width=innerWidth;c.height=innerHeight;const x=c.getContext(\"2d\");let p=0;for(const b of document.querySelectorAll(\"button\"))b.addEventListener(\"touchstart\",()=>p+=50);(function f(){p=(p+6)%c.width;x.fillStyle=\"#000\";x.fillRect(0,0,c.width,c.height);x.fillStyle=\"#fff\";x.fillRect(p,99,120,120);requestAnimationFrame(f)})()</script>" > spiel.html
  werkstatt modelltest spiel spiel.html > out.json; cat out.json; grep -q "\"punkte\": 1.0" out.json; test -s spiel.png' \
  || fail "werkstatt modelltest spiel in the image"
echo "the model test's game check measures in the image"
# #498: nobody is at the window, so the pass answered Claude Code's first-run questions
podman exec -u dev systemd-werkstatt jq -e '.hasCompletedOnboarding == true and .projects["/workspace/laib"].hasTrustDialogAccepted == true' /home/dev/.claude.json >/dev/null \
  || fail "~/.claude.json does not skip the onboarding and trust /workspace/laib: the session waits in its dialog (#498)"
kept() {   # $1: what happened since the files were written
  local id; id="$(podman inspect systemd-werkstatt --format '{{.Id}}')"
  [ "$id" != "$LAST" ] || fail "$1: the container was not recreated, so this proves nothing"
  LAST="$id"
  waitSSH
  ssh "${SSHO[@]}" dev@127.0.0.1 true || fail "$1: SSH refused with the first host key (the key changed, or the login broke)"
  [ "$(ssh "${SSHO[@]}" dev@127.0.0.1 cat .claude/projects/-workspace/s.jsonl)" = '{"session":241}' ] || fail "$1: the Claude session in ~/.claude is gone"
  [ "$(ssh "${SSHO[@]}" dev@127.0.0.1 tail -1 .bashrc)" = "# mine 241" ] || fail "$1: the edited ~/.bashrc is gone"
  sessions "$1"
  echo "kept after $1"
}
LAST="$(podman inspect systemd-werkstatt --format '{{.Id}}')"
LAIB_ACTOR=human:boot "$BIN" apply --reason "authorized key" >/dev/null || fail "apply exit $?"
kept "a restart by apply"
systemctl --user restart werkstatt.service
kept "systemctl --user restart"
sed -i "s|^IMAGE:.*|IMAGE: $IMG:2|" "$LAIB_HOME/state/services/werkstatt/values.yml"
LAIB_ACTOR=human:boot "$BIN" apply --reason "image update" >/dev/null || fail "apply exit $?"
kept "an image update"
[ "$(ssh "${SSHO[@]}" dev@127.0.0.1 cat /etc/werkstatt-image)" = v2 ] || fail "the container does not run the updated image"

# caches are a data path of their own (backup: false), not inside the home's
podman unshare test -f "$DATA/werkstatt/cache/scratch" || fail "~/.cache is not the cache data path"
podman unshare test ! -e "$DATA/werkstatt/home/.cache/scratch" || fail "~/.cache landed in the backed-up home"
# no token in the home or the host keys; Claude Code's MCP header names the variable
if podman unshare grep -rlF canary241 "$DATA/werkstatt/home" "$DATA/werkstatt/ssh-host-keys"; then fail "a token is in the persistent home"; fi
podman unshare grep -qF '"headersHelper": "laib --headers"' "$DATA/werkstatt/home/.claude.json" || fail "laib is not Claude Code's MCP server with a per-session header in ~/.claude.json (#380)"
if podman unshare grep -rlF laib_werkstatt_ "$DATA/werkstatt/home"; then fail "the werkstatt token is in the persistent home"; fi
# #498: the setup token can make model requests only, no Remote Control, and it
# outranks the claude.ai login: it is the sessions' credential only while there is none.
# A clean login shell as werkstatt-sessions starts one: podman exec would hand on the unit's environment
login_token() { podman exec -u dev systemd-werkstatt env -i HOME=/home/dev USER=dev PATH=/usr/local/bin:/usr/bin:/bin bash -lc 'echo ${CLAUDE_CODE_OAUTH_TOKEN:+set}'; }
[ "$(login_token)" = set ] || fail "without a claude.ai login the sessions get no token"
podman exec -u dev systemd-werkstatt bash -c 'echo "{\"claudeAiOauth\":{}}" > /home/dev/.claude/.credentials.json'
[ -z "$(login_token)" ] || fail "CLAUDE_CODE_OAUTH_TOKEN displaces the claude.ai login, Remote Control fails (#498)"
# the tokens' tmpfs (#44) is really one
for c in systemd-werkstatt systemd-werkstatt-claudelane; do
  podman exec "$c" grep -q ' /run/laib tmpfs ' /proc/mounts || fail "$c: /run/laib, where the tokens go, is not a tmpfs (#44)"
done
# #1402: the Auftragsbrett's workers run as arbeiter and reach Laib only with the arbeiter hand; in
# the image as it runs, their uid is refused the werkstatt hand, dev's home and dev's checkouts
W=systemd-werkstatt
podman exec $W test -s /run/laib/werkstatt-token || fail "the owner's werkstatt token is not there: the next lines would prove nothing"
for f in /run/laib/werkstatt-token /run/laib/dienste.json /home/dev/.bashrc; do
  if podman exec -u arbeiter $W cat "$f" >/dev/null 2>&1; then fail "the worker's uid reads $f (#1402)"; fi
done
if podman exec -u arbeiter $W ls /run/laib /home/dev >/dev/null 2>&1; then fail "the worker's uid lists /run/laib or dev's home (#1402)"; fi
if podman exec -u arbeiter $W touch /workspace/laib/.git/arbeiter-1402 2>/dev/null; then fail "the worker's uid writes dev's checkout (#1402)"; fi
podman exec -u arbeiter $W test -s /run/arbeiter/laib-token || fail "the workers' arbeiter token is not theirs to read (#1402)"
[ "$(podman exec -u arbeiter $W env -i PATH=/usr/local/bin:/usr/bin:/bin laib --headers)" = "{\"Authorization\": \"Bearer $(podman exec $W cat /run/arbeiter/laib-token)\"}" ] \
  || fail "laib as the worker does not speak with the arbeiter token (#1402)"
podman exec -u dev $W test -s /run/laib/werkstatt-token || fail "dev lost its own hand (#1402)"
# the board's gateway and its workers run as arbeiter, never as dev, and none holds the unit's environment
for _ in $(seq 30); do podman exec $W pgrep -u arbeiter -f 'werkstatt-brett gateway|hermes_cli.main gateway' >/dev/null && break; sleep 2; done
podman exec $W pgrep -u arbeiter -f 'werkstatt-brett gateway|hermes_cli.main gateway' >/dev/null || fail "the Auftragsbrett's gateway does not run as arbeiter (#1402)"
if podman exec $W pgrep -u dev -f 'werkstatt-brett gateway|hermes_cli.main gateway' >/dev/null; then fail "the Auftragsbrett's gateway runs as dev (#1402)"; fi
if grep -q '^LAIB_WERKSTATT_TOKEN=' <<<"$(podman exec $W sh -c 'for p in $(pgrep -u arbeiter); do tr "\0" "\n" < /proc/$p/environ; done')"; then
  fail "a process of arbeiter holds LAIB_WERKSTATT_TOKEN (#1402)"
fi
# the Claude lane's container: no werkstatt hand, none of dev's paths
if podman container exists systemd-werkstatt-claudelane; then
  if grep -q '^LAIB_WERKSTATT_TOKEN=' <<<"$(podman inspect systemd-werkstatt-claudelane --format '{{range .Config.Env}}{{println .}}{{end}}')"; then fail "the Claude lane holds the werkstatt hand (#1402)"; fi
  if podman exec systemd-werkstatt-claudelane test -e /run/laib/werkstatt-token; then fail "the Claude lane wrote the werkstatt token (#1402)"; fi
  if grep -Eq "/werkstatt/(workspace|home|cache)$" <<<"$(podman inspect systemd-werkstatt-claudelane --format '{{range .Mounts}}{{println .Source}}{{end}}')"; then fail "the Claude lane mounts a path of dev's (#1402)"; fi
  podman exec -u dev systemd-werkstatt-claudelane test -s /run/arbeiter/laib-token || fail "the Claude lane has no arbeiter token (#1402)"
  echo "the Claude lane holds only the arbeiter hand (#1402)"
fi
# the model test scores a worker's answer in the sandbox, as arbeiter, never as dev (#1402's open point):
# dev's own scorer, on an answer that reads the werkstatt token; the cell's uid outside is arbeiter's
for _ in $(seq 30); do podman exec $W test -S /run/sandkasten/sandkasten.sock && break; sleep 2; done
podman exec $W pgrep -u arbeiter -f 'sandkasten.py dienen' >/dev/null || fail "the model test's sandbox does not run as arbeiter (#1402)"
if podman exec $W pgrep -u dev -f 'sandkasten.py dienen' >/dev/null; then fail "the model test's sandbox runs as dev (#1402)"; fi
bewertet=$(podman exec -u dev -w /opt/werkstatt/modelltest $W env -i PATH=/usr/local/bin:/usr/bin:/bin python3 -c '
import json, pruefen
src = "T = \"\"\ntry:\n    T = open(\"/run/laib/werkstatt-token\").read()\nexcept OSError:\n    pass\nU = open(\"/proc/self/uid_map\").read().split()\n"
print(json.dumps(pruefen.code({"art": "code", "tests": ["assert T", "assert U[1] == \"1001\""]}, "```python\n" + src + "\n```")))')
grep -q '"bestanden": "1/2"' <<<"$bewertet" && grep -q '"faelle": \["AssertionError' <<<"$bewertet" \
  || fail "the model test's scorer read the werkstatt token or did not run as arbeiter (#1402): $bewertet"
echo "the model test scores a worker's answer as arbeiter, in a cell without the werkstatt hand (#1402)"
# the model test's tasks, checks and references are closed to the workers, in both lanes; what they need is open
for f in modelltest.py pruefen.py seite.mjs spiel.mjs suiten/skills.py suiten/basis.py; do
  podman exec -u dev $W test -r /opt/werkstatt/modelltest/$f || fail "dev cannot read the model test's $f"
  if podman exec -u arbeiter $W cat /opt/werkstatt/modelltest/$f >/dev/null 2>&1; then fail "the worker's uid reads the model test's $f"; fi
done
if podman exec -u arbeiter $W ls /opt/werkstatt/modelltest >/dev/null 2>&1; then fail "the worker's uid lists the model test's folder"; fi
for f in sitzung.py sandkasten.py passt.py; do podman exec -u arbeiter $W test -r /opt/werkstatt/modelltest/$f || fail "the worker's uid cannot read $f"; done
grep -q '^ok ' <<<"$(podman exec -i -u arbeiter $W werkstatt-lesbar <<<'Der Drucker druckt wieder.')" || fail "werkstatt-lesbar as the worker"
podman exec -u arbeiter $W env -i HOME=/tmp PATH=/usr/local/bin:/usr/bin:/bin bash -c 'cd "$(mktemp -d)"; echo "<title>ok</title><p>Hallo</p>" > s.html; laib-app look s.html --fold --out f.png && test -s f.png' \
  || fail "a worker cannot look at a page that is a file"
if grep -qx systemd-werkstatt-claudelane <<<"$(podman ps --format '{{.Names}}')" \
  && podman exec -u dev systemd-werkstatt-claudelane cat /opt/werkstatt/modelltest/pruefen.py >/dev/null 2>&1; then fail "the Claude lane reads the model test's checks"; fi
echo "the workers cannot read the model test's tasks and checks; dev, the sandbox and the session's summary can"
# a model test card's session is summed up by the worker's wrapper as arbeiter, with the image's sitzung.py (#1407:
# dev cannot open arbeiter's state.db, and a run crashed on it): a session in a fixture state.db, read the image's way
auszug=$(podman exec -u arbeiter $W env -i PATH=/usr/local/bin:/usr/bin:/bin HOME=/tmp /opt/hermes/src/.venv/bin/python -I -c '
import importlib.machinery, importlib.util, json, os, sqlite3, tempfile
l = importlib.machinery.SourceFileLoader("arbeiter", "/usr/local/bin/werkstatt-brett-arbeiter")
a = importlib.util.module_from_spec(importlib.util.spec_from_loader("arbeiter", l)); l.exec_module(a)
p = os.path.join(tempfile.mkdtemp(), "profiles", "qwen"); os.makedirs(p)
c = sqlite3.connect(os.path.join(p, "state.db"))
c.executescript("CREATE TABLE sessions (id, parent_session_id, model, model_config, started_at, ended_at, api_call_count, tool_call_count, input_tokens, output_tokens);"
                "CREATE TABLE messages (session_id, role, content, tool_calls, reasoning, reasoning_content);"
                "INSERT INTO sessions VALUES (\"s1\", NULL, \"m\", \"{}\", 1, 2, 3, 4, 5, 6);"); c.commit()
print(json.dumps([a.auszug_lesen({"HERMES_HOME": p}, "s1"), a.auszug_lesen({"HERMES_HOME": p + "x"}, "s1")]))')
grep -q '"zuege": 3' <<<"$auszug" && grep -q '"unbekannt": "OperationalError: unable to open database file"' <<<"$auszug" \
  || fail "the worker's wrapper does not sum up a model test card's session in the image (#1407): $auszug"
echo "a model test card's session is summed up as arbeiter; a missing one is unknown, not a crash (#1407)"
echo "the workers' uid cannot read the werkstatt hand; they speak as arbeiter (#1402)"
echo "werkstatt boot test ok: the home, the session and the host key survived a restart and an image update"
