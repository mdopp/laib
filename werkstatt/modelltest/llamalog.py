"""How fast llama read and wrote during an agentic card, and how many of its guessed tokens it kept
(werkstatt modelltest; owner 2026-12-07: „die Geschwindigkeit, nicht nur Minuten“).

Hermes keeps no llama timings per request, so an agentic run had no tok/s. llama's own log has them:
for every request one `prompt eval time = … ms / … tokens`, one `eval time = … ms / … tokens` and,
with a drafter or an MTP head, one `draft acceptance = … (A accepted / G generated)` line, each tagged
with the child server's port (`[48781]`) and the request's task id. The router names the preset it
spawns on that port (`spawning server instance with name=qwen4-q3 on port 48781`), so a line belongs
to a preset by its port, also when two presets share one GGUF file (qwen4-q3 and qwen4-q3-d3).

`laib logs llama` is read once per run (read tier; the session's hand); a request counts for a card
when its lines were written inside the card's run window (the worker's start and end, epoch seconds,
one second of slack: the journal keeps whole seconds). Another consumer of the same preset inside
that window would count too; the household model is another preset, so the Bote never does. Nothing
read is a number: no line, no request, and the field stays None („–“, nicht gemessen)."""
import json, re, subprocess
from datetime import datetime

GREP = r"spawning server instance with name|eval time =|draft acceptance ="
ZEILEN = 20000
_ZEIT = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d) ")
_SPAWN = re.compile(r"spawning server instance with name=(\S+) on port (\d+)")
_SLOT = re.compile(r"\[(\d+)\] .*\| task (\d+) \| +(prompt eval time|eval time|draft acceptance) = +([\d.]+)"
                   r"(?: ms / +(\d+) tokens| \( *(\d+) accepted / +(\d+) generated\))")


def lesen(stunden: int, run=subprocess.run) -> str | None:
    """llama's journal of the last `stunden` hours, only the lines this module reads; None when laib did not answer"""
    try:
        p = run(["laib", "logs", "llama", "--since", f"{max(1, stunden)}h", "--lines", str(ZEILEN), "--grep", GREP],
                capture_output=True, text=True, timeout=120)
        units = json.loads(p.stdout) if p.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return units.get("llama.service") if isinstance(units, dict) else None


def anfragen(text: str) -> list[dict]:
    """every finished request in the log: {t, preset, prompt_n, prompt_ms, gen_n, gen_ms, draft_ok, draft_n}"""
    namen, offen, fertig = {}, {}, []
    for zeile in (text or "").splitlines():
        z = _ZEIT.match(zeile)
        if not z:
            continue
        t = datetime.fromisoformat(z.group(1)).timestamp()
        if s := _SPAWN.search(zeile):
            namen[s.group(2)] = s.group(1)
            continue
        m = _SLOT.search(zeile)
        if not m or m.group(1) not in namen:
            continue
        port, task, art = m.group(1), m.group(2), m.group(3)
        if art == "prompt eval time":   # a request's first line: one before it on the same task id is done
            a = offen[(port, task)] = {"t": t, "preset": namen[port], "prompt_ms": float(m.group(4)), "prompt_n": int(m.group(5)),
                                       "gen_ms": None, "gen_n": None, "draft_ok": None, "draft_n": None}
            fertig.append(a)
        elif (a := offen.get((port, task))) is not None:
            a["t"] = t
            if art == "eval time":
                a["gen_ms"], a["gen_n"] = float(m.group(4)), int(m.group(5))
            else:
                a["draft_ok"], a["draft_n"] = int(m.group(6)), int(m.group(7))
    return fertig


def messen(alle: list[dict], preset: str, von: float | None, bis: float | None) -> dict | None:
    """the requests of `preset` that ended within [von, bis], summed: decode and prefill tok/s and the share of
    drafted tokens llama kept; None when there is no window or no request in it"""
    if von is None or bis is None:
        return None
    xs = [a for a in alle if a["preset"] == preset and von - 1 <= a["t"] <= bis + 1]
    if not xs:
        return None
    gen = [(a["gen_n"], a["gen_ms"]) for a in xs if a["gen_n"] is not None and a["gen_ms"]]
    pre = [(a["prompt_n"], a["prompt_ms"]) for a in xs if a["prompt_ms"]]
    dr = [(a["draft_ok"], a["draft_n"]) for a in xs if a["draft_n"]]
    return {"anfragen": len(xs),
            "gen_n": sum(n for n, _ in gen), "gen_ms": round(sum(ms for _, ms in gen), 1),
            "prompt_n": sum(n for n, _ in pre), "prompt_ms": round(sum(ms for _, ms in pre), 1),
            "draft_ok": sum(o for o, _ in dr) if dr else None, "draft_n": sum(n for _, n in dr) if dr else None}


def einlesen(alle: list[dict], preset: str, von: float | None, bis: float | None) -> dict | None:
    """the first request of `preset` within a run's window: the next model reading the card it was handed (brief,
    comments, the hop's sentence) — {tokens, s}; None when the log has none"""
    if von is None or bis is None:
        return None
    xs = sorted((a for a in alle if a["preset"] == preset and von - 1 <= a["t"] <= bis + 1), key=lambda a: a["t"])
    return {"tokens": xs[0]["prompt_n"], "s": round(xs[0]["prompt_ms"] / 1000, 1)} if xs else None


def route_nachtragen(erg: dict, text: str | None) -> int:
    """each switch of a route's cards gets the next model's re-reading (einlesen); returns how many got one"""
    alle, n = anfragen(text or ""), 0
    for t in erg.get("aufgaben") or []:
        for w in t.get("wechsel") or []:
            e = einlesen(alle, w.get("nach") or "", w.get("lauf_von"), w.get("lauf_bis"))
            if e:
                w["einlesen_tokens"], w["einlesen_s"], n = e["tokens"], e["s"], n + 1
    return n


def nachtragen(erg: dict, text: str | None) -> int:
    """writes each agentic card's `llama` (messen) into the run's tasks from the log text; returns how many got one.
    A task without a window (an error before the card ran) or without a request in it keeps none."""
    if not text or erg.get("modus") != "agent":
        return 0
    alle = anfragen(text)
    n = 0
    for t in erg.get("aufgaben") or []:
        m = messen(alle, erg.get("modell") or "", t.get("von"), t.get("bis"))
        if m:
            t["llama"], n = m, n + 1
    return n
