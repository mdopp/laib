#!/usr/bin/env python3
"""`werkstatt-fertig` (laib#1566 §5): a card is done when its „Fertig, wenn …“ is measured, and a worker keeps
going until it is. The owner, 2026-12-13: „Warum arbeitest du nicht in einer Schleife weiter bis du das Problem
gelöst hast?“

The card's brief says „Fertig, wenn …“ in words; its machine form is `pruefe.py` in the card's folder, the
convention the model test and ADR 0040's gate already use: exit 0 only when every point holds, and one line
per point, „ok: <Satz>“ or „fehlt: <Satz>“ (the skill these-log-auswertung: the thesis first, then the program
tells). Every run is a line in the folder's `.pruefungen.jsonl` ({zeit, gruen, ok, fehlt}), the log the routing
reads for progress (a green line) and the calibration for the last verdict.

  werkstatt-fertig [pruefen] [--ordner D]   runs D/pruefe.py (D: $HERMES_KANBAN_WORKSPACE, else here) and
                                            notes it; exit 0 green, 1 red, 9 no pruefe.py
  werkstatt-fertig stand [--ordner D] [--json]
                                            the checks so far: how many, the last verdict, what is missing
  werkstatt-fertig vorlage                  a pruefe.py to start from

THE LOOP LIVES IN THE RUNNERS, NOT IN THE PROMPT (laib CLAUDE.md rule 1). The lane qwen's plugin
(brett_kontext.tor) and the Claude lane's runner (claudelane.work) call entscheiden() when the worker says
„fertig“: the card's check runs, and a red one does not end the card. The worker is told what is missing and
goes on, up to VERSUCHE times it said „fertig“ while red in this run (the checks it runs on its way do not
count); then it stops and asks the owner what he decides, saying what
it tried. A card whose brief says „Fertig, wenn“ but has no check is asked once to write one (or to say how it
checked). Melder turns each new check into a „Zwischenstand“ on the card while the worker runs, so the owner
sees the progress without waiting for the end. A model test's card runs without it (its measurement compares
with earlier runs).

DONE ONLY WITH PROOF (laib#1566 §5 everywhere, not only the Werkstatt's own check of #1563): when the worker
says „fertig“, the runner runs the card's check once more, right then, and its closing note carries the command and
what it said („Geprüft: python3 pruefe.py, eben erneut gelaufen: grün, 2 von 2 Punkten …“). A card with no check
closes only with „Nicht gemessen: …“ in its note, in those words; a card whose brief says „Fertig, wenn“, or that
filed a card in the Inbox, is asked once to write one first.

NOT DONE WHILE THE INBOX DECIDES (owner's audit 2026-12-14, point 1): `laib propose` and `laib repair` from a card
note the Inbox card's number in the card's folder (`.vorschlaege.jsonl`, written by the Werkstatt's `laib`, so
`laib-app ship`'s card is there too). While one of them waits for the owner's tap, „fertig“ does not end the card: it
blocks, saying what it waits for, and werkstatt-wecken (dev's pass, wecken.py) gives it back to its lane once the
Inbox decided; the worker then measures again (the route, the page, its pruefe.py) and only a green check ends it.

The card's logbook (laib#1565): a command that does something a person must be able to trace on the card — a
Claude session restarted (`werkstatt sitzungen neu`), a change measured live (`laib-app live`) — writes one
line to the folder's `.karte.jsonl` ({zeit, text}, eintragen()); the Melder hands each new line to the runner,
which puts it on the card at once, in both lanes, as it does the interim reports. A command outside a card
($HERMES_KANBAN_WORKSPACE unset) writes nothing.

Stdlib only; a failure here never stops a worker (the callers catch it).
"""
import json, os, re, subprocess, sys, time
from pathlib import Path

LOG = ".pruefungen.jsonl"
LOGBUCH = ".karte.jsonl"                                   # lines a command writes for the card (laib#1565)
PRUEFE = "pruefe.py"
VORSCHLAEGE = ".vorschlaege.jsonl"                         # the Inbox cards this card filed (laib, in the Werkstatt)
LAIB = os.environ.get("WERKSTATT_FERTIG_LAIB") or "laib"
GEFRAGT = ".pruefung-gefragt"                              # asked once in this run for a check
PRUEF_S = 180                                              # the longest one check may run
VERSUCHE = int(os.environ.get("BRETT_FERTIG_VERSUCHE") or 3)   # red „fertig“ in one run, then the owner decides (rule 6)
MELDE_S = 90                                               # the shortest gap between two interim reports
PUNKT = re.compile(r"^\s*(ok|erfüllt|fehlt|nicht erfüllt|rot)\s*[:–-]\s*(.+?)\s*$", re.I)
FERTIG_WENN = re.compile(r"(?im)^[\s>*_#-]*fertig,?\s+wenn\b")
VORLAGE = '''#!/usr/bin/env python3
"""Die Prüfung dieser Karte: „Fertig, wenn …“ als Programm. Je Punkt eine Zeile „ok: …“ oder „fehlt: …“,
Exit 0 nur, wenn alles erfüllt ist. Erst schreiben, dann bauen: am Anfang ist sie rot."""
import subprocess, sys

punkte = []


def punkt(satz, erfuellt):
    punkte.append(erfuellt)
    print(("ok: " if erfuellt else "fehlt: ") + satz)


# Beispiel: die Seite antwortet und zeigt keinen Fehler in der Konsole
r = subprocess.run(["laib-app", "look", "https://example.invalid", "--phone"], capture_output=True, text=True)
punkt("Die Seite lädt ohne Fehler auf dem Handy", r.returncode == 0)

sys.exit(0 if all(punkte) else 1)
'''


def ordner(env=os.environ) -> str:
    return env.get("HERMES_KANBAN_WORKSPACE") or os.getcwd()


def eintragen(text: str, env=os.environ, now: float | None = None) -> bool:
    """one line for the card's logbook; False outside a card or when it cannot be written"""
    ws = env.get("HERMES_KANBAN_WORKSPACE") or ""
    if not ws or not os.path.isdir(ws) or not text:
        return False
    try:
        with open(os.path.join(ws, LOGBUCH), "a", encoding="utf-8") as f:
            f.write(json.dumps({"zeit": time.time() if now is None else now, "text": str(text)[:2000]}, ensure_ascii=False) + "\n")
        return True
    except OSError:
        return False


def laeufe(ws: str, datei: str = LOG) -> list:
    """the folder's checks so far (or another of its JSON-lines files), oldest first; lines that are not JSON
    objects are skipped"""
    out = []
    try:
        with open(os.path.join(ws, datei), encoding="utf-8") as f:
            for z in f:
                try:
                    d = json.loads(z)
                except ValueError:
                    continue
                if isinstance(d, dict):
                    out.append(d)
    except OSError:
        pass
    return out


def lesen(text: str, code: int) -> dict:
    """a check's output as its verdict and its points; red without a „fehlt“ line says only that"""
    ok, fehlt = [], []
    for z in (text or "").splitlines():
        m = PUNKT.match(z)
        if m:
            (ok if m.group(1).lower() in ("ok", "erfüllt") else fehlt).append(m.group(2)[:160])
    return {"gruen": code == 0, "ok": ok[:20], "fehlt": fehlt[:20]}


def notieren(ws: str, zeile: dict) -> None:
    with open(os.path.join(ws, LOG), "a", encoding="utf-8") as f:
        f.write(json.dumps(zeile, ensure_ascii=False) + "\n")


def messen(ws: str, run=subprocess.run, timeout: float = PRUEF_S, von: str = "werkstatt-fertig") -> dict | None:
    """runs the folder's pruefe.py once and notes it; None when the folder has none. A check that notes itself
    (the model test's) is not noted twice, except by the gate (von "fertig"), whose lines the budget counts."""
    if not ws or not os.path.isfile(os.path.join(ws, PRUEFE)):
        return None
    vorher = len(laeufe(ws))
    try:
        p = run(["python3", PRUEFE], cwd=ws, capture_output=True, text=True, timeout=timeout)
        text, code = (p.stdout or "") + "\n" + (p.stderr or ""), p.returncode
    except subprocess.TimeoutExpired:
        text, code = f"fehlt: Die Prüfung hat in {int(timeout)} Sekunden nicht geantwortet", 1
    except OSError as e:
        text, code = f"fehlt: Die Prüfung startet nicht ({e.strerror or e})", 1
    zeile = dict(zeit=time.time(), von=von, **lesen(text, code))
    if von == "fertig" or len(laeufe(ws)) == vorher:   # the gate's line always: the budget counts it
        notieren(ws, zeile)
    return zeile


def seit(ws: str, t: float) -> list:
    return [z for z in laeufe(ws) if float(z.get("zeit") or 0) >= t]


def will_messen(brief: str) -> bool:
    """the brief names its done-condition („Fertig, wenn …“)"""
    return bool(FERTIG_WENN.search(brief or ""))


def fehlt_text(z: dict) -> str:
    f = z.get("fehlt") or []
    return "; ".join(f[:3]) + (f" und {len(f) - 3} weitere" if len(f) > 3 else "") if f else "die Prüfung sagt nicht, was"


# what the worker reads when it said „fertig“ too early; the last sentence is its lane's way to ask
OHNE = ("Noch nicht abgeschlossen: {warum}, aber im Arbeitsordner gibt es keine Prüfung. "
        "Schreib pruefe.py, das genau das misst (je Punkt eine Zeile „ok: …“ oder „fehlt: …“, Exit 0 nur, wenn alles "
        "erfüllt ist; eine Vorlage gibt werkstatt-fertig vorlage), lass es mit werkstatt-fertig laufen und schließ erst "
        "ab, wenn es grün ist. Lässt es sich nicht mit einem Programm messen, {nochmal}")
WEITER = ("Nicht abgeschlossen: die Prüfung (pruefe.py) ist rot, Versuch {n} von {max}. Es fehlt: {fehlt}. Mach "
          "weiter: versuch einen anderen Weg, prüf mit werkstatt-fertig und schließ erst ab, wenn sie grün ist. "
          "Brauchst du eine Entscheidung des Admins, {fragen}")
STOPP = ("Nicht abgeschlossen: die Prüfung (pruefe.py) ist nach {n} Versuchen noch rot. Es fehlt: {fehlt}. Hör jetzt "
         "auf und {stopp}")
WARTET = ("Nicht abgeschlossen: {karten} in der Inbox {wartet} noch auf die Freigabe des Besitzers. Schließ die Karte "
          "nicht ab: {warten} Sobald er entschieden hat, gibt die Werkstatt dir die Karte von selbst zurück; dann prüfst "
          "du, ob es wirkt (laib-app ship oder laib-app check, laib-app look, werkstatt-fertig), und schließt erst ab, "
          "wenn die Prüfung grün ist.")
SPUR = {
    "qwen": {"nochmal": "ruf kanban_complete noch einmal und sag im Satz, wie du es geprüft hast.",
             "fragen": "frag ihn mit kanban_block (feste Möglichkeiten als wahl).",
             "stopp": "frag den Admin mit kanban_block: was du versucht hast, was noch fehlt und was er entscheiden "
                      "soll (wahl).",
             "warten": "blockiere sie mit kanban_block und sag ihm in einem Satz, was seine Freigabe bewirkt."},
    "claude": {"nochmal": "antworte noch einmal mit ergebnis fertig und sag im Text, wie du es geprüft hast.",
               "fragen": "antworte mit ergebnis frage (feste Möglichkeiten in wahl).",
               "stopp": "antworte mit ergebnis frage: was du versucht hast, was noch fehlt und was der Admin "
                        "entscheiden soll (wahl).",
               "warten": "die Werkstatt hält sie offen, bis er entschieden hat."},
}
# the worker may end the card: the closing note gets the second part (the proof, or that nothing measured it)
DURCH = ("gruen", "ungeprueft")


def vorschlaege(ws: str) -> list[int]:
    """the Inbox cards this card filed, in order, each once (`laib propose` and `laib repair` from the card)"""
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


def merken(ws: str, nr: int, verb: str = "propose") -> None:
    """one Inbox card this card filed (laibctl calls it after a propose or repair)"""
    if ws and nr > 0 and os.path.isdir(ws):
        with open(os.path.join(ws, VORSCHLAEGE), "a", encoding="utf-8") as f:
            f.write(json.dumps({"id": nr, "verb": verb, "zeit": time.time()}) + "\n")


def inbox(run=subprocess.run, laib: str = LAIB) -> dict | None:
    """the Inbox's cards by number (`laib inbox --all`), None when it cannot be read"""
    try:
        p = run([laib, "inbox", "--all", "--limit", "0"], capture_output=True, text=True, timeout=120)
        got = json.loads(p.stdout)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return None
    items = got if isinstance(got, list) else (got.get("proposals") or []) if isinstance(got, dict) else []
    return {int(c["id"]): c for c in items if isinstance(c, dict) and isinstance(c.get("id"), int)}


def wartend(c: dict) -> bool:
    """an Inbox card that still waits: open, or approved and not yet carried out on the box"""
    return c.get("status") == "open" or (c.get("status") == "approved" and c.get("outcome") in (None, "", "waiting"))


def offene(ws: str, run=subprocess.run) -> list[int]:
    """the cards this card filed that still wait for the owner; [] also when the Inbox cannot be read"""
    nummern = vorschlaege(ws)
    if not nummern:
        return []
    karten = inbox(run) or {}
    return [n for n in nummern if n in karten and wartend(karten[n])]


def beleg(z: dict) -> str:
    """the closing note's proof: the command, that it ran just now, and what it said"""
    ok = z.get("ok") or []
    punkte = f", {len(ok)} von {len(ok)} Punkten erfüllt: " + "; ".join(ok[:4]) + (f" und {len(ok) - 4} weitere" if len(ok) > 4 else "") if ok else ""
    return f"Geprüft: python3 {PRUEFE} (werkstatt-fertig), eben vor dem Abschluss erneut gelaufen: grün{punkte}."


UNGEPRUEFT = "Nicht gemessen: für diesen Auftrag gibt es keine Prüfung (pruefe.py), die Werkstatt hat nichts nachgemessen."


def entscheiden(ws: str, beginn: float, brief: str, spur: str = "qwen", versuche: int = VERSUCHE,
                run=subprocess.run) -> tuple[str, str]:
    """the worker says „fertig“: (art, text). art gruen or ungeprueft: it may end the card, and the text goes into
    its closing note (the proof, or „Nicht gemessen“); else it may not, and the text is what the worker reads:
    wartet (a card it filed waits in the Inbox), ohne (no check, asked once per run), weiter (red, within the
    budget), stopp (red, the budget spent). beginn: the run's start, the budget counts from there."""
    w = SPUR.get(spur) or SPUR["qwen"]
    offen = offene(ws, run)
    if offen:
        karten = ", ".join(f"#{n}" for n in offen)
        return "wartet", WARTET.format(karten=("Deine Karte " if len(offen) == 1 else "Deine Karten ") + karten,
                                       wartet="wartet" if len(offen) == 1 else "warten", **w)
    z = messen(ws, run=run, von="fertig")
    if z is None:
        marke = os.path.join(ws or ".", GEFRAGT)
        gefiled = bool(vorschlaege(ws)) if ws else False
        if not (will_messen(brief) or gefiled) or not ws or not os.path.isdir(ws) or \
                (os.path.exists(marke) and os.path.getmtime(marke) >= beginn):
            return "ungeprueft", UNGEPRUEFT
        Path(marke).write_text(str(time.time()))
        warum = "der Auftrag sagt „Fertig, wenn …“" if will_messen(brief) else "die Karte hat etwas in der Inbox vorgeschlagen"
        return "ohne", OHNE.format(warum=warum, **w)
    if z["gruen"]:
        return "gruen", beleg(z)
    # the budget counts the times the worker said „fertig“ while red, not the checks it ran on its way
    n = sum(1 for x in seit(ws, beginn) if x.get("gruen") is False and x.get("von") == "fertig")
    if n < versuche:
        return "weiter", WEITER.format(n=n, max=versuche, fehlt=fehlt_text(z), **w)
    return "stopp", STOPP.format(n=n, fehlt=fehlt_text(z), **w)


def warten_frage(ws: str, run=subprocess.run) -> str:
    """what the owner reads on a card that waits for his tap (the Claude lane's runner blocks it with this)"""
    offen = offene(ws, run) or vorschlaege(ws)[-1:]
    karten = " und ".join(f"#{n}" for n in offen) or "in der Inbox"
    return (f"Wartet auf deine Freigabe: Karte {karten} in der Inbox. Sobald du entschieden hast, macht die Werkstatt "
            "hier von selbst weiter und prüft, ob es wirkt. Wenn du nichts tust, bleibt alles, wie es ist.")


WAHL = ["Weiter versuchen", "So lassen"]


def frage(ws: str, beginn: float) -> tuple[str, list]:
    """the owner's question when a worker's tries are spent (the Claude lane's runner asks it itself): what is
    missing, his choices, what happens without an answer"""
    alle = [z for z in seit(ws, beginn) if z.get("gruen") is False]
    rot = [z for z in alle if z.get("von") == "fertig"] or alle
    if not rot:
        was = "Ob der Auftrag erfüllt ist, ließ sich nicht messen: es gibt keine Prüfung dafür."
    else:
        was = f"Die Prüfung ist nach {len(rot)} Versuchen noch rot. Es fehlt: {fehlt_text(rot[-1])}."
    return (f"Noch nicht fertig. {was}\nSoll weiter versucht werden? Wenn du nichts sagst, bleibt der Auftrag so "
            "stehen, wie er ist.", list(WAHL))


def zwischenstand(z: dict, nr: int) -> str:
    """one check as the line the owner reads on the card"""
    ok, fehlt = z.get("ok") or [], z.get("fehlt") or []
    if z.get("gruen"):
        alle = f", alle {len(ok)} Punkte erfüllt" if ok else ""
        return f"Zwischenstand: die Prüfung ist grün{alle} (Prüfung {nr})."
    if not ok and not fehlt:
        return f"Zwischenstand: die Prüfung ist noch rot (Prüfung {nr})."
    return f"Zwischenstand: {len(ok)} von {len(ok) + len(fehlt)} Punkten erfüllt (Prüfung {nr}). Es fehlt noch: {fehlt_text(z)}."


class Melder:
    """the interim reports of one run: a check newer than the last report whose verdict or points changed, at
    most one every MELDE_S; what is not said yet is said at the next tick"""

    def __init__(self, ws: str, beginn: float, abstand: float = MELDE_S):
        self.ws, self.beginn, self.abstand = ws, beginn, abstand
        self.gesagt, self.zuletzt, self.eintraege = None, 0.0, 0

    def neu(self, now: float | None = None) -> str | None:
        now = time.time() if now is None else now
        if self.ws:   # the logbook's new lines at once: a restart is said when it happened, not at the next tick
            alle = [z for z in laeufe(self.ws, LOGBUCH) if float(z.get("zeit") or 0) >= self.beginn and z.get("text")]
            neue, self.eintraege = alle[self.eintraege:], len(alle)
            if neue:
                return "\n".join(str(z["text"]) for z in neue)
        if not self.ws or now - self.zuletzt < self.abstand:
            return None
        alle = [z for z in laeufe(self.ws) if "gruen" in z]
        jetzt = [z for z in alle if float(z.get("zeit") or 0) >= self.beginn]
        if not jetzt:
            return None
        z = jetzt[-1]
        schluessel = (z.get("gruen"), tuple(z.get("ok") or ()), tuple(z.get("fehlt") or ()))
        if schluessel == self.gesagt:
            return None
        self.gesagt, self.zuletzt = schluessel, now
        return zwischenstand(z, len(alle))


def stand(ws: str) -> dict:
    alle = [z for z in laeufe(ws) if "gruen" in z]
    letzte = alle[-1] if alle else None
    return {"ordner": ws, "pruefung": os.path.isfile(os.path.join(ws, PRUEFE)), "pruefungen": len(alle),
            "rot": sum(1 for z in alle if z.get("gruen") is False), "gruen": sum(1 for z in alle if z.get("gruen")),
            "zuletzt": letzte}


def main(argv: list[str]) -> int:
    args = list(argv)
    ws = ordner()
    if "--ordner" in args:
        i = args.index("--ordner")
        if i + 1 >= len(args):
            print("werkstatt-fertig: --ordner braucht einen Ordner", file=sys.stderr)
            return 2
        ws = args[i + 1]
        del args[i:i + 2]
    cmd = args[0] if args and not args[0].startswith("-") else "pruefen"
    if cmd == "vorlage":
        sys.stdout.write(VORLAGE)
        return 0
    if cmd == "stand":
        s = stand(ws)
        if "--json" in args:
            print(json.dumps(s, ensure_ascii=False))
        elif not s["pruefungen"]:
            print("noch keine Prüfung gelaufen" + ("" if s["pruefung"] else f" (kein {PRUEFE} in {ws})"))
        else:
            z = s["zuletzt"]
            print(f"{s['pruefungen']} Prüfungen, {s['rot']} rot, {s['gruen']} grün; zuletzt "
                  f"{'grün' if z.get('gruen') else 'rot'}: {zwischenstand(z, s['pruefungen'])}")
        return 0
    if cmd != "pruefen":
        print(__doc__.split("\n\n")[2], file=sys.stderr)
        return 2
    z = messen(ws)
    if z is None:
        print(f"kein {PRUEFE} in {ws}: schreib zuerst die Prüfung (werkstatt-fertig vorlage)", file=sys.stderr)
        return 9
    for p in z["ok"]:
        print("ok:    " + p)
    for p in z["fehlt"]:
        print("fehlt: " + p)
    print("GRÜN" if z["gruen"] else "ROT")
    return 0 if z["gruen"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
