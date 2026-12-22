"""#266, #471, #520, #521, #591: laib-nutzung, laib-directory, laib-ablage and laib-journal under Hermes' own plugin loader,
pre_llm_call collector and turn finalizer, not a fake: run with the image's
Python and HERMES_HOME pointing at what post-deploy rendered (config.yaml
enabling both plugins, plugins/laib-*). argv[1]: Hermes' source dir
(/opt/hermes in the image). The CI job runs it in the Hermes image the
template pins (values.example.yml), so a hook Hermes renames shows up here
before counts stop or the directory's screens stop reaching the person."""
import dataclasses, json, logging, os, sys, threading, types
from http.server import BaseHTTPRequestHandler, HTTPServer

SEEN = []
LINES = []  # what the directory was asked


class FakeUsageMetrics(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        SEEN.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")


class FakeDirectory(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        line = req["params"]["arguments"]["eingabe"]
        LINES.append(line)
        text = {"Menü": "VERZEICHNIS\n\n1 GERÄTE\n\nHOMES>", "Ist das Licht an?": "WEITER: ha\nPROMPT: HOMES/GERÄTE>"}.get(line, "WEITER: -\nPROMPT: HOMES>")
        body = json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"content": [{"type": "text", "text": text}]}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


srv = HTTPServer(("127.0.0.1", 0), FakeUsageMetrics)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["USAGE_METRICS_URL"] = "http://127.0.0.1:%d" % srv.server_port
psrv = HTTPServer(("127.0.0.1", 0), FakeDirectory)
threading.Thread(target=psrv.serve_forever, daemon=True).start()
os.environ["DIRECTORY_MCP_URL"] = "http://127.0.0.1:%d/mcp" % psrv.server_port
# #591: laib-journal notes who switched in HA to Laib's MCP, the context id from HA's state
NOTES = []
ASKED = []  # what Home Assistant's conversation API was asked


class FakeLaib(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):  # Home Assistant's /api/states/<id>: changed just now, by this call's context
        import datetime
        body = json.dumps({"state": "on", "last_updated": datetime.datetime.now(datetime.timezone.utc).isoformat(), "context": {"id": "ctx-proof"}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/conversation/process":   # #520: HA's own intents, first; HA switches "Bambi an" and "Mach Bambi aus"
            ASKED.append((self.headers.get("Authorization"), req))
            hit = req["text"] in ("Bambi an", "Mach Bambi aus")
            res = ({"response_type": "action_done", "speech": {"plain": {"speech": "Eingeschaltet" if req["text"] == "Bambi an" else "Ausgeschaltet"}},
                    "data": {"targets": [], "success": [{"name": "Bambi", "type": "entity", "id": "light.bambi"}], "failed": []}} if hit else
                   {"response_type": "error", "speech": {"plain": {"speech": "Entschuldigung, das habe ich nicht verstanden"}}, "data": {"code": "no_intent_match"}})
            body = json.dumps({"response": res, "conversation_id": None}).encode()
        else:
            NOTES.append((self.headers.get("Authorization"), req["params"]))
            body = json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"content": [{"type": "text", "text": "ok"}]}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


lsrv = HTTPServer(("127.0.0.1", 0), FakeLaib)
threading.Thread(target=lsrv.serve_forever, daemon=True).start()
os.environ.update(LAIB_MCP_URL="http://127.0.0.1:%d/mcp" % lsrv.server_port, HA_URL="http://127.0.0.1:%d" % lsrv.server_port,
                  LAIB_TOKEN="bote-proof", HA_TOKEN="ha-proof")
with open(os.path.join(os.environ["HERMES_HOME"], "personen.json"), "w") as f:
    f.write('{"signal:+4917000": "anna", "signal:+4917001": "ben"}')
# the welcome (owner, 2026-11-09): anna has had it, so the turns below stay as they were; ben gets it at the end
with open(os.path.join(os.environ["HERMES_HOME"], "laib-willkommen-gesendet.json"), "w") as f:
    f.write('{"begruesst": ["anna"]}')
sys.path.insert(0, sys.argv[1])

from hermes_cli import plugins  # noqa: E402
from model_tools import _emit_post_tool_call_hook  # noqa: E402  the call site of every tool call
from agent.turn_finalizer import _apply_output_hooks  # noqa: E402  transform_llm_output, then post_llm_call
from agent.turn_context import _collect_pre_llm_call_context  # noqa: E402  pre_llm_call's context into the user turn
from agent.prompt_builder import format_steer_marker  # noqa: E402  Hermes' own steer frame, as it writes it (#520)

plugins.discover_plugins(force=True)
for name in ["mcp__haushalt__kalender", "mcp__directory__eingabe", "mcp__haushalt__kalender"]:
    _emit_post_tool_call_hook(function_name=name, function_args={"q": "Anna"}, result="{}", session_id="s-9", turn_id="t1")


def turn(turn_id, message, answer, platform="signal"):
    agent = types.SimpleNamespace(session_id="s-9", model="gemma", platform=platform, _persist_disabled=False)
    return _apply_output_hooks(agent, answer, logging.getLogger("proof"), platform=platform, effective_task_id="task",
                               turn_id=turn_id, original_user_message=message, messages=[])[0]


def pre(turn_id, message, platform="signal", user="+4917000"):
    agent = types.SimpleNamespace(session_id="s-9", model="gemma", platform=platform, _persist_disabled=False, _user_id=user, _parent_session_id="")
    return _collect_pre_llm_call_context(agent, effective_task_id="task", turn_id=turn_id, original_user_message=message, messages=[], conversation_history=[])


# #520: at the top level nothing is routed, so the user turn is the person's words alone
assert pre("t1", "[Anna] Wann kommt der Müll?") == "", "laib-directory added context to a turn with nothing to route"
assert pre("t4", "Ist das Licht an?").startswith("Verzeichnis:"), "laib-directory's routing did not reach the user turn"
a = turn("t1", "[Anna] Wann kommt der Müll?", "[unbeantwortet] Das weiß ich nicht.")
pre("t2", "Licht an")
b = turn("t2", "Licht an", "HOMES>\nErledigt.")
# #471: a screen turn is the directory's screen, verbatim, whatever the model wrote
assert "Bildschirm" in pre("t3", "Menü")
c = turn("t3", "Menü", "Hier ist das Menü: 1. Geräte")
assert c == "```\nVERZEICHNIS\n\n1 GERÄTE\n\nHOMES>\n```", c
# #520: Hermes' steer frame, copied by the model around the person's words, never reaches the person
pre("t5", "Bambi aus")
d = turn("t5", "Bambi aus", "Bambi ist aus." + format_steer_marker("Bambi aus"))
assert d == "Bambi ist aus.\n\nBambi aus", repr(d)
mod = next((m for m in list(sys.modules.values()) if getattr(m, "MARK", None) == "[unbeantwortet]"), None)
assert mod is not None, "Hermes did not load laib-nutzung (plugins.enabled, plugins/laib-nutzung)"
mod.flush()
for s in SEEN:
    print("sent:", s)
# #510: at the top level the prompt line the model copied is dropped
assert (a, b) == ("Das weiß ich nicht.", "Erledigt."), (a, b)
got = {body["event"]: body["count"] for path, body in SEEN if path == "/ingest"}
assert got == {"werkzeug.haushalt.kalender": 2, "zug": 4, "unbeantwortet": 1}, got
assert [body for path, body in SEEN if path == "/miss"] == [{"source": "bote", "text": "Wann kommt der Müll?", "day": SEEN[0][1]["day"]}], SEEN
assert "Anna" not in json.dumps(SEEN, ensure_ascii=False) and "s-9" not in json.dumps(SEEN)
# #591: a switch through ha, by the person who wrote this turn, reaches Laib's journal; a read does not
import time  # noqa: E402
pre("t7", "Schalte Bambi bitte ein")
_emit_post_tool_call_hook(function_name="mcp__ha__GetLiveContext", function_args={}, result=json.dumps({"result": '{"success": true, "result": "Bambi: off"}'}), session_id="s-9", turn_id="t7")
done = {"speech": {}, "response_type": "action_done", "data": {"success": [{"name": "Bambi", "type": "entity", "id": "light.bambi"}], "failed": []}}
_emit_post_tool_call_hook(function_name="mcp__ha__HassTurnOn", function_args={"name": "Bambi"}, result=json.dumps({"result": json.dumps(done)}), session_id="s-9", turn_id="t7")
for _ in range(50):
    if NOTES:
        break
    time.sleep(0.1)
time.sleep(0.3)
assert NOTES == [("Bearer bote-proof", {"name": "laib_note", "arguments": {"kind": "watch", "text": "ha person=anna service=intent.HassTurnOn entity=light.bambi context=ctx-proof"}})], NOTES
# #520, ADR 0015: HA's own intents first, on both paths. Signal ("Bambi an" from anna's number) and
# Homes's Sprechen field (Hermes' API server: platform api_server, no sender): HA switches, the person
# reads HA's answer whatever the model wrote, and laib-journal still notes who switched (#591)
NOTES.clear()
ASKED.clear()
assert "Home Assistant" in pre("t8", "Bambi an"), "HA's answer was not announced to the model"
e = turn("t8", "Bambi an", "Bambi an.")
assert e == "Eingeschaltet", repr(e)
assert "Home Assistant" in pre("t9", "[Haus] Mach Bambi aus", platform="api_server", user="")
f = turn("t9", "[Haus] Mach Bambi aus", "OK", platform="api_server")
assert f == "Ausgeschaltet", repr(f)
assert [(a, q["text"], q["agent_id"], q["language"]) for a, q in ASKED] == [
    ("Bearer ha-proof", "Bambi an", "conversation.home_assistant", "de"), ("Bearer ha-proof", "Mach Bambi aus", "conversation.home_assistant", "de")], ASKED
for _ in range(50):
    if len(NOTES) == 2:
        break
    time.sleep(0.1)
assert sorted(n[1]["arguments"]["text"] for n in NOTES) == [
    "ha person=- service=conversation.process entity=light.bambi context=ctx-proof",
    "ha person=anna service=conversation.process entity=light.bambi context=ctx-proof"], NOTES
# what HA did not understand (no_intent_match) is the model's turn, as before
assert pre("t10", "Erzähl mir einen Witz über Bambi", platform="api_server", user="") == ""
g = turn("t10", "Erzähl mir einen Witz über Bambi", "Ein Reh kommt in eine Bar.", platform="api_server")
assert g == "Ein Reh kommt in eine Bar.", repr(g)
# #521: laib-ablage under Hermes' own gateway hooks: pre_gateway_dispatch marks a PDF sent with
# "ablegen", post_gateway_admission (after Hermes' sender check) files it and answers, so a hook
# Hermes renames or a payload it narrows shows up here, not as documents that never arrive.
import asyncio  # noqa: E402
from gateway.config import Platform  # noqa: E402
from gateway.platforms.event import MessageEvent  # noqa: E402
from gateway.run_inbound import GatewayInboundMixin  # noqa: E402
from gateway.run_inbound_consumer import run_post_admission_hook  # noqa: E402
from gateway.session import SessionSource  # noqa: E402

FILED = []


class FakeAblage(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        FILED.append((self.path, self.headers.get("Authorization"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        body = json.dumps({"ok": True, "titel": "Stromrechnung"}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


asrv = HTTPServer(("127.0.0.1", 0), FakeAblage)
threading.Thread(target=asrv.serve_forever, daemon=True).start()
os.environ["ABLAGE_URL"] = "http://127.0.0.1:%d/ablage" % asrv.server_port
os.environ["NOTIFY_TOKEN"] = "notify-proof"
pdf = os.path.join(os.environ["HERMES_HOME"], "doc_proof.pdf")
with open(pdf, "wb") as f:
    f.write(b"%PDF-1.7 proof")
source = SessionSource(platform=Platform.SIGNAL, chat_id="+4917000", user_id="+4917000", user_name="Anna")


async def ablegen(text):
    event = MessageEvent(text=text, source=source, media_urls=[pdf], media_types=["application/pdf"])
    event = await GatewayInboundMixin._hm_pre_gateway_dispatch_hook(types.SimpleNamespace(), event, source)
    return await run_post_admission_hook(types.SimpleNamespace(), event, source, "proof-key")


assert asyncio.run(ablegen("Was steht da drin?")) == (False, None), "laib-ablage took a message without the word"
assert not FILED
handled, reply = asyncio.run(ablegen("Stromrechnung ablegen"))
assert handled and reply.startswith("Liegt in Paperless, Titel „Stromrechnung“"), (handled, reply)
assert [(p, a, b["titel"], b["absender"]) for p, a, b in FILED] == [("/ablage", "Bearer notify-proof", "Stromrechnung", "+4917000")], FILED
# #587: a reply carries the quoted message in front, as Hermes writes it; the engine gets the person's
# words only (the quote's ABSENDER read as ENDE, and the Bote said AUF WIEDERSEHEN)
quoted = GatewayInboundMixin._prepend_inbound_reply_context(
    types.SimpleNamespace(reply_to_text="Laib hat verworfen.\n\nDamit unbekannte Absender …", reply_to_message_id="1", reply_to_is_own_message=True),
    source, "Dir sollte die Nummer bekannt sein")
assert quoted.startswith("[Replying to"), quoted
LINES.clear()
pre("t6", quoted)
assert LINES == ["Dir sollte die Nummer bekannt sein"], LINES
# 2026-12-07 (owner: „20000 sind verdammt viel“): what needs no model, a screen or what HA did, is the reply at
# admission under Hermes' own consumer hook; the rest goes on, and the directory is not asked twice


async def admit(text):
    return await run_post_admission_hook(types.SimpleNamespace(), MessageEvent(text=text, source=source), source, "proof-key")


ASKED.clear()
LINES.clear()
assert asyncio.run(admit("Menü")) == (True, "```\nVERZEICHNIS\n\n1 GERÄTE\n\nHOMES>\n```"), "a screen reached the model"
assert asyncio.run(admit("Bambi an")) == (True, "Eingeschaltet"), "HA's switch reached the model"
assert asyncio.run(admit("Erzähl mir was")) == (False, None), "a message for the model was consumed"
assert asyncio.run(admit("Auftrag: ein Rezeptdienst"))[1] != "Eingeschaltet"
assert [q["text"] for _, q in ASKED] == ["Bambi an", "Erzähl mir was"], ASKED
pre("t30", "Erzähl mir was")
assert LINES == ["Menü", "Bambi an", "Erzähl mir was"], LINES
# #586: Hermes' notice to the owner about a dropped sender is Laib's text (pre-start's locales overlay)
from gateway.run_inbound_unauthorized import unauthorized_owner_hint  # noqa: E402
hint = unauthorized_owner_hint("signal", "+4900000002", "Anna", hermes_home="/opt/data")
assert "box.yml people" in hint and "Wer ist das?" in hint and "+4900000002" in hint and ".env" not in hint and "hermes pairing" not in hint, hint
# #587: no generated get_prompt / list_prompts for ha, whose prompt names the model guessed
import hermes_yaml  # noqa: E402
from tools.mcp_tool_registration import _select_utility_schemas  # noqa: E402
conf = hermes_yaml.safe_load(open(os.path.join(os.environ["HERMES_HOME"], "config.yaml")))
both = types.SimpleNamespace(initialize_result=types.SimpleNamespace(capabilities=types.SimpleNamespace(prompts=object(), resources=object())), session=None)
assert _select_utility_schemas("ha", both, conf["mcp_servers"]["ha"]) == [], conf["mcp_servers"]["ha"]
assert _select_utility_schemas("laib", both, conf["mcp_servers"]["laib"]), "the check would pass with utilities off everywhere"
# the welcome (owner, 2026-11-09): post-deploy's line in front of ben's first answer, once; Hermes must
# hand pre_llm_call the sender and transform_llm_output the same turn, or nobody is welcomed
assert os.path.exists(os.path.join(os.environ["HERMES_HOME"], "laib-willkommen.json")), "post-deploy wrote no welcome line"
pre("t11", "Hallo", user="+4917001")
h = turn("t11", "Hallo", "Hallo! Was kann ich tun?")
assert h.startswith("Hallo Ben, ich bin ") and h.endswith("\n\nHallo! Was kann ich tun?"), repr(h)
pre("t12", "Hallo", user="+4917001")
assert turn("t12", "Hallo", "Hallo! Was kann ich tun?") == "Hallo! Was kann ich tun?", "ben was welcomed twice"
# #1423: laib-sitzung under Hermes' own pre_gateway_dispatch, session store and state.db: a route whose compression
# breaker is latched (two ineffective strikes in state.db) starts afresh through the gateway's /new funnel, the
# old session stays in state.db, ended; a route that is fine keeps its session and gets the plugin's clock
import inspect  # noqa: E402
from pathlib import Path  # noqa: E402
from gateway.config import GatewayConfig  # noqa: E402
from gateway.run import GatewayRunner  # noqa: E402
from gateway.session import SessionStore  # noqa: E402

# importing the gateway loads HERMES_HOME/.env, whose LAIB_MCP_URL is the box's: the note goes to the fake again
os.environ.update(LAIB_MCP_URL="http://127.0.0.1:%d/mcp" % lsrv.server_port, LAIB_TOKEN="bote-proof")
assert inspect.iscoroutinefunction(GatewayRunner._handle_reset_command), "the /new funnel laib-sitzung calls is gone or no longer async"
assert list(inspect.signature(GatewayRunner._handle_reset_command).parameters)[1:] == ["event"], inspect.signature(GatewayRunner._handle_reset_command)
store = SessionStore(Path(os.environ["HERMES_HOME"]) / "sessions", GatewayConfig())
RESETS = []


async def reset_funnel(event):
    RESETS.append(event.text)
    store.reset_session(GatewayRunner._session_key_for_source(gw, event.source))


gw = types.SimpleNamespace(session_store=store, _handle_reset_command=reset_funnel)
gw._session_key_for_source = types.MethodType(GatewayRunner._session_key_for_source, gw)
old = store.get_or_create_session(source)
key = GatewayRunner._session_key_for_source(gw, source)
assert store.lookup_by_session_key(key).session_id == old.session_id, (key, old.session_key)
assert store._db.get_compression_ineffective_count(old.session_id) == 0
asyncio.run(GatewayInboundMixin._hm_pre_gateway_dispatch_hook(gw, MessageEvent(text="Und morgen?", source=source), source))
assert RESETS == [] and store.lookup_by_session_key(key).session_id == old.session_id, "a talk that goes on was cut"
assert isinstance(store.lookup_by_session_key(key).metadata.get("laib_letzte_nachricht"), float), store.lookup_by_session_key(key).metadata
store._db.set_compression_ineffective_count(old.session_id, 2)
asyncio.run(GatewayInboundMixin._hm_pre_gateway_dispatch_hook(gw, MessageEvent(text="Hallo?", source=source), source))
assert RESETS == [""], RESETS
new = store.lookup_by_session_key(key).session_id
assert new != old.session_id, "the latched session was not replaced"
assert (store._db.get_session(old.session_id) or {}).get("ended_at") is not None, "the old session is not ended in state.db"
for _ in range(50):
    if any("laib#1423" in n[1]["arguments"]["text"] for n in NOTES if n[1].get("name") == "laib_note"):
        break
    time.sleep(0.1)
said = [n[1]["arguments"]["text"] for n in NOTES if n[1].get("name") == "laib_note" and "laib#1423" in n[1]["arguments"]["text"]]
assert len(said) == 1 and "anna" in said[0] and old.session_id in said[0] and "Hallo" not in said[0], NOTES
# #1422 under Hermes' own pre_tool_call and post_tool_call: a tool Laib refused three times in a row is blocked
# in the next turn too (laib-sitzung); an admin's laib_wish never reaches Laib as a Box-Aufgabe for the admins
# (laib-auftrag: a card, or the board's sentence), a family member's does, and the admins hear of it
for _ in range(3):
    _emit_post_tool_call_hook(function_name="mcp__laib__laib_propose", function_args={"reason": "Neustart"}, session_id="s-9", turn_id="t20",
                              result=json.dumps({"error": "laib: over MCP a proposal needs content: --patch"}))
directive, said = plugins.get_pre_tool_call_directive("mcp__laib__laib_propose", {"reason": "Neustart"}, session_id="s-9", turn_id="t21")
assert directive == "block" and "laib_propose" in said and "weiter" in said, (directive, said)
assert plugins.get_pre_tool_call_directive("mcp__laib__laib_status", {}, session_id="s-9", turn_id="t21")[0] is None
with open(os.path.join(os.environ["HERMES_HOME"], "auftrag-admins.json"), "w") as f:
    f.write('{"admins": ["signal:+4917000"]}')
pre("t22", "Frag den Admin, ob er die Werkstatt neu startet", user="+4917000")
directive, said = plugins.get_pre_tool_call_directive("mcp__laib__laib_wish", {"text": "Werkstatt neu starten", "von": "anna"}, session_id="s-9", turn_id="t22")
# the proof has no Werkstatt board: the admin hears that, and nothing goes to Laib (the card itself: test_brett_hermes0038)
assert directive == "block" and said.startswith("Nicht weitergegeben") and "Auftragsbrett" in said, (directive, said)
FILED.clear()
os.environ.update(MITTEILUNG_URL="http://127.0.0.1:%d/mitteilung" % asrv.server_port, NOTIFY_TOKEN="notify-proof")
pre("t23", "Ich wünsche mir einen Rezeptdienst", user="+4917001")
assert plugins.get_pre_tool_call_directive("mcp__laib__laib_wish", {"text": "Rezeptdienst", "von": "ben"}, session_id="s-9", turn_id="t23")[0] is None
_emit_post_tool_call_hook(function_name="mcp__laib__laib_wish", function_args={"text": "Rezeptdienst", "von": "ben"}, session_id="s-9", turn_id="t23",
                          result=json.dumps({"result": json.dumps({"aufgabe": 41, "message": "Der Wunsch liegt beim Admin als Box-Aufgabe #41."})}))
for _ in range(50):
    if FILED:
        break
    time.sleep(0.1)
assert [(p, a, b["an"]) for p, a, b in FILED] == [("/mitteilung", "Bearer notify-proof", "anna")] and "Rezept" not in FILED[0][2]["text"], FILED
# Owner, 2026-12-07: laib-zwischenruf under Hermes' own pre_gateway_dispatch and a bare GatewayRunner: a Signal turn
# Hermes claimed after the message and still running after the delay gets the plugin's one line, through the adapter
# Hermes would answer with, marked as Hermes marks an interim send; a turn that ended first gets nothing. Hermes'
# heartbeat, as post-deploy rendered it, is off for Signal and on for Homes' Sprechen field (api_server).
from gateway.display_config import resolve_display_setting  # noqa: E402
from gateway.run import _interim_metadata  # noqa: E402
from gateway.session_state import TurnState  # noqa: E402

assert {"agent", "started_ts"} <= {f.name for f in dataclasses.fields(TurnState)}, "TurnState no longer has agent / started_ts"
assert _interim_metadata() == {"_interim_send": True}, _interim_metadata()
assert resolve_display_setting(conf, "signal", "long_running_notifications", True) is False, conf.get("display")
assert resolve_display_setting(conf, "api_server", "long_running_notifications", True) is True, conf.get("display")
assert conf["agent"]["gateway_notify_interval"] == 30, conf["agent"]
zw = next((m for m in list(sys.modules.values()) if getattr(m, "TEXT", "").startswith("Das dauert etwas länger")), None)
assert zw is not None, "Hermes did not load laib-zwischenruf (plugins.enabled, plugins/laib-zwischenruf)"
zw.DELAY = 0.3
SIGNAL_SENT = []


class FakeSignal:
    async def send(self, chat_id, content, reply_to=None, metadata=None):
        SIGNAL_SENT.append((chat_id, content, metadata))
        return types.SimpleNamespace(success=True, message_id=None)


runner = object.__new__(GatewayRunner)
runner.adapters, runner.config = {Platform.SIGNAL: FakeSignal()}, GatewayConfig()
assert runner._delivery_adapter_for(source) is runner.adapters[Platform.SIGNAL]
zkey = runner._session_key_for_source(source)


async def lange(text, dauert):
    await GatewayInboundMixin._hm_pre_gateway_dispatch_hook(runner, MessageEvent(text=text, source=source), source)
    turn = runner._session_state(zkey).turn   # Hermes claims the turn after the hook (run_inbound.py)
    turn.agent, turn.started_ts = object(), time.time()
    await asyncio.sleep(dauert)
    turn.clear()
    await asyncio.sleep(0.6)


asyncio.run(lange("Bambi an", 0.05))
assert SIGNAL_SENT == [], SIGNAL_SENT
asyncio.run(lange("Wie hoch ist der K2?", 0.6))
assert SIGNAL_SENT == [("+4917000", zw.TEXT, {"_interim_send": True})], SIGNAL_SENT
# owner, 2026-12-22: laib-scan under Hermes' own hooks. The answer „Scan fertig“ names is done at admission, with who
# wrote and the quote; for the model's call Hermes takes the plugin's person over the model's; no wish, no call
from hermes_cli.plugins import _dispatch_pre_tool_call_hooks  # noqa: E402  the merge every tool call goes through
SCANS = []


class FakeHomes(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        SCANS.append((self.headers.get("Authorization"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))["params"]))
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": "Ich fange an."}]}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


hsrv = HTTPServer(("127.0.0.1", 0), FakeHomes)
threading.Thread(target=hsrv.serve_forever, daemon=True).start()
os.environ.update(HAUSHALT_MCP_URL="http://127.0.0.1:%d/mcp/haushalt" % hsrv.server_port, HAUSHALT_TOKEN="haushalt-proof")
FERTIG = "Scan fertig: 3 Dokumente in Paperless (12 Seiten)."


async def antworten(text):
    event = MessageEvent(text=text, source=source, reply_to_text=FERTIG, reply_to_message_id="1")
    event = await GatewayInboundMixin._hm_pre_gateway_dispatch_hook(gw, event, source)
    return await run_post_admission_hook(types.SimpleNamespace(), event, source, "proof-key")


assert asyncio.run(antworten("ein Dokument, Titel Antrag Kfz")) == (True, "Ich fange an."), SCANS
assert SCANS == [("Bearer haushalt-proof", {"name": "scan_aendern", "arguments": {
    "aktion": "ein_dokument", "titel": "Antrag Kfz", "person": "anna", "zitat": FERTIG}})], SCANS
wunsch = GatewayInboundMixin._prepend_inbound_reply_context(
    types.SimpleNamespace(reply_to_text=FERTIG, reply_to_message_id="1", reply_to_is_own_message=True), source, "Das gehört alles in eine Datei")
pre("t40", wunsch)
said, args = _dispatch_pre_tool_call_hooks("mcp__haushalt__scan_aendern", {"aktion": "ein_dokument", "person": "ben"}, session_id="s-9", turn_id="t40")
assert (said, args) == (None, {"aktion": "ein_dokument", "person": "anna", "zitat": FERTIG}), (said, args)
for n in range(3):
    pre("t4%d" % (n + 1), "Was steht in dem Brief?")
said, args = _dispatch_pre_tool_call_hooks("mcp__haushalt__scan_aendern", {"aktion": "ein_dokument"}, session_id="s-9", turn_id="t43")
assert said and "nichts geändert" in said, (said, args)
print("hermes plugin proof ok")
