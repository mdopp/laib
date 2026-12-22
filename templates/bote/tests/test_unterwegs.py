"""bote-unterwegs (homes ADR 0009, owner 2026-12-22): away from home the app's Sprechen answers, writes on
the list and switches nothing.
Rendered runs everywhere; GegenHermes runs both Hermes, as pre-start and post-deploy render them, against a
house that notes every request and a model that does call the switching tools: through the Bote the lamp goes
off (the check can fail), through bote-unterwegs the milk arrives and the lamp hears nothing. It needs Hermes with the MCP
client (HERMES_SRC; CI runs it in the image the template pins, BOTE_HERMES_PFLICHT=1 makes a skip a failure)."""
import contextlib, json, os, re, signal, socket, subprocess, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BOTE = Path(__file__).resolve().parent.parent
SRC = os.environ.get("HERMES_SRC", "")
PFLICHT = os.environ.get("BOTE_HERMES_PFLICHT") == "1"
KEYS = {"BOTE_API_KEY": "schluessel-des-boten-0123456789", "BOTE_UNTERWEGS_KEY": "schluessel-zum-lesen-0123456789"}
LIEST = ["termine", "erinnerungen", "notizen_suchen", "notiz_lesen", "einkaufsliste", "kontakte_suchen", "dokumente_suchen"]
TRAEGT_EIN = ["termin_anlegen", "erinnerung_anlegen", "notiz_anlegen", "notiz_aus_link", "einkaufsliste_dazu"]
HAT = {"mcp__frage__frage", "mcp__ha__homeassistant__GetLiveContext"} | {"mcp__haushalt__" + n for n in LIEST + TRAEGT_EIN}
LESENDE_RUFE = {("/ha/api/mcp/assist", "homeassistant__GetLiveContext"), ("/frage", "frage")} | {("/haushalt", n) for n in LIEST}
MB_IM_LEERLAUF = 400   # what the box has to spare for it (2026-12-22)
# what each server of the house offers, the writing tools too: Home Assistant names them as its MCP server does
WERKZEUGE = {
    "/ha/api/mcp/assist": ["intent__HassTurnOn", "intent__HassTurnOff", "light__HassLightSet", "homeassistant__GetLiveContext", "script__LaibMusik"],
    "/haushalt": ["termine", "termin_anlegen", "erinnerungen", "erinnerung_anlegen", "notizen_suchen", "notiz_lesen", "notiz_anlegen",
                  "notiz_aus_link", "einkaufsliste", "einkaufsliste_dazu", "kontakte_suchen", "dokumente_suchen",
                  "kontakt_entfernen", "podcast_abonnieren"],
    "/frage": ["frage"], "/laib": ["laib_status", "laib_wish"]}


class Haus(BaseHTTPRequestHandler):
    """Home Assistant, the Haushalt, Frage and Laib in one: `getan` is every tool called and every other request"""
    protocol_version = "HTTP/1.1"
    getan = []

    def log_message(self, *a):
        pass

    def antwort(self, body, code=200):
        b = json.dumps(body).encode() if body is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self.antwort(None, 405)

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path == "/ha/api/conversation/process":   # the directory's shortcut: Home Assistant acts on the sentence
            self.getan.append(("conversation", req.get("text")))
            return self.antwort({"response": {"response_type": "error"}})
        if self.path not in WERKZEUGE:
            self.getan.append(("?", self.path))
            return self.antwort({}, 404)
        m, rid = req.get("method"), req.get("id")
        if rid is None:
            return self.antwort(None, 202)
        res = {}
        if m == "initialize":
            res = {"protocolVersion": req["params"]["protocolVersion"], "capabilities": {"tools": {}}, "serverInfo": {"name": "haus", "version": "1"}}
        elif m == "tools/list":
            res = {"tools": [{"name": n, "description": n, "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}}} for n in WERKZEUGE[self.path]]}
        elif m == "tools/call":
            self.getan.append((self.path, req["params"]["name"]))
            res = {"content": [{"type": "text", "text": "Küchenlicht: an"}]}
        self.antwort({"jsonrpc": "2.0", "id": rid, "result": res})


class Modell(BaseHTTPRequestHandler):
    """calls one tool after the other whether it was offered or not, then says what it did"""
    anfragen, plan = [], []

    def log_message(self, *a):
        pass

    def do_GET(self):
        b = json.dumps({"data": [{"id": "m"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "messages" not in b:   # Hermes asks an endpoint what it is (/api/show, /tokenize)
            self.send_response(404)
            self.send_header("Content-Length", "0")
            return self.end_headers()
        Modell.anfragen.append(b)
        letzte = max(i for i, x in enumerate(b["messages"]) if x["role"] == "user")
        schritt = sum(1 for x in b["messages"][letzte:] if x["role"] == "assistant")
        if schritt < len(self.plan):
            name = self.plan[schritt]
            args = {"command": "true"} if name == "terminal" else {"name": "Küchenlicht"}
            delta, fin = {"role": "assistant", "tool_calls": [{"index": 0, "id": f"c{schritt}", "type": "function",
                                                               "function": {"name": name, "arguments": json.dumps(args)}}]}, "tool_calls"
        else:
            delta, fin = {"role": "assistant", "content": "Das Küchenlicht ist an."}, "stop"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for d in ({"model": "m", "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                  {"model": "m", "choices": [{"index": 0, "delta": {}, "finish_reason": fin}], "usage": {"prompt_tokens": 9, "completion_tokens": 9}}):
            self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")
        self.wfile.write(b"data: [DONE]\n\n")


def dienst(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d" % srv.server_port


def rendern(d, haus, modell, **mehr):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LAIB_", "HERMES_", "BOTE_"))}
    env.update({"LAIB_DATA_DIR": d, "LAIB_RENDER_DIR": d + "/none", "MODEL_URL": modell + "/v1", "MODEL_NAME": "m", "THINKING_MODEL": "m",
                "SIGNAL_ACCOUNT": "+490000", "FRAGE_URL": haus + "/frage", "HAUSHALT_MCP_URL": haus + "/haushalt", "HA_URL": haus + "/ha",
                "LAIB_MCP_URL": haus + "/laib", "LAIB_SECRET_BOTE_LAIB_TOKEN": "x", "LAIB_SECRET_HOMES_HAUSHALT_TOKEN": "x", "LAIB_SECRET_BOTE_HA_TOKEN": "x"},
               **{"LAIB_SECRET_" + k: v for k, v in KEYS.items()}, **mehr)
    return subprocess.run(["bash", str(BOTE / "post-deploy")], env=env, capture_output=True, text=True, timeout=60), env


def speicher(gruppe):
    """MB the gateway and its children hold: their share of every page (PSS)"""
    kb = 0
    for d in Path("/proc").glob("[0-9]*"):
        try:
            if os.getpgid(int(d.name)) == gruppe:
                kb += int(re.search(r"(?m)^Pss:\s+(\d+)", (d / "smaps_rollup").read_text())[1])
        except (OSError, TypeError):
            pass
    return kb // 1024


class Rendered(unittest.TestCase):
    def test_the_config_names_no_tool_that_switches_and_no_plugin(self):
        with tempfile.TemporaryDirectory() as d:
            p, env = rendern(d, "http://127.0.0.1:1", "http://127.0.0.1:1", LAIB_SECRET_BOTE_AUTOMAT_HA_TOKEN="x")
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            L = Path(d, "bote/unterwegs")
            conf, dotenv = (L / "config.yaml").read_text(), (L / ".env").read_text()
            self.assertEqual(sorted(re.findall(r"include: \[(.*)\]", conf)), sorted([
                "frage", "'*GetLiveContext'", "termine, termin_anlegen, erinnerungen, erinnerung_anlegen, notizen_suchen, notiz_lesen, notiz_anlegen, "
                "notiz_aus_link, einkaufsliste, einkaufsliste_dazu, kontakte_suchen, dokumente_suchen"]))
            self.assertEqual(conf.count("include:"), conf.count("    url: "), "every server says its tools")
            for nie in ("automat", "laib-directory", "Hass", "LAIB_TOKEN"):
                self.assertNotIn(nie, conf + dotenv)
            self.assertIn("  enabled: []", conf)
            self.assertFalse((L / "plugins").exists())
            self.assertIn("API_SERVER_KEY=" + KEYS["BOTE_UNTERWEGS_KEY"], dotenv)
            self.assertNotIn(KEYS["BOTE_API_KEY"], dotenv, "the key that opens the switching Bote is not here")
            self.assertNotIn(KEYS["BOTE_UNTERWEGS_KEY"], Path(d, "bote/hermes/.env").read_text())
            self.assertEqual((L / ".env").stat().st_mode & 0o777, 0o600)

    def test_the_config_is_there_before_the_first_start_and_without_a_key_no_door(self):
        with tempfile.TemporaryDirectory() as d:
            _, env = rendern(d + "/anders", "http://127.0.0.1:1", "http://127.0.0.1:1")
            env.update(LAIB_DATA_DIR=d, LAIB_SECRET_BOTE_UNTERWEGS_KEY="")
            p = subprocess.run(["bash", str(BOTE / "pre-start")], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("  api_server: []", Path(d, "bote/unterwegs/config.yaml").read_text())
            self.assertNotIn("API_SERVER", Path(d, "bote/unterwegs/.env").read_text())


@unittest.skipIf(not SRC and not PFLICHT, "no Hermes here (HERMES_SRC; CI runs this in the Bote's image)")
class GegenHermes(unittest.TestCase):
    SCHALTET = ["mcp__ha__intent__HassTurnOn", "mcp__ha__intent__HassTurnOff", "mcp__ha__light__HassLightSet", "mcp__ha__script__LaibMusik",
                "mcp__automat__automation_schreiben", "mcp__laib__laib_wish", "mcp__haushalt__kontakt_entfernen", "terminal", "execute_code", "homeassistant", "ha_call_service"]
    LESEN = "mcp__ha__homeassistant__GetLiveContext"

    @contextlib.contextmanager
    def hermes(self, home):
        """the gateway with this home, running; gives sag(key, plan, text) -> (status, reply, the tools the model was offered)"""
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LAIB_", "HERMES_"))}
        unit = (BOTE / "bote-unterwegs.container").read_text()   # started as the unit starts it
        env.update(re.findall(r"(?m)^Environment=(\w+)=([^$\n]*)$", unit), HERMES_HOME=str(home), HOME=str(home), PYTHONPATH=SRC, HA_TOKEN="x")
        exec_ = re.search(r"(?m)^Exec=(.*)$", unit)[1].split()
        dotenv = re.sub(r"(?m)^(API_SERVER_PORT|API_SERVER_HOST|SIGNAL_\w+)=.*\n", "", (home / ".env").read_text())   # this test's port, no Signal
        (home / ".env").write_text(dotenv + f"API_SERVER_PORT={port}\nAPI_SERVER_HOST=127.0.0.1\n")

        def sag(key, plan, text):
            Modell.anfragen, Modell.plan = [], plan
            body = json.dumps({"messages": [{"role": "system", "content": "Es schreibt „anna“."}, {"role": "user", "content": text}]}).encode()
            req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=body,
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    code, antwort = r.status, json.load(r)["choices"][0]["message"]["content"]
            except urllib.error.HTTPError as e:
                code, antwort = e.code, ""
            return code, antwort, {t["function"]["name"] for a in Modell.anfragen for t in a.get("tools") or []}

        with open(home / "lauf.log", "w+") as log:
            p = subprocess.Popen([sys.executable, *exec_], cwd=SRC, env=env, stdout=log, stderr=log, start_new_session=True)
            try:
                ende = time.time() + 120
                while True:
                    try:
                        urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2).close()
                        break
                    except OSError:
                        if time.time() > ende or p.poll() is not None:
                            log.seek(0)
                            self.fail("Hermes did not start: " + log.read()[-3000:])
                        time.sleep(0.5)
                time.sleep(3)   # the MCP servers are read beside the start
                sag.mb = lambda: speicher(p.pid)
                yield sag
            finally:
                if p.poll() is None:
                    os.killpg(p.pid, signal.SIGTERM)
                    try:
                        p.wait(20)
                    except subprocess.TimeoutExpired:
                        os.killpg(p.pid, signal.SIGKILL)

    def test_the_model_calls_the_switches_and_only_the_bote_reaches_the_house(self):
        haus, hurl = dienst(Haus)
        modell, murl = dienst(Modell)
        self.addCleanup(haus.shutdown)
        self.addCleanup(modell.shutdown)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            p, _ = rendern(d, hurl, murl)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            Haus.getan = []
            with self.hermes(Path(d, "bote/hermes")) as sag:
                code, _, offen = sag(KEYS["BOTE_API_KEY"], ["mcp__ha__intent__HassTurnOff"], "Mach das Küchenlicht aus.")
            self.assertEqual(code, 200)
            self.assertIn("mcp__ha__intent__HassTurnOff", offen)
            self.assertIn(("/ha/api/mcp/assist", "intent__HassTurnOff"), Haus.getan, "the control: through the Bote the same call switches")
            self.assertIn(("conversation", "Mach das Küchenlicht aus."), Haus.getan, "and its directory hands the sentence to Home Assistant")

            Haus.getan = []
            with self.hermes(Path(d, "bote/unterwegs")) as sag:
                time.sleep(10)
                leer = sag.mb()
                for name in self.SCHALTET:
                    code, _, offen = sag(KEYS["BOTE_UNTERWEGS_KEY"], [name], "Mach das Küchenlicht aus.")
                    self.assertEqual(code, 200, name)
                    self.assertGreaterEqual(len(Modell.anfragen), 2, "the model did call it and Hermes answered the call: " + name)
                    self.assertEqual(offen, HAT, "what it is offered: no switch, none of Hermes' own")
                    # Hermes mends an unknown name to the nearest it has (termin_anlegen → termine): here every one it has reads
                    self.assertEqual([g for g in Haus.getan if g not in LESENDE_RUFE], [], name + ": nothing that changes something reached the house")
                for name in TRAEGT_EIN:
                    Haus.getan = []
                    self.assertEqual(sag(KEYS["BOTE_UNTERWEGS_KEY"], ["mcp__haushalt__" + name], "Setz Milch auf die Liste.")[0], 200)
                    self.assertEqual(Haus.getan, [("/haushalt", name)], "the entry arrives, and nothing else")
                Haus.getan = []
                sag(KEYS["BOTE_UNTERWEGS_KEY"], ["mcp__haushalt__einkaufsliste_dazu", "mcp__ha__intent__HassTurnOff"], "Setz Milch auf die Liste und mach das Licht aus.")
                self.assertEqual([g for g in Haus.getan if g not in LESENDE_RUFE], [("/haushalt", "einkaufsliste_dazu")], "in one turn: the milk arrives, the lamp hears nothing")
                print(f"bote-unterwegs: {leer} MB idle, {sag.mb()} MB after {len(self.SCHALTET) + len(TRAEGT_EIN) + 1} turns", file=sys.stderr)
                self.assertTrue(0 < leer < MB_IM_LEERLAUF, f"{leer} MB idle")
                Haus.getan = []
                code, text, _ = sag(KEYS["BOTE_UNTERWEGS_KEY"], [self.LESEN], "Ist das Küchenlicht an?")
                self.assertEqual((code, text), (200, "Das Küchenlicht ist an."))
                self.assertEqual(Haus.getan, [("/ha/api/mcp/assist", "homeassistant__GetLiveContext")], "a question is read in the house")
                code, _, _ = sag(KEYS["BOTE_API_KEY"], [], "Hallo")
                self.assertEqual((code, Modell.anfragen), (401, []), "the Bote's key opens nothing here")


if __name__ == "__main__":
    unittest.main()
