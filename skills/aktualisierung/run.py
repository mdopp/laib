"""aktualisierung: the week's updates (#287, #376, #528, #368).

Moved out of the Operator's Go (operator/loop.go patches, #839). The script
reads laib updates; it proposes itself, once while open, a value a status finding offers (Home
Assistant's extensions and, as its own value, HA_FIRMWARE, the device
firmware it can install) and a new host image; firmware HA cannot install,
minor versions and registry errors go into the note for a human. The model sees the patch
versions and weighs which are worth proposing; check() lets it propose only
those, exactly as offered. Laib's own update is self-update.sh's (#547); a
new digest is the nightly versionen's (ADR 0034).

A Pflicht since ADR 0039: SKILL.md holds its name, its time
(metadata.trigger, Saturday 10:00) and the model's text; its fixed rules are
RULES below, read by the Operator, never by the kernel and never by the model.
"""

import re

import laibskill
from laibskill import field, first_line

# The rules (ADR 0039, formerly skill.yml's fields): the tools the Operator
# offers of what the kernel granted (allowed-tools ∩ the hand ops; this is a
# second fence, it narrows, never grants), at most
# three proposals from the model, only the patch values (#376: the runner
# offers only those, refuses any other proposal and puts the minor versions
# and the registry errors into the note for a human), the model judges what
# the script prepared (#839) and the session's output is proposals.
RULES = {"tools": ["updates", "propose", "note", "inbox", "diag"], "limits": {"propose": 3},
         "updates": "patch", "modell": "urteil", "output": "propose"}

# a status finding's fix that is one value proposal (#528), filed as it stands:
# Home Assistant's check names the extensions to install this way
OFFER_FIX = re.compile(r"^laib propose --set services/([a-z0-9-]+)/values\.yml:([A-Z][A-Z0-9_]*)=(\S+)$", re.ASCII)


def run(s):
    s.offers = {}
    r = s.call("laib_updates")
    ups = r.json()
    if not isinstance(ups, list):
        return idle(s, "Aktualisierungen nicht lesbar: " + first_line(r.text) + ".")
    h = []
    inbox = s.call("laib_inbox").json()
    open_reasons = {field(p, "reason") for p in inbox} if isinstance(inbox, list) else set()

    def propose(what, **args):
        if args["reason"] in open_reasons:
            h.append(f"{what}: der Vorschlag ist noch offen.")
            return
        r = s.call("laib_propose", **args)
        h.append(f"{what} ließ sich nicht vorschlagen: {first_line(r.text)}." if r.error else f"{what} vorgeschlagen, für einen Menschen.")

    findings = s.call("laib_diag").json()
    for f in findings if isinstance(findings, list) else []:
        svc, detail, m = field(f, "service"), field(f, "detail"), OFFER_FIX.match(field(f, "fix"))
        if field(f, "probe") == "status" and m and m.group(1) == svc:
            propose(f"{svc}: {detail}", reason=f"{svc}: {detail}", service=m.group(1), key=m.group(2), value=m.group(3))
        elif field(f, "probe") == "status" and detail.startswith("Firmware: ") and detail.endswith("(nur gemeldet)"):
            h.append(f"{svc}: {detail}.")
    listed = ["Patch-Versionen, die du vorschlagen kannst:"]
    for u in ups:
        svc, key, image, cur, patch = (field(u, k) for k in ("service", "key", "image", "current", "patch"))
        if svc == "laib":
            continue
        if svc == "host" and patch:
            # the host image (#368): proposed here, a human approves
            diff = f"--- a/host/image\n+++ b/host/image\n@@ -1,2 +1,2 @@\n # tag: {key}\n-{image}@{cur}\n+{image}@{patch}\n"
            r = s.call("laib_propose", reason=f"Host-Image {key}: {cur} → {patch}", patch=diff)
            h.append(f"Host-Image {key} → {patch} ließ sich nicht vorschlagen: {first_line(r.text)}." if r.error else f"Host-Image {key} → {patch} vorgeschlagen, für einen Menschen.")
            continue
        if patch:
            # with its digest when the registry names one: a patch keeps the value pinned (ADR 0034, #1130)
            value = image + ":" + patch + ("@" + field(u, "patchDigest") if field(u, "patchDigest") else "")
            s.offers[svc + " " + key] = value
            listed.append(f"- service {svc}, key {key}, value {value} (jetzt {cur})")
        if field(u, "minor"):
            h.append(f"{svc}: Minor-Version {field(u, 'minor')} (jetzt {cur}) für einen Menschen.")
        if field(u, "error"):
            h.append(f"{svc}: Registry nicht lesbar ({field(u, 'error')}).")
    if not s.offers:
        return idle(s, " ".join(h))
    return laibskill.done(context="\n".join(listed) + "\n", human=" ".join(h), checks=["laib_propose"])


def idle(s, human):
    note = ("Keine Patch-Versionen zum Vorschlagen. " + human).strip()
    s.call("laib_note", kind="watch", text=note)
    return laibskill.done(outcome="idle", note=note)


def check(s, tool, args):
    v = args.get("value")
    if not isinstance(v, str) or not v or s.offers.get(f"{args.get('service', '')} {args.get('key', '')}") != v:
        return "vorschlagen kannst du nur die Patch-Versionen oben, service, key und value genau so"
    return ""
