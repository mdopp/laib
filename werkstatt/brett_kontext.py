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

It also keeps a conversation from looking like a loop: Hermes routes a card
to `triage` when it is blocked twice with the same kind after an unblock
(BLOCK_RECURRENCE_LIMIT 2, kanban_db._route_block), and a question answered
and then a new question is not a loop. Before kanban_block (pre_tool_call,
"modify") the kind alternates against the card's stored block_kind (`art`),
as the Claude lane does for its blocks.
"""
import json, os, sqlite3, time

_last = {"session": None, "verdichtet_um": None}


def kontext(usage, context_length, session_id, now=None):
    """The kontext for this call; notes a compression when the session changed."""
    if _last["session"] and session_id and session_id != _last["session"]:
        _last["verdichtet_um"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    if session_id:
        _last["session"] = session_id
    used = (usage or {}).get("prompt_tokens") or 0
    return {"benutzt": int(used), "fenster": int(context_length or 0), "verdichtet_um": _last["verdichtet_um"]}


def schreiben(db, run_id, k):
    """Merges kontext into the run's metadata; the rest of it stays."""
    conn = sqlite3.connect(db, timeout=30)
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
            meta["kontext"] = k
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


def on_tool_call(tool_name="", args=None, **_):
    if tool_name != "kanban_block" or not isinstance(args, dict):
        return None
    db, task = os.environ.get("HERMES_KANBAN_DB"), os.environ.get("HERMES_KANBAN_TASK")
    if not db or not task:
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
