"""bote-brett, the Auftragsbrett's door for Homes (ADR 0038 §4, owner 2026-12-04), against Hermes itself.

Runs with Hermes' own Python: CI runs it in the image the Bote pins
(values.example.yml HERMES_IMAGE), HERMES_SRC=/opt/hermes, and fails there
if Hermes does not import (BRETT_HERMES_PFLICHT). Elsewhere it is skipped.
Nothing here fakes Hermes: the door calls Hermes' Kanban handlers on a
real board folder.

What it holds:
- no route of Hermes' Kanban API but the nine Homes needs answers, with
  the key or without; without the key nothing answers at all;
- the board is haus: a request naming another is refused and writes nothing;
- a body field the route does not name is refused (no workspace, no
  skills, no model, no author but „du“, no lane but qwen and claude);
- a card's round trip: filed, a line from du, a question answered (the
  card back to ready, only from blocked), a file up and down, the other
  lane; and the door serves it over HTTP as the container starts it;
- Besprechung (owner 2026-12-05): a card filed with triage stays there;
  the household model's line and a new brief only there; „Los“ to ready,
  „Anhalten“ back from ready, running (its run ended, its claim freed) or
  blocked, never from done;
- Probe (laib ADR 0039 §6): metadata {"probe": true} is the card's Hermes
  tenant "probe", which the lanes read; any other metadata key, a probe
  that is not a JSON boolean, or a tenant of its own is refused;
- Mit der Box besprechen (laib#1429): one Inbox entry is one card — the
  same idempotency key inbox-<n> gives the same card until it is archived;
  a key of another shape is refused and files nothing;
- Wegräumen (owner 2026-12-07): {"status": "archived"} archives any card
  but a running one (its worker is the Werkstatt's, never signalled from
  here), a second time changes nothing, and the card is still there,
  archived, never deleted;
- Erledigt (owner 2026-12-06): the board answers with done cards and with
  archived ones whose last change is at most 14 days old, never older ones;
- a card's model (owner 2026-12-05): only one llama lists now, or claude
  (the other lane), or claude-sonnet / claude-opus (that lane, the model
  kept for its `--model`; owner 2026-12-06); an unknown one, or any while llama is silent, is a
  German sentence and changes nothing.

BRETT_PROBEN=<dir> writes the answers of the round trip there: Homes pins
them as its fake's samples (homes internal/brett/testdata).
"""
import http.server, importlib.util, json, os, socket, subprocess, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
if os.environ.get("HERMES_SRC"):
    sys.path.insert(0, os.environ["HERMES_SRC"])
try:
    from hermes_cli import kanban_db as kb, kanban_db_boards as kbb, kanban_db_connect as kbc
    from fastapi.testclient import TestClient
except ImportError:   # not Hermes' Python
    if os.environ.get("BRETT_HERMES_PFLICHT"):   # CI: a skip there would be a check that cannot fail
        raise
    kb = None

KEY = "probe-key"
P = "/api/plugins/kanban"
# the nine routes the door serves (brett_tuer.py's docstring), as FastAPI names them
ERLAUBT = {("GET", P + "/board"), ("GET", P + "/tasks/{task_id}"), ("POST", P + "/tasks"),
           ("PATCH", P + "/tasks/{task_id}"), ("POST", P + "/tasks/{task_id}/comments"),
           ("GET", P + "/tasks/{task_id}/attachments"), ("POST", P + "/tasks/{task_id}/attachments"),
           ("GET", P + "/attachments/{attachment_id}"), ("POST", P + "/tasks/{task_id}/reassign")}


def load():
    spec = importlib.util.spec_from_file_location("brett_tuer_%d" % time.monotonic_ns(), HERE / "brett_tuer.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def llama(ids):
    """llama's proxy as the door reads it: GET /v1/models, the presets (laib-lease's catalogue)"""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"object": "list", "data": [i if isinstance(i, dict) else {"id": i} for i in ids]}).encode()
            self.send_response(200 if self.path == "/v1/models" else 404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


@unittest.skipIf(kb is None, "Hermes is not importable here (CI runs this in the Bote's Hermes image)")
class Tuer(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        env = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(env)))
        for k in ("HERMES_KANBAN_DB", "HERMES_KANBAN_TASK", "HERMES_KANBAN_RUN_ID"):
            os.environ.pop(k, None)
        # as bote-brett.container sets them
        os.environ.update(HOME=str(self.d), HERMES_HOME=str(self.d / "home"), HERMES_KANBAN_HOME=str(self.d / "brett"),
                          HERMES_KANBAN_BOARD="haus", BRETT_KEY=KEY)
        kbb.create_board("haus", name="Auftragsbrett")
        kbb.create_board("anders", name="Ein anderes")
        self.tuer = load()
        self.c = TestClient(self.tuer.app)
        self.h = {"Authorization": "Bearer " + KEY}

    def card(self, **body):
        r = self.c.post(P + "/tasks", json=dict({"title": "Bau ein Weltraumspiel", "body": "mit Sternen"}, **body), headers=self.h)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["task"]["id"]

    def count(self, board):
        conn = kbc.connect(board=board)
        try:
            return conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        finally:
            conn.close()

    def ask(self, tid, kind="needs_input"):
        """the worker asks, as kanban_block does, its choices and gauge in the run's metadata (ADR 0038, the lanes)"""
        conn = kbc.connect(board="haus")
        try:
            run = kb.claim_task(conn, tid, ttl_seconds=600)
            self.assertTrue(kb.block_task(conn, tid, reason="Welche Farbe sollen die Sterne haben?", kind=kind,
                                          expected_run_id=run.current_run_id))
            meta = {"wahl": ["Blau", "Rot"], "ergebnis": "frage", "kontext": {"benutzt": 12000, "fenster": 32000, "verdichtet_um": None}}
            with kb.write_txn(conn):
                conn.execute("UPDATE task_runs SET metadata = ? WHERE id = ?", (json.dumps(meta), run.current_run_id))
        finally:
            conn.close()

    def test_without_the_key_nothing_answers(self):
        for h in ({}, {"Authorization": "Bearer falsch"}, {"Authorization": KEY}, {"X-Hermes-Session-Token": KEY}):
            for method, path in [("GET", P + "/board"), ("POST", P + "/tasks"), ("GET", P + "/config"), ("GET", "/api/status"), ("GET", "/")]:
                r = self.c.request(method, path, headers=h, json={"title": "x"})
                self.assertEqual(r.status_code, 401, (h, method, path, r.text))
        self.assertEqual(self.count("haus"), 0)
        os.environ["BRETT_KEY"] = ""   # an empty key is no key: never "Bearer " alone
        self.assertEqual(self.c.get(P + "/board", headers={"Authorization": "Bearer "}).status_code, 401)

    def test_no_other_route_of_hermes_answers(self):
        # Ablauf L-94: no delete, no dispatch, no other board through the door
        from plugins.kanban.dashboard import plugin_api
        tid = self.card()
        hermes_routes = set()
        for route in plugin_api.router.routes:
            for method in getattr(route, "methods", None) or {"WEBSOCKET"}:
                hermes_routes.add((method, P + route.path))
        self.assertTrue(ERLAUBT <= hermes_routes, "the door serves a route Hermes does not have: %s" % (ERLAUBT - hermes_routes))
        refused = sorted(hermes_routes - ERLAUBT)
        self.assertGreater(len(refused), 30, "Hermes' Kanban API shrank: read plugin_api.py again")
        for method, path in refused:
            url = path.replace("{task_id}", tid).replace("{run_id}", "1").replace("{attachment_id}", "1") \
                      .replace("{slug}", "haus").replace("{profile_name}", "qwen").replace("{", "").replace("}", "")
            if method == "WEBSOCKET":
                with self.assertRaises(Exception, msg=path):
                    with self.c.websocket_connect(url, headers=self.h):
                        pass
                continue
            if method == "HEAD":
                continue
            r = self.c.request(method, url, headers=self.h, json={"ids": [tid], "status": "done", "profile": "qwen"})
            self.assertIn(r.status_code, (404, 405), "%s %s answered %d: %s" % (method, url, r.status_code, r.text[:200]))
        # the dashboard's own surface is not here either
        for path in ("/api/config", "/api/env", "/api/files", "/api/sessions", "/api/status", "/api/plugins/kanban/dispatch", "/docs", "/openapi.json"):
            self.assertEqual(self.c.get(path, headers=self.h).status_code, 404, path)
        r = self.c.get(P + "/tasks/" + tid, headers=self.h)
        self.assertEqual((r.status_code, r.json()["task"]["status"]), (200, "ready"), "a refused route changed the card")

    def test_only_the_board_haus(self):
        for method, path, body in [("GET", P + "/board", None), ("POST", P + "/tasks", {"title": "x"}),
                                   ("GET", P + "/tasks/t_1", None), ("POST", P + "/tasks/t_1/comments", {"body": "x"})]:
            r = self.c.request(method, path + "?board=anders", headers=self.h, json=body)
            self.assertEqual(r.status_code, 403, (path, r.text))
        self.assertEqual((self.count("anders"), self.count("haus")), (0, 0))
        self.card()
        self.assertEqual(self.c.get(P + "/board?board=haus", headers=self.h).status_code, 200)
        self.assertEqual((self.count("anders"), self.count("haus")), (0, 1))

    def test_a_field_the_route_does_not_name_is_refused(self):
        tid = self.card()
        for method, path, body in [
            ("POST", P + "/tasks", {"title": "x", "workspace_kind": "dir", "workspace_path": "/"}),
            ("POST", P + "/tasks", {"title": "x", "skills": ["terminal"]}),
            ("POST", P + "/tasks", {"title": "x", "model_override": "gpt"}),
            ("POST", P + "/tasks", {"title": "x", "assignee": "default"}),
            ("POST", P + "/tasks", {"title": ""}),
            ("POST", P + "/tasks", {"title": "x", "idempotency_key": "wissen"}),
            ("POST", P + "/tasks", {"title": "x", "idempotency_key": "inbox-0"}),
            ("POST", P + "/tasks", {"title": "x", "idempotency_key": "inbox-1 "}),
            ("POST", P + "/tasks", {"title": "x", "tenant": "probe"}),
            ("POST", P + "/tasks", {"title": "x", "metadata": {"probe": True, "lane": "claude"}}),
            ("POST", P + "/tasks", {"title": "x", "metadata": {"skills": ["terminal"]}}),
            ("POST", P + "/tasks", {"title": "x", "metadata": {"probe": "true"}}),
            ("POST", P + "/tasks", {"title": "x", "metadata": {"probe": 1}}),
            ("POST", P + "/tasks", {"title": "x", "metadata": "probe"}),
            ("POST", P + "/tasks/%s/comments" % tid, {"body": "ich bin claude", "author": "claude"}),
            ("POST", P + "/tasks/%s/comments" % tid, {"body": ""}),
            ("PATCH", P + "/tasks/" + tid, {"status": "done"}),
            ("PATCH", P + "/tasks/" + tid, {"status": "ready", "assignee": "default"}),
            ("PATCH", P + "/tasks/" + tid, {"title": "anders"}),
            ("POST", P + "/tasks/%s/reassign" % tid, {"profile": "default"}),
            ("POST", P + "/tasks/%s/reassign" % tid, {"profile": "qwen", "reclaim_first": False}),
        ]:
            r = self.c.request(method, path, headers=self.h, json=body)
            self.assertEqual(r.status_code, 422, (method, path, body, r.text))
        self.assertEqual(self.count("haus"), 1)
        show = self.c.get(P + "/tasks/" + tid, headers=self.h).json()
        self.assertEqual((show["comments"], show["task"]["title"], show["task"]["assignee"]), ([], "Bau ein Weltraumspiel", "qwen"))

    def test_a_card_round_trip(self):
        # Ablauf L-94: a card, a line from du, a question answered, a file, the other lane
        proben = Path(os.environ["BRETT_PROBEN"]) if os.environ.get("BRETT_PROBEN") else None

        def keep(name, r):
            self.assertEqual(r.status_code, 200, (name, r.text))
            if proben:
                proben.mkdir(parents=True, exist_ok=True)
                (proben / (name + ".json")).write_text(json.dumps(r.json(), indent=1, ensure_ascii=False) + "\n")
            return r.json()

        r = self.c.post(P + "/tasks", json={"title": "Bau ein Weltraumspiel", "body": "mit Sternen"}, headers=self.h)
        tid = keep("task-created", r)["task"]["id"]
        self.assertEqual(self.c.get(P + "/tasks/" + tid, headers=self.h).json()["task"]["assignee"], "qwen")
        self.ask(tid)
        self.assertEqual(self.c.patch(P + "/tasks/" + tid, json={"status": "ready"}, headers=self.h).status_code, 200,
                         "a question unblocked without a line is still unblocked")
        self.ask(tid, "capability")   # Hermes moves a card blocked twice with one kind to triage: the lanes alternate (brett_kontext.py)
        blocked = keep("task-blocked", self.c.get(P + "/tasks/" + tid, headers=self.h))
        self.assertEqual(blocked["task"]["status"], "blocked")
        self.assertEqual(blocked["runs"][-1]["metadata"]["wahl"], ["Blau", "Rot"])
        keep("comment", self.c.post(P + "/tasks/%s/comments" % tid, json={"body": "Blau"}, headers=self.h))
        keep("unblocked", self.c.patch(P + "/tasks/" + tid, json={"status": "ready"}, headers=self.h))
        r = self.c.patch(P + "/tasks/" + tid, json={"status": "ready"}, headers=self.h)
        self.assertEqual(r.status_code, 409, "a ready card was moved again: " + r.text)
        r = self.c.post(P + "/tasks/%s/attachments" % tid, files={"file": ("skizze.png", b"\x89PNG\r\n\x1a\nbild", "image/png")}, headers=self.h)
        att = keep("attachment-uploaded", r)["attachment"]
        self.assertEqual((att["filename"], att["content_type"], att["size"], att["uploaded_by"]), ("skizze.png", "image/png", 12, "du"))
        keep("attachments", self.c.get(P + "/tasks/%s/attachments" % tid, headers=self.h))
        r = self.c.get(P + "/attachments/%d" % att["id"], headers=self.h)
        self.assertEqual((r.status_code, r.content, r.headers["content-type"]), (200, b"\x89PNG\r\n\x1a\nbild", "image/png"))
        keep("reassigned", self.c.post(P + "/tasks/%s/reassign" % tid, json={"profile": "claude"}, headers=self.h))
        show = keep("task", self.c.get(P + "/tasks/" + tid, headers=self.h))
        self.assertEqual((show["task"]["assignee"], show["task"]["status"]), ("claude", "ready"))
        self.assertEqual([(c["author"], c["body"]) for c in show["comments"]], [("du", "Blau")])
        self.assertEqual([a["uploaded_by"] for a in show["attachments"]], ["du"])
        board = keep("board", self.c.get(P + "/board", headers=self.h))
        self.assertIn(tid, [t["id"] for col in board["columns"] for t in col["tasks"]])
        self.assertEqual(self.c.get(P + "/tasks/t_gibtsnicht", headers=self.h).status_code, 404)
        self.assertEqual(self.c.post(P + "/tasks/t_gibtsnicht/comments", json={"body": "x"}, headers=self.h).status_code, 404)

    def test_a_probe_card_carries_its_mark(self):
        # Ablauf L-120 (laib ADR 0039 §6): Homes' „Ausprobieren“ files metadata {"probe": true}; the
        # card carries it as Hermes' tenant "probe", which the lanes read; any other card has none
        probe = self.card(title="Probier den Skill aus", metadata={"probe": True})
        plain = self.card(title="Ein Auftrag", metadata={"probe": False})
        bare = self.card(title="Noch ein Auftrag")
        tenant = lambda tid: self.c.get(P + "/tasks/" + tid, headers=self.h).json()["task"]["tenant"]
        self.assertEqual((tenant(probe), tenant(plain), tenant(bare)), ("probe", None, None))
        conn = kbc.connect(board="haus")
        try:
            self.assertEqual(kb.get_task(conn, probe).tenant, "probe", "the lane's read of the card lacks the mark")
        finally:
            conn.close()

    def test_one_inbox_entry_is_one_card(self):
        # Ablauf L-110: „Mit der Box besprechen“ a second time opens the same card, not a new one
        first = self.card(title="Besprechen: #12", idempotency_key="inbox-12", body="Was: erkläre #12")
        again = self.card(title="Besprechen: #12 (anders)", idempotency_key="inbox-12")
        other = self.card(title="Besprechen: #13", idempotency_key="inbox-13")
        self.assertEqual(again, first, "a second tap filed a second card")
        self.assertNotEqual(other, first)
        self.assertEqual(self.count("haus"), 2)
        show = self.c.get(P + "/tasks/" + first, headers=self.h).json()["task"]
        self.assertEqual((show["title"], show["body"]), ("Besprechen: #12", "Was: erkläre #12"), "the second tap rewrote the card")
        conn = kbc.connect(board="haus")
        try:
            self.assertTrue(kb.archive_task(conn, first))
        finally:
            conn.close()
        self.assertNotEqual(self.card(title="Besprechen: #12", idempotency_key="inbox-12"), first,
                            "an archived card came back instead of a fresh one")

    def test_a_card_is_cleared_away_never_deleted(self):
        # Ablauf L-154: „Wegräumen“ archives a card; a running one stays until it is stopped
        conn = kbc.connect(board="haus")
        try:
            blockiert, laeuft = self.card(title="Alt"), self.card(title="Läuft")
            self.ask(blockiert)
            kb.claim_task(conn, laeuft, ttl_seconds=600)
        finally:
            conn.close()
        weg = lambda tid: self.c.patch(P + "/tasks/" + tid, json={"status": "archived"}, headers=self.h)
        r = weg(blockiert)
        self.assertEqual((r.status_code, r.json()["task"]["status"]), (200, "archived"), r.text)
        events = [e["kind"] for e in r.json()["events"]]
        r = weg(blockiert)
        self.assertEqual((r.status_code, r.json()["task"]["status"]), (200, "archived"), "a second tap is no error")
        self.assertEqual([e["kind"] for e in r.json()["events"]], events, "a second tap archived it again")
        r = weg(laeuft)
        self.assertEqual(r.status_code, 409, r.text)
        self.assertEqual(self.c.get(P + "/tasks/" + laeuft, headers=self.h).json()["task"]["status"], "running",
                         "a running card was archived under its worker")
        self.assertEqual(weg("t_gibtsnicht").status_code, 404)
        self.assertEqual(self.count("haus"), 2, "a card was deleted")
        cols = {c["name"]: [t["id"] for t in c["tasks"]] for c in self.c.get(P + "/board", headers=self.h).json()["columns"]}
        self.assertEqual(cols["archived"], [blockiert], "the cleared card is not under Erledigt")

    def test_done_and_lately_archived_cards_are_on_the_board(self):
        # Ablauf L-102: the model test archives its cards after scoring; „Erledigt (n)“ shows them for 14 days
        proben = Path(os.environ["BRETT_PROBEN"]) if os.environ.get("BRETT_PROBEN") else None
        fertig, offen = self.card(title="Fertig"), self.card(title="Offen")
        conn = kbc.connect(board="haus")
        try:
            # as werkstatt modelltest files, ends and archives its cards (modelltest/agent.py)
            neu, alt = (kb.create_task(conn, title="Modelltest: " + t, body="Ein Auftrag des Modelltests", assignee="qwen",
                                       created_by="modelltest", priority=-1) for t in ("frisch", "alt"))
            for tid in (fertig, neu, alt):
                run = kb.claim_task(conn, tid, ttl_seconds=600)
                self.assertTrue(kb.complete_task(conn, tid, result="erledigt", summary="Fertig.", expected_run_id=run.current_run_id))
            for tid in (neu, alt):
                self.assertTrue(kb.archive_task(conn, tid))
            vor = int(time.time()) - 15 * 86400   # alt: every change of it 15 days ago
            with kb.write_txn(conn):
                conn.execute("UPDATE task_events SET created_at = ? WHERE task_id = ?", (vor, alt))
                conn.execute("UPDATE tasks SET created_at = ?, started_at = ?, completed_at = ? WHERE id = ?", (vor, vor, vor, alt))
        finally:
            conn.close()
        r = self.c.get(P + "/board", headers=self.h)
        self.assertEqual(r.status_code, 200, r.text)
        if proben:
            proben.mkdir(parents=True, exist_ok=True)
            (proben / "board-erledigt.json").write_text(json.dumps(r.json(), indent=1, ensure_ascii=False) + "\n")
            show = self.c.get(P + "/tasks/" + neu, headers=self.h).json()
            (proben / "task-archiviert.json").write_text(json.dumps(show, indent=1, ensure_ascii=False) + "\n")
        cols = {c["name"]: [t["id"] for t in c["tasks"]] for c in r.json()["columns"]}
        self.assertEqual(cols["done"], [fertig])
        self.assertEqual(cols["archived"], [neu], "an archived card older than 14 days stayed, or a new one is missing")
        self.assertIn(offen, cols["ready"])
        self.assertNotIn(alt, [t for ids in cols.values() for t in ids])
        # the change of an old archived card brings it back: its last change counts, not its age
        conn = kbc.connect(board="haus")
        try:
            kb.add_comment(conn, alt, author="du", body="Noch eine Zeile")
        finally:
            conn.close()
        cols = {c["name"]: [t["id"] for t in c["tasks"]] for c in self.c.get(P + "/board", headers=self.h).json()["columns"]}
        self.assertEqual(sorted(cols["archived"]), sorted([neu, alt]))

    def test_a_besprechung_round_trip(self):
        # Ablauf L-100: a card in Besprechung, the household model's line and the brief only there, „Los“, „Anhalten“
        proben = Path(os.environ["BRETT_PROBEN"]) if os.environ.get("BRETT_PROBEN") else None
        brief = "Was: Ein Weltraumspiel mit Sternen.\nFertig, wenn: es unter apps.example.org/space läuft.\nGrenzen: keine Werbung."
        tid = self.card(body="Was: Bau ein Weltraumspiel", triage=True)
        show = lambda: self.c.get(P + "/tasks/" + tid, headers=self.h).json()
        self.assertEqual(show()["task"]["status"], "triage")
        for body in ({"body": "Bau ein Weltraumspiel mit Sternen"}, {"body": "Gern. Welche Farbe?", "author": "hausmodell"}):
            r = self.c.post(P + "/tasks/%s/comments" % tid, json=body, headers=self.h)
            self.assertEqual(r.status_code, 200, r.text)
        r = self.c.patch(P + "/tasks/" + tid, json={"body": brief}, headers=self.h)
        self.assertEqual(r.status_code, 200, r.text)
        s = show()
        self.assertEqual((s["task"]["body"], [c["author"] for c in s["comments"]]), (brief, ["du", "hausmodell"]))
        if proben:
            proben.mkdir(parents=True, exist_ok=True)
            (proben / "task-besprechung.json").write_text(json.dumps(s, indent=1, ensure_ascii=False) + "\n")
        for body in ({"body": brief, "status": "ready"}, {"body": ""}):
            self.assertEqual(self.c.patch(P + "/tasks/" + tid, json=body, headers=self.h).status_code, 422, body)
        # „Los“: the worker's task is the brief
        self.assertEqual(self.c.patch(P + "/tasks/" + tid, json={"status": "ready"}, headers=self.h).status_code, 200)
        self.assertEqual((show()["task"]["status"], show()["task"]["body"]), ("ready", brief))
        r = self.c.post(P + "/tasks/%s/comments" % tid, json={"body": "Noch etwas?", "author": "hausmodell"}, headers=self.h)
        self.assertEqual(r.status_code, 409, "the household model talked on a card that is at work: " + r.text)
        self.assertEqual(self.c.patch(P + "/tasks/" + tid, json={"body": "Was: anders"}, headers=self.h).status_code, 409)
        self.assertEqual(show()["task"]["body"], brief, "a brief changed under its worker")
        # „Anhalten“ from ready, from running (its run ended, the claim freed), from blocked; never from done
        self.assertEqual(self.c.patch(P + "/tasks/" + tid, json={"status": "triage"}, headers=self.h).status_code, 200)
        self.assertEqual(show()["task"]["status"], "triage")
        self.assertEqual(self.c.patch(P + "/tasks/" + tid, json={"status": "triage"}, headers=self.h).status_code, 409)
        self.c.patch(P + "/tasks/" + tid, json={"status": "ready"}, headers=self.h)
        conn = kbc.connect(board="haus")
        try:
            run = kb.claim_task(conn, tid, ttl_seconds=600).current_run_id
        finally:
            conn.close()
        self.assertEqual(self.c.patch(P + "/tasks/" + tid, json={"status": "triage"}, headers=self.h).status_code, 200)
        s = show()
        self.assertEqual(s["task"]["status"], "triage")
        self.assertIsNone(s["task"]["claim_lock"], "the claim was not freed")
        [ended] = [x for x in s["runs"] if x["id"] == run]
        self.assertIsNotNone(ended["ended_at"], "the run is still open")
        self.c.patch(P + "/tasks/" + tid, json={"status": "ready"}, headers=self.h)
        self.ask(tid)
        self.assertEqual(self.c.patch(P + "/tasks/" + tid, json={"status": "triage"}, headers=self.h).status_code, 200)
        done = self.card()
        conn = kbc.connect(board="haus")
        try:
            r = kb.claim_task(conn, done, ttl_seconds=600).current_run_id
            self.assertTrue(kb.complete_task(conn, done, summary="fertig", expected_run_id=r))
        finally:
            conn.close()
        self.assertEqual(self.c.patch(P + "/tasks/" + done, json={"status": "triage"}, headers=self.h).status_code, 409)

    def with_llama(self, *ids):
        srv = llama(ids)
        self.addCleanup(srv.shutdown)
        os.environ["MODEL_URL"] = "http://127.0.0.1:%d/v1" % srv.server_address[1]

    def model(self, tid, m, board=""):
        return self.c.patch(P + "/tasks/" + tid + board, json={"model_override": m}, headers=self.h)

    def test_a_cards_model_is_one_llama_lists_or_claude(self):
        # Ablauf L-97
        self.with_llama("qwen3.6-35b-a3b", "gemma-4-12b", "qwen3.8-27b", "qwen4-35b-a3b")
        tid = self.card()
        r = self.model(tid, "qwen3.8-27b")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["task"]["model_override"], r.json()["task"]["assignee"]), ("qwen3.8-27b", "qwen"))
        r = self.model(tid, "claude")
        self.assertEqual((r.json()["task"]["model_override"], r.json()["task"]["assignee"]), (None, "claude"))
        r = self.model(tid, "gemma-4-12b")   # a model of the box takes the card back from the claude lane
        self.assertEqual((r.json()["task"]["model_override"], r.json()["task"]["assignee"]), ("gemma-4-12b", "qwen"))
        for m in ("claude-sonnet", "claude-opus"):   # the Claude lane, its model kept for `claude -p --model`
            r = self.model(tid, m)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual((r.json()["task"]["model_override"], r.json()["task"]["assignee"]), (m, "claude"))
        r = self.model(tid, "claude")        # back to Claude Code's default: the override cleared
        self.assertEqual((r.json()["task"]["model_override"], r.json()["task"]["assignee"]), (None, "claude"))

    def test_a_model_llama_does_not_list_is_refused_in_words(self):
        # Ablauf L-97
        self.with_llama("qwen3.6-35b-a3b", "qwen4-35b-a3b")
        tid = self.card()
        for m in ("gpt-5", "Qwen3.6-35B-A3B-UD-IQ3_XXS", "default", "qwen", " ", "claude-haiku", "claude-sonnet-5-5", "Claude-Opus"):
            r = self.model(tid, m)
            self.assertEqual(r.status_code, 422, (m, r.text))
        r = self.model(tid, "gpt-5")
        self.assertIn("hat die Box nicht", r.json()["detail"])
        self.assertIn("qwen4-35b-a3b", r.json()["detail"])
        for body in ({"model_override": "qwen4-35b-a3b", "status": "ready"}, {"model_override": "qwen4-35b-a3b", "provider_override": "x"},
                     {"clear_model_override": True}, {"model": "qwen4-35b-a3b"}):
            r = self.c.patch(P + "/tasks/" + tid, json=body, headers=self.h)
            self.assertEqual(r.status_code, 422, (body, r.text))
        self.assertEqual(self.model(tid, "qwen4-35b-a3b", "?board=anders").status_code, 403)
        self.assertEqual(self.model("t_gibtsnicht", "qwen4-35b-a3b").status_code, 404)
        show = self.c.get(P + "/tasks/" + tid, headers=self.h).json()["task"]
        self.assertEqual((show["model_override"], show["assignee"]), (None, "qwen"), "a refused model changed the card")

    def test_a_model_too_small_for_a_worker_is_refused_in_words(self):
        # Ablauf L-158: Gemma 4 E4B (32k) died at every start (field bug 2026-12-08)
        self.with_llama({"id": "gemma-4-e4b", "short": "Gemma 4 E4B", "ctx": 32768}, {"id": "qwen4-35b-a3b", "ctx": 98304},
                        {"id": "gemma-4-12b", "ctx": 64000})
        tid = self.card()
        r = self.model(tid, "gemma-4-e4b")
        self.assertEqual(r.status_code, 422, r.text)
        self.assertEqual(r.json()["detail"], "Gemma 4 E4B kann keine Aufträge bearbeiten – sein Gedächtnis ist zu klein "
                                             "(33k, ein Auftrag braucht 64k). Wähl ein anderes Modell oder Claude.")
        show = self.c.get(P + "/tasks/" + tid, headers=self.h).json()["task"]
        self.assertIsNone(show["model_override"], "a refused model changed the card")
        for m in ("gemma-4-12b", "qwen4-35b-a3b"):
            self.assertEqual(self.model(tid, m).status_code, 200, m)

    def test_while_llama_is_silent_no_model_changes(self):
        tid = self.card()
        for url in ("", "http://127.0.0.1:1/v1"):
            os.environ["MODEL_URL"] = url
            r = self.model(tid, "claude")
            self.assertEqual(r.status_code, 503, r.text)
            self.assertIn("Sprachmodell antwortet nicht", r.json()["detail"])
        self.assertEqual(self.c.get(P + "/tasks/" + tid, headers=self.h).json()["task"]["assignee"], "qwen")

    def test_the_container_serves_it(self):
        """python brett_tuer.py, as bote-brett.container starts it: over HTTP, and not at all without its key"""
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = dict(os.environ, BRETT_LISTEN="127.0.0.1:%d" % port, PYTHONPATH=os.environ.get("HERMES_SRC", ""))
        p = subprocess.run([sys.executable, str(HERE / "brett_tuer.py")], env=dict(env, BRETT_KEY=""), capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("BRETT_KEY", p.stderr)
        proc = subprocess.Popen([sys.executable, str(HERE / "brett_tuer.py")], env=env, stderr=subprocess.PIPE, text=True)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.terminate)
        url = "http://127.0.0.1:%d%s/board" % (port, P)
        for _ in range(100):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=self.h), timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    self.assertIn("columns", json.load(r))
                    break
            except urllib.error.URLError as e:
                if isinstance(e, urllib.error.HTTPError):
                    raise
                time.sleep(0.2)
        else:
            proc.terminate()
            self.fail("the door did not answer: " + proc.stderr.read())
        with self.assertRaises(urllib.error.HTTPError) as no:
            urllib.request.urlopen(url, timeout=5)
        self.assertEqual(no.exception.code, 401)


if __name__ == "__main__":
    unittest.main()
