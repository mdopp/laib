"""The Bote's first turn (owner, 2026-12-07: „20000 sind verdammt viel. Das waren doch früher effektive
Werkzeuge.“): every tool's schema and the whole system prompt are in every first request, and the household
model reads about 1,000 tokens a second before it says a word. On the box it was 19,262 tokens (Hermes'
agent.log, API call #1 of the nightly probe „Hallo“): 76 tools, 15.9k of it. post-deploy now gives each MCP
server an include list and turns Hermes' own tools, memory and coding guidance off.

This renders the hook with every server wired, takes the tools the servers served on the box that day
(erster_zug/tools.json, from Hermes' schema cache; erster_zug/erneuern.py renews it) through the include
lists the way Hermes matches them (fnmatchcase on the server's own name), adds the SOUL and what Hermes and
the chat template put around it (erster_zug/hermes.json), and estimates the tokens from the characters with
ratios measured with the model's tokenizer on the same text (JSON 3.47, the German and English prose 3.9
characters a token; the estimate uses less, so it errs high). It fails above CAP, and on a name in an
include list that no server serves (a renamed tool would silently vanish from the Bote).

Not covered: a server whose tools grow on the box after the fixture's day, and the text Hermes adds itself
in a newer version; both show in agent.log's „API call #1: in=…“, which the nightly probes write."""
import fnmatch, json, os, re, subprocess, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOOK = HERE.parent / "post-deploy"
CAP = 8213                 # measured 7,695 with the tokenizer on 2026-12-07; was 19,262. 8,212 estimated with letzter_scan,
                           # scan_aendern and their line in the SOUL (owner 2026-12-22: „fass den letzten Scan als eine Datei zusammen“
                           # had no tool; caps: the need + 1), 7,845 before
JSON_CHARS, TEXT_CHARS = 3.35, 3.8


def render():
    """post-deploy with laib, frage, haushalt, ha and automat wired: (config.yaml, SOUL.md)"""
    import http.server, threading

    class Any(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")
        do_GET = do_POST

    srv = http.server.HTTPServer(("127.0.0.1", 0), Any)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d" % srv.server_port
    try:
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, LAIB_DATA_DIR=d, LAIB_RENDER_DIR=d + "/none", MODEL_URL="http://127.0.0.1:1/v1", SIGNAL_ACCOUNT="+490000",
                       MODEL_NAME="m", THINKING_MODEL="t", FRAGE_URL=url + "/mcp", HAUSHALT_MCP_URL=url + "/mcp/haushalt", PAPERLESS_URL=url,
                       LAIB_SECRET_BOTE_LAIB_TOKEN="x", LAIB_SECRET_HOMES_HAUSHALT_TOKEN="x", LAIB_SECRET_BOTE_HA_TOKEN="x",
                       LAIB_SECRET_BOTE_AUTOMAT_HA_TOKEN="x", LAIB_SECRET_USAGE_METRICS_TOKEN="x")
            p = subprocess.run(["bash", str(HOOK)], env=env, capture_output=True, text=True, timeout=60)
            assert p.returncode == 0, p.stdout + p.stderr
            h = Path(d, "bote/hermes")
            return (h / "config.yaml").read_text(), (h / "SOUL.md").read_text()
    finally:
        srv.shutdown()
        srv.server_close()


def includes(conf):
    """{server: [names or globs]} from mcp_servers.<s>.tools.include; None for a server without a list"""
    servers = conf.split("\nmcp_servers:\n", 1)[1].split("\n# ", 1)[0]
    out = {}
    for block in re.split(r"\n(?=  [a-z]+:\n)", "\n" + servers):
        m = re.match(r"\n?  ([a-z]+):\n", block)
        if not m:
            continue
        inc = re.search(r"\n      include: \[(.*)\]\n", block + "\n")
        out[m.group(1)] = [x.strip().strip("'\"") for x in inc.group(1).split(",")] if inc else None
    return out


def first_turn(conf, soul, servers=None):
    """(estimated tokens, tools sent) of the first request"""
    tools = json.loads((HERE / "erster_zug" / "tools.json").read_text())
    hermes = json.loads((HERE / "erster_zug" / "hermes.json").read_text())
    lists = includes(conf) if servers is None else servers
    sent, js = [], ""
    for server, wanted in lists.items():
        for t in tools.get(server, []):
            if wanted is not None and not any(fnmatch.fnmatchcase(t["name"], w) for w in wanted):
                continue
            name = re.sub(r"[^A-Za-z0-9_-]", "_", "mcp__%s__%s" % (server, t["name"]))
            sent.append(name)
            js += "\n" + json.dumps({"type": "function", "function": {"name": name, "description": t["description"],
                                                                     "parameters": t["inputSchema"]}}, ensure_ascii=False)
    soul_text = soul.strip()
    text = hermes["kopf"] + hermes["fuss"] + hermes["ende"] + "\n\n" + hermes["stabil"].replace("<<SOUL>>", soul_text) + "\n\n" + hermes["fluechtig"]
    return round(len(js) / JSON_CHARS + len(text) / TEXT_CHARS), sent


class FirstTurn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conf, cls.soul = render()

    def test_the_first_turn_stays_under_the_cap(self):
        n, sent = first_turn(self.conf, self.soul)
        self.assertLessEqual(n, CAP, "the Bote's first turn grew to about %d tokens (%d tools): every one of them is read before "
                                     "each first answer; drop a tool or a sentence, or raise CAP with the owner's yes" % (n, len(sent)))
        # Hermes' own toolsets are off on every platform: nothing but the servers' tools is sent
        toolsets = self.conf.split("platform_toolsets:\n", 1)[1].split("\n#", 1)[0]
        self.assertRegex(toolsets, r"^(  \w+: \[\]\n?)+$")
        for gone in ("memory_enabled: false", "user_profile_enabled: false", "task_completion_guidance: false",
                     "tool_use_enforcement: false", "execution_guidance: false", "parallel_tool_call_guidance: false"):
            self.assertIn(gone, self.conf)

    def test_the_check_goes_red_without_the_lists(self):
        everything = {s: None for s in includes(self.conf)}
        n, sent = first_turn(self.conf, self.soul, everything)
        self.assertEqual(len(sent), 74, "the fixture holds the 72 tools of 2026-12-07 and the two for the last scan")
        self.assertGreater(n, CAP, "all of the servers' tools fit under the cap: the cap measures nothing")

    def test_every_listed_tool_is_served(self):
        lists = includes(self.conf)
        self.assertEqual(set(lists), {"laib", "frage", "haushalt", "ha", "automat"}, lists)
        tools = json.loads((HERE / "erster_zug" / "tools.json").read_text())
        for server, wanted in lists.items():
            names = [t["name"] for t in tools[server]]
            for w in wanted or []:
                self.assertTrue(any(fnmatch.fnmatchcase(x, w) for x in names), "%s: %r matches no tool the server serves" % (server, w))

    def test_what_the_household_uses_is_still_there(self):
        """the owner's examples: a light off, a scene, a calendar question, a note, a Signal message"""
        _, sent = first_turn(self.conf, self.soul)
        for tool in ("mcp__ha__intent__HassTurnOff", "mcp__ha__intent__HassTurnOn", "mcp__ha__homeassistant__GetLiveContext",
                     "mcp__haushalt__termine", "mcp__haushalt__notiz_anlegen", "mcp__haushalt__erinnerung_anlegen",
                     "mcp__automat__automation_schreiben", "mcp__laib__laib_person_signal", "mcp__laib__laib_wish", "mcp__frage__frage"):
            self.assertIn(tool, sent)
        for gone in ("mcp__laib__laib_propose", "mcp__laib__laib_scan", "mcp__ha__todo__get_items", "mcp__haushalt__telefon_vereinheitlichen"):
            self.assertNotIn(gone, sent)


if __name__ == "__main__":
    unittest.main()
