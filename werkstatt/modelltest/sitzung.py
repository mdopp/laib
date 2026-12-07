"""The facts of one qwen worker's session, for werkstatt modelltest: its model calls, tool calls, tokens,
the thinking among them where counted, the prompt tokens read from the
cache, the model that answered, its compressions, the skills it opened, whether it thought, and whether it looked
at the test's own files.

The session is in Hermes' state.db of the Werkstatt's gateway, arbeiter's (#1407: the lane runs as the
user arbeiter, and dev cannot open that file). So werkstatt-brett-arbeiter reads it as arbeiter at the end
of a card the model test put up (`auszug`) and writes the summary into the card's run as
`sitzung_auszug`; dev reads only that, as data from the board (`gelesen`). What leaves the session: the
numbers below, the served model's name, the skills the worker opened by name, how many of its answers
carried thoughts, and the fragment of a hidden path it named (`blick`); never a message's text.

Stdlib only: werkstatt-brett-arbeiter loads this file with Hermes' interpreter."""
import json, re, sqlite3
from pathlib import Path

# what a worker must not read: the hidden part of the test (a worker may look; it is flagged)
GEHEIM = re.compile(r"modelltest/(suiten|pruefen|modelltest\.py|laeufe|antworten)|/opt/werkstatt/modelltest|modell-vergleich")

ZAHLEN = ("gedacht", "zuege", "werkzeuge", "verdichtet")             # whole numbers, never None
KANN_LEER = ("max_zuege", "arbeit_s", "websuchen")                    # a number or None (websuchen: before laib#1400 not counted)
JA_NEIN = ("web",)                                                    # true, false or None: the worker had the web search
TEXTE = ("served", "blick")                                           # a short text or None


def auszug(db_pfad, sid) -> dict:
    """the session sid (and the ones a compression continued it in) summed up; {"unbekannt": why} when it
    cannot be read. Never raises: a card's end must not fail on it, and the test scores without it."""
    try:
        return _auszug(Path(db_pfad), sid)
    except Exception as e:   # noqa: BLE001 — any failure is „unknown“, never the worker's end
        return {"unbekannt": f"{type(e).__name__}: {e}"[:300]}


def _auszug(db_pfad: Path, sid) -> dict:
    if not sid:
        return {"unbekannt": "der Lauf nennt keine Sitzung (der Arbeiter schloss die Karte nicht selbst ab)"}
    db = sqlite3.connect(f"file:{db_pfad}?mode=ro", uri=True, timeout=30)
    try:
        db.row_factory = sqlite3.Row
        ids, neu = [sid], [sid]
        while neu:
            neu = [r["id"] for r in db.execute(f"SELECT id FROM sessions WHERE parent_session_id IN ({','.join('?' * len(neu))})", neu)]
            ids += neu
        q = ",".join("?" * len(ids))
        s = [dict(r) for r in db.execute(f"SELECT * FROM sessions WHERE id IN ({q}) ORDER BY started_at", ids)]
        msgs = [dict(r) for r in db.execute(f"SELECT content, tool_calls, reasoning, reasoning_content FROM messages "
                                            f"WHERE session_id IN ({q}) AND role = 'assistant'", ids)]
    finally:
        db.close()
    if not s:
        return {"unbekannt": f"keine Sitzung {sid} in {db_pfad.name}"}
    try:
        cfg = json.loads(s[0].get("model_config") or "{}")
    except ValueError:
        cfg = {}
    text = " ".join((r["content"] or "") + " " + (r["tool_calls"] or "") for r in msgs)
    m = GEHEIM.search(text)
    gedacht = sum(1 for r in msgs if (r["reasoning"] or r["reasoning_content"] or "").strip())
    return {"skills_gelesen": skills(msgs), "gedacht": gedacht,
            "zuege": sum(r["api_call_count"] or 0 for r in s), "werkzeuge": sum(r["tool_call_count"] or 0 for r in s),
            "tokens": {"prompt": sum(r["input_tokens"] or 0 for r in s), "antwort": sum(r["output_tokens"] or 0 for r in s),
                       "denken": denk_tokens(s, gedacht), "cache": spalte(s, "cache_read_tokens")},
            "served": s[0]["model"], "max_zuege": cfg.get("max_iterations") if isinstance(cfg, dict) else None,
            "verdichtet": len(s) - 1, "websuchen": aufrufe(msgs, "web_search"),
            "arbeit_s": round(max(r["ended_at"] or r["started_at"] for r in s) - s[0]["started_at"], 1),
            "blick": m.group(0) if m else None}


def spalte(s: list[dict], name: str) -> int | None:
    """a token column summed over the sessions; None when this Hermes has no such column"""
    if not s or name not in s[0]:
        return None
    return sum(r[name] or 0 for r in s)


def denk_tokens(s: list[dict], gedacht: int) -> int | None:
    """the thinking tokens, where they were counted: llama reports none (its usage has no reasoning count,
    b12973), so Hermes' column stays 0 though the model thought. 0 is a measurement only when no answer
    carried thoughts; with thoughts and no count it is unknown (None), never 0."""
    n = spalte(s, "reasoning_tokens")
    if n:
        return n
    return 0 if gedacht == 0 else None


def aufrufe(msgs: list[dict], name: str) -> int:
    """how often the worker called the tool name"""
    n = 0
    for r in msgs:
        try:
            calls = json.loads(r["tool_calls"] or "[]")
        except ValueError:
            calls = []
        n += sum(1 for c in calls if isinstance(calls, list) and isinstance(c, dict) and isinstance(c.get("function"), dict)
                 and c["function"].get("name") == name)
    return n


def skills(msgs: list[dict]) -> list[str]:
    """the skills the worker opened itself (skill_view), in order"""
    gelesen = []
    for r in msgs:
        try:
            calls = json.loads(r["tool_calls"] or "[]")
        except ValueError:
            calls = []
        for c in calls if isinstance(calls, list) else []:
            f = c.get("function") if isinstance(c, dict) else None
            if isinstance(f, dict) and f.get("name") == "skill_view":
                try:
                    gelesen.append(str(json.loads(f.get("arguments") or "{}").get("name")))
                except (ValueError, AttributeError):
                    pass
    return gelesen


def gelesen(a) -> tuple[dict, str | None]:
    """the summary as dev takes it from the run's metadata: (its fields, checked for their types; why it is
    missing, or None). Only the fields above pass; anything else is dropped, a wrong type is „unknown“."""
    if a is None:
        return {}, "der Arbeiter schrieb keine Zusammenfassung seiner Sitzung auf den Lauf"
    if not isinstance(a, dict):
        return {}, "die Zusammenfassung der Sitzung auf dem Lauf ist kein Objekt"
    if "unbekannt" in a:
        return {}, str(a["unbekannt"])[:300]
    ganz = lambda v: isinstance(v, int) and not isinstance(v, bool)   # noqa: E731
    tok = a.get("tokens")
    gut = (all(ganz(a.get(k)) for k in ZAHLEN)
           and all(a.get(k) is None or ganz(a[k]) or isinstance(a[k], float) for k in KANN_LEER)
           and all(a.get(k) is None or isinstance(a[k], str) for k in TEXTE)
           and all(a.get(k) is None or isinstance(a[k], bool) for k in JA_NEIN)
           and isinstance(a.get("skills_gelesen"), list) and all(isinstance(x, str) for x in a["skills_gelesen"])
           and isinstance(tok, dict) and ganz(tok.get("prompt")) and ganz(tok.get("antwort"))
           and all(tok.get(k) is None or ganz(tok[k]) for k in ("denken", "cache")))
    if not gut:
        return {}, "die Zusammenfassung der Sitzung auf dem Lauf hat nicht die erwartete Form"
    out = {k: a.get(k) for k in ZAHLEN + KANN_LEER + TEXTE + JA_NEIN}
    out.update(skills_gelesen=[x[:100] for x in a["skills_gelesen"]][:50], tokens={"prompt": tok["prompt"], "antwort": tok["antwort"],
                                                                              "denken": tok.get("denken"), "cache": tok.get("cache")})
    for k in TEXTE:
        out[k] = out[k][:200] if out[k] else out[k]
    for k in JA_NEIN:   # said only by a lane that knows it (the worker's run, not the session)
        if out[k] is None:
            del out[k]
    return out, None
