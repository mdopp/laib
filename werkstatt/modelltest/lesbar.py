#!/usr/bin/env python3
"""Is a message written for a person? The machine half of the guide's skill schreib-fuer-menschen
(owner 2026-12-07: „Ich sterbe vor Langeweile und genervtheit wenn ich so etwas sehe.“).

befunde(text, frage) checks what a machine can say: „du“, not „Sie“; about four short lines; none of
our terms unexplained (the cold reader); no „Ich habe …“ narration; no raw prefix, no emoji; and for a question (a
block) its chips and what happens without an answer. Whether the first line names the effect, or a
message holds one decision, it cannot tell: that is the writer's own check.

Used by werkstatt modelltest (the art „menschen“, pruefen.py) and by hand:
`python3 lesbar.py [--frage] < text` prints each rule and exits 1 on a broken one."""
import json, re, sys

ZEILEN, WOERTER = 5, 90   # about four lines; a numbered list of two findings is fine
# words only someone inside the project knows (the cold reader, owner 2026-12-07); a word followed by „(“ is explained and allowed
FACHWORT = ("State", "Verb", "Verben", "Hand", "Hände", "Issue", "Issues", "PR", "Pull Request", "Relay", "Lane",
            "Triage", "kanban", "Diff", "Commit", "Merge", "Deploy", "Template", "Quadlet", "Token", "Endpoint",
            "Payload", "Inhaltsprüfung", "Kern", "Runner", "Session", "Prozess-ID", "tmux", "Pflicht", "Pflichten", "Laib",
            "Operator", "Werkstatt", "Auftragsbrett", "Inbox", "Freigabe-Karte")
_FACHWORT = re.compile(r"(?<![\w-])(%s)(?![\w-])(?!\s*\()" % "|".join(map(re.escape, FACHWORT)))
_SIE = re.compile(r"\b(Sie|Ihr|Ihre|Ihren|Ihrem|Ihrer)\b")
_SATZANFANG = re.compile(r"(^|[.!?:;„\"(\n]|\s[-–])\s*$")
_SIE_IMMER = re.compile(r"\b(Ihnen|haben Sie|können Sie|möchten Sie|wollen Sie|würden Sie|sind Sie)\b")
_WAHL = re.compile(r"(?i)^\s*wahl:\s*(\[.*\])\s*$")
_NICHTS = re.compile(r"(?i)wenn du nichts (tust|machst|sagst)|ohne (deine )?antwort|wenn du nicht antwortest")
_ICH = re.compile(r"(?i)\bich (habe|hab)\b")
_ROH = re.compile(r"^\s*(BLOCKED|ERROR|Fehler|Error|FAILED)\s*:", re.M)
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50]")
_CODE = re.compile(r"`[^`]+`|(?<![\w.])/[\w.-]+/[\w./-]+|#\d{3,}")
_URL = re.compile(r"https?://\S+")


def wahl_aus(text: str):
    """(the text without a last line `wahl: [...]`, its two to five choices or None), as Homes reads it"""
    lines = text.rstrip().split("\n")
    m = _WAHL.match(lines[-1]) if lines else None
    try:
        w = json.loads(m.group(1)) if m else None
    except ValueError:
        w = None
    if isinstance(w, list) and 2 <= len(w) <= 5 and all(isinstance(x, str) and x.strip() for x in w):
        return "\n".join(lines[:-1]), w
    return text, None


def siezt(text: str) -> bool:
    """„Sie“ or „Ihr…“ in the middle of a sentence (at its start it may be „sie“, they), or a form that is
    always the polite one"""
    if _SIE_IMMER.search(text):
        return True
    return any(not _SATZANFANG.search(text[:m.start()]) for m in _SIE.finditer(text))


def befunde(text: str, frage: bool = False, wahl=None) -> dict:
    """each rule the machine can check → kept (True) or broken (False); frage: the message asks him
    (a block); wahl: choices the lane carries outside the text (Hermes' metadata, the Claude lane's field)"""
    rumpf, eigene = wahl_aus(text or "")
    ohne_url = _URL.sub("", rumpf)
    zeilen = [z for z in rumpf.splitlines() if z.strip()]
    erg = {
        "du, nicht Sie": not siezt(ohne_url),
        f"höchstens {ZEILEN} Zeilen und {WOERTER} Wörter": 0 < len(zeilen) <= ZEILEN and len(rumpf.split()) <= WOERTER,
        "keine Fachwörter, Pfade, Befehle oder Nummern": not _FACHWORT.search(ohne_url) and not _CODE.search(ohne_url),
        "kein „Ich habe …“": not _ICH.search(rumpf),
        "kein roher Vorsatz, kein Emoji": not _ROH.search(rumpf) and not _EMOJI.search(rumpf),
    }
    if frage:
        w = eigene or wahl
        erg["zwei bis drei Antworten (wahl)"] = isinstance(w, list) and 2 <= len(w) <= 4
        erg["sagt, was ohne ihn passiert"] = bool(_NICHTS.search(rumpf))
    return erg


def punkte(text: str, frage: bool = False, wahl=None) -> float:
    erg = befunde(text, frage, wahl)
    return sum(erg.values()) / len(erg)


if __name__ == "__main__":
    erg = befunde(sys.stdin.read(), frage="--frage" in sys.argv[1:])
    for regel, ok in erg.items():
        print(("ok    " if ok else "FEHLT ") + regel)
    sys.exit(0 if all(erg.values()) else 1)
