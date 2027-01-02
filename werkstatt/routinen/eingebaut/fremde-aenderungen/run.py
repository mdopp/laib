#!/usr/bin/env python3
"""fremde-aenderungen: a stranger's change is read against the rules before it takes the owner's time (owner 2026-12-29:
„ein flow bei dem irgendwie agentisch … ein MR geprüft wird … Und erst am Ende mir zur Genehmigung vorlegt“), a Werkstatt
routine (ADR 0039 §5).

The reviewer and its rules are github.com/mdopp/blaupause, scripts/pruefer.py, taken fresh from main, which only the owner
and his agent change. It sends back what misses a rule and never approves. For a change that misses nothing this lays one
card that waits for the owner, once per state of the change. Nothing open by a stranger: nothing happens, no model is asked."""
import json, os, subprocess, sys, tempfile
from pathlib import Path

PROJEKTE = ["homes", "homes-android", "laib", "archiv", "gestaltung", "blaupause"]
REGELN = "https://github.com/mdopp/blaupause"
HERMES = os.environ.get("BRETT_HERMES") or "/usr/local/bin/hermes"
STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "werkstatt" / "fremde-aenderungen.json"


def befehl(*args, run=subprocess.run, ok=(0,), zeit=300):
    p = run(list(args), capture_output=True, text=True, timeout=zeit)
    if p.returncode not in ok:
        raise RuntimeError(f"{args[0]}: {(p.stderr or p.stdout).strip()[-300:]}")
    return p.stdout


def pruefen(ordner: str) -> list[dict]:
    """what came of every stranger's open change, project by project; one that GitHub does not answer for is a fault"""
    befehl("git", "clone", "--quiet", "--depth", "1", "--branch", "main", REGELN, ordner)
    alle = []
    for p in PROJEKTE:
        alle += json.loads(befehl(sys.executable, f"{ordner}/scripts/pruefer.py", f"mdopp/{p}", "--json", ok=(0, 1), zeit=1000) or '[{"wort": "not reviewed", "grund": "GitHub antwortet nicht", "projekt": "mdopp/%s", "nummer": 0}]' % p)
    return alle


def karte(x: dict) -> tuple[str, str]:
    url = f"https://github.com/{x['projekt']}/pull/{x['nummer']}"
    return f"Jemand schlägt etwas für {x['projekt'].split('/')[1]} vor", "\n\n".join([
        x["satz"] or "Der Prüfer hat keinen Satz dazu geschrieben.",
        "Alle festen Prüfungen sind grün, und der Prüfer fand keinen Verstoß gegen die Regeln. Er kann sich irren: Sieh kurz hinein, bevor du zustimmst.",
        f"Annehmen: {url}/files öffnen, „Review changes“ → „Approve“, dann auf der ersten Seite „Merge“. Ablehnen: dort „Close“.",
        "Tust du nichts, bleibt alles, wie es ist.",
        f"Titel des Vorschlags (fremder Text): {x['titel']}"])


def durchgang(pruefen=pruefen, befehl=befehl) -> dict:
    try:
        gelegt = json.loads(STATE.read_text())
    except (OSError, ValueError):
        gelegt = {}
    with tempfile.TemporaryDirectory() as d:
        alle = pruefen(d + "/blaupause")
    letzte, neu = "", 0
    for x in alle:
        wer = f"{x['projekt']}#{x['nummer']}"
        stand = x.get("stand") or x.get("grund")  # not reviewed: said once per reason, asked again every hour
        if not stand or gelegt.get(wer) == stand:
            continue
        if "grund" in x:
            befehl("laib", "note", "--kind", "watch", f"Fremde Änderung {wer}: nicht geprüft, {x['grund']}")
        else:
            titel, text = karte(x)
            letzte, neu = json.loads(befehl(HERMES, "kanban", "--board", "haus", "create", titel, "--body", text, "--initial-status", "blocked",
                                            "--idempotency-key", f"fremd:{wer}:{x['stand']}", "--created-by", "werkstatt", "--json"))["id"], neu + 1
        gelegt[wer] = stand
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_name(STATE.name + ".tmp")
        tmp.write_text(json.dumps(gelegt))
        os.replace(tmp, STATE)
    return {"karte": letzte, "neu": neu, "angesehen": len(alle)}


def main() -> int:
    try:
        print(json.dumps(durchgang(), ensure_ascii=False))
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        print(f"fremde-aenderungen: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
