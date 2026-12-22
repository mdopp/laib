#!/usr/bin/env bash
# Real-boot test (issue #7): no shims. Needs a user systemd with Podman's
# Quadlet generator (podman >= 4.4), e.g. the ubuntu-24.04 GitHub runner or
# any box. Applies the whoami template for real, waits for the container's
# health, checks status, adds usage-metrics as it ships (#238), then removes
# the units again.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${LAIB_BIN:-$ROOT/laib}"
WORK="$(mktemp -d)"
export LAIB_HOME="$WORK/home"
export LAIB_QUADLET="${LAIB_QUADLET:-$HOME/.config/containers/systemd}"
export LAIB_SYSTEMD="${LAIB_SYSTEMD:-$HOME/.config/systemd/user}"
cleanup() {
  systemctl --user stop whoami.service 2>/dev/null || true
  systemctl --user stop usage-metrics.service homes-boot.service 2>/dev/null || true
  podman secret rm laib.whoami.whoami.TOKEN >/dev/null 2>&1 || true
  podman secret rm laib.usage-metrics.usage-metrics.USAGE_METRICS_TOKEN >/dev/null 2>&1 || true
  for s in HOMES_PROXY_SECRET LAIB_TOKEN HOMES_USAGE_TOKEN; do podman secret rm "laib.homes-boot.homes-boot.$s" >/dev/null 2>&1 || true; done
  systemctl --user stop laib-operator.service laib-haushalt.service laib-updater.service 2>/dev/null || true
  for s in laib-operator.laib-operator.LAIB_TOKEN laib-haushalt.laib-haushalt.LAIB_TOKEN laib-haushalt.laib-haushalt.HAUSHALT_KEY laib-updater.laib-updater.UPDATER_KEY; do podman secret rm "laib.$s" >/dev/null 2>&1 || true; done
  [ -z "${CANARY:-}" ] || sudo rm -rf /mnt/data/laib
  rm -rf "$LAIB_QUADLET/whoami" "$LAIB_QUADLET/usage-metrics" "$LAIB_QUADLET/homes-boot" "$LAIB_QUADLET/laib-operator" "$LAIB_QUADLET/laib-haushalt" "$LAIB_QUADLET/laib-updater" "$WORK" "$(dirname "$LAIB_QUADLET")/containers.conf.d/50-laib.conf"
  systemctl --user daemon-reload 2>/dev/null || true
}
trap cleanup EXIT

systemctl --user --version >/dev/null
podman --version
mkdir -p "$LAIB_QUADLET"
# the box config as every box has it (#281): journald's drop-in under a scratch /etc, the log driver for real
export LAIB_ETC="$WORK/etc"; bash "$ROOT/scripts/install-box.sh" --box-config
# the boot check the install writes beside the binaries (#368); these harnesses run no install
mkdir -p "$LAIB_ETC/systemd/system" && : > "$LAIB_ETC/systemd/system/laib-boot-check.service"

LAIB_ACTOR=human:boot "$BIN" init --domain boot.test --data-dir "$HOME/laib-data" >/dev/null
# No proxy, no sso: just the one service, so the check is Quadlet itself.
cat > "$LAIB_HOME/state/box.yml" <<YML
domain: boot.test
dataDir: $WORK/data
roles: {}
gpu: {present: false}
YML
mkdir -p "$LAIB_HOME/state/services/whoami"
cat > "$LAIB_HOME/state/services/whoami/laib.yml" <<YML
name: whoami
template: {registry: builtin, name: whoami, version: 1}
routes: []
secrets:
  - name: WHOAMI_TOKEN
data: []
health:
  http: http://127.0.0.1:18080/
ports: []
YML
cat > "$LAIB_HOME/state/services/whoami/values.yml" <<YML
IMAGE: docker.io/traefik/whoami:v1.10
TOKEN: !secret WHOAMI_TOKEN
YML
cat > "$LAIB_HOME/state/services/whoami/whoami.container" <<'UNIT'
[Unit]
Description=whoami boot test

[Container]
Image=${IMAGE}
PublishPort=127.0.0.1:18080:80
Environment=WHOAMI_NAME=${SERVICE}.${DOMAIN}
Environment=TOKEN=${TOKEN}

[Service]
Restart=no

[Install]
WantedBy=default.target
UNIT

"$BIN" plan > plan.out; head -5 plan.out   # no pipe: head closing early made plan die of SIGPIPE under pipefail (exit 141)
LAIB_ACTOR=human:boot "$BIN" apply --reason "boot test" || { echo "apply exit $?"; journalctl --user -u whoami.service -u laib-haushalt.service --no-pager | tail -30; exit 1; }
grep -q "whoami.boot.test" <<<"$(curl -fsS http://127.0.0.1:18080/)" || { echo "FAIL: whoami does not answer with its name"; exit 1; }
# #224: the token is a podman secret: in the container's environment (whoami's ?env=true), in no unit
# file, on no podman run argv; a rotation replaces it and restarts the container with the new value
tokenOK() {
  local tok; tok="$(podman secret inspect --showsecret --format "{{.SecretData}}" laib.whoami.whoami.TOKEN)"
  [ -n "$tok" ] && [ "$tok" != "$1" ] || { echo "FAIL: no podman secret for TOKEN, or the old value" >&2; exit 1; }
  grep -qF "TOKEN=$tok" <<<"$(curl -fsS "http://127.0.0.1:18080/?env=true")" || { echo "FAIL: the container's TOKEN is not the podman secret" >&2; exit 1; }
  if grep -rqF -- "$tok" "$LAIB_QUADLET/whoami" || grep -qF -- "$tok" <<<"$(podman inspect systemd-whoami --format "{{.Config.CreateCommand}}")"; then echo "FAIL: the token is in the unit or on podman run's argv" >&2; exit 1; fi
  echo "$tok"
}
TOK="$(tokenOK "")"
LAIB_ACTOR=human:boot "$BIN" secret rotate WHOAMI_TOKEN >/dev/null || { echo "FAIL: rotate exit $?"; exit 1; }
tokenOK "$TOK" >/dev/null
# #238: a stateful template as it ships (embedded, laib add): the counter API
# counts only with its generated token, reads the count back, and keeps it
# across a restart, because the SQLite file lives in the declared data path
LAIB_ACTOR=human:boot "$BIN" add usage-metrics "boot test" > add-um.out || { echo "add usage-metrics exit $?"; cat add-um.out; journalctl --user -u usage-metrics.service --no-pager | tail -20; exit 1; }
UM=http://127.0.0.1:8094
UMTOK="$(podman secret inspect --showsecret --format "{{.SecretData}}" laib.usage-metrics.usage-metrics.USAGE_METRICS_TOKEN)"
[ -n "$UMTOK" ] || { echo "FAIL: no podman secret for USAGE_METRICS_TOKEN"; exit 1; }
printf 'Authorization: Bearer %s\n' "$UMTOK" > "$WORK/um.auth"
DAY="$(date -u +%F)"
umCode() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
for h in "X-None: 1" "Authorization: Bearer wrong"; do
  [ "$(umCode -X POST -H "$h" -H 'Content-Type: application/json' -d "{\"app\":\"boot\",\"event\":\"refused\",\"day\":\"$DAY\",\"count\":5}" "$UM/ingest")" = 401 ] || { echo "FAIL: /ingest without the token is not refused ($h)"; exit 1; }
  [ "$(umCode -H "$h" "$UM/summary")" = 401 ] || { echo "FAIL: /summary without the token is not refused ($h)"; exit 1; }
done
curl -fsS -X POST -H @"$WORK/um.auth" -H 'Content-Type: application/json' -d "{\"app\":\"boot\",\"event\":\"test\",\"day\":\"$DAY\",\"count\":2}" "$UM/ingest" | python3 -c 'import sys,json; r=json.load(sys.stdin); assert r["total"]==2, r'
systemctl --user restart usage-metrics.service
for _ in $(seq 1 30); do curl -fsS "$UM/healthz" >/dev/null 2>&1 && break; sleep 1; done
curl -fsS -H @"$WORK/um.auth" "$UM/summary?days=1" | python3 -c 'import sys,json; s=json.load(sys.stdin); assert s["total"]==2 and s["apps"]==[{"app":"boot","total":2,"events":[{"event":"test","count":2}]}], s'
test -s "$WORK/data/usage-metrics/usage-metrics.db" || { echo "FAIL: the counters are not in the declared data path"; exit 1; }
# #266: an unanswered sentence, the one text usage-metrics keeps: only with the token, read back, and
# gone once it is past its 30 days. A real container's clock cannot be faked (a static Go binary reads
# the vDSO clock, not libfaketime), so the row is moved back instead, which is the same to retention:
# stopped, its day set to 30 days ago, started; the sweep at boot deletes it before the first request
MISS="{\"source\":\"boot\",\"text\":\"Wann kommt der Müll?\",\"day\":\"$DAY\"}"
[ "$(umCode -X POST -H 'Content-Type: application/json' -d "$MISS" "$UM/miss")" = 401 ] || { echo "FAIL: /miss without the token is not refused"; exit 1; }
[ "$(umCode "$UM/misses")" = 401 ] || { echo "FAIL: /misses without the token is not refused"; exit 1; }
curl -fsS -X POST -H @"$WORK/um.auth" -H 'Content-Type: application/json' -d "$MISS" "$UM/miss" | python3 -c 'import sys,json; r=json.load(sys.stdin); assert r["count"]==1, r'
curl -fsS -H @"$WORK/um.auth" "$UM/misses?days=30" | python3 -c 'import sys,json; m=json.load(sys.stdin)["misses"]; assert m==[{"source":"boot","text":"Wann kommt der Müll?","count":1,"lastDay":sys.argv[1]}], m' "$DAY"
systemctl --user stop usage-metrics.service
python3 - "$WORK/data/usage-metrics/usage-metrics.db" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
n = c.execute("UPDATE misses SET day = date('now', '-30 days')").rowcount
c.commit()
assert n == 1, n
PY
systemctl --user start usage-metrics.service
for _ in $(seq 1 30); do curl -fsS "$UM/healthz" >/dev/null 2>&1 && break; sleep 1; done
curl -fsS -H @"$WORK/um.auth" "$UM/misses?days=30" | python3 -c 'import sys,json; m=json.load(sys.stdin); assert m["misses"]==[] and m["total"]==0, m'
python3 -c 'import sqlite3,sys; n=sqlite3.connect(sys.argv[1]).execute("SELECT count(*) FROM misses").fetchone()[0]; assert n==0, "the sweep left %d misses in the file" % n' "$WORK/data/usage-metrics/usage-metrics.db"
curl -fsS -H @"$WORK/um.auth" "$UM/summary?days=1" | python3 -c 'import sys,json; s=json.load(sys.stdin); assert s["total"]==2, s'
"$BIN" status --json | python3 -c 'import sys,json; r=json.load(sys.stdin)["ready"]; assert r["state"]=="bereit" and r["red"]==0 and r["drift"]==0, r'
"$BIN" diag --json | python3 -c 'import sys,json; f=json.load(sys.stdin); assert not [x for x in f if x["severity"]=="rot"], f'
grep -qi "whoami" <<<"$("$BIN" logs whoami --since 10m)" || { echo "FAIL: no journald lines"; exit 1; }
# the operator against the real unit with a scripted model on the typed
# surface (#53, the default): inspect, restart, note. whoami is stopped first:
# the Operator restarts only what a finding says a restart fixes (#1585), and
# a stopped unit is one (diag's repair restart)
systemctl --user stop whoami.service
python3 - 18081 <<'PY2' &
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
SCRIPT = [
  {"role":"assistant","tool_calls":[{"id":"1","type":"function","function":{"name":"laib_inspect","arguments":json.dumps({"service":"whoami"})}}]},
  {"role":"assistant","tool_calls":[{"id":"2","type":"function","function":{"name":"laib_restart","arguments":json.dumps({"service":"whoami"})}}]},
  {"role":"assistant","tool_calls":[{"id":"3","type":"function","function":{"name":"laib_note","arguments":json.dumps({"kind":"incident","text":"whoami neu gestartet, grün."})}}]},
  {"role":"assistant","content":"fertig"},
]
i = 0
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        global i
        n = int(self.headers.get("Content-Length", 0)); json.loads(self.rfile.read(n))
        m = SCRIPT[min(i, len(SCRIPT)-1)]; i += 1
        out = json.dumps({"choices":[{"message": m}]}).encode()
        self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)
HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
PY2
FAKE=$!
LAIB_LISTEN=127.0.0.1:18090 "$BIN" serve >/dev/null 2>&1 & SERVE=$!
sleep 1
OPS_TOKEN="$(LAIB_ACTOR=human:boot "$BIN" token mint ops --json | python3 -c 'import sys,json; print(json.load(sys.stdin)["token"])')"
LAIB_MCP_URL=http://127.0.0.1:18090/mcp LAIB_TOKEN="$OPS_TOKEN" MODEL_URL=http://127.0.0.1:18081/v1 OPERATOR_HOME="$WORK/op" OPERATOR_SKILLS="$ROOT/skills" "${LAIB_OPERATOR_BIN:-$ROOT/laib-operator}" -once event:whoami > "$WORK/op.json" || { echo "operator exit $?"; cat "$WORK/op.json"; kill $FAKE $SERVE; exit 1; }
kill $FAKE $SERVE 2>/dev/null; wait $FAKE $SERVE 2>/dev/null || true
python3 -c 'import sys,json; t, d, ss = open(sys.argv[1]).read().strip(), json.JSONDecoder(), {}
while t:  # one session per event skill of rot: vorfall; durchgang listens to durchgang-rot, a red Durchgang (ADR 0039)
    s, n = d.raw_decode(t); ss[s["skill"]] = s; t = t[n:].strip()
assert ss["vorfall"]["outcome"] == "green" and "durchgang" not in ss, ss' "$WORK/op.json"
grep -q "whoami.boot.test" <<<"$(curl -fsS http://127.0.0.1:18080/)" || { echo "FAIL: whoami not back after the operator's restart"; exit 1; }
"$BIN" journal --json | python3 -c 'import sys,json; es=json.load(sys.stdin); assert any(e["verb"]=="restart" and e["actor"]=="ops" for e in es) and any(e["verb"]=="note" for e in es), [e["verb"] for e in es]'
# (before Homes: its test stops homes-boot on purpose, and enable's apply verifies every service)
# ADR 0027 (#624): the Operator in its own container, for real — the image
# boot.yml built from this commit (OPERATOR_IMAGE, pinned into this laib),
# the unit laib renders. Laib's key, secrets.age and the state repo stay out
# of reach; its folder is in. The folders are /mnt/data/laib, as on every box
# (render.LaibHome): a scratch one here, with a canary key, secrets.age and
# state, and the test's own LAIB_HOME beside it.
[ -n "${OPERATOR_IMAGE:-}" ] && podman image exists "$OPERATOR_IMAGE" || { echo "FAIL: no operator image $OPERATOR_IMAGE (boot.yml builds it)"; exit 1; }
[ ! -e /mnt/data/laib ] || { echo "FAIL: /mnt/data/laib exists on this machine: the boot test will not touch it"; exit 1; }
CANARY=1; sudo mkdir -p /mnt/data/laib/state /mnt/data/laib/operator && sudo chown -R "$(id -un)" /mnt/data/laib
echo canary-key > /mnt/data/laib/age.key; echo canary-secrets > /mnt/data/laib/state/secrets.age; echo mine > /mnt/data/laib/operator/canary
printf 'laib:\n  port: 18090\nmodel:\n  url: http://127.0.0.1:18081/v1\n' >> "$LAIB_HOME/state/box.yml"
LAIB_ACTOR=human:boot "$BIN" operator enable > op-enable.out || { echo "FAIL: operator enable exit $?"; cat op-enable.out; journalctl --user -u laib-operator.service --no-pager | tail -30; exit 1; }
[ "$(systemctl --user is-active laib-operator.service)" = active ] || { echo "FAIL: laib-operator.service is not active"; journalctl --user -u laib-operator.service --no-pager | tail -30; exit 1; }
for _ in $(seq 1 30); do curl -fsS http://127.0.0.1:5901/ready >/dev/null 2>&1 && break; sleep 1; done
grep -q bereit <<<"$(curl -fsS http://127.0.0.1:5901/ready)" || { echo "FAIL: the Operator in its container does not answer on 127.0.0.1:5901"; journalctl --user -u laib-operator.service --no-pager | tail -30; exit 1; }
OPC=systemd-laib-operator
grep -qx "$OPERATOR_IMAGE" <<<"$(podman inspect "$OPC" --format '{{.ImageName}}')" || { echo "FAIL: the Operator runs another image: $(podman inspect "$OPC" --format '{{.ImageName}}')"; exit 1; }
# the control that can go red: its own folder is there, written by core
[ "$(podman cp "$OPC:/operator/canary" - | tar -xO)" = mine ] || { echo "FAIL: the Operator does not see its own folder"; exit 1; }
# what it must not reach, by every path it has on the host
for f in /mnt/data/laib/age.key /mnt/data/laib/state/secrets.age /mnt/data/laib/state "$LAIB_HOME/age.key" "$LAIB_HOME/state/secrets.age" "$LAIB_HOME/state" "$LAIB_HOME/journal"; do
  if podman cp "$OPC:$f" - >/dev/null 2>&1; then echo "FAIL: $f is readable inside the Operator's container"; exit 1; fi
done
mounts="$(podman inspect "$OPC" --format '{{range .Mounts}}{{.Source}}={{.Destination}} {{end}}')"
for m in $mounts; do
  src="${m%%=*}"   # a source that is the key or a folder above it
  for k in /mnt/data/laib/age.key "$LAIB_HOME/age.key"; do
    case "$k" in "$src" | "${src%/}/"*) echo "FAIL: the Operator mounts $src, which holds $k"; exit 1;; esac
  done
done
grep -q "/mnt/data/laib/operator=/operator" <<<"$mounts" || { echo "FAIL: the Operator's folder is not its mount: $mounts"; exit 1; }
TOKV="$(podman secret inspect --showsecret --format "{{.SecretData}}" laib.laib-operator.laib-operator.LAIB_TOKEN)"
[ -n "$TOKV" ] || { echo "FAIL: no podman secret with the Operator's token"; exit 1; }
if grep -rqF -- "$TOKV" "$LAIB_QUADLET/laib-operator" || grep -qF -- "$TOKV" <<<"$(podman inspect "$OPC" --format "{{.Config.CreateCommand}}")"; then echo "FAIL: the Operator's token is in its unit or on podman run's argv"; exit 1; fi
# #839: a skill's script in the image as it ships — its Python, its door (laibskill.py), the review's
# run.py, talking over stdin and stdout as the runner does — and the Operator's /proc closed to a
# process of its own user in the container: the token stays out of a script's reach
printf '%s\n%s\n' '{"skill":{"name":"durchsicht"},"trigger":{"kind":"tick"},"state":null,"now":""}' '{"text":"laib weg","error":true}' \
  | podman exec -i "$OPC" python3 -I -S -B -X utf8 /skills/laibskill.py /skills/durchsicht/run.py > "$WORK/script.out" || { echo "FAIL: durchsicht's script does not run in the image"; cat "$WORK/script.out"; exit 1; }
grep -q '"call": "laib_status"' "$WORK/script.out" && grep -q 'laib status nicht lesbar (laib weg)' "$WORK/script.out" || { echo "FAIL: the script in the image did not speak the runner's channel"; cat "$WORK/script.out"; exit 1; }
if podman exec "$OPC" python3 -I -S -c 'open("/proc/1/environ","rb").read()' >/dev/null 2>&1; then echo "FAIL: a process in the Operator's container reads its environment (#839)"; exit 1; fi
podman exec "$OPC" python3 -I -S -c 'open("/proc/self/environ","rb").read()' >/dev/null 2>&1 || { echo "FAIL: the control: a process cannot read even its own /proc"; exit 1; }
# #860: the nightly eval's cases ship in the image, both sets, as JSON
podman exec "$OPC" python3 -I -S -c 'import json; [json.load(open("/evals/" + f)) for f in ("incidents.json", "incidents-typed.json")]' || { echo "FAIL: the eval's cases are not in the Operator's image (#860)"; exit 1; }
LAIB_ACTOR=human:boot "$BIN" operator disable >/dev/null || { echo "FAIL: operator disable exit $?"; exit 1; }
[ "$(systemctl --user is-active laib-operator.service)" != active ] || { echo "FAIL: the Operator still runs after disable"; exit 1; }
# #266: Homes counts what the family uses into usage-metrics, server-side, never who. The image as it
# ships, as a pod reaches usage-metrics (host.containers.internal) with its token as a podman secret.
# A page view is counted in memory and flushed on the next tick or when Homes stops: stopping it is the
# tick here, so the test does not wait five minutes
mkdir -p "$LAIB_HOME/state/services/homes-boot"
cat > "$LAIB_HOME/state/services/homes-boot/laib.yml" <<YML
name: homes-boot
template: {registry: builtin, name: homes-boot, version: 1}
routes: []
secrets:
  - name: HOMES_BOOT_PROXY
  - name: HOMES_BOOT_LAIB
  - name: USAGE_METRICS_TOKEN
    external: true
data:
  - path: \${DATA_DIR}/homes-boot
health:
  http: http://127.0.0.1:18650/healthz
ports: []
YML
cat > "$LAIB_HOME/state/services/homes-boot/values.yml" <<YML
IMAGE: ghcr.io/mdopp/homes:latest
PROXY: !secret HOMES_BOOT_PROXY
LAIB: !secret HOMES_BOOT_LAIB
USAGE_TOKEN: !secret USAGE_METRICS_TOKEN
YML
cat > "$LAIB_HOME/state/services/homes-boot/homes-boot.container" <<'UNIT'
[Unit]
Description=Homes boot test (#266)

[Container]
Image=${IMAGE}
PublishPort=127.0.0.1:18650:8650
DropCapability=all
AddCapability=DAC_OVERRIDE
NoNewPrivileges=true
ReadOnly=true
PidsLimit=1000
Environment=HOMES_LISTEN=0.0.0.0:8650
Environment=LAIB_URL=http://127.0.0.1:1
Environment=LAIB_TOKEN=${LAIB}
Environment=HOMES_PROXY_SECRET=${PROXY}
Environment=HOMES_DATA=/data
Environment=HOMES_USAGE_URL=http://host.containers.internal:8094
Environment=HOMES_USAGE_TOKEN=${USAGE_TOKEN}
Volume=${DATA_DIR}/homes-boot:/data:Z

[Service]
Restart=no

[Install]
WantedBy=default.target
UNIT
LAIB_ACTOR=human:boot "$BIN" apply --reason "boot test: homes" || { echo "apply homes exit $?"; journalctl --user -u homes-boot.service --no-pager | tail -30; exit 1; }
HP="$(podman secret inspect --showsecret --format "{{.SecretData}}" laib.homes-boot.homes-boot.HOMES_PROXY_SECRET)"
if grep -rqF -- "$UMTOK" "$LAIB_QUADLET/homes-boot"; then echo "FAIL: usage-metrics' token is in Homes's unit"; exit 1; fi
for _ in 1 2; do curl -fsS -o /dev/null -H "X-Homes-Proxy: $HP" -H "Remote-User: anna" -H "Remote-Name: Anna" "http://127.0.0.1:18650/start?von=widget.device"; done
systemctl --user stop homes-boot.service
curl -fsS -H @"$WORK/um.auth" "$UM/summary?days=1" | python3 -c '
import sys, json
s = json.load(sys.stdin)
homes = {e["event"]: e["count"] for a in s["apps"] if a["app"] == "homes" for e in a["events"]}  # its own name since homes#401
assert homes.get("seite.start") == 2 and homes.get("von.widget.device") == 2, s
assert "anna" not in json.dumps(s).lower(), "who looked must never reach usage-metrics"'
# ADR 0027 (#624, part 2): laib-haushalt in its own container, for real —
# the image boot.yml built from this commit (HAUSHALT_IMAGE, pinned into
# this laib), the unit every apply renders. The door reaches it on
# 127.0.0.1:5902 with its key, nobody else does; laib's key, secrets.age,
# the state repo and the journal are not in it, by any path it has.
[ -n "${HAUSHALT_IMAGE:-}" ] && podman image exists "$HAUSHALT_IMAGE" || { echo "FAIL: no haushalt image $HAUSHALT_IMAGE (boot.yml builds it)"; exit 1; }
[ "$(systemctl --user is-active laib-haushalt.service)" = active ] || { echo "FAIL: laib-haushalt.service is not active"; journalctl --user -u laib-haushalt.service --no-pager | tail -30; exit 1; }
HHC=systemd-laib-haushalt
grep -qx "$HAUSHALT_IMAGE" <<<"$(podman inspect "$HHC" --format '{{.ImageName}}')" || { echo "FAIL: laib-haushalt runs another image: $(podman inspect "$HHC" --format '{{.ImageName}}')"; exit 1; }
# the control that can go red: laib scan goes through the door into the container, and the answer is the program's
rc=0; OUT="$(LAIB_ACTOR=human:boot "$BIN" scan status 2>&1)" || rc=$?
[ "$rc" = 3 ] && grep -q "nicht eingerichtet" <<<"$OUT" || { echo "FAIL: laib scan did not reach laib-haushalt in its container (rc $rc): $OUT"; journalctl --user -u laib-haushalt.service --no-pager | tail -30; exit 1; }
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -d '{"argv":["scan","start"]}' http://127.0.0.1:5902/call)" = 401 ] || { echo "FAIL: laib-haushalt takes a call without the door's key"; exit 1; }
podman cp "$HHC:/usr/share/hwdata/oui.txt" "$WORK/oui.txt" && grep -q "(hex)" "$WORK/oui.txt" || { echo "FAIL: podman cp reads nothing in laib-haushalt's container (the maker list is in its image)"; exit 1; }
for f in /mnt/data/laib/age.key /mnt/data/laib/state/secrets.age /mnt/data/laib/state "$LAIB_HOME/age.key" "$LAIB_HOME/state/secrets.age" "$LAIB_HOME/state" "$LAIB_HOME/journal"; do
  if podman cp "$HHC:$f" - >/dev/null 2>&1; then echo "FAIL: $f is readable inside laib-haushalt's container"; exit 1; fi
done
for m in $(podman inspect "$HHC" --format '{{range .Mounts}}{{.Source}}={{.Destination}} {{end}}'); do
  src="${m%%=*}"
  for k in /mnt/data/laib/age.key "$LAIB_HOME/age.key" "$LAIB_HOME/state" "$LAIB_HOME/journal"; do
    case "$k" in "$src" | "${src%/}/"*) echo "FAIL: laib-haushalt mounts $src, which holds $k"; exit 1;; esac
  done
done
for s in LAIB_TOKEN HAUSHALT_KEY; do
  v="$(podman secret inspect --showsecret --format "{{.SecretData}}" "laib.laib-haushalt.laib-haushalt.$s")"
  [ -n "$v" ] || { echo "FAIL: no podman secret $s for laib-haushalt"; exit 1; }
  if grep -rqF -- "$v" "$LAIB_QUADLET/laib-haushalt" || grep -qF -- "$v" <<<"$(podman inspect "$HHC" --format "{{.Config.CreateCommand}}")"; then echo "FAIL: laib-haushalt's $s is in its unit or on podman run's argv"; exit 1; fi
done
# ADR 0035 (#1233): laib-updater in its own container, for real — laib updates is answered by it
# (the registries over the net), a call without the door's key is refused, it mounts nothing and
# holds no token of laib's; the pinned cosign is in its image.
[ -n "${UPDATER_IMAGE:-}" ] && podman image exists "$UPDATER_IMAGE" || { echo "FAIL: no updater image $UPDATER_IMAGE (boot.yml builds it)"; exit 1; }
for i in $(seq 1 15); do [ "$(systemctl --user is-active laib-updater.service)" = active ] && break; sleep 1; done
[ "$(systemctl --user is-active laib-updater.service)" = active ] || { echo "FAIL: laib-updater.service is not active"; journalctl --user -u laib-updater.service --no-pager | tail -30; exit 1; }
UC=systemd-laib-updater
grep -qx "$UPDATER_IMAGE" <<<"$(podman inspect "$UC" --format '{{.ImageName}}')" || { echo "FAIL: laib-updater runs another image"; exit 1; }
OUT="$(LAIB_ACTOR=human:boot "$BIN" updates --json 2>&1)" && python3 -c 'import sys,json; r=json.load(sys.stdin); assert isinstance(r, list) and any(u["service"]=="whoami" for u in r), r' <<<"$OUT" || { echo "FAIL: laib updates did not come from laib-updater: $OUT"; journalctl --user -u laib-updater.service --no-pager | tail -30; exit 1; }
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -d '{"argv":["updates"]}' http://127.0.0.1:5903/call)" = 401 ] || { echo "FAIL: laib-updater takes a call without the door's key"; exit 1; }
[ -z "$(podman inspect "$UC" --format '{{range .Mounts}}{{.Source}} {{end}}' | tr -d ' ')" ] || { echo "FAIL: laib-updater mounts $(podman inspect "$UC" --format '{{range .Mounts}}{{.Source}} {{end}}')"; exit 1; }
podman cp "$UC:/cosign" "$WORK/cosign" && test -s "$WORK/cosign" || { echo "FAIL: the pinned cosign is not in laib-updater's image"; exit 1; }
if grep -q "LAIB_TOKEN" <<<"$(podman inspect "$UC" --format '{{json .Config.Env}}')"; then echo "FAIL: laib-updater holds a token of laib's"; exit 1; fi
# #1071: a green nightly run removes the images nothing needs, and keeps every one a unit names (CI only:
# on a box it would judge the box's images by this test's state)
if [ -n "${CI:-}" ]; then
  podman pull -q mirror.gcr.io/library/busybox:stable >/dev/null
  RED_BEFORE="$("$BIN" status --json | python3 -c 'import sys,json; print(json.load(sys.stdin)["ready"]["red"])')"
  echo '[]' > "$LAIB_HOME/images-kept.json" # not the first run, which only records
  LAIB_ACTOR=laib "$BIN" updates --run > updates.out || { echo "FAIL: updates --run exit $?"; cat updates.out; "$BIN" journal --verb updates; exit 1; }
  if podman image exists mirror.gcr.io/library/busybox:stable; then echo "FAIL: the green run left an image nothing needs"; podman images; exit 1; fi
  # (the Operator's image may go: it was disabled above, no unit names it, enable pulls it again)
  for i in docker.io/traefik/whoami:v1.10 "$HAUSHALT_IMAGE" "$UPDATER_IMAGE"; do
    [ -z "$i" ] || podman image exists "$i" || { echo "FAIL: the green run removed $i, which a unit names"; exit 1; }
  done
  "$BIN" journal --json | python3 -c 'import sys,json; es=json.load(sys.stdin); assert any(e["verb"]=="updates" and "Abbilder entfernt" in e.get("detail","") for e in es), [e.get("detail") for e in es if e["verb"]=="updates"]'
  red="$("$BIN" status --json | python3 -c 'import sys,json; print(json.load(sys.stdin)["ready"]["red"])')"
  [ "$red" -le "$RED_BEFORE" ] || { echo "FAIL: red $RED_BEFORE before the image run, $red after"; "$BIN" status; "$BIN" diag; "$BIN" journal --verb updates; exit 1; }
fi
echo "boot test ok: whoami answered through a real Quadlet unit, and the operator restarted it for real; usage-metrics counted with its token only and kept the count across a restart, kept a miss and forgot it past its 30 days; Haus counted a page view and a widget tap into it, never who; the Operator ran in its own container and saw its folder, not the age key, secrets.age or the state repo; laib-haushalt answered the door in its own container, refused a call without the key, and the age key, secrets.age, the state repo and the journal were not in it; laib-updater answered laib updates in its own container, with no mount and no token"
