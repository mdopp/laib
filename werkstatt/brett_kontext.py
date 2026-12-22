"""laib-kontext (ADR 0038): how full a card's context is, for the Homes app's gauge.

A Hermes plugin in the Werkstatt's worker profile (werkstatt-brett places it
as profiles/qwen/plugins/laib-kontext). Hermes' board keeps no token count
(task_runs has summary and metadata, no token columns, v0.22.2), so the
worker reports it: after every model call (post_api_request, Hermes' own
hook) the run's metadata gets

    kontext: {benutzt: <tokens of the last prompt>, fenster: <the model's window>,
              verdichtet_um: <ISO time of the last compression in this run, or null>}

`benutzt` is the prompt of the last call, which is what the context holds
(not the sum over calls). Hermes compresses a conversation by ending its
session and going on in a new one (end_reason compression), so a worker
whose session id changes was compressed then. Written into the run the
dispatcher pinned (HERMES_KANBAN_DB, HERMES_KANBAN_RUN_ID), so the gauge
moves while the card runs. Hermes' complete and block replace the run's
metadata with the worker's own, so the last value also goes to the file
werkstatt-brett-arbeiter names (BRETT_KONTEXT_DATEI), which writes it into
the ended run once the worker is gone. Outside a kanban worker it does
nothing. Stdlib only; a failure never stops the turn.

And, while routing gives the card a stronger tier (laib ADR 0040, BRETT_WEITERGEBEN_DATEI set by the
arbeiter), it holds the two ends a weaker model gets wrong (tor): kanban_complete while the card's own check
(pruefe.py) is red, and kanban_block that asks nothing. Neither happens; the signal goes to the arbeiter, which
hands the card up.

And a completion that says the Werkstatt's sessions are reachable goes through only on `laib status
werkstatt` (gemessen_tor, laib#1563), quoted in its note; otherwise it is held and the worker blocks the card.

It also keeps a conversation from looking like a loop: Hermes routes a card
to `triage` when it is blocked twice with the same kind after an unblock
(BLOCK_RECURRENCE_LIMIT 2, kanban_db._route_block), and a question answered
and then a new question is not a loop. Before kanban_block (pre_tool_call,
"modify") the kind alternates against the card's stored block_kind (`art`),
as the Claude lane does for its blocks.

And it keeps a worker from talking past the owner (card t_191a2533,
2026-12-06: qwen posted seven near-identical status reports in two and a
half minutes, then the block's reason and one more comment repeating it;
after a compression it no longer knew it had already written): before
kanban_comment on its own card ("block") the worker may comment only when
the card's newest line is not already its own — one answer to each line of
the owner, and the one comment before a failing kanban_block. A board that
cannot be read lets the comment through. The owner, 2026-12-06: „das darf
aber nicht darin enden, dass ich jetzt 20 Minuten auf einen Zwischenstand
warten muss“: so the guard also relaxes by time (zwischenstand_erlaubt): 1,
3, 6, 10, 15, 20, 25 … minutes after the owner's last line (or the run's
start, whichever is later) one more short „Zwischenstand: …“ each, every
line of the owner resets it, and a comment that repeats one of the worker's
earlier ones is refused at any time.

And it shows what the worker is doing, without a comment: before every
tool call (pre_tool_call) the run's metadata gets

    stand: {text: <a short German step>, seit: <ISO time of that step>, schritte: <tool calls so far>}

overwritten each time, written like `kontext`. The step comes from a fixed
map of tool names and their arguments (schritt): no model, nothing of a
message, no path, no value; only a name from a known namespace (a service,
a skill) that looks like one. Homes shows it as the card's one live line.

And it notes which of the guide's skills the worker opened (skills_merken): the run's `skills`, begun by the
arbeiter with what the order was given (brett_skills.py), kept in BRETT_SKILLS_DATEI over Hermes' complete.
"""
import difflib, json, os, re, shlex, sqlite3, subprocess, time

_last = {"session": None, "verdichtet_um": None}


def kontext(usage, context_length, session_id, now=None):
    """The kontext for this call; notes a compression when the session changed."""
    if _last["session"] and session_id and session_id != _last["session"]:
        _last["verdichtet_um"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    if session_id:
        _last["session"] = session_id
    used = (usage or {}).get("prompt_tokens") or 0
    return {"benutzt": int(used), "fenster": int(context_length or 0), "verdichtet_um": _last["verdichtet_um"]}


def schreiben(db, run_id, k, key="kontext", timeout=30):
    """Merges kontext (or another key) into the run's metadata; the rest of it stays."""
    conn = sqlite3.connect(db, timeout=timeout)
    try:
        with conn:
            row = conn.execute("SELECT metadata FROM task_runs WHERE id = ?", (int(run_id),)).fetchone()
            if row is None:
                return False
            try:
                meta = json.loads(row[0]) if row[0] else {}
            except ValueError:
                meta = {}
            if not isinstance(meta, dict):
                meta = {}
            meta[key] = k
            conn.execute("UPDATE task_runs SET metadata = ? WHERE id = ?", (json.dumps(meta, ensure_ascii=False), int(run_id)))
        return True
    finally:
        conn.close()


def on_api_response(usage=None, context_length=None, session_id="", **_):
    db, run_id = os.environ.get("HERMES_KANBAN_DB"), os.environ.get("HERMES_KANBAN_RUN_ID")
    if not db or not run_id:
        return None
    k = kontext(usage, context_length, session_id)
    try:
        datei = os.environ.get("BRETT_KONTEXT_DATEI")
        if datei:
            with open(datei, "w") as f:
                json.dump(k, f)
        schreiben(db, run_id, k)
    except Exception:
        pass
    return None


def art(stored, wanted):
    """The block kind that does not repeat the card's last one (dependency waits are not counted)."""
    if wanted == "dependency" or stored != wanted:
        return wanted
    return None if wanted is not None else "needs_input"


def gespeichert(db, task_id):
    """The card's stored block_kind; "" when it cannot be read."""
    try:
        con = sqlite3.connect(db, timeout=10)
        try:
            row = con.execute("SELECT block_kind FROM tasks WHERE id = ?", (task_id,)).fetchone()
        finally:
            con.close()
        return row[0] if row else ""
    except sqlite3.Error:
        return ""


SCHON_GESAGT = ("Kein Kommentar: die letzte Zeile auf der Karte ist schon deine. Was du gerade tust, sieht der "
               "Admin schon auf der Karte, ohne Kommentar. Der nächste kurze Zwischenstand geht in %d Minute(n). Beende "
               "den Lauf mit kanban_complete, oder frag mit kanban_block (feste Möglichkeiten als metadata wahl). "
               "Schreibt der Admin dir, antworte ihm einmal.")
WIEDERHOLT = ("Kein Kommentar: das steht schon auf der Karte. Ein Zwischenstand sagt etwas Neues in einem Satz "
              "(„Zwischenstand: …“), oder du arbeitest weiter.")
BESITZER = ("du", "user", "dashboard")   # the owner's lines on the board (Homes' door files them as „du“)
AEHNLICH = 0.8                           # a comment this close to one of the worker's own is a repeat


def eigen():
    """The worker's author on the board: Hermes' persisted identity, the profile (qwen); "" unknown."""
    try:
        from hermes_cli.profiles import current_profile_name
        return current_profile_name("") or ""
    except Exception:
        return os.environ.get("HERMES_PROFILE", "")


def schwelle(n):
    """Minutes after the owner's last line from which the worker's n-th comment since may be written:
    1, 3, 6, 10, then every 5 more (15, 20, 25 …)."""
    return n * (n + 1) // 2 if n <= 4 else 10 + 5 * (n - 4)


def zwischenstand_erlaubt(minuten, eigene):
    """Whether one more comment may go: eigene of the worker's comments are on the card since the owner's
    last line (or the run's start), minuten have passed since then. The first (the answer) always."""
    return eigene <= 0 or minuten >= schwelle(eigene)


def zeilen(db, task_id):
    """The card's comments, oldest first, as (author, body, created_at); None when they cannot be read."""
    try:
        con = sqlite3.connect(db, timeout=10)
        try:
            return con.execute("SELECT author, body, created_at FROM task_comments WHERE task_id = ? ORDER BY id",
                               (task_id,)).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return None


def laufbeginn(db, run_id):
    """When the run began (Unix seconds); 0 when unknown."""
    try:
        con = sqlite3.connect(db, timeout=10)
        try:
            row = con.execute("SELECT started_at FROM task_runs WHERE id = ?", (int(run_id),)).fetchone()
        finally:
            con.close()
        return int(row[0] or 0) if row else 0
    except (sqlite3.Error, TypeError, ValueError):
        return 0


def _kern(text):
    return " ".join(re.sub(r"^\s*zwischenstand:\s*", "", str(text or ""), flags=re.I).lower().split())


def wiederholt(body, frueher):
    """Whether body says again what one of the worker's earlier comments said."""
    k = _kern(body)
    return bool(k) and any(difflib.SequenceMatcher(None, k, _kern(f)).ratio() >= AEHNLICH for f in frueher)


def kommentar(db, task, args, now=None, run_id=None):
    """None to let a kanban_comment through; Hermes' block when it repeats the worker or comes too soon."""
    if (args.get("task_id") or task) != task:
        return None  # another card: the handoff channel between cards stays open
    wer = eigen()
    rows = zeilen(db, task) if wer else None
    # the Werkstatt's own interim reports (werkstatt-fertig's Melder) are neither the owner's line nor the worker's
    rows = [r for r in rows or [] if not (r[0] == "werkstatt" and str(r[1] or "").startswith("Zwischenstand:"))]
    if not rows:
        return None  # unknown worker, unreadable board, or nothing on the card yet
    if wiederholt(args.get("body"), [b for a, b, _ in rows if a == wer]):
        return {"action": "block", "message": WIEDERHOLT}
    if rows[-1][0] != wer:
        return None  # an answer: the card's newest line is someone else's
    now = time.time() if now is None else now
    run_id = os.environ.get("HERMES_KANBAN_RUN_ID") if run_id is None else run_id
    seit = max([int(t or 0) for a, _, t in rows if a in BESITZER] + [laufbeginn(db, run_id) if run_id else 0])
    eigene = sum(1 for a, _, t in rows if a == wer and int(t or 0) >= seit)
    minuten = (now - seit) / 60
    if zwischenstand_erlaubt(minuten, eigene):
        return None
    warte = max(1, int(schwelle(eigene) - minuten + 0.999))
    return {"action": "block", "message": SCHON_GESAGT % warte}


# What the worker is doing, from its tool calls (stand). Fixed words only: a value of the call never
# reaches the line except a name that matches NAME, from a namespace that holds only names.
NAME = re.compile(r"^[a-z][a-z0-9_.-]{0,47}$")
TESTS = "lässt die Tests laufen"
DATEIEN = "sieht sich Dateien an"
PRUEFUNGEN = "lässt die Prüfungen des Repos laufen"
WERKZEUGE = {
    "read_file": "liest eine Datei", "write_file": "schreibt eine Datei", "patch": "ändert eine Datei",
    "search_files": "durchsucht Dateien", "skills_list": "sieht nach, welche Skills es gibt",
    "skill_manage": "pflegt einen Skill", "todo": "plant die nächsten Schritte", "todo_list": "plant die nächsten Schritte",
    "kanban_show": "liest den Auftrag", "kanban_comment": "schreibt auf die Karte", "kanban_block": "stellt eine Frage",
    "kanban_complete": "schließt den Auftrag ab", "kanban_attachments": "liest die Anhänge",
}
LAIB = {  # laib <verb>: the hand arbeiter reads the box and proposes; {} takes the verb's name argument
    "logs": ("liest die Logs von %s", "liest die Logs"), "journal": "sieht im Tagebuch nach", "propose": "schreibt den Vorschlag",
    "status": "sieht nach, wie es der Box geht", "context": "liest den Zustand der Box", "net": "sieht sich das Netz an",
    "inspect": ("untersucht %s", "untersucht einen Dienst"), "diag": ("untersucht %s", "untersucht einen Dienst"),
    "template": ("liest die Vorlage %s", "liest die Vorlagen"), "inbox": "sieht in die Inbox",
    "planned": "sieht nach, was geplant ist", "befunde": "liest die Befunde", "version": "sieht nach, welche Version läuft",
}
UNTER = {  # program: {its first argument: step}
    "laib-app": {"check": "prüft die Adresse", "new": "legt die App an", "look": "sieht sich die Seite an",
                 "mermaid": "zeichnet ein Diagramm"},
    "werkstatt": {"messen": "misst am Telefon", "automat": "sieht sich die Automationen an",
                  "modelltest": "vergleicht Modelle"},
    "git": {"clone": "holt ein Repo", "commit": "hält die Änderung fest", "push": "schickt die Änderung zu GitHub",
            "diff": "sieht sich die Änderungen an", "log": "sieht sich die Änderungen an",
            "status": "sieht sich die Änderungen an", "show": "sieht sich die Änderungen an"},
    "go": {"test": TESTS, "build": "baut den Code", "vet": "prüft den Code", "run": "startet das Programm"},
    "npm": {"test": TESTS, "ci": "installiert Pakete", "install": "installiert Pakete"},
    "npx": {"playwright": TESTS},
}
PROGRAMME = {
    "werkstatt-wissen": "liest das Wissen der Werkstatt", "gofmt": "prüft die Form des Codes", "pytest": TESTS,
    "loc.sh": PRUEFUNGEN, "ratchet.py": PRUEFUNGEN, "farben.py": PRUEFUNGEN, "drift.sh": PRUEFUNGEN,
    "c4.sh": PRUEFUNGEN, "ablaeufe.py": PRUEFUNGEN, "pins.sh": PRUEFUNGEN, "copies.sh": PRUEFUNGEN,
    "curl": "prüft eine Verbindung", "dig": "prüft eine Verbindung", "ping": "prüft eine Verbindung",
    "openssl": "prüft eine Verbindung",
    **{p: DATEIEN for p in ("grep", "rg", "find", "ls", "cat", "head", "tail", "sed", "less", "wc", "tree", "jq", "diff")},
}
VORSPANN = ("cd", "export", "source", ".", "set", "true", "echo", "sleep", "timeout", "env", "time")


def _name(v):
    v = str(v or "").strip()
    return v if NAME.match(v) else ""


def _einsetzen(muster, name):
    """A step, or (with a name, without): („liest die Logs von %s“, „liest die Logs“)."""
    if isinstance(muster, str):
        return muster
    return muster[0] % name if name else muster[1]


def _woerter(segment):
    try:
        return shlex.split(segment)
    except ValueError:
        return segment.split()


def befehl(command):
    """The step of a terminal command: its first program that is not cd, export or the like."""
    for segment in re.split(r"&&|\|\||[;|\n]", str(command or "")):
        w = [x for x in _woerter(segment) if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", x)]
        while w and (w[0] in VORSPANN or w[0].isdigit()):
            w = [] if w[0] in ("cd", "export", "source", ".", "set", "true", "echo", "sleep") else w[1:]
        if not w:
            continue
        prog, rest = os.path.basename(w[0]), []
        it = iter(w[1:])
        for x in it:
            if prog == "git" and x in ("-C", "-c"):
                next(it, None)   # git -C <folder>: the folder is no subcommand
            elif not x.startswith("-"):
                rest.append(x)
        if prog == "laib":
            verb = rest[0] if rest else ""
            if verb == "template" and rest[1:2] == ["lint"]:
                return "prüft die Vorlage"
            name = next((n for n in map(_name, rest[1:]) if n), "")
            return _einsetzen(LAIB[verb], name) if verb in LAIB else "fragt Laib"
        if prog == "gh":
            sub = " ".join(rest[:2])
            if sub == "pr create":
                return "öffnet den Pull Request"
            if sub == "pr merge":
                return "führt den Pull Request zusammen"
            if sub == "pr checks" or rest[:1] == ["run"]:
                return "sieht nach, ob die Prüfungen grün sind"
            return "fragt GitHub"
        if prog.startswith("python"):
            if "unittest" in w or "pytest" in w:
                return TESTS
            script = next((os.path.basename(x) for x in rest if x.endswith(".py")), "")
            return PROGRAMME.get(script, "führt ein Skript aus")
        if prog in UNTER:
            return UNTER[prog].get(rest[0] if rest else "", "arbeitet mit " + prog)
        return PROGRAMME.get(prog, "führt einen Befehl aus")
    return "führt einen Befehl aus"


def schritt(tool_name, args):
    """The short German step a tool call is; None for a call that is no step (the heartbeat)."""
    args = args if isinstance(args, dict) else {}
    if tool_name == "kanban_heartbeat":
        return None
    if tool_name == "terminal":
        return befehl(args.get("command"))
    if tool_name == "skill_view":
        return _einsetzen(("lädt den Skill %s", "lädt einen Skill"), _name(args.get("name")))
    if tool_name in WERKZEUGE:
        return WERKZEUGE[tool_name]
    if str(tool_name).startswith("kanban_"):
        return "arbeitet am Auftragsbrett"
    return "arbeitet mit einem Werkzeug"


# The Claude lane's tools (claudelane.py reads them from Claude Code's stream): the same words, the same rule.
CLAUDE = {
    "Read": "liest eine Datei", "Grep": "durchsucht Dateien", "Glob": "durchsucht Dateien", "LS": DATEIEN,
    "Edit": "ändert eine Datei", "MultiEdit": "ändert eine Datei", "NotebookEdit": "ändert eine Datei",
    "Write": "schreibt eine Datei", "WebSearch": "sucht im Netz", "Task": "gibt eine Teilaufgabe ab",
    "Agent": "gibt eine Teilaufgabe ab", "TodoWrite": "plant die nächsten Schritte",
    "BashOutput": "wartet auf einen Befehl", "KillShell": "beendet einen Befehl", "KillBash": "beendet einen Befehl",
    "StructuredOutput": "schreibt die Antwort",
}
HOST = re.compile(r"^(?=.{1,63}$)[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")


def _host(url):
    """A URL's host and nothing else of it; "" when it has none that looks like one."""
    try:
        from urllib.parse import urlsplit
        h = (urlsplit(str(url or "").strip()).hostname or "").lower()
    except ValueError:
        return ""
    return h if HOST.match(h) else ""


def schritt_claude(tool_name, args):
    """The step of one of Claude Code's tool calls, as schritt for Hermes' tools."""
    args = args if isinstance(args, dict) else {}
    tool_name = str(tool_name or "")
    if tool_name == "Bash":
        return befehl(args.get("command"))
    if tool_name == "WebFetch":
        return _einsetzen(("liest die Seite %s", "liest eine Seite"), _host(args.get("url")))
    if tool_name == "Skill":
        return _einsetzen(("lädt den Skill %s", "lädt einen Skill"), _name(args.get("skill") or args.get("command")))
    if tool_name in CLAUDE:
        return CLAUDE[tool_name]
    if tool_name.startswith("mcp__laib__laib_"):
        verb = tool_name[len("mcp__laib__laib_"):]
        return _einsetzen(LAIB[verb], "") if verb in LAIB else "fragt Laib"
    return "arbeitet mit einem Werkzeug"


_stand = {"run": None, "schritte": 0}


def stand(tool_name, args, run_id, now=None):
    """The run's live line for this call, its step counted; None for a call that is no step."""
    text = schritt(tool_name, args)
    if text is None:
        return None
    if _stand["run"] != run_id:
        _stand.update(run=run_id, schritte=0)
    _stand["schritte"] += 1
    return {"text": text, "seit": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "schritte": _stand["schritte"]}


def stand_schreiben(tool_name, args):
    db, run_id = os.environ.get("HERMES_KANBAN_DB"), os.environ.get("HERMES_KANBAN_RUN_ID")
    if not db or not run_id:
        return
    try:
        s = stand(tool_name, args, run_id)
        if s:
            schreiben(db, run_id, s, key="stand", timeout=5)   # a busy board costs the turn seconds, never more
    except Exception:
        pass


def ohne_frage(text, wahl=None):
    """a block that asks nothing: no question mark, no choices (brett_route.block_ohne_frage, the same rule)"""
    t = text or ""
    return not wahl and "?" not in t and not re.search(r"(?im)^\s*wahl:", t)


PRUEFUNG_S = 180


def tor(tool_name, args, env=None, run=subprocess.run):
    """The gate of routing (laib ADR 0040), only while the card has a stronger tier (the arbeiter sets
    BRETT_WEITERGEBEN_DATEI then): kanban_complete while the card's own check (pruefe.py in its folder) is red,
    or kanban_block that asks nothing, does not happen; the signal goes into the file for the arbeiter, which
    hands the card up within seconds, and the worker reads why. None lets the call through."""
    env = os.environ if env is None else env
    datei = env.get("BRETT_WEITERGEBEN_DATEI")
    if tool_name == "kanban_complete" and not datei:
        return fertig_tor(env, run, args)
    if not datei or tool_name not in ("kanban_complete", "kanban_block"):
        return None
    if tool_name == "kanban_block":
        wahl = ((args or {}).get("metadata") or {}).get("wahl") if isinstance((args or {}).get("metadata"), dict) else None
        if not ohne_frage((args or {}).get("reason"), wahl):
            return None
        signal, text = {"art": "block_ohne_frage"}, ("Nicht blockiert: ohne Frage an den Admin übernimmt ein stärkeres "
                                                     "Modell die Karte. Hör jetzt auf.")
    else:
        ws = env.get("HERMES_KANBAN_WORKSPACE") or ""
        if not ws or not os.path.isfile(os.path.join(ws, "pruefe.py")):
            return fertig_tor(env, run, args)   # no check, no hand-up; the note says what measured it
        try:
            gruen = run(["python3", "pruefe.py"], cwd=ws, capture_output=True, timeout=PRUEFUNG_S).returncode == 0
        except (OSError, subprocess.SubprocessError):
            gruen = False
        if gruen:
            return fertig_tor(env, run, args)   # green: through, with the proof in the note
        signal, text = {"art": "pruefung"}, ("Nicht abgeschlossen: die Prüfung (python3 pruefe.py) ist rot. Ein stärkeres "
                                             "Modell übernimmt die Karte. Hör jetzt auf.")
    try:
        with open(datei, "w") as f:
            json.dump(signal, f)
    except OSError:
        return None
    return {"action": "block", "message": text}


# A worker says „erreichbar“ only on a measurement (laib#1563). On card t_e4fb32a5 (2026-12-13) a worker
# wrote „die Claude-Sitzungen … sind jetzt erreichbar. Die Fehlermeldungen zur Remote Control sind behoben“
# while the Werkstatt's check was red the whole time: its own reading. So a completion that says the
# Werkstatt's sessions are reachable, connected, restarted or fixed goes through only when `laib status
# werkstatt` says so: the service green (or paused by a person, every session measured „erreichbar“), and
# its closing note quotes that line. Otherwise the card stays open, blocked with what the worker saw. Both
# lanes: this plugin for the lane qwen (gemessen_tor), claudelane.finish for the Claude lane.
SITZUNG = re.compile(r"(?i)sitzung|session|remote[ -]?control|(?<!\w)/rc\b|claude-app")
ERREICHBAR = re.compile(r"(?i)erreichbar|verbunden|verbindet sich|neu gestartet|läuft wieder|laufen wieder|behoben|reachable|connected")


def behauptet_erreichbar(text):
    """whether a closing text says something about the Werkstatt's sessions being reachable"""
    t = text or ""
    return bool(SITZUNG.search(t) and ERREICHBAR.search(t))


def werkstatt_gemessen(run=subprocess.run, laib="laib"):
    """(green, the line to quote): `laib status werkstatt` now; anything unread is not green"""
    try:
        p = run([laib, "status", "werkstatt"], capture_output=True, text=True, timeout=60)
        st = json.loads(p.stdout)
        svc = next(x for x in st.get("services") or [] if isinstance(x, dict) and x.get("name") == "werkstatt")
    except (OSError, ValueError, TypeError, AttributeError, StopIteration, subprocess.SubprocessError):
        return False, "laib status werkstatt: nicht gelesen"
    state = str(svc.get("state") or "unbekannt")
    sitz = [x for x in (svc.get("eigenes") or {}).get("sitzungen") or [] if isinstance(x, dict)]
    ok = [x for x in sitz if x.get("zustand") == "erreichbar"]
    line = "laib status werkstatt: %s · %d von %d Claude-Sitzungen erreichbar" % (state, len(ok), len(sitz))
    nicht = ["%s (%s)" % (x.get("name"), x.get("warum") or x.get("zustand")) for x in sitz if x not in ok]
    if nicht:
        line += "; nicht erreichbar: " + ", ".join(nicht)
    return bool(sitz) and len(ok) == len(sitz) and state in ("grün", "pausiert"), line


def gemessen_tor(tool_name, args, run=subprocess.run):
    """kanban_complete that claims the sessions reachable: through with the measurement quoted, or held"""
    if tool_name != "kanban_complete" or not isinstance(args, dict):
        return None
    text = " ".join(str(args.get(k) or "") for k in ("summary", "result"))
    if not behauptet_erreichbar(text):
        return None
    gruen, line = werkstatt_gemessen(run)
    if gruen:
        quote = " Gemessen: " + line + "."
        return {"action": "modify", "args": dict(args, **{k: str(args[k]) + quote for k in ("summary", "result") if args.get(k)})}
    return {"action": "block", "message": (
        "Nicht abgeschlossen: du schreibst, die Werkstatt-Sitzungen seien erreichbar oder repariert, aber die Messung sagt "
        "etwas anderes (" + line + "). Schließ die Karte nicht ab: blockiere sie mit kanban_block, schreib, was du gesehen "
        "hast und dass die Messung nicht grün ist, und frag, ob der Besitzer selbst nachsehen soll.")}


def modul(name, pfad=None):
    """a module of the Werkstatt: pfad, beside this file in the repo, /opt/werkstatt in the image (the plugin itself is
    a copy in the lane's profile); None without it"""
    import importlib.util
    for p in (pfad, os.path.join(os.path.dirname(os.path.realpath(__file__)), name + ".py"), "/opt/werkstatt/" + name + ".py"):
        if p and os.path.isfile(p):
            spec = importlib.util.spec_from_file_location("werkstatt_" + name, p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


def fertig_modul(env):
    """werkstatt-fertig's module (laib#1566)"""
    return modul("fertig", env.get("BRETT_FERTIG_MODUL"))


def skills_merken(tool_name, args, env=None):
    """a guide skill this call opens, noted once in the run's `skills` and its file; never stops the call"""
    env = os.environ if env is None else env
    datei, db, run_id = env.get("BRETT_SKILLS_DATEI"), env.get("HERMES_KANBAN_DB"), env.get("HERMES_KANBAN_RUN_ID")
    if not datei or tool_name not in ("skill_view", "read_file", "terminal"):
        return
    try:
        S = modul("brett_skills")
        name, stand = S.geoeffnet(tool_name, args), S.lesen(datei)
        if name and stand and S.merken(stand, name):
            with open(datei, "w") as f:
                json.dump(stand, f)
            schreiben(db, run_id, stand, key="skills", timeout=5)
    except Exception:
        pass


def brief(db, task_id):
    """the card's brief (its body); "" when it cannot be read"""
    try:
        con = sqlite3.connect(db, timeout=10)
        try:
            row = con.execute("SELECT body FROM tasks WHERE id = ?", (task_id,)).fetchone()
        finally:
            con.close()
        return (row[0] or "") if row else ""
    except sqlite3.Error:
        return ""


def fertig_tor(env, run=subprocess.run, args=None):
    """the loop against „Fertig, wenn …“ (laib#1566 §5), on every card but a model test's (BRETT_FERTIG=aus, set by
    the arbeiter): kanban_complete runs the card's check, and a red one does not end the card; the worker reads
    what is missing and goes on, within the budget, then asks the owner (werkstatt-fertig's entscheiden). None
    lets the call through, also when anything here fails: the gate never strands a worker. A card it may end gets
    the proof into its note („modify“); one whose Inbox card still waits is held: the worker blocks it, and
    werkstatt-wecken gives it back after the owner's tap."""
    if env.get("BRETT_FERTIG") == "aus":
        return None
    ws = env.get("HERMES_KANBAN_WORKSPACE") or ""
    F = fertig_modul(env)
    if F is None or not ws:
        return None
    db, task, run_id = env.get("HERMES_KANBAN_DB"), env.get("HERMES_KANBAN_TASK"), env.get("HERMES_KANBAN_RUN_ID")
    text = brief(db, task) if db and task else ""
    beginn = (laufbeginn(db, run_id) if db and run_id else 0) or 0
    art, satz = F.entscheiden(ws, beginn, text, "qwen", run=run)
    if art not in F.DURCH:
        return {"action": "block", "message": satz}
    # done only with proof: the closing note carries the check run just now, or „Nicht gemessen“
    a = args if isinstance(args, dict) else {}
    teile = {k: (str(a[k]) + " " + satz).strip() for k in ("summary", "result") if a.get(k)} or {"summary": satz}
    return {"action": "modify", "args": dict(a, **teile)}


def zusammen(tool_name, args, tore=None):
    """the gates one after the other: a block ends it, a modify's args go on to the next gate, and the last args
    are the call's (the proof of werkstatt-fertig, then the measurement of laib#1563, both in the note)"""
    geaendert = None
    for t in tore or (tor, gemessen_tor):
        r = t(tool_name, geaendert if geaendert is not None else args)
        if r and r.get("action") == "block":
            return r
        if r and r.get("action") == "modify":
            geaendert = {**(args or {}), **(geaendert or {}), **r["args"]}
    return {"action": "modify", "args": geaendert} if geaendert is not None else None


def on_tool_call(tool_name="", args=None, **_):
    stand_schreiben(tool_name, args)
    skills_merken(tool_name, args)
    try:
        gesperrt = zusammen(tool_name, args)
    except Exception:
        gesperrt = None
    if gesperrt:
        return gesperrt
    if tool_name not in ("kanban_block", "kanban_comment") or not isinstance(args, dict):
        return None
    db, task = os.environ.get("HERMES_KANBAN_DB"), os.environ.get("HERMES_KANBAN_TASK")
    if not db or not task:
        return None
    if tool_name == "kanban_comment":
        try:
            return kommentar(db, task, args)
        except Exception:
            return None
    try:
        stored = gespeichert(db, task)
        if stored == "":
            return None
        kind = art(stored, args.get("kind"))
        return None if kind == args.get("kind") else {"action": "modify", "args": {"kind": kind}}
    except Exception:
        return None


def register(ctx):
    ctx.register_hook("post_api_request", on_api_response)
    ctx.register_hook("pre_tool_call", on_tool_call)
