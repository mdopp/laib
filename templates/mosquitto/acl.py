#!/usr/bin/env python3
"""mosquitto's acl_file (#1286), from logins.json beside this file.

Before, the broker had a password file and no ACL: every login could read and
send every topic, so the scan service's bridge (login `scan`) could have sent
to the door lock's. Now each login gets exactly the topics logins.json names
for it; once an acl_file exists, mosquitto refuses a login without a `user`
section everything, so a login in passwd that logins.json does not list is
said here, by name, and stays refused. No topic line stands before the first
`user` line (mosquitto would apply it to anonymous clients) and there is no
`pattern` line (it would apply to every login).

Usage: acl.py <acl path> <passwd path>. MQTT_USER from the environment.
Written atomically, 0600; the hook hands it to the broker's user."""
import json, os, sys

here = os.path.dirname(os.path.abspath(__file__))
acl, passwd = sys.argv[1], sys.argv[2]
logins = json.load(open(os.path.join(here, "logins.json")))["logins"]
user = os.environ["MQTT_USER"]

out = ["# rendered by laib (templates/mosquitto acl.py, #1286) from logins.json: deny by default"]
named = []
for name, rules in logins.items():
    name = name.replace("${MQTT_USER}", user)
    if not name or any(c.isspace() for c in name):
        sys.exit(f"logins.json: no usable login name {name!r}")
    named.append(name)
    out += ["", f"# {rules.get('wer', '')}".rstrip(), f"user {name}"]
    for access in ("read", "write", "readwrite"):
        for topic in rules.get(access, []):
            if not topic or any(c.isspace() for c in topic):
                sys.exit(f"logins.json: {name}: no usable topic {topic!r}")
            out.append(f"topic {access} {topic}")
if len(set(named)) != len(named):
    sys.exit(f"logins.json: a login twice: {named}")

with open(acl + ".tmp", "w") as f:
    os.chmod(acl + ".tmp", 0o600)
    f.write("\n".join(out) + "\n")
os.replace(acl + ".tmp", acl)

try:
    users = [l.partition(":")[0] for l in open(passwd).read().splitlines() if l.strip()]
except FileNotFoundError:
    users = []
for u in users:
    if u not in named:
        print(f"mosquitto: login {u} is in passwd but not in logins.json: the broker refuses it every topic (#1286)")
print(f"mosquitto acl rendered: {', '.join(named)}")
