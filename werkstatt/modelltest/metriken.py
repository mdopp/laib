"""What a task cost (werkstatt modelltest, owner 2026-12-06: „zeig ab jetzt Metriken wie den
Tokenverbrauch“): tokens in and out, the thinking among them, model calls, time, and how fast llama read
and wrote — per task, summed per run and suite, and as the report's bar chart of tokens per point.

Where each number comes from, and where there is none:

- `--modus einmal`: llama's own `usage` and `timings` of the one request (prompt, completion, prefill and
  decode tok/s, drafted and kept tokens; one model call).
- agentic on llama's lane: the worker's session in Hermes (sitzung.py): its prompt and completion tokens
  over every call, its calls and time. Hermes keeps no llama timings, so prefill and decode tok/s and the
  kept share of drafted tokens come from llama's own log over the card's window (llamalog.py, `llama`).
- the Claude lane: Claude Code's `result` (claudelane.py `verbrauch`): input with the cache read and
  written, output, thinking, turns. No tok/s (an API's time is not the GPU's).

Thinking is part of the completion tokens on both sides. llama reports no reasoning count
(b12973's `usage` has none): a session or answer with thoughts has its thinking „nicht gemessen“; one
without thoughts thought 0 tokens. Anything not measured is None here and „–“ in the report, never 0:
an old run without tokens is no run that used none."""
import html

FEHLT = "–"
FUSSNOTE = ("„–“ heißt nicht gemessen, nie 0: ältere Läufe ohne Tokens, Denk-Tokens bei llama (es zählt sie nicht "
            "getrennt; die Gedanken stecken in den Antwort-Tokens), tok/s bei Claude (eine API-Zeit ist keine Grafikkarte) "
            "und agentisch, wo llamas Protokoll für die Zeit der Karte nichts hatte (Läufe vor dem 2026-12-07). "
            "„Vorausgeraten: behalten“ ist der Anteil der vorausgeratenen Tokens (MTP oder Entwurfsmodell), den llama "
            "behielt. Tokens gesamt = Prompt (bei Claude mit Cache) + Antwort; „Tokens je Punkt“ teilt die Tokens der "
            "gemessenen, bewerteten Proben durch ihre Punkte.")


def _zahl(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else None


def _llama(t: dict) -> dict:
    return t["llama"] if isinstance(t.get("llama"), dict) else {}


def _rate(paare: list) -> float | None:
    """n per second over (n, ms) pairs"""
    ms = sum(m for _, m in paare)
    return round(sum(n for n, _ in paare) / ms * 1000, 1) if paare and ms else None


def _gen(t: dict, a) -> tuple | None:
    """(tokens written, ms) of a task: llama's log (agentic, llamalog.py), else the one request's timings"""
    ll = _llama(t)
    if _zahl(ll.get("gen_n")) is not None and _zahl(ll.get("gen_ms")):
        return ll["gen_n"], ll["gen_ms"]
    return (a, t["gen_ms"]) if a is not None and _zahl(t.get("gen_ms")) else None


def _pre(t: dict, p) -> tuple | None:
    ll = _llama(t)
    if _zahl(ll.get("prompt_n")) and _zahl(ll.get("prompt_ms")):
        return ll["prompt_n"], ll["prompt_ms"]
    return (p, t["prompt_ms"]) if p and _zahl(t.get("prompt_ms")) else None


def _treffer(ts: list[dict]) -> float | None:
    """the share of drafted tokens llama kept, in %, over the tasks that drafted"""
    paare = [(_llama(t).get("draft_ok"), _llama(t).get("draft_n")) for t in ts]
    paare = [(o, n) for o, n in paare if _zahl(o) is not None and _zahl(n)]
    return round(100 * sum(o for o, _ in paare) / sum(n for _, n in paare)) if paare else None


def verbrauch(t: dict, modus: str) -> dict:
    """one task record's cost, normalized; None where it was not measured"""
    tok = t.get("tokens") if isinstance(t.get("tokens"), dict) else {}
    p, a = _zahl(tok.get("prompt")), _zahl(tok.get("antwort"))
    prefill = _zahl(t.get("prefill_tok_s")) if not _llama(t) else None
    if prefill is None and (pr := _pre(t, p)):
        prefill = _rate([pr])
    decode = _zahl(t.get("tok_s")) if not _llama(t) else None
    if decode is None and (g := _gen(t, a)):
        decode = _rate([g])
    zuege = _zahl(t.get("zuege"))
    if zuege is None and modus == "einmal" and a is not None:
        zuege = 1
    return {"prompt": p, "antwort": a, "denken": _zahl(tok.get("denken")), "cache": _zahl(tok.get("cache")),
            "gesamt": p + a if p is not None and a is not None else None,
            "decode": decode, "prefill": prefill, "treffer": _treffer([t]), "zuege": zuege, "zeit_s": _zahl(t.get("zeit_s"))}


def mittel_streuung(xs: list) -> tuple[float | None, float | None]:
    xs = [x for x in xs if x is not None]
    if not xs:
        return None, None
    m = sum(xs) / len(xs)
    return m, ((sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5 if len(xs) > 1 else 0.0)


def summe(tasks: list[dict], modus: str) -> dict:
    """the cost of a set of task records (one suite of a run, or all of a run's suites); errors left out"""
    ts = [t for t in tasks if not t.get("fehler")]
    v = [verbrauch(t, modus) for t in ts]
    gesamt = [x["gesamt"] for x in v]
    m, s = mittel_streuung(gesamt)
    paare = [(x["gesamt"], (t.get("bewertung") or {}).get("punkte")) for x, t in zip(v, ts)]
    paare = [(g, pk) for g, pk in paare if g is not None and pk is not None]
    punkte = sum(pk for _, pk in paare)
    gen = [g for g in (_gen(t, x["antwort"]) for x, t in zip(v, ts)) if g]
    pre = [p for p in (_pre(t, x["prompt"]) for x, t in zip(v, ts)) if p]
    zeit = [x["zeit_s"] for x in v if x["zeit_s"] is not None]
    return {"n": len(ts), "n_tokens": sum(1 for g in gesamt if g is not None),
            "tokens": None if m is None else round(m), "tokens_streuung": None if s is None else round(s),
            "antwort": _rund(mittel_streuung([x["antwort"] for x in v])[0]),
            "denken": _rund(mittel_streuung([x["denken"] for x in v])[0]),
            "n_denken": sum(1 for x in v if x["denken"] is not None),
            "je_punkt": round(sum(g for g, _ in paare) / punkte) if punkte > 0 else None,
            "punkte_gemessen": round(punkte, 2), "n_je_punkt": len(paare),
            "decode": _rate(gen),
            "prefill": round(_rate(pre)) if _rate(pre) is not None else None,
            "treffer": _treffer(ts),
            "zuege": _rund(mittel_streuung([x["zuege"] for x in v])[0], 1),
            "minuten": round(sum(zeit) / 60, 1) if zeit else None}


def _rund(x, stellen=0):
    if x is None:
        return None
    return round(x) if stellen == 0 else round(x, stellen)


def zahl(x, einheit: str = "") -> str:
    """a number as the report says it (thousands with a thin space), „–“ when not measured"""
    if x is None:
        return FEHLT
    s = f"{x:,.0f}".replace(",", " ") if isinstance(x, (int, float)) and abs(x) >= 1000 else f"{x:g}"
    return s + einheit


def tokens_text(v: dict) -> str:
    if v["tokens"] is None:
        return FEHLT
    t = f"{zahl(v['tokens'])} ± {zahl(v['tokens_streuung'])}"
    return t + (f" ({v['n_tokens']} von {v['n']} gemessen)" if v["n_tokens"] < v["n"] else "")


KOPF = ["Modell", "Modus", "Denken", "Skill", "Web", "Tokens je Aufgabe (Ø ± Streuung)", "davon Antwort Ø", "davon Denken Ø",
        "Tokens je Punkt", "Prefill tok/s", "Decode tok/s", "Vorausgeraten: behalten", "Züge Ø", "Minuten"]


def je_punkt_text(v: dict) -> str:
    """tokens per point; measured tokens but no point at all is said so, not „–“"""
    if v["je_punkt"] is None and v["n_je_punkt"]:
        return "kein Punkt"
    return zahl(v["je_punkt"])


def zeile(name: tuple, v: dict) -> list[str]:
    return [*name, tokens_text(v), zahl(v["antwort"]), zahl(v["denken"]), je_punkt_text(v), zahl(v["prefill"]),
            zahl(v["decode"]), zahl(v["treffer"], " %"), zahl(v["zuege"]), zahl(v["minuten"])]


def balken(reihen: list[tuple[str, int | None, str]], titel: str) -> str:
    """a horizontal bar per run (one series: one hue, the value as text beside the bar, the bar's own title as
    its hover); a run without the number says „nicht gemessen“ instead of a bar of length 0"""
    # the longest bar fills its strip (the row less its number, which stays beside it); no inline style
    groesste = max((w for _, w, _ in reihen if w), default=0)
    zeilen = []
    for name, w, text in reihen:
        if w is None:
            zeilen.append(f"<div class=bz><span class=bn>{html.escape(name)}</span><span class=bw><span class=m>"
                          f"{html.escape(text if text != FEHLT else FEHLT + ' nicht gemessen')}</span></span></div>")
            continue
        breite = max(1.0, 100 * w / groesste) if groesste else 1.0
        tip = html.escape(f"{name}: {zahl(w)} Tokens je Punkt")
        zeilen.append(f"<div class=bz title='{tip}'><span class=bn>{html.escape(name)}</span><span class=bw>"
                      f"<svg class=bb viewBox='0 0 100 10' preserveAspectRatio=none aria-hidden=true>"
                      f"<rect width='{breite:.1f}' height=10 /></svg><span class=bv>{zahl(w)}</span></span></div>")
    return (f"<figure class=chart role=group aria-label='{html.escape(titel)}'><figcaption>{html.escape(titel)}</figcaption>"
            + "".join(zeilen) + "</figure>")


STIL = (":root{--serie:#257de0}@media(prefers-color-scheme:dark){:root{--serie:#338ced}}"
        ".chart{margin:.6em 0 1.2em;max-width:40em}.chart figcaption{color:var(--mute);margin-bottom:.4em}"
        ".bz{display:grid;grid-template-columns:minmax(8em,40%) 1fr;gap:.6em;align-items:center;margin:.3em 0}"
        ".bn{color:var(--fg);overflow-wrap:anywhere}.bw{display:flex;align-items:center;gap:.4em;min-width:0}"
        ".bb{display:block;height:.9em;flex:1 1 0;min-width:2em}.bb rect{fill:var(--serie)}"
        ".bv{color:var(--fg);font-variant-numeric:tabular-nums;white-space:nowrap}")
