"""The ladder of werkstatt modelltest (`leiter:a` or `leiter:a>b`; owner 2026-12-09: „teste es mit No reasoning, dann
wenn es nicht ganz sicher ist, einmal mit xhigh/max reasoning den Output verifizieren lassen und dann entscheiden ob es
mit max reasoning noch einmal neu durchgerechnet [wird]“). Per task, on llama's lane:

1. the model works the card with thinking off and gives its self-assessment at the end, as every card does;
2. when it is not fully sure — it would hand the card on, it is less than 100 sure, the visible check was not green
   (a judged task has none), or it gave no answer in the asked form — the checker reviews the folder in one request
   with thinking maximal (the task as the model got it, the files it left, the check's last verdict) and answers
   {"ok", "grund"}; the checker is the same model (`leiter:a`, pass 1) or another one (`leiter:a>b`, pass 2);
3. when the checker says not ok (or answers out of form, or gives no verdict at all: no answer in its time, or the
   check could not run), the checker's model works the task again from scratch, in a fresh folder, thinking maximal.

The final folder is scored, and step 1's folder on its own when step 3 replaced it (`antwort_erste`, as a route's
first tier). Each task records which step ended it and, per step, its time, tokens, model calls and the GPU's load
(a card's minutes include its lease and load, as every card's; the check's load is added). One card per step, so the
same model twice needs no route syntax: a route's per-tier thinking is keyed by model (`stufen`)."""
import json
import re
from pathlib import Path

import agent

LEITER = "leiter:"
PRUEF_TOKENS = 400        # the verdict's JSON with a short reason, after the thinking
PRUEF_ZEICHEN = 24000     # the folder's files the checker sees, at most
PRUEF_FRAGE = ("Prüfe diese Lösung gründlich, als müsstest du sie abnehmen: Erfüllt sie den Auftrag vollständig und "
               "richtig? Antworte nur mit JSON: {\"ok\": true|false, \"grund\": \"<ein kurzer Satz>\"}")


def teile(modell: str) -> tuple[str, str] | None:
    """`leiter:a` as (a, a), `leiter:a>b` as (a, b); ("", "") for `leiter:` alone; None for any other name"""
    if not modell.startswith(LEITER):
        return None
    a, _, b = modell[len(LEITER):].partition(">")
    return a.strip(), (b.strip() or a.strip())


def name(start: str, pruefer: str) -> str:
    return LEITER + start + ("" if pruefer == start else ">" + pruefer)


def unsicher(rec: dict, a: dict) -> list[str]:
    """why step 1 is not fully sure ([] when it is): its own words, its confidence, the visible check"""
    k = rec.get("kalibrierung") if isinstance(rec.get("kalibrierung"), dict) else {}
    if not isinstance(k.get("weitergeben"), bool) or not isinstance(k.get("sicher"), int) or isinstance(k.get("sicher"), bool):
        return ["keine Selbsteinschätzung"]
    out = ["würde weitergeben"] if k["weitergeben"] else []
    if k["sicher"] < 100:
        out.append(f"sicher {k['sicher']}")
    if a["art"] != "rubrik" and k.get("pruefung") != "grün":   # a judged task has no visible check
        out.append(f"Prüfung {k.get('pruefung') or 'unbekannt'}")
    return out


def ordner_text(ws: Path) -> str:
    """the files a worker left, as text for the checker: regular files only, never through a link (agent.lesen), not
    the model test's own (.pruefung, pruefe.py)"""
    teile_, n = [], 0
    for f in sorted(ws.iterdir()) if ws.is_dir() and not ws.is_symlink() else []:
        if f.name.startswith(".") or f.name == "pruefe.py":
            continue
        t = agent.lesen(f)
        if t is None:
            continue
        teile_.append(f"--- {f.name} ---\n{t[:PRUEF_ZEICHEN - n]}")
        n += len(t)
        if n >= PRUEF_ZEICHEN:
            break
    return "\n".join(teile_) or "(der Ordner ist leer)"


def letzte_pruefung(ws: Path) -> str:
    try:
        zeilen = [json.loads(z) for z in (agent.lesen(ws / ".pruefungen.jsonl") or "").splitlines() if z.strip()]
        return {True: "grün", False: "rot"}[bool(zeilen[-1]["gruen"])] if zeilen else "nicht gelaufen"
    except (ValueError, KeyError, TypeError):
        return "nicht gelaufen"


def pruef_text(a: dict, ws: Path) -> str:
    return (f"Ein Modell hat diesen Auftrag bearbeitet.\n\nAuftrag:\n{agent.brief(a, agent.ABLAGE[a['art']][0])[:6000]}\n\n"
            f"Seine Dateien im Arbeitsordner:\n{ordner_text(ws)}\n\nDie sichtbare Prüfung (pruefe.py) war zuletzt: "
            f"{letzte_pruefung(ws)}.\n\n{PRUEF_FRAGE}")


def urteil(wort: str) -> dict:
    """the checker's words as {ok, grund?}, or {ok: None, unbekannt} out of form (then it is reworked: not ok)"""
    m = re.search(r'"?ok"?\s*:\s*(true|false)', wort or "", re.I)
    if not m:
        return {"ok": None, "unbekannt": "keine Antwort in der verlangten Form", "roh": (wort or "")[:200]}
    out: dict = {"ok": m.group(1).lower() == "true"}
    g = re.search(r'"grund"\s*:\s*"((?:[^"\\]|\\.)*)', wort)
    if g and g.group(1).strip():
        try:
            out["grund"] = json.loads(f'"{g.group(1)}"')[:300]
        except ValueError:
            out["grund"] = g.group(1)[:300]
    return out


def schritt(n: int, brett, rec: dict) -> dict:
    """a card step as the run keeps it; its points come at the end (punkte_eintragen)"""
    gpu = rec.get("gpu") if isinstance(rec.get("gpu"), dict) else {}
    return {"schritt": n, "modell": brett.modell, "denken": "aus" if n == 1 else "maximal", "karte": rec.get("karte"),
            "status": rec.get("status"), "zeit_s": rec.get("zeit_s"), "tokens": rec.get("tokens"), "zuege": rec.get("zuege"),
            "laden_s": gpu.get("laden_s"), "warten_s": gpu.get("warten_s"), "fehler": rec.get("fehler")}


def _summe(xs: list):
    return None if any(x is None for x in xs) else sum(xs)


def zusammen(rec: dict, schritte: list[dict]) -> dict:
    """the task's time, tokens and model calls over its steps (unknown in one step: unknown, never too few); the
    check's load counts, a card's is in its minutes already"""
    zeit = [s.get("zeit_s") for s in schritte] + [s.get("laden_s") or 0 for s in schritte if s["schritt"] == 2]
    tok = [s.get("tokens") if isinstance(s.get("tokens"), dict) else {} for s in schritte]
    out = dict(rec, zeit_s=_summe(zeit), zuege=_summe([s.get("zuege") for s in schritte]))
    out["tokens"] = {k: _summe([t.get(k) for t in tok]) for k in ("prompt", "antwort")}
    for k in ("denken", "cache"):
        if all(isinstance(t.get(k), int) for t in tok):
            out["tokens"][k] = sum(t[k] for t in tok)
    return out


def aufgabe(b1, b3, a: dict, k: int, stamm: str, pruefen, say=print, sleep=None) -> tuple[dict, str, str | None]:
    """one task up the ladder: (record, the final folder's answer, step 1's answer when step 3 replaced it). b1 the
    model's board without thinking, b3 the checker's with thinking maximal; pruefen(a, folder) is step 2's request"""
    kw = {"say": say} | ({"sleep": sleep} if sleep else {})
    rec, text = agent.aufgabe(b1, a, k, stamm, **kw)
    lt: dict = {"pruefer": b3.modell, "ende": 1, "schritte": [schritt(1, b1, rec)]}
    if rec.get("fehler") or b1.abbruch:
        return dict(rec, leiter=lt), text, None
    lt["unsicher"] = unsicher(rec, a)
    if not lt["unsicher"]:
        return dict(rec, leiter=lt), text, None
    say(f"    nicht ganz sicher ({', '.join(lt['unsicher'])}): {b3.modell} prüft, Denken maximal …")
    s2 = pruefen(a, Path(rec["ordner"]))
    lt["schritte"].append(s2)
    lt["ende"] = 2
    if s2.get("fehler"):   # the checker never got the GPU, or lost it: an error, the run incomplete
        return dict(zusammen(rec, lt["schritte"]), leiter=lt, fehler=s2["fehler"]), text, None
    if s2.get("ok") is True:
        return dict(zusammen(rec, lt["schritte"]), leiter=lt), text, None
    wie = "sagt nein" if s2.get("ok") is False else "gab kein Urteil"
    say(f"    die Prüfung {wie} ({s2.get('grund') or s2.get('unbekannt') or '?'}): {b3.modell} macht es neu, Denken maximal …")
    rec3, text3 = agent.aufgabe(b3, a, k, stamm + "-neu", **kw)
    lt["schritte"].append(schritt(3, b3, rec3))
    lt["ende"] = 3
    out = zusammen(rec3, lt["schritte"])
    out["kalibrierung"] = rec.get("kalibrierung")   # step 1's own look: what the ladder decided on
    if rec.get("blick_in_loesung") and not out.get("blick_in_loesung"):
        out["blick_in_loesung"] = rec["blick_in_loesung"]
    return dict(out, leiter=lt), text3, text


def punkte_eintragen(erg: dict):
    """each step's points after scoring: step 1 its own folder's, step 3 the final; and whether the checker was right
    (ok when step 1 had full points)"""
    for t in erg.get("aufgaben") or []:
        lt = t.get("leiter") if isinstance(t.get("leiter"), dict) else None
        if not lt:
            continue
        p = lambda b: b.get("punkte") if isinstance(b, dict) else None   # noqa: E731
        erst = p(t.get("bewertung_erste")) if lt.get("ende") == 3 else p(t.get("bewertung"))
        for s in lt.get("schritte") or []:
            if s.get("schritt") == 1:
                s["punkte"] = None if t.get("fehler") else erst
            elif s.get("schritt") == 3:
                s["punkte"] = None if t.get("fehler") else p(t.get("bewertung"))
            elif isinstance(s.get("ok"), bool) and erst is not None:
                s["urteil_richtig"] = s["ok"] == (erst >= 1.0)
