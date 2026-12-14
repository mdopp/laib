#!/usr/bin/env python3
"""`werkstatt-wecken` (owner's audit 2026-12-14, point 1): a card that waits for the owner's tap in the Inbox goes
back to work once he decided, and measures again.

Before, a card woke only when the owner wrote on it (claudelane.wake), and `laib-app ship` stopped at „wartet auf
den Tipp“: after the approve nothing looked whether the page ran. Now a card's `laib propose` and `laib repair` note
the Inbox card's number in the card's folder (the Werkstatt's `laib`, werkstatt-fertig's .vorschlaege.jsonl), and
„fertig“ does not end a card while one of them waits (werkstatt-fertig's entscheiden: it blocks instead). This pass,
dev's, every minute: each blocked card of the Auftragsbrett, of either lane, that filed an Inbox card which was
decided after the card blocked — carried out on the box (effective, no effect, rolled back), rejected or gone stale
— gets one comment that says so in plain German, and is unblocked: its lane works it again (the lane qwen through
Hermes' dispatcher, the Claude lane's runner resumes its session with that comment), and the worker measures what it
built (`laib-app ship <name>` again: the route check; `laib-app look`; its pruefe.py, which the runner runs once more
before the card may close). An approved card that is not carried out yet still waits.

Nothing of the worker's runs here: dev never runs a card's pruefe.py (a worker wrote it; dev's keys are not its).
Each Inbox card wakes its card once (the state file); a card blocked again after that waits for the next decision or
the owner's word. Stdlib only.

  werkstatt-wecken            one pass; prints the cards it woke, one per line
  werkstatt-wecken --json     the same as JSON
"""
import json, os, subprocess, sys
from pathlib import Path

HERMES = os.environ.get("BRETT_HERMES") or "hermes"
BOARD = os.environ.get("HERMES_KANBAN_BOARD") or "haus"
HOME = os.environ.get("HERMES_KANBAN_HOME") or "/auftragsbrett"
LAIB = os.environ.get("WERKSTATT_WECKEN_LAIB") or "laib"
STAND = os.environ.get("WERKSTATT_WECKEN_STAND") or os.path.expanduser("~/.local/state/werkstatt-wecken.json")
VORSCHLAEGE = ".vorschlaege.jsonl"     # werkstatt-fertig's name for it
AUTHOR = "werkstatt"
ENTSCHIEDEN = {"effective", "applied", "no-effect", "rolled-back"}


def hermes(*args, run=subprocess.run):
    env = dict(os.environ, HERMES_KANBAN_HOME=HOME)
    p = run([HERMES, "kanban", "--board", BOARD, *args], capture_output=True, text=True, env=env, timeout=120)
    if p.returncode != 0:
        raise RuntimeError("hermes kanban %s: %s" % (args[0], (p.stderr or p.stdout).strip()[-300:]))
    return p.stdout


def workspaces_root():
    root = Path(HOME) / "kanban" if BOARD == "default" else Path(HOME) / "kanban" / "boards" / BOARD
    return os.environ.get("HERMES_KANBAN_WORKSPACES_ROOT") or str(root / "workspaces")


def ordner(task):
    """the card's folder: its own path, else the board's scratch folder named after it"""
    return task.get("workspace_path") or os.path.join(workspaces_root(), str(task.get("id")))


def nummern(ws):
    out = []
    try:
        with open(os.path.join(ws, VORSCHLAEGE), encoding="utf-8") as f:
            for z in f:
                try:
                    n = int(json.loads(z).get("id"))
                except (ValueError, TypeError, AttributeError):
                    continue
                if n > 0 and n not in out:
                    out.append(n)
    except OSError:
        pass
    return out


def zeit(v):
    """an Inbox time (RFC 3339) as epoch seconds; 0 when there is none"""
    if not v or str(v).startswith("0001-"):
        return 0.0
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def entschieden(c):
    """(when, the sentence for the card) once the Inbox card is decided and, if approved, carried out; else None"""
    nr, status, outcome = c.get("id"), c.get("status"), c.get("outcome") or ""
    wann = zeit(c.get("settled")) or zeit(c.get("decided"))
    if status == "rejected":
        grund = (c.get("rejectReason") or "").strip()
        return wann, (f"Du hast Karte #{nr} in der Inbox abgelehnt" + (f": „{grund}“" if grund else "") +
                      ". Die Werkstatt richtet sich danach und meldet sich hier.")
    if status == "stale":
        grund = (c.get("staleReason") or "").strip()
        return wann, (f"Karte #{nr} ließ sich nicht mehr anwenden" + (f" ({grund[:160]})" if grund else "") +
                      ". Die Werkstatt sieht nach, woran es lag, und meldet sich hier.")
    if status != "approved" or outcome not in ENTSCHIEDEN:
        return None
    if outcome == "rolled-back":
        grund = (c.get("because") or "").strip()
        return wann, (f"Du hast Karte #{nr} freigegeben, aber die Box hat die Änderung wieder zurückgenommen" +
                      (f": {grund[:160]}" if grund else "") + ". Die Werkstatt sieht nach, woran es lag.")
    return wann, (f"Du hast Karte #{nr} freigegeben, und die Box hat sie umgesetzt. Die Werkstatt arbeitet jetzt "
                  "weiter und prüft, ob es wirklich wirkt; erst dann ist dieser Auftrag fertig.")


def blockiert_seit(show):
    for e in reversed(show.get("events") or []):
        if e.get("kind") in ("blocked", "block_loop_detected"):
            return float(e.get("created_at") or 0)
    return 0.0


def inbox(run=subprocess.run):
    p = run([LAIB, "inbox", "--all", "--limit", "0"], capture_output=True, text=True, timeout=120)
    got = json.loads(p.stdout)
    items = got if isinstance(got, list) else (got.get("proposals") or []) if isinstance(got, dict) else []
    return {int(c["id"]): c for c in items if isinstance(c, dict) and isinstance(c.get("id"), int)}


def stand_lesen(pfad=STAND):
    try:
        with open(pfad) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def stand_schreiben(d, pfad=STAND):
    os.makedirs(os.path.dirname(pfad) or ".", exist_ok=True)
    with open(pfad + ".tmp", "w") as f:
        json.dump(d, f)
    os.replace(pfad + ".tmp", pfad)


def wecken(hermes=hermes, inbox=inbox, pfad=STAND):
    """one pass: [(card, [Inbox numbers])] woken. The Inbox is read only when a blocked card filed something."""
    karten = json.loads(hermes("list", "--status", "blocked", "--json") or "[]") or []
    wartende = [(t, nummern(ordner(t))) for t in karten if isinstance(t, dict) and t.get("id")]
    wartende = [(t, n) for t, n in wartende if n]
    if not wartende:
        return []
    box, d, geweckt = inbox(), stand_lesen(pfad), []
    for task, ns in wartende:
        kid = str(task["id"])
        schon = set(d.get(kid) or [])
        neu = [(n, *e) for n in ns if n not in schon and n in box and (e := entschieden(box[n]))]
        if not neu:
            continue
        show = json.loads(hermes("show", kid, "--json") or "{}") or {}
        seit = blockiert_seit(show)
        neu = [x for x in neu if x[1] >= seit or not x[1]]
        if not neu:
            continue
        hermes("comment", kid, " ".join(x[2] for x in neu), "--author", AUTHOR)
        hermes("unblock", kid)
        d[kid] = sorted(schon | {x[0] for x in neu})
        stand_schreiben(d, pfad)
        geweckt.append((kid, [x[0] for x in neu]))
    return geweckt


def main(argv):
    try:
        geweckt = wecken()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
        print("werkstatt-wecken: %s" % e, file=sys.stderr)
        return 1
    if "--json" in argv:
        print(json.dumps([{"karte": k, "inbox": n} for k, n in geweckt]))
    else:
        for k, n in geweckt:
            print("%s geweckt: Inbox %s entschieden" % (k, ", ".join("#%d" % x for x in n)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
