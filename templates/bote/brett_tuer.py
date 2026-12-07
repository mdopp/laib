"""bote-brett: the Auftragsbrett's door for Homes (ADR 0038 §4, owner 2026-12-04).

Homes reads and writes the board through Hermes' own Kanban REST API
(plugins/kanban/dashboard/plugin_api.py, v0.22.2), not through Laib:
„Laib muss sicher und stabil sein“, and the board is not the box's state.
This is not Hermes' dashboard. The dashboard serves the whole agent (its
config, files, chat terminal, sessions, MCP, OAuth) and on any bind but
loopback swaps its session token for a cookie login; started headless it
also runs a cron ticker. Here only Hermes' Kanban handlers run, called
with fixed arguments, and only these routes exist:

    GET   /api/plugins/kanban/board                     the board's columns; archived cards only while their
                                                        last change is within ERLEDIGT_TAGE (below)
    GET   /api/plugins/kanban/tasks/{id}                a card, its comments, runs, files
    POST  /api/plugins/kanban/tasks                     a new card: title, body, assignee qwen|claude, triage
                                                        (true: it starts in Besprechung, below), and Hermes'
                                                        idempotency_key only as inbox-<n> (below), and
                                                        metadata only as {"probe": true|false} (below)
    PATCH /api/plugins/kanban/tasks/{id}                {"status": "ready"} on a blocked card (unblock) or a
                                                        triage card („Los“); {"status": "triage"} on a ready,
                                                        running or blocked card („Anhalten“); {"body": brief}
                                                        on a triage card only; {"status": "archived"} on any
                                                        card but a running one („Wegräumen“, below); or
                                                        {"model_override": m}: the card's model (below)
    POST  /api/plugins/kanban/tasks/{id}/comments       a line from „du“, or from „hausmodell“ on a triage card
    GET   /api/plugins/kanban/tasks/{id}/attachments    its files
    POST  /api/plugins/kanban/tasks/{id}/attachments    a file, always from „du“
    GET   /api/plugins/kanban/attachments/{id}          a file's bytes
    POST  /api/plugins/kanban/tasks/{id}/reassign       to qwen or claude, a running card released first

The card's model (owner 2026-12-05: any model llama offers, or Claude) is
Hermes' own per-card `model_override`, which its dispatcher passes to the
worker as `-m`. The door sets it only to a model in llama's current list
(GET MODEL_URL/models, the proxy's catalogue, asked at each change) or to
`claude`, which is the other lane: the override cleared, the card
reassigned to `claude`; `claude-sonnet` and `claude-opus` go to that lane
too, kept as the override, which the Claude lane turns into `--model
sonnet|opus` (owner 2026-12-06: Sonnet and Opus as references); a model of the box puts a card of the claude lane
back on `qwen`. A model whose window llama lists below Hermes' floor
(MIN_FENSTER, a worker refuses it at its start; field bug 2026-12-08,
Gemma 4 E4B at 32k) is refused too. Anything else is refused with a German sentence (422);
when llama does not answer, nothing changes (503). A new card still names
no model: its worker starts on the lane's own and writes it on the card.

**Besprechung** (owner 2026-12-05, „Besprechung als Normalfall“): a new
card starts in Hermes' `triage`, which its dispatcher never spawns (and
never decomposes: the Werkstatt sets `kanban.auto_decompose: false`).
There the household model talks with the owner and keeps the card's body
as its brief („Was: … / Fertig, wenn: … / Grenzen: …“); Homes asks the
model and posts its line as `hausmodell`, which the door allows only on a
triage card, as it allows a new body only there: what a worker took up is
not rewritten under it. „Los“ is triage → ready, the worker's task is the
brief. „Anhalten“ is back to triage: Hermes ends the run as reclaimed and
frees the claim; the worker sees its run gone and stops (the Werkstatt's
arbeiter and Claude lane watch for it), and gives the GPU back.

**Mit der Box besprechen** (laib#1429): an Inbox entry talked through
on a card. Homes files it with Hermes' own `idempotency_key`
`inbox-<n>`, so the same entry opens the same card: Hermes returns the
card that has the key unless it is archived. No other key is taken: the
key names an Inbox entry and nothing else, and a card's id stays
Hermes'. The card's decision stays in Laib's Inbox.

**Probe** (laib ADR 0039 §6, homes#461): Homes' „Ausprobieren“ files its
card with `metadata: {"probe": true}`. Hermes' card has no metadata, so
the door stores the mark in Hermes' own `tenant` field as `probe` — the
one field a card carries that the lanes read back and nothing else here
sets. A lane runs such a card's session with LAIB_PROBE=1, so every
proposal it files is a Probe in Laib's Inbox, shown and never approved.
`metadata` takes `probe` (a JSON boolean) and nothing else.

**Wegräumen** (owner 2026-12-07: „Wie werde ich alte wieder los?“):
`{"status": "archived"}` is Hermes' own archive of a card, which Homes asks
for an admin's „Wegräumen“ (and for a „Besprechen: #n“ card once Inbox
entry n is decided). Not a running card (409): Hermes' archive would kill
the worker's pid on the host it runs on, and that is the Werkstatt, not
this container — „Anhalten“ first. An archived card is archived again
without a change (200): a second tap, or the app's undo window ending
twice, is no error. Nothing is deleted: the card stays in Hermes'
`archived` column (below), and Hermes' delete stays outside the door.

**Erledigt** (owner 2026-12-06: the app's „Erledigt (n)“ row was never
there): the board answers with Hermes' `archived` column too, but only the
cards whose last change (their newest event, or their completion) is at
most ERLEDIGT_TAGE days old, so the answer stays small; `done` cards are
always there, as Hermes shows them. The model test archives each card after
scoring (werkstatt modelltest): without this a finished card vanished at once.

Everything else is 404: no delete, no dispatch, no terminate, no boards,
no config, no profiles, no WebSocket. The board is always `haus`; a
request naming another is refused (403). A body field the route does not
name is refused (422): no workspace path, no skills, no model but llama's or claude(-sonnet|-opus),
no author but „du“ (and „hausmodell“ in Besprechung). The bearer is BRETT_KEY (the template's secret
BOTE_BRETT_KEY, generated on add). The door never dispatches: Hermes'
dispatcher is the Werkstatt gateway's.
"""

import hmac
import json
import os
import sys
import time
import urllib.request
from typing import Literal, Optional, Union

sys.path.insert(0, os.environ.get("HERMES_SRC", "/opt/hermes"))

from fastapi import FastAPI, File, HTTPException, Request, UploadFile  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field, StrictBool  # noqa: E402

from hermes_cli import kanban_db  # noqa: E402
from plugins.kanban.dashboard import plugin_api as hermes  # noqa: E402

BOARD = "haus"
PROBE = "probe"   # a trial's card: Hermes' own tenant, the one field of a card the lanes read back (laib ADR 0039 §6)
OWNER = "du"
PREFIX = "/api/plugins/kanban"
MAX_BODY = 26 << 20  # Hermes' 25 MB attachment cap and a multipart envelope
ERLEDIGT_TAGE = 14   # how long an archived card stays on the board's answer (owner 2026-12-06)
Lane = Literal["qwen", "claude"]


def key() -> str:
    return os.environ.get("BRETT_KEY", "").strip()


def refused(request: Request) -> Optional[JSONResponse]:
    """Every request, before its route is looked up: the bearer, the one board, a body no bigger than a file."""
    want = key()
    got = request.headers.get("authorization", "")
    if not want or not hmac.compare_digest(got.encode(), f"Bearer {want}".encode()):
        return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    if request.query_params.get("board", BOARD) != BOARD:
        return JSONResponse({"detail": f"only the board {BOARD!r}"}, status_code=403)
    size = request.headers.get("content-length") or "0"
    if not size.isdigit() or int(size) > MAX_BODY:
        return JSONResponse({"detail": "too large"}, status_code=413)
    return None


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CardMeta(Strict):
    probe: StrictBool = False   # a trial's card (laib ADR 0039 §6): nothing else is taken here


class NewCard(Strict):
    title: str = Field(min_length=1, max_length=200)
    body: Optional[str] = Field(default=None, max_length=20000)
    assignee: Lane = "qwen"
    triage: bool = False
    idempotency_key: Optional[str] = Field(default=None, pattern=r"^inbox-[1-9][0-9]{0,8}$")
    metadata: CardMeta = CardMeta()


class Unblock(Strict):
    status: Literal["ready", "triage", "archived"]


class Brief(Strict):
    body: str = Field(min_length=1, max_length=20000)


class SetModel(Strict):
    model_override: str = Field(min_length=1, max_length=100)


class Comment(Strict):
    body: str = Field(min_length=1, max_length=20000)
    author: Literal["du", "hausmodell"] = OWNER


class Lanes(Strict):
    profile: Lane


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def door(request: Request, call_next):
    return refused(request) or await call_next(request)


@app.get(PREFIX + "/board")
async def board():
    b = await hermes.get_board_endpoint(tenant=None, include_archived=True, board=BOARD,
                                        workflow_template_id=None, current_step_key=None)
    return recent_archive(b)


def recent_archive(b: dict) -> dict:
    """The board without the archived cards whose last change is older than ERLEDIGT_TAGE; a new dict,
    since Hermes may hand the same answer to a concurrent reader."""
    since = int(time.time()) - ERLEDIGT_TAGE * 86400
    with hermes._board_conn(BOARD) as (_b, conn):
        recent = {r[0] for r in conn.execute(
            "SELECT t.id FROM tasks t WHERE t.status = 'archived' AND MAX("
            " COALESCE((SELECT MAX(e.created_at) FROM task_events e WHERE e.task_id = t.id), 0),"
            " COALESCE(t.completed_at, 0)) >= ?", (since,))}
    cols = [dict(c, tasks=[t for t in c["tasks"] if t["id"] in recent]) if c["name"] == "archived" else c
            for c in b["columns"]]
    return dict(b, columns=cols)


@app.get(PREFIX + "/tasks/{task_id}")
def task(task_id: str):
    return hermes.get_task(task_id, board=BOARD, run_state_type=None, run_state_name=None)


@app.post(PREFIX + "/tasks")
def create(card: NewCard):
    return hermes.create_task(hermes.CreateTaskBody(title=card.title, body=card.body, assignee=card.assignee,
                                                    triage=card.triage, idempotency_key=card.idempotency_key,
                                                    tenant=PROBE if card.metadata.probe else None),
                              board=BOARD)


MIN_FENSTER = 64000   # Hermes' MINIMUM_CONTEXT_LENGTH: a worker on a smaller window does not start (werkstatt/brett_arbeiter.py)


def box_models() -> Optional[dict]:
    """The presets llama offers now (the proxy's catalogue, laib-lease), {id: entry}; None when it does not answer."""
    url = os.environ.get("MODEL_URL", "").strip().rstrip("/")
    if not url:
        return None
    try:
        with urllib.request.urlopen(url + "/models", timeout=5) as r:
            data = json.load(r).get("data") or []
    except (OSError, ValueError, AttributeError):
        return None
    return {str(m["id"]): m for m in data if isinstance(m, dict) and m.get("id")}


def zu_klein(entry: dict) -> bool:
    ctx = entry.get("ctx")
    return isinstance(ctx, int) and not isinstance(ctx, bool) and 0 < ctx < MIN_FENSTER


def the_card(task_id: str):
    with hermes._board_conn(BOARD) as (_b, conn):
        t = kanban_db.get_task(conn, task_id)
    if t is None:
        raise HTTPException(status_code=404, detail=f"task {task_id} not found")
    return t


@app.patch(PREFIX + "/tasks/{task_id}")
def patch(task_id: str, want: Union[Unblock, SetModel, Brief]):
    if isinstance(want, SetModel):
        return set_model(task_id, want.model_override.strip())
    if isinstance(want, Brief):
        return brief(task_id, want.body)
    if want.status == "triage":
        return anhalten(task_id)
    if want.status == "archived":
        return wegraeumen(task_id)
    return unblock(task_id)


CLAUDE_MODELS = ("claude", "claude-sonnet", "claude-opus")   # the Claude lane's (werkstatt/claudelane.py MODELLE)


def set_model(task_id: str, model: str):
    """The card's model: one of llama's, or claude(-sonnet|-opus) (the other lane). Never a model llama does not list."""
    ids = box_models()
    if ids is None:
        raise HTTPException(status_code=503, detail="Die Modelle der Box sind gerade nicht zu sehen: das Sprachmodell "
                                                    "antwortet nicht. Es bleibt beim bisherigen; versuch es gleich noch einmal.")
    if model not in CLAUDE_MODELS and model not in ids:
        raise HTTPException(status_code=422, detail="Das Modell „%s“ hat die Box nicht. Sie hat: %s – oder Claude "
                                                    "(claude, claude-sonnet, claude-opus)."
                                                    % (model, ", ".join(ids) or "keines"))
    if model in ids and zu_klein(ids[model]):
        name = ids[model].get("short") or ids[model].get("label") or model
        raise HTTPException(status_code=422, detail="%s kann keine Aufträge bearbeiten – sein Gedächtnis ist zu klein "
                                                    "(%dk, ein Auftrag braucht 64k). Wähl ein anderes Modell oder Claude."
                                                    % (name, (ids[model]["ctx"] + 500) // 1000))
    t = the_card(task_id)
    lane = "claude" if model in CLAUDE_MODELS else "qwen"
    body = hermes.UpdateTaskBody(clear_model_override=True) if model == "claude" else hermes.UpdateTaskBody(model_override=model)
    hermes.update_task(task_id, body, board=BOARD)
    if t.assignee != lane:
        hermes.reassign_task_endpoint(
            task_id, hermes.ReassignBody(profile=lane, reclaim_first=True, reason="umgehängt in Homes"), board=BOARD)
    return hermes.get_task(task_id, board=BOARD, run_state_type=None, run_state_name=None)


def unblock(task_id: str):
    # Hermes' PATCH to ready also takes a running card off its worker and reopens a reviewed one;
    # the door lets it do only a reply's work (a question answered) and „Los“ (a Besprechung ends)
    t = the_card(task_id)
    if t.status not in ("blocked", "triage"):
        raise HTTPException(status_code=409, detail=f"task {task_id} is {t.status}, not blocked or triage")
    return hermes.update_task(task_id, hermes.UpdateTaskBody(status="ready"), board=BOARD)


def anhalten(task_id: str):
    """„Anhalten“: back to Besprechung. Hermes ends a running card's run (reclaimed) and frees its claim;
    the worker, in the Werkstatt, sees its run gone and stops. Not a card that is done, in review or there."""
    t = the_card(task_id)
    if t.status not in ("ready", "todo", "running", "blocked"):
        raise HTTPException(status_code=409, detail=f"task {task_id} is {t.status}, nothing to stop")
    return hermes.update_task(task_id, hermes.UpdateTaskBody(status="triage"), board=BOARD)


def wegraeumen(task_id: str):
    """„Wegräumen“: Hermes' archive, never of a running card (its worker is the Werkstatt's, not this
    container's: Hermes would signal a pid here). Archived already: the card as it is."""
    t = the_card(task_id)
    if t.status == "running":
        raise HTTPException(status_code=409, detail=f"task {task_id} is running: stop it first")
    if t.status != "archived":
        hermes.update_task(task_id, hermes.UpdateTaskBody(status="archived"), board=BOARD)
    return hermes.get_task(task_id, board=BOARD, run_state_type=None, run_state_name=None)


def brief(task_id: str, body: str):
    """The brief is the card's body, written only in Besprechung: a worker's task does not change under it."""
    if the_card(task_id).status != "triage":
        raise HTTPException(status_code=409, detail=f"task {task_id} is not in triage: its brief is fixed")
    return hermes.update_task(task_id, hermes.UpdateTaskBody(body=body), board=BOARD)


@app.post(PREFIX + "/tasks/{task_id}/comments")
def comment(task_id: str, line: Comment):
    if line.author != OWNER and the_card(task_id).status != "triage":
        raise HTTPException(status_code=409, detail=f"task {task_id} is not in triage: the household model talks only there")
    return hermes.add_comment(task_id, hermes.CommentBody(body=line.body, author=line.author), board=BOARD)


@app.get(PREFIX + "/tasks/{task_id}/attachments")
def files(task_id: str):
    return hermes.list_task_attachments(task_id, board=BOARD)


@app.post(PREFIX + "/tasks/{task_id}/attachments")
async def attach(task_id: str, file: UploadFile = File(...)):
    return await hermes.upload_task_attachment(task_id, file=file, board=BOARD, uploaded_by=OWNER)


@app.get(PREFIX + "/attachments/{attachment_id}")
def attachment(attachment_id: int):
    return hermes.download_attachment(attachment_id, board=BOARD)


@app.post(PREFIX + "/tasks/{task_id}/reassign")
def reassign(task_id: str, lane: Lanes):
    return hermes.reassign_task_endpoint(
        task_id, hermes.ReassignBody(profile=lane.profile, reclaim_first=True, reason="umgehängt in Homes"), board=BOARD)


def main() -> int:
    import uvicorn
    if not key():
        print("bote-brett: BRETT_KEY is empty: no door without its key", file=sys.stderr)
        return 1
    os.umask(0o002)  # the board's folder is shared with the Werkstatt's dev (group 10000, werkstatt-brett teilen)
    host, _, port = os.environ.get("BRETT_LISTEN", "0.0.0.0:8647").rpartition(":")
    uvicorn.run(app, host=host, port=int(port), proxy_headers=False, server_header=False, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
