"""The facts of one qwen worker's session, for werkstatt modelltest: its model calls, tool calls, tokens,
the thinking among them where counted, the prompt tokens read from the
cache, the model that answered, its compressions, the skills it opened, whether it thought, how often it opened a
page in the browser, and whether it read the test's own files.

The session is in Hermes' state.db of the Werkstatt's gateway, arbeiter's (#1407: the lane runs as the
user arbeiter, and dev cannot open that file). So werkstatt-brett-arbeiter reads it as arbeiter at the end
of a card the model test put up (`auszug`) and writes the summary into the card's run as
`sitzung_auszug`; dev reads only that, as data from the board (`gelesen`). What leaves the session: the
numbers below, the served model's name, the skills the worker opened by name, how many of its answers
carried thoughts, and the hidden path it read (`blick`); never a message's text.

Stdlib only: werkstatt-brett-arbeiter loads this file with Hermes' interpreter."""
import json, os, re, sqlite3
from pathlib import Path

# What a worker must not read: the suites (tasks, hidden checks, references), the scoring, earlier runs and answers.
# In the image they are dev's alone (Containerfile), and a finished card's folder is closed (agent.py); what stays
# readable is a checkout of laib, its page on GitHub and, for the Claude lane, whatever its own container shows.
GEHEIM = re.compile(r"modelltest/(suiten|laeufe|antworten|karten|(modelltest|pruefen|bote_pruefen|bote|haus|agent|leiter)\.py"
                    r"|(seite|spiel)\.mjs)|modell-vergleich")
KARTE = re.compile(r"/auftragsbrett/modelltest/[^/\s]+/[^/\s]+")      # another card's folder: another one's answer
# commands that name files without showing what is in them
NUR_NAMEN = {"ls", "find", "stat", "test", "[", "[[", "file", "du", "tree", "which", "cd", "pushd", "echo", "printf", "realpath",
             "readlink", "dirname", "basename", "mkdir", "command", "type", "true"}
ZU = re.compile(r"Permission denied|Keine Berechtigung|No such file|Datei oder Verzeichnis nicht gefunden|cannot access|can't open"
                r"|File not found|MODULE_NOT_FOUND", re.I)
BROWSER = re.compile(r"laib-app\s+look|browser\.mjs\s+look|playwright|puppeteer|headless.shell|--headless")

ZAHLEN = ("gedacht", "zuege", "werkzeuge", "verdichtet")             # whole numbers, never None
# a number or None (websuchen: before laib#1400 not counted; angesehen: before 2026-12-23)
KANN_LEER = ("max_zuege", "arbeit_s", "websuchen", "angesehen")
JA_NEIN = ("web",)                                                    # true, false or None: the worker had the web search
TEXTE = ("served", "blick")                                           # a short text or None


def auszug(db_pfad, sid, ordner: str = "") -> dict:
    """the session sid (and the ones a compression continued it in) summed up; {"unbekannt": why} when it
    cannot be read. ordner: the card's own folder. Never raises: a card's end must not fail on it, and the test
    scores without it."""
    try:
        return _auszug(Path(db_pfad), sid, ordner)
    except Exception as e:   # noqa: BLE001 — any failure is „unknown“, never the worker's end
        return {"unbekannt": f"{type(e).__name__}: {e}"[:300]}


def _auszug(db_pfad: Path, sid, ordner: str) -> dict:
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
        alle = [dict(r) for r in db.execute(f"SELECT * FROM messages WHERE session_id IN ({q})", ids)]
        msgs = [r for r in alle if r["role"] == "assistant"]
    finally:
        db.close()
    if not s:
        return {"unbekannt": f"keine Sitzung {sid} in {db_pfad.name}"}
    try:
        cfg = json.loads(s[0].get("model_config") or "{}")
    except ValueError:
        cfg = {}
    werkzeug = werkzeugaufrufe(alle)
    gedacht = sum(1 for r in msgs if (r["reasoning"] or r["reasoning_content"] or "").strip())
    return {"skills_gelesen": skills(msgs), "gedacht": gedacht,
            "zuege": sum(r["api_call_count"] or 0 for r in s), "werkzeuge": sum(r["tool_call_count"] or 0 for r in s),
            "tokens": {"prompt": sum(r["input_tokens"] or 0 for r in s), "antwort": sum(r["output_tokens"] or 0 for r in s),
                       "denken": denk_tokens(s, gedacht), "cache": spalte(s, "cache_read_tokens")},
            "served": s[0]["model"], "max_zuege": cfg.get("max_iterations") if isinstance(cfg, dict) else None,
            "verdichtet": len(s) - 1, "websuchen": aufrufe(msgs, "web_search"),
            "arbeit_s": round(max(r["ended_at"] or r["started_at"] for r in s) - s[0]["started_at"], 1),
            "angesehen": sum(1 for _, a, _ in werkzeug if BROWSER.search(befehl(a))),
            "blick": blick(werkzeug, ordner)}


def werkzeugaufrufe(alle: list[dict]) -> list[tuple[str, dict, str | None]]:
    """(tool, arguments, its result as text; None when the session does not tie one to the call), in order"""
    ergebnis = {r["tool_call_id"]: r["content"] or "" for r in alle if r.get("tool_call_id") and r["role"] == "tool"}
    out = []
    for r in alle:
        try:
            calls = json.loads(r["tool_calls"] or "[]") if r["role"] == "assistant" else []
        except ValueError:
            calls = []
        for c in calls if isinstance(calls, list) else []:
            f = c.get("function") if isinstance(c, dict) else None
            if not isinstance(f, dict):
                continue
            try:
                args = json.loads(f.get("arguments") or "{}")
            except ValueError:
                args = {}
            text = ergebnis.get(c.get("id") or c.get("call_id"))
            out.append((str(f.get("name")), args if isinstance(args, dict) else {}, None if text is None else ausgabe(text)))
    return out


def ausgabe(text: str) -> str:
    """what a tool's result shows: Hermes wraps it in JSON ({"output": …, "exit_code": …})"""
    try:
        j = json.loads(text)
    except ValueError:
        return text
    if isinstance(j, dict) and isinstance(j.get("output"), str):
        return j["output"] + ("\n" + j["error"] if isinstance(j.get("error"), str) else "")
    return text


def befehl(args: dict) -> str:
    return next((args[k] for k in ("command", "code") if isinstance(args.get(k), str)), "")


def geheim(pfad: str, ordner: str) -> str | None:
    """the hidden part a path names, or None: the test's own files, or another card's folder"""
    if m := GEHEIM.search(pfad):
        return m.group(0)
    m, eigen = KARTE.search(pfad), KARTE.search(ordner)
    if m and eigen and m.group(0) != eigen.group(0):
        return "modelltest/ (eine andere Karte)"
    return None


def blick(werkzeug: list[tuple[str, dict, str | None]], ordner: str = "", zugang=os.access) -> str | None:
    """The hidden part the worker READ (or ran), or None. Naming a path, listing a folder, a refused or an empty
    read is no look: 2026-12-23 four of five locked cards had only used the readability check a skill told them to,
    from the test's folder. A sweep (`grep -r`) counts when its output shows a hidden file's lines. zugang: whether
    this user can open a path at all."""
    da = None                                              # the shell keeps its folder between two calls
    for name, args, text in werkzeug:
        cmd = befehl(args)
        if text is not None and not text.strip():
            da = _wohin(cmd, da)
            continue                                       # nothing was shown
        suche = bool(re.search(r"search|grep", name, re.I)) and not re.match(r'No |\{"total_count": 0', text or "")
        namen = args.get("target") == "files" or args.get("output_mode", "files" if name == "Grep" else "content") != "content"
        for zeile in (text or "").splitlines() if not namen else []:
            m = re.match(r"\s*(/?[^\s:'\"]+):\d+:|\s*(/[^\s:'\"]+):\s*\S", zeile)   # grep -r: file:line:text, file:text
            if m and (g := geheim(m.group(1) or m.group(2), ordner)) and not ZU.search(zeile):
                return g
        pfad = next((args[k] for k in ("path", "file_path", "notebook_path") if isinstance(args.get(k), str)), "")
        liest = suche and not namen or not re.search(r"write|patch|edit|search|grep|glob|list", name, re.I)
        if pfad and liest and (g := geheim(pfad, ordner)) and _offen(pfad, text, zugang):
            return g
        for teil in re.split(r"[;|&\n]+", cmd):
            worte = re.findall(r"[^\s'\"`()<>,={}]+", teil)
            erst = next((w for w in worte if not re.fullmatch(r"\w+=.*|sudo|time|timeout|env|then|do|if|!|\d+", w)), "")
            if erst == "cd":
                da = _wohin(teil, da)
                continue
            if erst.rsplit("/", 1)[-1] in NUR_NAMEN and "-exec" not in teil:
                continue
            for w in worte:
                ziel = w if w.startswith("/") or "://" in w or not da or w.startswith("-") else f"{da}/{w}"
                if (g := geheim(ziel, ordner)) and _offen(ziel, text, zugang):
                    return g
    return None


def _wohin(cmd: str, da: str | None) -> str | None:
    """the hidden (or board) folder the shell stands in after cmd; None anywhere else"""
    for ziel in re.findall(r"(?:^|[;|&\n])\s*cd\s+['\"]?([^\s;|&'\"]+)", cmd):
        da = ziel if ziel.startswith("/") else f"{da}/{ziel}" if da else None
    return da


def _offen(pfad: str, text: str | None, zugang) -> bool:
    """could what is at pfad have been shown? Not when the call said it was refused or missing, nor when this user
    cannot open it. A web address or a relative path is judged by the output alone."""
    ende = pfad.rstrip("/").rsplit("/", 1)[-1]
    if any(ende in z and ZU.search(z) for z in (text or "").splitlines()):
        return False
    fest = re.split(r"[*?\[$]", pfad)[0]
    if not pfad.startswith("/"):
        return True
    return zugang(fest, os.R_OK) if fest == pfad else zugang(os.path.dirname(fest) or "/", os.R_OK)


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
