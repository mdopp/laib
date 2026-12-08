"""The suite haushalt's harness: one message to Hermes with the Bote's profile, as on Signal, against the
fakes of one made-up house (haus.py), with the model under test behind a measuring proxy.

  Hermes (the Werkstatt's, the Bote's version)
     ├─ model ──> the proxy here ──> llama through the lease (MODEL_URL, MODEL_KEY)
     └─ MCP   ──> the fakes here: laib, frage, haushalt, ha, automat, each serving the Bote's lean tools

The profile is bote_profil.json: the config.yaml and SOUL.md templates/bote/post-deploy renders with every
server wired (the include lists of laib PR #1494) and the tools those lists let through, by their real
schemas (templates/bote/tests/erster_zug/tools.json). werkstatt/tests/test_modelltest_haushalt.py fails
when the template and the copy here differ, and renews it. What this harness changes in that config: the
URLs (model and servers point here), the plugins (none: the laib-directory answers screens and HA's own
intents before the model on the box, and the test measures the model), and --yolo (an untrusted server's
write would wait for a person's „ja“ in the chat; the Automat's own code still gates every automation).

The proxy measures what Hermes does not keep: per model request the time to its first token (content,
thought or tool call), its whole time, its tokens; it asks llama to stream and gives Hermes what Hermes
asked for. It also sets Hermes' date line to the suite's fixed day (HAUS["datumszeile"]), and on a cold
sample sends the first request with cache_prompt false: the whole prompt read again, as after another
conversation pushed it out of llama's cache."""
import json, os, re, shutil, subprocess, tempfile, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from haus import SCHREIBEN, Haus

HERE = Path(__file__).resolve().parent
PROFIL = HERE / "bote_profil.json"
HERMES = os.environ.get("WERKSTATT_MODELLTEST_HERMES") or shutil.which("hermes") or "/usr/local/bin/hermes"
SERVER = ("laib", "frage", "haushalt", "ha", "automat")
ZEIT_S = float(os.environ.get("WERKSTATT_MODELLTEST_BOTE_ZEIT") or 300)   # one message, all of its turns
MAX_ZUEGE = 12
DATUMSZEILE = re.compile(r"Conversation started: [^\n]*")


def hermes_bereit() -> str:
    """"" when the Werkstatt's Hermes can reach MCP servers (its mcp extra), else the sentence why not"""
    py = os.environ.get("WERKSTATT_MODELLTEST_HERMES_PY") or "/opt/hermes/src/.venv/bin/python"
    try:
        ok = subprocess.run([py, "-c", "import mcp"], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    return "" if ok else ("Der Hermes der Werkstatt kann keine MCP-Server erreichen (Paket mcp fehlt in " + py + "): "
                          "ein neueres Werkstatt-Image bringt es mit (laib updates).")


def profil() -> dict:
    return json.loads(PROFIL.read_text())


def harness() -> str:
    p = profil()
    return f"Hermes mit dem Profil des Boten ({p.get('quelle', '?')}), Werkzeuge als Fakes eines erfundenen Hauses, eine Nachricht je Aufgabe"


class Messung:
    """the model requests of one conversation, as the proxy saw them"""

    def __init__(self, kalt: bool):
        self.kalt_offen = kalt
        self.anfragen: list[dict] = []
        self.lock = threading.Lock()


def _sse(r):
    """the data lines of an event stream, as raw lines and parsed JSON (None for [DONE] or a non-JSON line)"""
    for raw in r:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        try:
            yield raw, (None if data == "[DONE]" else json.loads(data))
        except ValueError:
            yield raw, None


def zusammensetzen(chunks: list[dict]) -> dict:
    """a chat completion from its streamed chunks: content, reasoning, tool calls by index, usage, timings"""
    msg, calls, fin, last = {"role": "assistant", "content": ""}, {}, None, {}
    reasoning = ""
    for c in chunks:
        last = c
        for ch in c.get("choices") or []:
            d = ch.get("delta") or {}
            msg["content"] += d.get("content") or ""
            reasoning += d.get("reasoning_content") or ""
            for tc in d.get("tool_calls") or []:
                cur = calls.setdefault(tc.get("index", 0), {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                cur["id"] = tc.get("id") or cur["id"]
                f = tc.get("function") or {}
                cur["function"]["name"] += f.get("name") or ""
                cur["function"]["arguments"] += f.get("arguments") or ""
            fin = ch.get("finish_reason") or fin
    if reasoning:
        msg["reasoning_content"] = reasoning
    if calls:
        msg["tool_calls"] = [calls[i] for i in sorted(calls)]
    out = {"id": last.get("id", "modelltest"), "object": "chat.completion", "created": last.get("created", int(time.time())),
           "model": last.get("model", ""), "choices": [{"index": 0, "message": msg, "finish_reason": fin or "stop"}]}
    for k in ("usage", "timings"):
        if any(c.get(k) for c in chunks):
            out[k] = next(c[k] for c in reversed(chunks) if c.get(k))
    return out


class Dienste:
    """one local HTTP server: /mcp/<server> the fakes, /v1/… the proxy to the model"""

    def __init__(self, haus: Haus, werkzeuge: dict, modell_url: str, key: str, datumszeile: str, messung: Messung, extra: dict | None = None):
        self.haus, self.werkzeuge, self.modell_url, self.key = haus, werkzeuge, modell_url.rstrip("/"), key
        self.datumszeile, self.messung, self.extra = datumszeile, messung, extra or {}
        dienste = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _json(self, code: int, body, headers=None):
                data = b"" if body is None else json.dumps(body, ensure_ascii=False).encode()
                self.send_response(code)
                if body is not None:
                    self.send_header("Content-Type", "application/json")
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _body(self) -> bytes:
                return self.rfile.read(int(self.headers.get("Content-Length") or 0))

            def do_GET(self):
                if self.path.startswith("/v1/"):
                    return dienste.weiter_get(self)
                self._json(405, {"error": "kein Ereignisstrom"})

            def do_DELETE(self):
                self._json(200, {})

            def do_POST(self):
                body = self._body()
                if self.path.startswith("/v1/chat/completions"):
                    return dienste.modell(self, body)
                m = re.match(r"^/mcp/([a-z]+)", self.path)
                if not m or m.group(1) not in SERVER:
                    return self._json(404, {"error": "unbekannt"})
                try:
                    req = json.loads(body or b"{}")
                except ValueError:
                    return self._json(400, {"error": "kein JSON"})
                if isinstance(req, list):
                    out = [r for r in (dienste.mcp(m.group(1), x) for x in req) if r is not None]
                    return self._json(200, out) if out else self._json(202, None)
                out = dienste.mcp(m.group(1), req)
                self._json(202, None) if out is None else self._json(200, out, {"Mcp-Session-Id": "modelltest"})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def schliessen(self):
        self.srv.shutdown()
        self.srv.server_close()

    # --- MCP (JSON over HTTP, as a streamable-HTTP server may answer) ---------

    def mcp(self, server: str, req: dict) -> dict | None:
        rid, method, params = req.get("id"), req.get("method", ""), req.get("params") or {}
        if rid is None:   # a notification
            return None
        if method == "initialize":
            res = {"protocolVersion": params.get("protocolVersion") or "2025-03-26", "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": server, "version": "modelltest"}}
        elif method == "ping":
            res = {}
        elif method == "tools/list":
            res = {"tools": self.werkzeuge.get(server, [])}
        elif method == "tools/call":
            text, fehler = self.haus.rufen(server, params.get("name", ""), params.get("arguments") or {})
            res = {"content": [{"type": "text", "text": text}], "isError": fehler}
        else:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"{method} gibt es hier nicht"}}
        return {"jsonrpc": "2.0", "id": rid, "result": res}

    # --- the proxy to the model -------------------------------------------------

    def _hoch(self, path: str, data: bytes | None, method: str):
        h = {"Content-Type": "application/json", "X-Laib-Background": "modelltest"}
        if self.key:
            h["Authorization"] = "Bearer " + self.key
        return urllib.request.urlopen(urllib.request.Request(self.modell_url + path, data=data, method=method, headers=h), timeout=ZEIT_S)

    def weiter_get(self, h):
        try:
            with self._hoch(h.path[3:], None, "GET") as r:
                h._json(r.status, json.loads(r.read() or b"{}"))
        except urllib.error.HTTPError as e:
            h._json(e.code, {"error": str(e)})
        except (OSError, ValueError) as e:
            h._json(502, {"error": str(e)[:200]})

    def modell(self, h, body: bytes):
        try:
            req = json.loads(body)
        except ValueError:
            return h._json(400, {"error": "kein JSON"})
        will_strom = bool(req.get("stream"))
        for m in req.get("messages") or []:
            if m.get("role") == "system" and isinstance(m.get("content"), str):
                m["content"] = DATUMSZEILE.sub(self.datumszeile, m["content"])
        req.update(self.extra)
        with self.messung.lock:
            kalt, self.messung.kalt_offen = self.messung.kalt_offen, False
        req["cache_prompt"] = not kalt
        req["stream"] = True
        req["stream_options"] = {"include_usage": True}
        rec = {"kalt": kalt, "start": time.time()}
        t0 = time.monotonic()
        chunks: list[dict] = []
        try:
            r = self._hoch("/chat/completions", json.dumps(req).encode(), "POST")
        except urllib.error.HTTPError as e:
            rec.update(fehler=f"HTTP {e.code}", gesamt_s=round(time.monotonic() - t0, 3))
            self.messung.anfragen.append(rec)
            return h._json(e.code, {"error": {"message": (e.read() or b"")[:300].decode("utf-8", "replace")}})
        except OSError as e:
            rec.update(fehler=str(e)[:200], gesamt_s=round(time.monotonic() - t0, 3))
            self.messung.anfragen.append(rec)
            return h._json(502, {"error": {"message": str(e)[:200]}})
        with r:
            if will_strom:
                h.send_response(200)
                h.send_header("Content-Type", "text/event-stream")
                h.send_header("Connection", "close")
                h.end_headers()
                h.close_connection = True
            for raw, c in _sse(r):
                if c is not None:
                    chunks.append(c)
                    if "erstes_token_s" not in rec and any(
                            (ch.get("delta") or {}).get(k) for ch in c.get("choices") or [] for k in ("content", "reasoning_content", "tool_calls")):
                        rec["erstes_token_s"] = round(time.monotonic() - t0, 3)
                if will_strom:
                    try:
                        h.wfile.write(raw if raw.endswith(b"\n") else raw + b"\n")
                        h.wfile.write(b"\n")
                        h.wfile.flush()
                    except OSError:
                        pass
        ganz = zusammensetzen(chunks)
        us, tm = ganz.get("usage") or {}, ganz.get("timings") or {}
        msg = ganz["choices"][0]["message"]
        rec.update(gesamt_s=round(time.monotonic() - t0, 3), modell=ganz.get("model"), prompt=us.get("prompt_tokens", tm.get("prompt_n")),
                   antwort=us.get("completion_tokens", tm.get("predicted_n")), cache=tm.get("cache_n"),
                   gen_ms=tm.get("predicted_ms"), prompt_ms=tm.get("prompt_ms"), werkzeuge=len(msg.get("tool_calls") or []),
                   gedacht=bool(msg.get("reasoning_content")), draft_n=tm.get("draft_n"), draft_ok=tm.get("draft_n_accepted"))
        self.messung.anfragen.append(rec)
        if not will_strom:
            h._json(200, ganz)


# --- one conversation -----------------------------------------------------------

def konfig(p: dict, url: str, modell: str, denken: bool) -> str:
    """the Bote's config.yaml with this harness's URLs, its plugins taken out"""
    text = p["config"]
    for s in SERVER:
        text = text.replace("{{%s}}" % s, f"{url}/mcp/{s}")
    text = text.replace("{{model_url}}", url + "/v1").replace("{{model}}", modell)
    text = re.sub(r"\nplugins:\n  enabled: \[[^\]]*\]\n?", "\n", text)
    if denken:   # the Bote thinks only on „/model denken“; a level of the test turns it on for every request
        text = text.replace("enable_thinking: false", "enable_thinking: true")
    return text


def antwort_lesen(out: str) -> str:
    """Hermes' final answer from `chat -Q`: stdout without its session lines"""
    zeilen = [z for z in out.strip().splitlines() if not re.match(r"^\s*(session_id|Session|Resume|hermes --resume)\b", z, re.I)]
    return "\n".join(zeilen).strip()


def gespraech(a: dict, haus_def: dict, modell: str, env: dict, kalt: bool, denken: str = "aus", budget: int = 0,
              seed: int | None = None, temperatur: float | None = None, hermes: str | None = None,
              zeit_s: float | None = None) -> tuple[dict, dict]:
    """(record, result): one message to Hermes with the Bote's profile. The record is the run's measurement
    (time, first token cold or warm, tokens, model and tool calls, an error); the result is what the scorer
    reads: the reply and what the house holds afterwards. A failure of the harness is an error, never a score.
    seed and temperatur go into every request, as one-shot (samples differ by seed)."""
    p = profil()
    haus = Haus(haus_def)
    messung = Messung(kalt)
    extra = {"chat_template_kwargs": {"enable_thinking": denken != "aus"}}
    if denken != "aus" and budget > 0:
        extra["reasoning_budget_tokens"] = budget
    extra.update({k: v for k, v in (("seed", seed), ("temperature", temperatur)) if v is not None})
    d = Dienste(haus, p["werkzeuge"], env["MODEL_URL"], env.get("MODEL_KEY", ""), haus_def["datumszeile"], messung, extra)
    home = Path(tempfile.mkdtemp(prefix="modelltest-bote-"))
    rec: dict = {"kalt": kalt}
    try:
        (home / "config.yaml").write_text(konfig(p, d.url, modell, denken != "aus"))
        (home / "SOUL.md").write_text(p["soul"])
        run_env = {k: v for k, v in os.environ.items() if k not in ("MODEL_KEY", "HERMES_KANBAN_HOME", "HERMES_KANBAN_BOARD")}
        run_env.update(HERMES_HOME=str(home), HOME=str(home), OPENAI_API_KEY="modelltest", MODEL_API_KEY="modelltest", LAIB_TOKEN="modelltest",
                       HAUSHALT_TOKEN="modelltest", HA_TOKEN="modelltest", HERMES_ACCEPT_HOOKS="1", PYTHONDONTWRITEBYTECODE="1")
        argv = [hermes or HERMES, "chat", "-Q", "--oneshot", "--yolo", "--max-turns", str(MAX_ZUEGE), "--source", "tool", "-q", a["nachricht"]]
        t0 = time.monotonic()
        try:
            pr = subprocess.run(argv, env=run_env, cwd=home, capture_output=True, text=True, timeout=zeit_s or ZEIT_S)
            out, err, code = pr.stdout, pr.stderr, pr.returncode
        except subprocess.TimeoutExpired as e:
            out, err, code = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""), "", None
            rec["fehler"] = f"Hermes war nach {int(zeit_s or ZEIT_S)} s nicht fertig"
        except OSError as e:
            out, err, code = "", str(e), None
            rec["fehler"] = f"Hermes startet nicht: {e}"
        rec["hermes_s"] = round(time.monotonic() - t0, 2)
    finally:
        d.schliessen()
        shutil.rmtree(home, ignore_errors=True)
    an = messung.anfragen
    if code not in (0, None) and not rec.get("fehler"):
        rec["fehler"] = f"Hermes endete mit {code}: {(err or out).strip()[-300:]}"
    if not an and not rec.get("fehler"):
        rec["fehler"] = "Hermes fragte das Modell nie: " + (err or out).strip()[-300:]
    if bad := [x for x in an if x.get("fehler")]:
        rec["fehler"] = rec.get("fehler") or f"das Modell antwortete nicht: {bad[0]['fehler']}"
    rec.update(measure(an))
    if (served := {x.get("modell") for x in an if x.get("modell")}) and modell not in served:
        rec["fehler"] = rec.get("fehler") or f"geantwortet hat {', '.join(sorted(served))}, nicht {modell}"
    rec["werkzeugaufrufe"] = len(haus.aufrufe)
    rec["schreibaufrufe"] = sum(1 for c in haus.aufrufe if c["werkzeug"] in SCHREIBEN)
    erg = {"nachricht": a["nachricht"], "antwort": antwort_lesen(out), "kalt": kalt, **haus.ergebnis()}
    return rec, erg


def measure(an: list[dict]) -> dict:
    """the conversation's numbers from its model requests; None where nothing measured them"""
    ok = [x for x in an if not x.get("fehler")]
    if not ok:
        return {"zuege": len(an) or None}
    summe = lambda k: sum(x[k] for x in ok) if all(isinstance(x.get(k), (int, float)) for x in ok) else None   # noqa: E731
    ende = max(x["start"] + x["gesamt_s"] for x in ok)
    out = {"zuege": len(an), "erstes_token_s": ok[0].get("erstes_token_s"), "zeit_s": round(ende - ok[0]["start"], 2),
           "modell_s": round(sum(x["gesamt_s"] for x in ok), 2), "served": ok[-1].get("modell"),
           "tokens": {"prompt": summe("prompt"), "antwort": summe("antwort"), "cache": summe("cache"),
                      "denken": None if any(x.get("gedacht") for x in ok) else 0},
           "gen_ms": summe("gen_ms"), "prompt_ms": summe("prompt_ms"), "gedacht": sum(1 for x in ok if x.get("gedacht")),
           "anfragen": [{k: x.get(k) for k in ("kalt", "erstes_token_s", "gesamt_s", "prompt", "antwort", "cache", "werkzeuge")} for x in an]}
    if out["gen_ms"] and out["tokens"]["antwort"] is not None:
        out["tok_s"] = round(out["tokens"]["antwort"] / out["gen_ms"] * 1000, 1)
    if out["prompt_ms"] and out["tokens"]["prompt"]:
        out["prefill_tok_s"] = round(out["tokens"]["prompt"] / out["prompt_ms"] * 1000, 1)
    if any(x.get("draft_n") for x in ok):
        out["llama"] = {"anfragen": len(ok), "gen_n": out["tokens"]["antwort"], "gen_ms": out["gen_ms"], "prompt_n": out["tokens"]["prompt"],
                        "prompt_ms": out["prompt_ms"], "draft_ok": sum(x.get("draft_ok") or 0 for x in ok), "draft_n": sum(x.get("draft_n") or 0 for x in ok)}
    return out
