#!/usr/bin/env bash
# In the guest, as core (vm-install, part services): the gate between the
# programs (ADR 0042) as laib renders it, with real connections. asker names
# target's port 8091 and not its 8093; the step before rebooted the box.
set -euo pipefail
export LAIB_HOME=/mnt/data/laib LAIB_ACTOR=human:core
L() { local i rc; for i in $(seq 60); do rc=0; /var/opt/laib/laib "$@" || rc=$?; [ "$rc" = 4 ] || return "$rc"; sleep 3; done; return 4; }
fail() { echo "reach: $*"; sudo nft list table inet laib; exit 1; }
tpl() { mkdir -p "$R/$1"; cat > "$R/$1/$2"; }
R=/mnt/data/laib/registries/vm/templates H=host.containers.internal IMG=mirror.gcr.io/library/busybox:stable
systemctl is-active --quiet laib-reach.service || fail "laib-reach.service did not run at boot"
grep -q 198.18.0.0/16 <<<"$(ip -4 route show table local 198.18.0.0/16)" || fail "no route after the reboot: programs would go past the gate"
for s in target asker evil; do printf 'IMAGE: %s\n' "$IMG" | tpl $s values.example.yml; done
printf 'name: target\ntemplate: {registry: vm, name: target, version: 1}\nports:\n  - {port: 8091, lan: false}\n  - {port: 8093, lan: false}\n' | tpl target laib.yml
printf '[Container]\nImage=${IMAGE}\nExec=httpd -f -p 80 -h /tmp\nPublishPort=8091:80\nPublishPort=8093:80\n\n[Install]\nWantedBy=default.target\n' | tpl target target.container
for s in asker evil; do
  printf 'name: %s\ntemplate: {registry: vm, name: %s, version: 1}\nreaches: []\n' $s $s | tpl $s laib.yml
done
printf '[Container]\nImage=${IMAGE}\nExec=httpd -f -p 80 -h /tmp\nPublishPort=127.0.0.1:8092:80\nEnvironment=URL=http://host.containers.internal:8091\n\n[Install]\nWantedBy=default.target\n' | tpl asker asker.container
printf '[Container]\nImage=${IMAGE}\nExec=sleep infinity\nAddCapability=NET_ADMIN NET_RAW\n\n[Install]\nWantedBy=default.target\n' | tpl evil evil.container
L add target; L add asker; L add evil
for p in 8091 8093; do for i in $(seq 20); do rc=0; curl -s -o /dev/null http://127.0.0.1:$p/ || rc=$?; [ $rc = 0 ] && break; sleep 1; done; [ $rc = 0 ] || fail "target does not listen on $p: nothing to prove"; done
ask() { # an HTTP answer of any kind is an answer; a refusal comes at once, a timeout is neither
  local out; out=$(podman exec "systemd-$1" wget -T 8 -q -O /dev/null "http://$2:$3/" 2>&1) || true
  case "$out" in *"404"* | "") echo answer ;; *refused*) echo refused ;; *) echo "other: $out" ;; esac; }
want() { local got; got=$(ask "$2" "$3" "$4"); [ "$got" = "$1" ] || fail "$2 to $3:$4: $got, want $1"; echo "reach: $2 to $3:$4: $got"; }
finding() { grep -q "$1" <<<"$(L diag --json 2>/dev/null || true)"; }

echo "== reported, not refused"
want answer asker $H 8091; want answer asker $H 8093
finding "asker wollte auf der Box Ports erreichen.*noch erlaubt.*8093" || { L diag || true; fail "diag does not name the service and the port"; }
finding "erreichen[^\"]*8091" && fail "a named port is a finding"

echo "== a taken-over one with NET_ADMIN gives up the box's address, so its packets to it leave the container"
lan=$(sed -n 's/^lanIp: *//p' "$LAIB_HOME/state/box.yml"); route=$(podman exec systemd-evil ip -o route show default)
dev=$(sed -n '1s/.* dev \([^ ]*\).*/\1/p' <<<"$route") gw=$(sed -n '1s/.* via \([^ ]*\).*/\1/p' <<<"$route")
podman exec systemd-evil sh -ec "ip addr flush dev $dev; ip addr add 10.99.0.2/24 dev $dev; ip route add $gw dev $dev; ip route add default via $gw dev $dev"
want answer evil "$lan" 8091   # reported only: the way is there, so a refusal below is the gate's

echo "== refused"
grep -q '^laib:' "$LAIB_HOME/state/box.yml" || fail "box.yml has no laib:"
sed -i -E 's/^laib:.*/&\n    enforce: [asker, evil]/' "$LAIB_HOME/state/box.yml"
before=$(podman inspect --format '{{.State.StartedAt}}' systemd-asker)
L apply --reason "the gate refuses (ADR 0042)" | tail -3
[ "$before" = "$(podman inspect --format '{{.State.StartedAt}}' systemd-asker)" ] || fail "enforcing restarted the service"
finding "asker wollte" && fail "the old finding outlived the ruleset"
want answer asker $H 8091; want refused asker $H 8093
finding "asker wollte auf der Box Ports erreichen.*abgewiesen.*8093" || fail "a refused port is no finding"
want refused asker $H 5900   # laib's own door, not named
curl -s -o /dev/null http://127.0.0.1:8092/ || fail "asker's own published port does not answer"
podman exec systemd-asker nslookup example.com >/dev/null || fail "asker has no DNS"
want refused evil "$lan" 8091; want refused evil $H 8091
podman exec systemd-evil sh -ec "ip addr add 198.18.0.1/32 dev $dev; ip route replace default via $gw dev $dev src 198.18.0.1"
want refused evil "$lan" 8091   # under an address of the gate's that is not its own
echo "reach: the gate holds"
