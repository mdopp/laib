"""vorfall: an incident's first aid, before the model (#792).

Moved out of the Operator's Go (operator/vorfall.go firstAid, #839). An
incident a look opened (trigger.opened) gets its first steps without a
model: each service's last log line, the restart diag offers where it is
granted, and whether it is still red; then one note in German says what it
saw and did, and what comes next. Nothing red any more: the session ends
green, no model. Still red: the model gets the incident, with what was done
(trigger.done); the trigger goes back to the runner marked aided, so a
replay from the queue does not restart again and an escalation says what was
seen. A red the kernel posted, or one aided already, goes to the model as it
came. #861: a lesson the owner let in for the incident's finding is named
in the note with its fix, and handed back as used. #978: the log line is
the service's last real error (skills/lib/logzeilen.py, as the log review
tells one), read from laib logs' {unit: lines}, not its JSON's last line.

A Pflicht since ADR 0039: SKILL.md holds its name, its time (the event rot) and the
model's text; its fixed rules are RULES below.

#1585 (owner 2026-12-14): a restart only where a finding says it helps. A finding
declares it as its repair ["restart", <service>] (diag: a unit failed, health red, a
check unmeasured past its grace; a status file's own, e.g. the Werkstatt's sessions all
unreachable). The script stays and vets the model's laib_restart (check below): a
service no current finding offers a restart for — a parity, configuration, login or
permission finding — is not restarted, and the model is told to escalate once with
the reason. On 2026-12-14 the model restarted the Werkstatt for a parity finding.
"""

import json
from datetime import datetime, timedelta, timezone

import laibskill
from laibskill import field, first_line
from lib import logzeilen

# The rules (ADR 0039, formerly skill.yml's fields), the Operator's, never the kernel's or the model's:
# repair and wahl only propose (#858); a capable model also looks inside, at the journal and the plan (#286).
RULES = {"tools": ["diag", "logs", "inspect", "restart", "propose", "repair", "wahl", "escalate", "note"], "more": ["look", "read", "journal", "plan", "apply", "planned"],
         "modell": "frei", "output": "note"}

WAIT = timedelta(minutes=30)  # the runner's incidentWait: still red then, it escalates


def services(tr):
    """The incident's services: its own and the ones to restart, at most three."""
    out = []
    for svc in [field(tr, "service")] + list(field(tr, "restart", []) or []):
        if svc and svc not in out:
            out.append(svc)
    return out[:3]


def still_red(s, svcs):
    """Which of svcs diag shows red now, and diag's findings; (None, None) when diag cannot be read."""
    r = s.call("laib_diag")
    try:
        fs = json.loads(r.text) if not r.error else None
    except ValueError:
        fs = None
    if not isinstance(fs, list):
        return None, None
    return sorted({field(f, "service") for f in fs if field(f, "severity") == "rot" and field(f, "service") in svcs}), fs


def lessons_for(tr, lessons):
    """The owner's lessons for the incident's findings (#861): per finding
    its fix in one line — the condensed lesson's Lösung, or what helped."""
    out = {}
    for text in lessons or []:
        lines = (text or "").splitlines()
        finding = lines[0][len("# Lehre: "):] if lines and lines[0].startswith("# Lehre: ") else ""
        if finding in (tr.get("finding") or []):
            fix = [x.lstrip("- ").strip() for x in lines if x.lstrip("- ").startswith(("Lösung:", "Was half:"))]
            out[finding] = fix[0] if fix else ""
    return out


def offered(s, tr, findings=None):
    """The services the model may restart: the incident's own restarts and every service a current finding
    offers one for (repair ["restart", svc]), but for a failed timer job, which a restart does not run; diag read once, when restart is granted at all."""
    granted = s.skill.get("granted") or []
    out = set(field(tr, "restart", []) or [])
    if "restart" in granted and "diag" in granted:
        if findings is None:
            r = s.call("laib_diag")
            findings = r.json() if isinstance(r.json(), list) else []
        out |= {f["repair"][1] for f in findings if isinstance(f, dict) and not f.get("helfer") and isinstance(f.get("repair"), list)
                and len(f["repair"]) == 2 and f["repair"][0] == "restart"}
    return sorted(out)


def check(s, tool, args):
    """The model's laib_restart (#1585): only where a finding says a restart helps."""
    args = args or {}
    svc = str(args.get("service") or next(iter(str(args.get("args") or "").split()), ""))   # typed, or the old one string
    if tool != "laib_restart" or svc in getattr(s, "restartable", []):
        return ""
    return (f"kein Neustart von {svc or 'diesem Dienst'}: kein Befund sagt, dass ein Neustart hilft (laib diag bietet "
            "keinen an). Ein Neustart hilft nur, wenn der Dienst nicht läuft, hängt oder nach dem Start nicht verbunden "
            "ist; ein Befund zu Parität, Einstellung, Anmeldung oder Rechten bleibt danach, wie er ist. Schlag die "
            "Änderung vor (propose), oder eskaliere einmal mit diesem Grund (escalate), dann die Notiz.")


def to_model(s, tr, findings=None, **done):
    """Hands the incident to the model, the script staying to vet its restarts."""
    s.restartable = offered(s, tr, findings)
    return laibskill.done(checks=["laib_restart"], **done)


def run(s):
    tr = dict(s.trigger)
    if not tr.get("opened") or tr.get("aided"):
        return to_model(s, tr)
    granted = s.skill.get("granted") or []
    svcs, saw, done = services(tr), [], []
    for svc in svcs:
        if "logs" in granted:
            r = s.call("laib_logs", service=svc, since="1h")  # {unit: lines}: its last real error, else its last line
            line = "" if r.error else logzeilen.last_error(r.json()) if isinstance(r.json(), dict) else r.text.strip().split("\n")[-1][:200]
            if line:
                saw.append(f"{svc}: „{line}“")
        if "restart" in granted and svc in (tr.get("restart") or []):
            r = s.call("laib_restart", service=svc)
            green = field(r.json(), "green", None)  # {checks, green}; a refusal or an error is text
            done.append(f"{svc} neu gestartet ({'grün' if green is True else 'rot' if green is False else first_line(r.text or 'ohne Antwort')})")
    tr.update(aided=True, saw=" ".join(saw), done=", ".join(done) or "Logs gelesen")
    red, findings = still_red(s, svcs) if done and "diag" in granted else (None, None)
    fixed = red == []
    now = laibskill.when(s.now) or datetime.now(timezone.utc)
    # for a person first (what is broken, what was tried, what comes next), the evidence last
    text = f"Vorfall {now:%H:%M}: {field(tr, 'sagt') or field(tr, 'detail') + '.'}"
    if tr.get("vorher"):
        text += f" Das ist nicht neu: {tr['vorher']}."
    if done:
        text += f" Schon versucht: {tr['done']}."
    taught = lessons_for(tr, s.data.get("lessons"))
    for finding, fix in taught.items():
        text += f" Lehre zu {finding}: {fix or 'liegt vor'}."
    if fixed:
        text += " Danach ist nichts davon mehr rot, du musst nichts tun."
    else:
        text += f" Als Nächstes sucht der Operator die Ursache, du musst gerade nichts tun; findet er bis {now + WAIT:%H:%M} keine Hilfe, gibt er den Fall einmal weiter."
    if field(tr, "sagt"):
        text += f" Befund: {field(tr, 'detail')}."
    text += f" Im Log: {tr['saw']}." if saw else ""
    s.call("laib_note", kind="incident", text=text)
    if fixed:
        return laibskill.done(outcome="green", note=text, trigger=tr, lessons=list(taught))
    return to_model(s, tr, findings, trigger=tr, lessons=list(taught))
