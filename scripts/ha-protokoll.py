#!/usr/bin/env python3
"""Do the filters of packages/laib_protokoll.yaml (templates/home-assistant/pre-start) still hold in this Home
Assistant? A filter works on the exact logger, so a line that moves to another module comes back without a word.
Run in Home Assistant's own image (.github/workflows/vuln.yml, nightly, the newest released one):

1. each of the five lines is found in the source, with the logger that writes it, and a filter there drops it;
   one that is gone or worded anew is red too: somebody has to look what became of it;
2. Home Assistant runs with the package, a message to a person fails and the model gives no answer: the marker word
   they carry is not in its log, and is without the package.

`ha-protokoll.py --source <dir>` reads another tree than the installed one (1 only)."""
import ast, http.server, json, os, pathlib, re, subprocess, sys, tempfile, threading

M = "Geheimwort"
LINES = ("Status code %d. Payload: ", "Error getting audio for ", "Last content in chat log is not", "Delayed command failed", "Timer not found")
# writes one of the lines too, and is not in this house (conversation agents: Home Assistant's own and Frage)
ELSEWHERE = {"homeassistant.components.google_generative_ai_conversation": "Google's cloud model"}
TEXT = re.search(r'write\("packages/laib_protokoll\.yaml", """(.*?)"""\)',
                 (pathlib.Path(__file__).parent.parent / "templates/home-assistant/pre-start").read_text(), re.S).group(1)
DROPS = {n: [re.compile(p) for p in json.loads(ps)] for n, ps in re.findall(r"(?m)^    (\S+): (\[.*\])$", TEXT)}


def literal(node):
    """the text of a call's first argument, "" for anything computed"""
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


def loggers(f, module, package, beside=True):
    """name → logger, for `X = logging.getLogger(…)` in a module or in the one beside it that it imports X from"""
    tree = ast.parse(f.read_text(errors="replace"))
    known = {"__name__": module, "__package__": package}
    out = {}
    for n in ast.walk(tree):
        if beside and isinstance(n, ast.ImportFrom) and n.level == 1 and n.module and (f.parent / f"{n.module}.py").exists():
            there = loggers(f.parent / f"{n.module}.py", f"{package}.{n.module}", package, beside=False)
            out.update({a.asname or a.name: there[a.name] for a in n.names if a.name in there})
        if isinstance(n, (ast.Assign, ast.AnnAssign)) and isinstance(n.value, ast.Call) and getattr(n.value.func, "attr", "") == "getLogger" and n.value.args:
            a = n.value.args[0]
            for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                if isinstance(t, ast.Name):
                    out[t.id] = known.get(a.id) if isinstance(a, ast.Name) else literal(a)
    return out


def source(root):
    bad, seen = [], set()
    for f in sorted(root.rglob("*.py")):
        text = f.read_text(errors="replace")
        if not any(re.sub(r"%\w", "", w) in re.sub(r"%\w", "", text) for w in LINES):
            continue
        parts = ("homeassistant",) + f.relative_to(root).with_suffix("").parts
        package = ".".join(parts[:-1])
        module = package if parts[-1] == "__init__" else ".".join(parts)
        known = loggers(f, module, package)
        for c in ast.walk(ast.parse(text)):
            if not (isinstance(c, ast.Call) and getattr(c.func, "attr", "") in ("warning", "error", "exception", "critical", "info") and c.args):
                continue
            line = literal(c.args[0])
            hit = next((w for w in LINES if w in line), None)
            if not hit:
                continue
            seen.add(hit)
            name = known.get(getattr(c.func.value, "id", ""))
            said = re.sub(r"%[a-z]", M, line)
            if any(p.search(said) for p in DROPS.get(name, [])):
                print(f"dropped: {name}: {line[:60]!r}")
            elif name in ELSEWHERE:
                print(f"not in this house, {ELSEWHERE[name]}: {name}")
            else:
                bad.append(f"{f.relative_to(root)}:{c.lineno} writes {line[:60]!r} to the logger {name or 'unknown'}, and no filter there drops it")
    return bad + [f"no line {w!r} any more: look how Home Assistant says it now" for w in LINES if w not in seen]


class No(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(500)
        self.end_headers()

    def log_message(self, *a):
        pass


COMPONENT = f'''import types
async def async_setup(hass, config):
    from homeassistant.components.conversation import util
    try:
        util.async_get_result_from_chat_log(types.SimpleNamespace(language="de"), types.SimpleNamespace(
            content=[types.SimpleNamespace(text="{M}")], llm_input_provided_index=0, conversation_id="x", continue_conversation=False))
    except Exception:
        pass
    return True
'''


def run(package, port):
    """Home Assistant's log with the two failures, with or without the package"""
    with tempfile.TemporaryDirectory() as d:
        c = pathlib.Path(d)
        (c / "packages").mkdir()
        (c / "custom_components/marker").mkdir(parents=True)
        (c / "configuration.yaml").write_text(f"""homeassistant:
  packages: !include_dir_named packages
marker:
rest_command:
  mitteilung: {{url: "http://127.0.0.1:{port}/", method: post, payload: '{{{{ text }}}}'}}
automation:
  - triggers: [{{trigger: homeassistant, event: start}}]
    actions: [{{action: rest_command.mitteilung, data: {{text: {M}}}}}]
""")
        if package:
            (c / "packages/laib_protokoll.yaml").write_text(TEXT)
        (c / "custom_components/marker/manifest.json").write_text(json.dumps({"domain": "marker", "name": "marker", "version": "1.0.0", "dependencies": ["conversation"], "codeowners": [], "documentation": "x"}))
        (c / "custom_components/marker/__init__.py").write_text(COMPONENT)
        try:
            p = subprocess.run([sys.executable, "-m", "homeassistant", "-c", d], capture_output=True, text=True, timeout=int(os.environ.get("HA_SECONDS", "90")))
            return p.stdout + p.stderr
        except subprocess.TimeoutExpired as e:
            return "".join((b or b"").decode(errors="replace") for b in (e.stdout, e.stderr))


def main():
    if sys.argv[1:2] == ["--source"]:
        bad = source(pathlib.Path(sys.argv[2]))
    else:
        import homeassistant, homeassistant.const
        print("Home Assistant", homeassistant.const.__version__)
        bad = source(pathlib.Path(homeassistant.__path__[0]))
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), No)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        for package in (False, True):
            log = run(package, srv.server_port)
            n = sum(M in line for line in log.splitlines())
            print(f"{'with' if package else 'without'} the package: {n} lines with the marker word")
            if package and n or not package and n != 2:
                bad.append(f"{n} lines with the marker word {'with' if package else 'without'} the package, want {0 if package else 2}:\n" + log[-3000:])
    for b in bad:
        print("::error title=Home Assistant's log::" + b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
