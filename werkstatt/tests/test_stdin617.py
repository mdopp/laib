"""#617: the Werkstatt's `laib` forwards its stdin, when it is not a TTY,
for every verb whose MCP schema has a `stdin` parameter (calendar
subscribe's address, write's content), read off tools/list, and keeps
--patch for propose. A verb without that parameter gets no stdin. #1291:
never with an input flag (--yaml), and an open stdin nobody writes to
counts as empty after a short wait, never a hang."""
import json, os, subprocess, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
TOOLS = [
    {"name": "laib_calendar", "description": "c", "inputSchema": {"type": "object", "properties": {"args": {"type": "string"}, "stdin": {"type": "string"}}}},
    {"name": "laib_write", "description": "w", "inputSchema": {"type": "object", "properties": {"args": {"type": "string"}, "stdin": {"type": "string"}}}},
    {"name": "laib_automat", "description": "a", "inputSchema": {"type": "object", "properties": {"args": {"type": "string"}, "stdin": {"type": "string"}}}},
    {"name": "laib_propose", "description": "p", "inputSchema": {"type": "object", "properties": {"args": {"type": "string"}, "patch": {"type": "string"}}}},
    {"name": "laib_status", "description": "s", "inputSchema": {"type": "object", "properties": {"args": {"type": "string"}}}},
]


class FakeLaib:
    def __init__(self):
        self.calls = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                result = {}
                if req["method"] == "tools/list":
                    result = {"tools": TOOLS}
                elif req["method"] == "tools/call":
                    fake.calls.append((req["params"]["name"], req["params"]["arguments"]))
                    result = {"content": [{"type": "text", "text": "ok"}]}
                body = json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": result}).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/mcp"


class Stdin(unittest.TestCase):
    def setUp(self):
        self.fake = FakeLaib()
        self.addCleanup(self.fake.srv.shutdown)
        self.tok = tempfile.NamedTemporaryFile("w", delete=False)
        self.tok.write("synthetic-617"); self.tok.close()
        self.addCleanup(os.unlink, self.tok.name)

    def laib(self, *args, stdin="", code=0):
        env = {k: v for k, v in os.environ.items() if not k.startswith("LAIB_")}
        env.update(LAIB_MCP_URL=self.fake.url, LAIB_TOKEN_FILE=self.tok.name, LAIB_RUN_DIR=tempfile.mkdtemp())
        p = subprocess.run(["python3", str(HERE / "laibctl.py"), *args], input=stdin, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return p if code else self.fake.calls[-1]

    def laib_open_stdin(self, *args):
        """stdin left open with nobody writing, as a tool runner leaves it (#1291)"""
        env = {k: v for k, v in os.environ.items() if not k.startswith("LAIB_")}
        env.update(LAIB_MCP_URL=self.fake.url, LAIB_TOKEN_FILE=self.tok.name, LAIB_RUN_DIR=tempfile.mkdtemp(), LAIB_STDIN_WAIT="0.5")
        p = subprocess.Popen(["python3", str(HERE / "laibctl.py"), *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True)
        self.addCleanup(p.stdin.close)
        start = time.monotonic()
        try:
            p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            p.kill()
            self.fail(f"laib {' '.join(args)} hung on an open stdin")
        self.assertEqual(p.returncode, 0, p.stderr.read())
        return time.monotonic() - start, self.fake.calls[-1]

    def test_a_json_value_keeps_its_quotes(self):
        # laib ADR 0041: a preset of the box is JSON in one value; its quotes reach laib as \" inside a word
        # (cmd/laib TestSplitArgsKeepsAQuotedJSONValue splits exactly this string back)
        name, args = self.laib("propose", "Qwen 5", "--set", 'services/llama/values.yml:PRESET_Q={"alias":"q","label":"Q 5 (Test)"}')
        self.assertEqual(name, "laib_propose")
        self.assertEqual(args["args"], '"Qwen 5" --set "services/llama/values.yml:PRESET_Q={\\"alias\\":\\"q\\",\\"label\\":\\"Q 5 (Test)\\"}"')

    def test_yaml_given_as_a_flag_never_waits_for_stdin(self):
        # #1291: `automat schreiben --yaml` hung for ten minutes on an open stdin
        took, (name, args) = self.laib_open_stdin("automat", "schreiben", "--yaml", "alias: x")
        self.assertEqual(name, "laib_automat")
        self.assertNotIn("stdin", args)
        self.assertLess(took, 5)
        self.assertNotIn("stdin", self.laib("automat", "schreiben", "--yaml=alias: x", stdin="alias: y")[1])

    def test_an_open_silent_stdin_counts_as_empty(self):
        # #1291: a verb that takes stdin waits only STDIN_WAIT, then goes without
        took, (_, args) = self.laib_open_stdin("calendar", "subscribe", "homes", "muell", "abo")
        self.assertNotIn("stdin", args)
        self.assertLess(took, 5)

    def test_automat_yaml_on_stdin_still_goes(self):
        self.assertEqual(self.laib("automat", "schreiben", stdin="alias: x\n")[1]["stdin"], "alias: x\n")

    def test_calendar_subscribe_gets_the_address(self):
        name, args = self.laib("calendar", "subscribe", "homes", "muell", "abo", "Müllabfuhr", stdin="https://example.invalid/m.ics")
        self.assertEqual(name, "laib_calendar")
        self.assertEqual(args["stdin"], "https://example.invalid/m.ics")

    def test_write_and_propose_patch_still_work(self):
        self.assertEqual(self.laib("write", "media", "/x", stdin="content")[1]["stdin"], "content")
        args = self.laib("propose", "--patch", "grund", stdin="--- a\n+++ b\n")[1]
        self.assertEqual(args["patch"], "--- a\n+++ b\n")
        self.assertNotIn("stdin", args)

    def test_a_verb_without_stdin_gets_none(self):
        self.assertNotIn("stdin", self.laib("status", stdin="ignored")[1])

    def test_empty_stdin_is_not_sent(self):
        self.assertNotIn("stdin", self.laib("calendar", "list")[1])

    def test_write_up_to_the_limit_goes_above_it_is_refused_before_upload(self):
        # #1238: 8 MiB is sent whole; one byte more is refused in German, nothing uploaded
        self.assertEqual(len(self.laib("write", "media", "/x", stdin="a" * (8 << 20))[1]["stdin"]), 8 << 20)
        before = len(self.fake.calls)
        p = self.laib("write", "media", "/x", stdin="a" * ((8 << 20) + 1), code=1)
        self.assertIn("zu groß", p.stderr)
        self.assertEqual(len(self.fake.calls), before)


if __name__ == "__main__":
    unittest.main()
