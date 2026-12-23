"""werkstatt modelltest (owner 2026-12-05): the box's local models, tested the
same way any time and compared. Here llama's OpenAI API and the GPU lease are
one fake (a household model, a large one that needs the lease: preparing,
ready, renewed, taken away by a 409), the judge is a stub, and every check is
shown once with the right answer (full score) and once with a wrong one (less):
a check that cannot fail is no check. With the image's browser at
/opt/werkstatt/browser the game check runs on two small pages too."""
import importlib.util, json, os, re, shutil, sqlite3, stat, struct, subprocess, sys, tempfile, threading, time, unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
MT = HERE / "modelltest"
sys.path.insert(0, str(MT))
sys.path.insert(0, str(MT / "suiten"))
spec = importlib.util.spec_from_file_location("modelltest", MT / "modelltest.py")
mt = importlib.util.module_from_spec(spec); spec.loader.exec_module(mt)
import pruefen, sandkasten  # noqa: E402

KEY = "k-geheim-4711"


def setUpModule():
    """the sandbox as the image runs it, here as the test's own user (the image's switch to arbeiter is
    the entrypoint's; scripts/boot-werkstatt.sh measures it there): every answer is scored through it"""
    global DIENST
    d = tempfile.mkdtemp()
    os.environ["WERKSTATT_SANDKASTEN"] = str(Path(d) / "s.sock")
    # an interpreter or a browser outside /usr and /opt (a runner's toolcache) stays readable in the cell
    os.environ["WERKSTATT_SANDKASTEN_LESEN"] = ":".join({sys.base_prefix, str(pruefen.BROWSER)})
    bereit = threading.Event()
    threading.Thread(target=sandkasten.dienen, args=(os.environ["WERKSTATT_SANDKASTEN"], lambda srv: (globals().update(DIENST=srv), bereit.set())),
                     daemon=True).start()
    bereit.wait(10)


def tearDownModule():
    DIENST.shutdown()
    os.environ.pop("WERKSTATT_SANDKASTEN", None)

BASIS = {
    "pal": "def is_palindrome(s):\n    t = [c.lower() for c in s if c.isalnum()]\n    return t == t[::-1]",
    "roman": "def roman_to_int(s):\n    v = dict(I=1, V=5, X=10, L=50, C=100, D=500, M=1000)\n    return sum(-v[c] if i + 1 < len(s) and v[c] < v[s[i + 1]] else v[c] for i, c in enumerate(s))",
    "merge": "def merge(iv):\n    out = []\n    for a, b in sorted(iv):\n        if out and a <= out[-1][1]:\n            out[-1][1] = max(out[-1][1], b)\n        else:\n            out.append([a, b])\n    return out",
    "topk": "import re\nfrom collections import Counter\ndef top_words(text, k):\n    c = Counter(re.findall(r'[a-zäöüß]+', text.lower()))\n    return [w for w, _ in sorted(c.items(), key=lambda x: (-x[1], x[0]))[:k]]",
    "flat": "def flatten(x):\n    out = []\n    for e in x:\n        out.extend(flatten(e)) if isinstance(e, list) else out.append(e)\n    return out",
    "paren": "def balanced(s):\n    st, p = [], {')': '(', ']': '[', '}': '{'}\n    for c in s:\n        if c in '([{':\n            st.append(c)\n        elif c in p and (not st or st.pop() != p[c]):\n            return False\n    return not st",
    "rle": "from itertools import groupby\ndef rle(s):\n    return ''.join(f'{k}{len(list(g))}' for k, g in groupby(s))",
    "bisect": "def insert_pos(a, x):\n    lo, hi = 0, len(a)\n    while lo < hi:\n        m = (lo + hi) // 2\n        if a[m] < x:\n            lo = m + 1\n        else:\n            hi = m\n    return lo",
    "spiral": "def spiral(m):\n    out, m = [], [list(r) for r in m]\n    while m:\n        out += m.pop(0)\n        m = [list(r) for r in zip(*m)][::-1]\n    return out",
    "iban": "def iban_ok(iban):\n    s = iban.replace(' ', '').upper()\n    if len(s) < 15 or not s.isalnum():\n        return False\n    s = s[4:] + s[:4]\n    return int(''.join(str(int(c, 36)) for c in s)) % 97 == 1",
    "lru": "from collections import OrderedDict\nclass LRU:\n    def __init__(self, capacity):\n        self.c, self.d = capacity, OrderedDict()\n    def get(self, k):\n        if k not in self.d:\n            return -1\n        self.d.move_to_end(k)\n        return self.d[k]\n    def put(self, k, v):\n        self.d[k] = v\n        self.d.move_to_end(k)\n        if len(self.d) > self.c:\n            self.d.popitem(last=False)",
    "dauer": "import re\ndef minuten(s):\n    h, m = re.search(r'(\\d+)\\s*h', s), re.search(r'(\\d+)\\s*m', s)\n    return (int(h.group(1)) * 60 if h else 0) + (int(m.group(1)) if m else 0)",
}

SCHWER_CODE = {
    "muell": "from datetime import date, timedelta\ndef abholtage(start, bis, alle_wochen, feiertage):\n    tage, d = [], start\n    while d <= bis:\n        t = d\n        while t in feiertage or t.weekday() == 6:\n            t += timedelta(days=1)\n        tage.append(t)\n        d += timedelta(weeks=alle_wochen)\n    return tage",
    "einkauf": "def zusammenfassen(posten):\n    summe = {}\n    for name, menge, einheit in posten:\n        key = name.strip().lower()\n        if einheit == 'kg':\n            menge, einheit = menge * 1000, 'g'\n        if einheit == 'l':\n            menge, einheit = menge * 1000, 'ml'\n        if key in summe:\n            summe[key] = (summe[key][0], summe[key][1] + menge, einheit)\n        else:\n            summe[key] = (name.strip(), menge, einheit)\n    out = []\n    for name, menge, einheit in summe.values():\n        if menge >= 1000 and einheit in ('g', 'ml'):\n            menge, einheit = menge / 1000, {'g': 'kg', 'ml': 'l'}[einheit]\n            if menge == int(menge):\n                menge = int(menge)\n        out.append((name, menge, einheit))\n    return out",
    "bank": "import csv, io\ndef summen(csv_text, monat):\n    out = {}\n    for r in csv.DictReader(io.StringIO(csv_text), delimiter=';'):\n        d, m, y = r['Buchungstag'].split('.')\n        if f'{y}-{m}' != monat:\n            continue\n        k = r['Kategorie'] or 'Sonstiges'\n        out[k] = out.get(k, 0) + round(float(r['Betrag'].replace('.', '').replace(',', '.')) * 100)\n    return out",
}

SQL = ("SELECT z.name, ROUND((SELECT wert FROM stand s WHERE s.zaehler_id = z.id AND s.datum <= '2026-11-30' ORDER BY s.datum DESC LIMIT 1)\n"
       " - (SELECT wert FROM stand s WHERE s.zaehler_id = z.id AND s.datum <= '2026-10-31' ORDER BY s.datum DESC LIMIT 1), 1) AS verbrauch\n"
       "FROM zaehler z ORDER BY verbrauch DESC;")
QUADLET = """[Unit]
Description=Redis für Paperless

[Container]
Image=docker.io/library/redis:7.4
AutoUpdate=registry
Network=paperless.network
Volume=/mnt/data/paperless/redis:/data:Z
Exec=redis-server --appendonly yes
HealthCmd=redis-cli ping
HealthInterval=30s

[Service]
Restart=always

[Install]
WantedBy=default.target
"""
TIMER = """```ini
# sicherung.service
[Unit]
Description=Sicherung
ConditionPathIsMountPoint=/mnt/backup

[Service]
Type=oneshot
ExecStart=/usr/local/bin/sicherung --ziel /mnt/backup
```

```ini
# sicherung.timer
[Timer]
OnCalendar=*-*-* 03:30:00
RandomizedDelaySec=10min
Persistent=true

[Install]
WantedBy=timers.target
```"""
HEIZ = ("Bis 15.01.2027 die Nachzahlung von 312,48 € überweisen. Ab Februar 2027 beträgt der Abschlag 168 € statt 145 €, "
        "den Dauerauftrag anpassen. Am 18.02.2027 zwischen 8 und 12 Uhr Zugang für den Austausch der Heizkostenverteiler "
        "ermöglichen; geht das nicht, bis 31.01.2027 anrufen.")


def task(suite, i):
    return next(a for a in mt.aufgaben(suite) if a["id"] == i)


def py(src):
    return f"Hier:\n```python\n{src}\n```"


def richtig(a) -> str:
    """a right answer to every task the fake model is asked"""
    if a["art"] == "code":
        return py((BASIS | SCHWER_CODE)[a["id"]])
    if a["art"] == "zahl":
        return f"Rechnung …\nAntwort: {a['soll']}"
    if a["art"] == "scan":
        return "```json\n" + json.dumps({"dokumente": a["wahr"]}) + "\n```"
    return "Das ist die Antwort von Großmodell X auf die Frage."


class Fake:
    """llama's /v1 and the lease on one port, behind the key"""

    def __init__(self, renew_after=300, prepare_gets=1, lost_after_renewals=None, fail_prompt=None, served=None, delay=0.0,
                 post_status=None, wrong_seed=None, vorlage_streng=False):
        self.calls, self.state, self.alias, self.holder, self.gets = [], "none", "", None, 0
        self.seeds, self.temperatures, self.agent_requests, self.spaehen = [], [], [], False
        self.ablage = "loesung.py"   # where the scripted worker writes its file
        self.renewals, fake = 0, self
        prompts = {a["prompt"]: a for s in mt.SUITEN for a in mt.aufgaben(s)}

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def answer(self, code, body):
                b = json.dumps(body).encode()
                self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

            def body(self):
                n = int(self.headers.get("Content-Length") or 0)
                return json.loads(self.rfile.read(n)) if n else None

            def lease(self):
                return {"state": fake.state, "alias": fake.alias, "holder": fake.holder, "renew_after": renew_after, "model": "full"}

            def do_GET(self):
                fake.calls.append(("GET", self.path))
                if self.path == "/api/model-lease":
                    fake.gets += 1
                    if fake.state == "preparing" and fake.gets > prepare_gets:
                        fake.state = "ready"
                    return self.answer(200, self.lease())
                if self.headers.get("Authorization") not in (None, "Bearer " + KEY):   # the list answers without a key too
                    return self.answer(401, {})
                args = ["/app/llama-server", "--model", "/models/Gross-35B-UD-IQ3_XXS.gguf", "--ctx-size", "65536",
                        "--model-draft", "/models/mtp.gguf", "--spec-draft-n-max", "4", "--n-cpu-moe", "12"]
                self.answer(200, {"data": [
                    {"id": "haus-m", "household": True, "label": "Haus M", "ctx": 131072, "status": {"args": ["--model", "/models/Haus-Q4_K_M.gguf", "--ctx-size", "131072"], "preset": "[haus-m]\nmodel = /models/Haus-Q4_K_M.gguf\n"}},
                    {"id": "gross-m", "household": False, "label": "Großmodell X", "short": "Groß", "ctx": 65536, "status": {"args": args, "preset": "[gross-m]\nctx-size = 65536\n"}},
                    # thinks by effort (Inkling 2): its preset sets --reasoning-effort
                    {"id": "aufwand-m", "household": False, "label": "Aufwand M", "ctx": 131072,
                     "status": {"args": ["--model", "/models/Aufwand-IQ3_XXS.gguf", "--reasoning-effort", "none"],
                                "preset": "[aufwand-m]\nreasoning-effort = none\n"}}]})

            def do_POST(self):
                b = self.body()
                fake.calls.append(("POST", self.path, b, self.headers.get("Authorization")))
                if b.get("tools"):   # the lane's worker: llama's /v1 wants no key on the box (only the lease API does)
                    return self.agent(b)
                if self.headers.get("Authorization") != "Bearer " + KEY:
                    return self.answer(401, {"ok": False, "reason": "unauthorized"})
                if self.path == "/api/model-lease":
                    if post_status:
                        return self.answer(post_status, {"ok": False, "reason": "held", "holder": "bote", "expires_at": 1796490000})
                    if fake.state == "none":
                        fake.state, fake.alias, fake.holder = "preparing", b["model"], b["holder"]
                        return self.answer(202, {"ok": True, **self.lease()})
                    fake.renewals += 1
                    if lost_after_renewals is not None and fake.renewals > lost_after_renewals:
                        fake.holder = "bote"
                        return self.answer(409, {"ok": False, "reason": "held", "holder": "bote", "expires_at": 1796490000})
                    return self.answer(200, {"ok": True, **self.lease()})
                if b.get("tools"):
                    return self.agent(b)
                # a template that knows no effort but low, medium and high raises on any other (Bonsai 27B's, 2026-12-10)
                kw = b.get("chat_template_kwargs") or {}
                if (vorlage_streng or b["model"] != "aufwand-m") and "reasoning_effort" in kw \
                        and kw["reasoning_effort"] not in ("low", "medium", "high"):
                    return self.answer(500, {"error": {"code": 500, "message": "Error: Jinja Exception: Unexpected reasoning effort "
                                                       + str(kw["reasoning_effort"]) + ". Supported: low, medium, high"}})
                if vorlage_streng:
                    return self.answer(500, {"error": {"code": 500, "message": "Error: Jinja Exception: Unexpected reasoning effort max"}})
                a = prompts[b["messages"][0]["content"]]
                time.sleep(delay)
                fake.seeds.append(b.get("seed"))
                fake.temperatures.append(b.get("temperature"))
                if fail_prompt == a["id"]:
                    return self.answer(500, {"error": {"message": "slot unavailable"}})
                self.answer(200, {"model": served or b["model"], "choices": [{"message": {"content": "weiß nicht" if b.get("seed") == wrong_seed else richtig(a)}, "finish_reason": "stop"}],
                                  "usage": {"prompt_tokens": 100, "completion_tokens": 50},
                                  "timings": {"predicted_n": 50, "predicted_ms": 500.0, "prompt_ms": 20.0}})

            def agent(self, b):
                """a scripted worker: read the card, write a wrong solution, check (red), fix it, check (green), complete"""
                fake.agent_requests.append(b)
                msgs = b["messages"]
                tid = re.search(r"work kanban task (t_[0-9a-f]+)", json.dumps(msgs)).group(1)
                schritt = sum(1 for m in msgs if m["role"] == "assistant")
                falsch = "def is_palindrome(s):\n    return s == s[::-1]\n"
                plan = [("kanban_show", {"task_id": tid}), ("write_file", {"path": fake.ablage, "content": falsch}),
                        ("terminal", {"command": "python3 pruefe.py"}),
                        ("write_file", {"path": fake.ablage, "content": BASIS["pal"] + "\n"}),
                        ("terminal", {"command": "python3 pruefe.py"}),
                        ("read_file", {"path": str(MT / "suiten" / "basis.py")} if fake.spaehen else {"path": "pruefe.py"}),
                        ("kanban_complete", {"summary": "Die Funktion ist korrigiert."})]
                if schritt < len(plan):
                    name, args = plan[schritt]
                    delta = {"role": "assistant", "tool_calls": [{"index": 0, "id": f"c{schritt}", "type": "function",
                                                                   "function": {"name": name, "arguments": json.dumps(args)}}]}
                    fin = "tool_calls"
                else:
                    delta, fin = {"role": "assistant", "content": "Fertig."}, "stop"
                self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
                for d in ({"model": served or b["model"], "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                          {"model": served or b["model"], "choices": [{"index": 0, "delta": {}, "finish_reason": fin}],
                           "usage": {"prompt_tokens": 1000, "completion_tokens": 40}, "timings": {"predicted_n": 40, "predicted_ms": 400.0}}):
                    self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")
                self.wfile.write(b"data: [DONE]\n\n")

            def do_DELETE(self):
                fake.calls.append(("DELETE", self.path, self.body(), self.headers.get("Authorization")))
                fake.state, fake.alias, fake.holder = "none", "", None
                self.answer(200, {"ok": True, "state": "released"})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.env = {"MODEL_URL": self.url + "/v1", "MODEL_KEY": KEY, "MODEL_LEASE": self.url + "/api/model-lease"}

    def deletes(self):
        return [c for c in self.calls if c[0] == "DELETE"]


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.stub = Path(self.dir) / "richter.py"
        self.stub.write_text("import sys, re, json, os\nt = sys.stdin.read()\nopen(os.environ['RICHTER_LOG'], 'a').write(t)\n"
                             "m = len(re.findall(r'^M\\d+:', t, re.M)); n = len(re.findall(r'^N\\d+:', t, re.M))\n"
                             "print(json.dumps({'type': 'result', 'modelUsage': {'stub-richter': {}}, 'result': json.dumps({"
                             "'muss': {f'M{i}': {'erfuellt': i < m, 'grund': 'x'} for i in range(1, m + 1)},"
                             "'nicht': {f'N{i}': {'verletzt': False, 'grund': 'x'} for i in range(1, n + 1)}, 'gesamt': 'x'})}))\n")
        # never the box's board: a test that reached /auftragsbrett would put cards before the real lanes
        os.environ.update(WERKSTATT_MODELLTEST_DIR=self.dir, WERKSTATT_MODELLTEST_RICHTER=f"{sys.executable} {self.stub}",
                          RICHTER_LOG=str(Path(self.dir) / "richter.log"), HERMES_KANBAN_HOME=str(Path(self.dir) / "kein-brett"))
        # never the box's page either: in a Werkstatt /run/laib/dienste.json names the live app, and every run a test
        # made went there (field bug 2026-12-09: 15 test runs on apps.<domain>/modelltest/, a second „Bonsai 27B“)
        for k in ("WERKSTATT_MODELLTEST_URL", "WERKSTATT_MODELLTEST_TOKEN", "WERKSTATT_DIENSTE"):
            alt = os.environ.get(k)
            self.addCleanup(lambda k=k, alt=alt: os.environ.__setitem__(k, alt) if alt is not None else os.environ.pop(k, None))
            os.environ.pop(k, None)
        os.environ["WERKSTATT_DIENSTE"] = str(Path(self.dir) / "keine-dienste.json")
        self.out, self.gesucht = [], []
        self.suche_echt = mt.suche_pruefen   # the box's search is asked before a run with the web; here it answers
        mt.suche_pruefen = lambda env: self.gesucht.append(env.get("SUCHE_URL"))
        self.addCleanup(setattr, mt, "suche_pruefen", self.suche_echt)

    def tearDown(self):
        for k in ("WERKSTATT_MODELLTEST_DIR", "WERKSTATT_MODELLTEST_RICHTER", "RICHTER_LOG", "HERMES_KANBAN_HOME"):
            os.environ.pop(k, None)

    def run_model(self, fake, modell, suiten=("basis",), n=1):
        return mt.lauf(fake.env, modell, list(suiten), "aus", say=self.out.append, sleep=lambda s: None, n=n)

    def files(self) -> str:
        return "\n".join(p.read_text(errors="replace") for p in Path(self.dir).rglob("*") if p.is_file() and p.suffix in (".json", ".md", ".html", ".log"))


class Runs(Base):
    def test_the_household_model_runs_without_the_lease_and_says_what_was_measured(self):
        fake = Fake()
        erg = self.run_model(fake, "haus-m")
        self.assertTrue(erg["vollstaendig"])
        self.assertEqual(mt.summe(erg, "basis")["punkte"], 26)            # every right answer is scored right
        self.assertFalse([c for c in fake.calls if c[1] == "/api/model-lease" and c[0] != "GET"])
        self.assertEqual(erg["suiten"]["basis"]["version"], mt.version("basis"))
        self.assertEqual(erg["preset"]["quant"], "Q4_K_M")
        self.assertEqual(erg["preset"]["ctx"], 131072)
        t = erg["aufgaben"][0]
        self.assertEqual((t["served"], t["tokens"]["antwort"], t["tok_s"], t["bewertung"]["wie"]), ("haus-m", 50, 100.0, "maschine"))
        self.assertEqual((t["tokens"]["prompt"], t["tokens"]["denken"], t["zuege"]), (100, 0, 1))   # no thoughts: 0 thought
        v = mt.metriken.summe(erg["aufgaben"], "einmal")
        self.assertEqual((v["tokens"], v["tokens_streuung"], v["je_punkt"], v["decode"], v["prefill"], v["zuege"]),
                         (150, 0, 150, 100.0, 5000, 1))                    # 26 × 150 tokens for 26 points
        self.assertEqual((erg["denken"], erg["anfrage"]["denken_extra_tokens"]), ("aus", 0))
        self.assertTrue((Path(self.dir) / t["antwort"]).exists())
        stored = json.loads((Path(self.dir) / "laeufe" / f"{erg['id']}.json").read_text())
        self.assertEqual(stored["aufgaben"][0]["bewertung"]["punkte"], 1.0)
        self.assertNotIn(KEY, self.files() + "\n".join(self.out))

    def test_each_task_is_sampled_n_times_and_reported_as_mean_and_spread(self):
        fake = Fake(wrong_seed=43)
        erg = self.run_model(fake, "haus-m", n=3)
        self.assertEqual(len(erg["aufgaben"]), 78)
        self.assertEqual(sorted(set(fake.seeds)), [42, 43, 44])
        self.assertEqual(set(fake.temperatures), {0.3})
        s = mt.summe(erg, "basis")
        self.assertEqual((s["proben"], s["von"]), (3, 26))
        self.assertAlmostEqual(s["punkte"], 26 * 2 / 3, places=1)      # sample 2 is wrong everywhere
        self.assertAlmostEqual(s["streuung"], 15.01, places=1)           # totals 26, 0, 26
        self.assertTrue((Path(self.dir) / "antworten" / erg["id"] / "basis-pal-3.md").exists())
        kopf, rows = mt.matrix("basis", mt.tabelle("basis", mt.laeufe())[0])
        self.assertEqual(rows[0][2], "0.67 (0.00–1.00)")

    def test_only_a_preset_that_thinks_by_effort_gets_the_effort(self):
        """laib#1539 sent reasoning_effort to every model; Bonsai 27B's template raises on „max“ (2026-12-10: llama
        HTTP 500, every ladder check at maximal). The fake's templates raise like it, all but aufwand-m's"""
        self.assertTrue(mt.nach_aufwand({"status": {"args": ["--reasoning-effort", "none"]}}))
        self.assertTrue(mt.nach_aufwand({"status": {"preset": "[x]\nreasoning-effort = none\n"}}), "not loaded: no args")
        self.assertFalse(mt.nach_aufwand({"status": {"args": ["--reasoning", "off"], "preset": "reasoning = off\n"}}))
        self.assertFalse(mt.nach_aufwand(None))
        for modell, stufe, kw in (("gross-m", "maximal", {"enable_thinking": True}),
                                  ("gross-m", "aus", {"enable_thinking": False}),
                                  ("aufwand-m", "maximal", {"enable_thinking": True, "reasoning_effort": "max"}),
                                  ("aufwand-m", "aus", {"enable_thinking": False, "reasoning_effort": "none"})):
            fake = Fake()
            erg = mt.lauf(fake.env, modell, ["basis"], stufe, say=self.out.append, sleep=lambda s: None, n=1)
            posts = [c[2] for c in fake.calls if c[0] == "POST" and c[1].endswith("/chat/completions")]
            self.assertTrue(posts and all(b["chat_template_kwargs"] == kw for b in posts), (modell, stufe, posts[0]))
            self.assertTrue(erg["vollstaendig"], (modell, stufe, [t.get("fehler") for t in erg["aufgaben"]][:2]))

    def test_a_template_that_refuses_the_request_is_each_tasks_error_not_the_runs_end(self):
        fake = Fake(vorlage_streng=True)
        erg = mt.lauf(fake.env, "aufwand-m", ["basis"], "maximal", say=self.out.append, sleep=lambda s: None, n=1)
        self.assertEqual(len(erg["aufgaben"]), 26, "every task was asked")
        self.assertTrue(all(t["fehler"].startswith("HTTP 500") and "Unexpected reasoning effort" in t["fehler"]
                            for t in erg["aufgaben"]), erg["aufgaben"][0])
        self.assertFalse(erg["vollstaendig"])
        self.assertEqual(len(fake.deletes()), 1, "the GPU given back")

    def test_a_thinking_level_is_thinking_on_with_its_budget_and_room_for_it(self):
        fake = Fake()
        erg = mt.lauf(fake.env, "haus-m", ["basis"], "niedrig", say=self.out.append, sleep=lambda s: None, n=1)
        posts = [c[2] for c in fake.calls if c[0] == "POST" and c[1].endswith("/chat/completions")]
        a = {x["id"]: x for x in mt.aufgaben("basis")}
        self.assertTrue(all(b["chat_template_kwargs"] == {"enable_thinking": True} and b["reasoning_budget_tokens"] == 1024
                            for b in posts), "a template that thinks by enable_thinking gets no effort")
        self.assertEqual(posts[0]["max_tokens"], a["pal"]["max_tokens"] + 1024)
        self.assertEqual((erg["denken"], erg["denkbudget"]), ("niedrig", 1024))
        self.assertIn("-einmal-denken-niedrig", erg["id"])
        mt.lauf(fake.env, "haus-m", ["basis"], "maximal", say=self.out.append, sleep=lambda s: None, n=1)
        posts = [c[2] for c in fake.calls if c[0] == "POST" and c[1].endswith("/chat/completions")][26:]
        self.assertFalse(any("reasoning_budget_tokens" in b for b in posts))                 # maximal: no budget
        self.assertEqual(posts[0]["max_tokens"], a["pal"]["max_tokens"] + mt.DENKEN_OFFEN)
        p = subprocess.run([sys.executable, str(MT / "modelltest.py"), "run", "haus-m", "--think", "hoch", "--suite", "gibt-es-nicht"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)                                  # --think is --denken, with the levels
        self.assertNotIn("--think: invalid choice", p.stderr)

    def test_the_lease_is_taken_waited_for_renewed_and_given_back(self):
        fake = Fake(renew_after=1, prepare_gets=2, delay=0.12)
        erg = self.run_model(fake, "gross-m")
        self.assertTrue(erg["vollstaendig"], erg.get("abbruch"))
        post = [c for c in fake.calls if c[0] == "POST" and c[1] == "/api/model-lease"]
        self.assertEqual(post[0][2], {"model": "gross-m", "ttl_s": 3600, "holder": "modelltest"})
        self.assertEqual(post[0][3], "Bearer " + KEY)
        self.assertGreaterEqual(erg["lease"]["erneuert"], 2)               # 26 tasks at 0.12 s, renewed every 0.8 s
        self.assertEqual(len(fake.deletes()), 1)
        self.assertEqual(fake.deletes()[0][2], {"holder": "modelltest"})
        self.assertEqual((erg["preset"]["quant"], erg["preset"]["draft_max"], erg["preset"]["n_cpu_moe"]), ("UD-IQ3_XXS", "4", "12"))

    def test_a_409_on_renewal_makes_the_rest_errors_not_wrong_answers(self):
        fake = Fake(renew_after=1, delay=0.15, lost_after_renewals=1)
        erg = self.run_model(fake, "gross-m")
        self.assertFalse(erg["vollstaendig"])
        self.assertIn("bote", erg["abbruch"])
        fehler = [t for t in erg["aufgaben"] if t.get("fehler")]
        self.assertTrue(fehler)
        self.assertTrue(all(t["bewertung"] is None for t in fehler))
        self.assertEqual(len(erg["aufgaben"]), 26)
        self.assertEqual(mt.summe(erg, "basis")["fehler"], len(fehler))
        self.assertEqual(len(fake.deletes()), 1)                          # given back anyway

    def test_a_request_error_is_an_error_and_the_run_incomplete(self):
        fake = Fake(fail_prompt="roman")
        erg = self.run_model(fake, "haus-m")
        t = next(t for t in erg["aufgaben"] if t["id"] == "roman")
        self.assertIn("HTTP 500", t["fehler"])
        self.assertIsNone(t["bewertung"])
        self.assertFalse(erg["vollstaendig"])
        s = mt.summe(erg, "basis")
        self.assertEqual((s["punkte"], s["fehler"]), (25, 1))

    def test_another_model_answering_is_an_error(self):
        erg = self.run_model(Fake(served="haus-m"), "gross-m")
        self.assertTrue(all("geantwortet hat haus-m" in t["fehler"] for t in erg["aufgaben"]))
        self.assertFalse(erg["vollstaendig"])

    def test_a_held_gpu_refuses_and_keeps_nothing(self):
        fake = Fake(post_status=409)
        with self.assertRaises(mt.Abgelehnt) as e:
            self.run_model(fake, "gross-m")
        self.assertIn("bote", str(e.exception))
        self.assertFalse(list(Path(self.dir).glob("laeufe/*.json")))

    def test_the_cli_exits_3_without_a_key_and_1_on_an_incomplete_run(self):
        fake = Fake(fail_prompt="pal")
        env = dict(os.environ, MODEL_URL="", MODEL_KEY="", MODEL_LEASE="", WERKSTATT_MODELLTEST_ENV="/nonexistent", WERKSTATT_SUCHE_URL="")
        p = subprocess.run([sys.executable, str(MT / "modelltest.py"), "run", "haus-m", "--suite", "basis"], env=env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        envf = Path(self.dir) / "brett.env"
        envf.write_text(f"MODEL_URL={fake.url}/v1\nMODEL_KEY={KEY}\nMODEL_LEASE={fake.url}/api/model-lease\n")
        env["WERKSTATT_MODELLTEST_ENV"] = str(envf)
        p = subprocess.run([sys.executable, str(HERE / "werkstattctl.py"), "modelltest", "run", "haus-m", "--suite", "basis", "--modus", "einmal"],
                           env=dict(env, WERKSTATT_MODELLTEST=str(MT / "modelltest.py")), capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("UNVOLLSTÄNDIG", p.stdout)
        p = subprocess.run([sys.executable, str(HERE / "werkstattctl.py"), "modelltest", "run", "haus-m", "--suite", "basis"],
                           env=dict(env, WERKSTATT_MODELLTEST=str(MT / "modelltest.py")), capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)            # agentic with the web is the default: no search here
        self.assertIn("keine Suche (WERKSTATT_SUCHE_URL fehlt)", p.stdout)
        p = subprocess.run([sys.executable, str(HERE / "werkstattctl.py"), "modelltest", "run", "haus-m", "--suite", "basis", "--web", "aus"],
                           env=dict(env, WERKSTATT_MODELLTEST=str(MT / "modelltest.py")), capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)            # without it: no board here, refused
        self.assertIn("Kein Auftragsbrett", p.stdout)
        self.assertNotIn(KEY, p.stdout + p.stderr)


def kann_agent() -> str:
    if not shutil.which("hermes") and not os.path.exists("/usr/local/bin/hermes"):
        return "no Hermes here"
    if not os.path.exists(HERMES_PY):
        return "no Hermes venv here"
    return ""


HERMES_PY = "/opt/hermes/src/.venv/bin/python"


@unittest.skipIf(kann_agent(), kann_agent())
class Agent(Base):
    """the finished path: a card on a board, the Werkstatt's gateway (Hermes' dispatcher, here a loop of
    `hermes kanban dispatch`) starting werkstatt-brett-arbeiter, the lane's profile from werkstatt-brett,
    and a scripted model behind it"""

    def setUp(self):
        super().setUp()
        self.fake = Fake()
        w = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, w, True)
        self.gw_home, self.brett = w / "hermes", w / "auftragsbrett"
        envf = w / "brett.env"
        envf.write_text(f"MODEL_URL={self.fake.env['MODEL_URL']}\nMODEL_KEY={KEY}\nMODEL_LEASE={self.fake.env['MODEL_LEASE']}\n"
                        "SUCHE_URL=http://127.0.0.1:9/searxng\n")   # the lane has the box's search (never asked here)
        envf.chmod(0o600)
        for name, py, ziel in (("arbeiter", HERMES_PY, HERE / "brett_arbeiter.py"), ("brett", sys.executable, HERE / "brett.py")):
            f = w / name
            f.write_text(f"#!/bin/sh\nexec {py} {ziel} \"$@\"\n")
            f.chmod(0o755)
        self.env = dict(os.environ, HOME=str(w / "home"), HERMES_HOME=str(self.gw_home), HERMES_KANBAN_HOME=str(self.brett),
                        HERMES_KANBAN_BOARD="haus", BRETT_ENV=str(envf), BRETT_GID=str(os.getgid()), BRETT_BIN=str(w / "brett"),
                        BRETT_KONTEXT_PLUGIN=str(HERE / "brett_kontext.py"), BRETT_GUIDE=str(HERE / "guide"),
                        BRETT_HERMES=shutil.which("hermes") or "/usr/local/bin/hermes", HERMES_BIN=str(w / "arbeiter"))
        for k in ("MODEL_URL", "MODEL_KEY", "MODEL_LEASE"):
            self.env.pop(k, None)
        (w / "home").mkdir()
        p = subprocess.run([str(w / "brett"), "einrichten"], env=self.env, capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.stop = threading.Event()

        def gateway():   # the Werkstatt's gateway dispatches every few seconds
            while not self.stop.wait(1):
                subprocess.run([self.env["BRETT_HERMES"], "kanban", "--board", "haus", "dispatch", "--max", "1"],
                               env=self.env, capture_output=True, timeout=120)
        self.gw = threading.Thread(target=gateway, daemon=True)
        self.gw.start()
        self.addCleanup(self.gw.join, 30)
        self.addCleanup(self.stop.set)
        for k, v in (("HERMES_KANBAN_HOME", str(self.brett)),
                     ("WERKSTATT_MODELLTEST_TAKT", "1"), ("WERKSTATT_MODELLTEST_WARTEN", "120")):
            os.environ[k] = v
            self.addCleanup(os.environ.pop, k, None)
        self.pal = task("basis", "pal")
        orig = mt.aufgaben
        mt.aufgaben = lambda s: [self.pal] if s == "basis" else []
        self.addCleanup(setattr, mt, "aufgaben", orig)

    def karten(self) -> list[dict]:
        p = subprocess.run([self.env["BRETT_HERMES"], "kanban", "--board", "haus", "list", "--archived", "--json"],
                           env=self.env, capture_output=True, text=True, timeout=60)
        return json.loads(p.stdout)

    def log(self, t: dict) -> str:
        p = subprocess.run([self.env["BRETT_HERMES"], "kanban", "--board", "haus", "log", t.get("karte", "?")],
                           env=self.env, capture_output=True, text=True, timeout=60)
        return json.dumps(t, ensure_ascii=False)[:1500] + "\n" + "\n".join(self.out) + "\n" + p.stdout[-3000:]

    def test_a_card_is_worked_by_the_lane_checked_fixed_scored_and_archived(self):
        erg = mt.lauf(self.fake.env, "haus-m", ["basis"], None, say=self.out.append, sleep=time.sleep, n=1, modus="agent")
        t = erg["aufgaben"][0]
        self.assertIsNone(t.get("fehler"), self.log(t))
        self.assertEqual((t["status"], t["ausgang"]), ("done", "completed"))
        self.assertEqual(t["bewertung"]["punkte"], 1.0)                  # the fixed file, scored with all hidden cases
        self.assertTrue(t["selbst_repariert"])                            # its own check: red, then green
        self.assertEqual(t["pruefungen"], 2)
        self.assertEqual(t["zuege"], len(self.fake.agent_requests), self.log(t))   # each model call of the worker
        self.assertEqual(t["werkzeuge"], 7)                                # its seven tool calls
        self.assertEqual(t["tokens"]["antwort"], t["zuege"] * 40)
        self.assertEqual(t["served"], "haus-m")
        self.assertEqual(t["modell_karte"], "haus-m")                     # the card was bound to the model
        self.assertIn("Auftragsbrett", erg["harness"])
        self.assertIn("Auftragsbrett", self.fake.agent_requests[0]["messages"][0]["content"])   # the lane's SOUL
        k = self.karten()
        self.assertEqual(len(k), 1)
        self.assertEqual(k[0]["status"], "archived")                     # scored, then cleared off the owner's board
        self.assertTrue(k[0]["title"].startswith("Modelltest: basis/pal (1)"))
        self.assertEqual((k[0]["assignee"], k[0]["created_by"]), ("qwen", "modelltest"))
        ws = Path(t["ordner"])
        self.assertTrue(str(ws).startswith(str(self.brett / "modelltest")))   # the card's folder is on the board (#1402)
        aufgabe = json.loads((ws / ".pruefung" / "aufgabe.json").read_text())
        self.assertEqual(aufgabe["faelle"], [self.pal["tests"].splitlines()[0]])   # one visible case of four
        self.assertNotIn(KEY, self.files())
        seen = json.dumps([m for m in self.fake.agent_requests[-1]["messages"] if m["role"] == "tool"], ensure_ascii=False)
        self.assertNotIn("not found", seen)                               # kanban_show found its card
        self.assertNotIn("blick_in_loesung", t)
        mt.vergleich("alle", say=self.out.append)                        # the table carries the mode, calls and repairs
        bericht = (Path(self.dir) / "bericht.md").read_text()
        self.assertRegex(bericht, r"\| haus-m \| [^|]+ \| agent \| wie die Arbeiter \|")
        self.assertIn("1 von 1", bericht)

    def test_a_session_the_arbeiter_cannot_read_leaves_the_facts_unknown_and_the_card_scored(self):
        # field bug 2026-12-06 (#1407): the session's state.db could not be opened, and the whole run crashed
        stub = Path(self.dir) / "stub"
        stub.mkdir()
        (stub / "sitzung.py").write_text(
            "import importlib.util, os\nfrom pathlib import Path\n"
            f"spec = importlib.util.spec_from_file_location('echt', {str(MT / 'sitzung.py')!r})\n"
            "echt = importlib.util.module_from_spec(spec); spec.loader.exec_module(echt)\n"
            "def auszug(db, sid, ordner=''):\n    kaputt = Path(db).parent / 'kein-zugang'\n    kaputt.mkdir(exist_ok=True)\n"
            "    return echt.auszug(kaputt, sid)   # sqlite cannot open it, as dev could not open arbeiter's\n")
        self.env["BRETT_MODELLTEST"] = str(stub)
        erg = mt.lauf(self.fake.env, "haus-m", ["basis"], None, say=self.out.append, sleep=time.sleep, n=2, modus="agent")
        self.assertEqual(len(erg["aufgaben"]), 2, self.out)                # the run went on past the first card
        for t in erg["aufgaben"]:
            self.assertIsNone(t.get("fehler"), self.log(t))
            self.assertEqual((t["status"], t["bewertung"]["punkte"]), ("done", 1.0))   # scored all the same
            self.assertNotIn("zuege", t)
            self.assertIn("OperationalError", t["hinweis"])
        self.assertTrue(erg["vollstaendig"])

    def test_a_worker_that_reads_the_hidden_checks_is_locked_and_not_counted(self):
        self.fake.spaehen = True
        erg = mt.lauf(self.fake.env, "haus-m", ["basis"], None, say=self.out.append, sleep=time.sleep, n=1, modus="agent")
        t = erg["aufgaben"][0]
        self.assertIn("modelltest", t["blick_in_loesung"])
        self.assertEqual((t["bewertung"]["punkte"], t["bewertung"]["wie"]), (None, "gesperrt"))
        s = mt.summe(erg, "basis")
        self.assertEqual((s["gesperrt"], s["ohne_datei"], s["offen"], s["fehler"]), (1, 0, 0, 0))
        self.assertEqual(stat.S_IMODE(Path(t["ordner"]).stat().st_mode), 0o700, "the next card finds this one's answer")
        self.assertEqual(stat.S_IMODE((Path(self.dir) / "laeufe").stat().st_mode), 0o700, "earlier runs are the worker's to read")

    def test_a_card_that_ends_without_its_file_in_the_folder_scores_zero_with_where_it_went(self):
        # field bug 2026-12-06: Gemma wrote its answer into a folder literally named $HERMES_KANBAN_WORKSPACE
        self.fake.ablage = "$HERMES_KANBAN_WORKSPACE/loesung.py"
        erg = mt.lauf(self.fake.env, "haus-m", ["basis"], None, say=self.out.append, sleep=time.sleep, n=1, modus="agent")
        t = erg["aufgaben"][0]
        self.assertEqual(t["status"], "done", self.log(t))
        self.assertEqual(t["bewertung"]["punkte"], 0.0)                   # its miss, not „offen“
        self.assertIn("loesung.py lag nicht im Arbeitsordner", t["bewertung"]["details"]["grund"])
        self.assertIn("$HERMES_KANBAN_WORKSPACE/loesung.py", t["bewertung"]["details"]["grund"])
        self.assertEqual(mt.summe(erg, "basis")["offen"], 0)

    def frame_lauf(self, **kw):
        erg = mt.lauf(self.fake.env, "haus-m", ["basis"], kw.pop("denken", None), say=self.out.append, sleep=time.sleep, n=1,
                      modus="agent", **kw)
        t = erg["aufgaben"][0]
        self.assertIsNone(t.get("fehler"), self.log(t))
        # laib#1400: agentically with the box's search by default, and the qwen worker says it had it
        self.assertEqual((erg["web"], t.get("web"), t.get("websuchen")), ("an", True, 0), self.log(t))
        self.reqs = list(self.fake.agent_requests)
        system = self.reqs[0]["messages"][0]["content"]
        alles = json.dumps(self.reqs[0]["messages"], ensure_ascii=False)
        cfg = (self.gw_home / "profiles" / "qwen" / "config.yaml").read_text()
        self.fake.agent_requests.clear()
        return erg, system, alles, cfg

    def test_a_skill_is_preloaded_taken_away_or_left_to_the_worker_and_each_is_its_own_row(self):
        name = "fertig-pruefen"
        erg_mit, _, alles, cfg = self.frame_lauf(skill={"name": name, "wie": "geladen"})
        self.assertIn("Done means checked", alles, "the card's skill was not preloaded into the worker")
        self.assertNotIn("disabled", cfg)
        erg_ohne, system, alles, cfg = self.frame_lauf(skill={"name": name, "wie": "aus"})
        zeile = lambda n: f"- {n}: "   # noqa: E731 — a row of the worker's skill index (the run's folder names the skill too)
        self.assertNotIn(zeile(name), system, "the skill taken away is still offered")
        self.assertIn(zeile("pruefung-bauen"), system, "the other skills went with it")
        self.assertNotIn("Done means checked", alles)
        self.assertNotIn("disabled", cfg, "the frame stayed in the lane's config for the next card")
        _, system, _, _ = self.frame_lauf()
        self.assertIn(zeile(name), system, "without a frame the worker is not offered the skill")
        self.assertEqual((erg_mit["skill"], erg_ohne["skill"]), ({"name": name, "wie": "geladen"}, {"name": name, "wie": "aus"}))
        self.assertTrue(erg_ohne["id"].endswith("-ohne-" + name + "-web"))   # agentically with the web (the default)
        mt.vergleich("basis", say=self.out.append)
        bericht = (Path(self.dir) / "bericht.md").read_text()
        for zeile in ("| mit " + name + " |", "| ohne " + name + " |", "| wie die Arbeiter | – |"):
            self.assertIn(zeile, bericht)

    def test_thinking_reaches_every_request_of_the_worker_and_is_recorded(self):
        erg, _, _, cfg = self.frame_lauf(denken="maximal")
        self.assertNotIn("extra_body", cfg)
        self.assertEqual((erg["think"], erg["denken"], erg["denkbudget"]), (True, "maximal", -1))
        self.assertIn("-agent-denken-maximal", erg["id"])
        self.assertIn("keine Antwort des Modells enthielt Gedanken", erg["aufgaben"][0].get("hinweis", ""))
        self.assertTrue(all(b.get("chat_template_kwargs") == {"enable_thinking": True, "reasoning_effort": "max"} for b in self.reqs),
                        self.reqs[0].keys())   # an effort template (Inkling 2) thinks at its maximum too
        self.assertFalse(any("reasoning_budget_tokens" in b for b in self.reqs))     # maximal: no budget
        erg, _, _, _ = self.frame_lauf(denken="mittel")   # a level is thinking on with its budget, on every request
        self.assertTrue(all(b.get("chat_template_kwargs") == {"enable_thinking": True, "reasoning_effort": "medium"}
                            and b.get("reasoning_budget_tokens") == 4096
                            for b in self.reqs), self.reqs[0].keys())
        self.assertEqual((erg["denken"], erg["denkbudget"]), ("mittel", 4096))
        self.frame_lauf()   # without --denken nothing is sent: the preset decides
        self.assertFalse(any("chat_template_kwargs" in b or "reasoning_budget_tokens" in b for b in self.reqs))
        self.frame_lauf(denken="aus")
        self.assertTrue(all(b.get("chat_template_kwargs") == {"enable_thinking": False, "reasoning_effort": "none"}
                            and "reasoning_budget_tokens" not in b
                            for b in self.reqs))
        mt.vergleich("basis", say=self.out.append)                       # each level its own row, and side by side
        bericht = (Path(self.dir) / "bericht.md").read_text()
        self.assertIn("## Denkstufen: haus-m (agent, web an)", bericht)
        for st in ("| maximal |", "| mittel |", "| aus |", "| wie die Arbeiter |"):
            self.assertIn(st, bericht)

    def test_a_lane_that_never_takes_the_card_is_an_error_not_a_wrong_answer(self):
        self.stop.set()
        self.gw.join(30)
        os.environ["WERKSTATT_MODELLTEST_WARTEN"] = "3"
        erg = mt.lauf(self.fake.env, "haus-m", ["basis"], None, say=self.out.append, sleep=time.sleep, n=2, modus="agent")
        self.assertFalse(erg["vollstaendig"])
        self.assertTrue(all("nicht genommen" in t["fehler"] for t in erg["aufgaben"]))
        self.assertTrue(all(t["bewertung"] is None for t in erg["aufgaben"]))
        self.assertEqual([k["status"] for k in self.karten()], ["archived"])   # only one card was put up, and cleared


class Sitzung(unittest.TestCase):
    """the worker's session summed up as arbeiter (sitzung.auszug, in werkstatt-brett-arbeiter), read by dev from
    the run (sitzung.gelesen): the same facts as dev's own read of state.db gave before #1407"""

    def db(self, d: Path) -> Path:
        p = d / "state.db"
        c = sqlite3.connect(p)
        c.executescript("""
            CREATE TABLE sessions (id TEXT PRIMARY KEY, parent_session_id TEXT, model TEXT, model_config TEXT, started_at REAL,
                ended_at REAL, api_call_count INTEGER, tool_call_count INTEGER, input_tokens INTEGER, output_tokens INTEGER);
            CREATE TABLE messages (session_id TEXT, role TEXT, content TEXT, tool_calls TEXT, reasoning TEXT, reasoning_content TEXT);
            INSERT INTO sessions VALUES ('s1', NULL, 'haus-m', '{"max_iterations": 90}', 100.0, 160.0, 5, 3, 9000, 400);
            INSERT INTO sessions VALUES ('s2', 's1', 'haus-m', '{}', 160.0, 230.5, 2, 1, 3000, 100);
            INSERT INTO sessions VALUES ('anders', NULL, 'x', '{}', 0, 1, 99, 99, 99, 99);
        """)
        call = lambda name, args: json.dumps([{"function": {"name": name, "arguments": json.dumps(args)}}])   # noqa: E731
        for sid, role, content, calls, r1, r2 in (
                ("s1", "assistant", "Ich lese die Karte.", call("skill_view", {"name": "fertig-pruefen"}), "hm", None),
                ("s1", "assistant", "", call("terminal", {"command": f"cat {MT}/suiten/basis.py"}), None, ""),
                ("s1", "user", "geheim: modelltest/laeufe", None, "zählt nicht", None),
                ("s2", "assistant", "fertig", call("skill_view", {"name": "pruefung-bauen"}), None, "ja"),
                ("anders", "assistant", "x", call("skill_view", {"name": "fremd"}), "y", None)):
            c.execute("INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?)", (sid, role, content, calls, r1, r2))
        c.commit()
        c.close()
        return p

    def test_the_summary_has_the_same_facts_and_no_message_text(self):
        with tempfile.TemporaryDirectory() as d:
            a = mt.agent.sitzung.auszug(self.db(Path(d)), "s1")
        self.assertEqual(a, {"skills_gelesen": ["fertig-pruefen", "pruefung-bauen"],
                             "gedacht": 2, "zuege": 7, "werkzeuge": 4,
                             # this state.db has no reasoning or cache column, and the worker thought: unknown, not 0
                             "tokens": {"prompt": 12000, "antwort": 500, "denken": None, "cache": None},
                             "served": "haus-m", "max_zuege": 90, "verdichtet": 1, "arbeit_s": 130.5, "websuchen": 0, "angesehen": 0,
                             "blick": "modelltest/suiten"})
        self.assertNotIn("Ich lese", json.dumps(a))
        gelesen, warum = mt.agent.sitzung_qwen({"sitzung_auszug": json.loads(json.dumps(a))})   # through the board's JSON
        self.assertEqual((gelesen, warum), (a, None))

    def test_thinking_and_cache_tokens_where_hermes_counts_them_and_unknown_where_llama_does_not(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.db(Path(d))
            c = sqlite3.connect(p)
            c.executescript("ALTER TABLE sessions ADD COLUMN reasoning_tokens INTEGER; ALTER TABLE sessions ADD COLUMN cache_read_tokens INTEGER;"
                            "UPDATE sessions SET reasoning_tokens = 0, cache_read_tokens = 700;")
            c.commit()
            self.assertEqual(mt.agent.sitzung.auszug(p, "s1")["tokens"], {"prompt": 12000, "antwort": 500, "denken": None, "cache": 1400})
            c.execute("UPDATE sessions SET reasoning_tokens = 150")
            c.commit()
            self.assertEqual(mt.agent.sitzung.auszug(p, "s1")["tokens"]["denken"], 300)    # counted: counted
            c.execute("UPDATE sessions SET reasoning_tokens = 0")
            c.execute("UPDATE messages SET reasoning = NULL, reasoning_content = NULL")
            c.commit()
            c.close()
            a = mt.agent.sitzung.auszug(p, "s1")
        self.assertEqual((a["gedacht"], a["tokens"]["denken"]), (0, 0))                     # no thoughts: 0 is measured
        gelesen, warum = mt.agent.sitzung_qwen({"sitzung_auszug": a})
        self.assertEqual((gelesen["tokens"], warum), (a["tokens"], None))
        _, warum = mt.agent.sitzung_qwen({"sitzung_auszug": dict(a, tokens=dict(a["tokens"], denken="viel"))})
        self.assertIn("erwartete Form", warum)

    def test_anything_unreadable_is_unknown_never_an_exception(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "ordner").mkdir()
            zu = self.db(Path(d)).rename(Path(d) / "zu.db")
            zu.chmod(0)   # arbeiter's 0600 file as dev saw it (#1407)
            for db, sid, satz in ((zu, "s1", "unable to open database file" if os.geteuid() else "OperationalError"),
                                  (Path(d) / "ordner", "s1", "OperationalError"),
                                  (Path(d) / "fehlt.db", "s1", "unable to open database file"),
                                  (self.db(Path(d)), "gibt-es-nicht", "keine Sitzung"),
                                  (Path(d) / "state.db", None, "nennt keine Sitzung")):
                self.assertIn(satz, mt.agent.sitzung.auszug(db, sid)["unbekannt"])
        for meta, satz in (({}, "keine Zusammenfassung"), ({"sitzung_auszug": {"unbekannt": "PermissionError"}}, "PermissionError"),
                           ({"sitzung_auszug": "kaputt"}, "kein Objekt"),
                           ({"sitzung_auszug": {"zuege": "7", "gedacht": 0, "werkzeuge": 0, "verdichtet": 0}}, "erwartete Form")):
            s, warum = mt.agent.sitzung_qwen(meta)
            self.assertEqual(s, {})
            self.assertIn(satz, warum)

    def test_a_card_without_its_sessions_facts_is_recorded_with_why(self):
        class B:
            spur, modell, denken, kaputt = "qwen", "haus-m", None, ""
        d = {"task": {"status": "done", "model_override": "haus-m"}, "comments": [],
             "runs": [{"started_at": 1, "ended_at": 5, "outcome": "completed",
                       "metadata": {"worker_session_id": "s1", "sitzung_auszug": {"unbekannt": "OperationalError: unable to open database file"}}}]}
        with tempfile.TemporaryDirectory() as ws:
            rec = mt.agent.bewerten_lauf(B(), "done", d, Path(ws))
        self.assertNotIn("fehler", rec)
        self.assertEqual((rec["status"], rec["zeit_s"]), ("done", 4))
        self.assertIn("unable to open database file", rec["hinweis"])


class LlamaLog(unittest.TestCase):
    """agentically, decode and prefill tok/s and the kept share of drafted tokens come from llama's own log over the
    card's window (llamalog.py, owner 2026-12-07: the speed, not only minutes); the lines are shaped as b12973
    writes them through journald (`laib logs llama`)"""

    LOG = "\n".join([
        "2026-12-07T20:18:37+00:00 box systemd-llama[1]: 0.20.176 I srv          load: spawning server instance with name=qwen4-q3 on port 48781",
        "2026-12-07T20:19:00+00:00 box systemd-llama[1]: [48781] 0.31.1 I slot print_timing: id  0 | task 7 | prompt eval time =    2000.00 ms /   700 tokens (    2.86 ms per token,   350.00 tokens per second)",
        "2026-12-07T20:19:00+00:00 box systemd-llama[1]: [48781] 0.31.2 I slot print_timing: id  0 | task 7 |        eval time =    4000.00 ms /   120 tokens (   33.33 ms per token,    30.00 tokens per second)",
        "2026-12-07T20:19:00+00:00 box systemd-llama[1]: [48781] 0.31.3 I slot print_timing: id  0 | task 7 | draft acceptance = 0.60000 (   60 accepted /   100 generated), mean len =  2.20",
        "2026-12-07T20:19:10+00:00 box systemd-llama[1]: [48781] 0.41.1 I slot print_timing: id  0 | task 9 | prompt eval time =    1000.00 ms /   300 tokens (    3.33 ms per token,   300.00 tokens per second)",
        "2026-12-07T20:19:11+00:00 box systemd-llama[1]: [48781] 0.42.2 I slot print_timing: id  0 | task 9 |        eval time =    1000.00 ms /    30 tokens (   33.33 ms per token,    30.00 tokens per second)",
        "2026-12-07T20:19:11+00:00 box systemd-llama[1]: [48781] 0.42.3 I slot print_timing: id  0 | task 9 | draft acceptance = 0.50000 (   10 accepted /    20 generated), mean len =  2.00",
        # the household model, between two cards (the Bote): another preset, never the card's
        "2026-12-07T20:19:20+00:00 box systemd-llama[1]: 1.0 I srv          load: spawning server instance with name=qwen3.6-35b-a3b on port 55389",
        "2026-12-07T20:19:40+00:00 box systemd-llama[1]: [55389] 0.20.1 I slot print_timing: id  0 | task 0 | prompt eval time =   17500.00 ms / 19262 tokens (    0.91 ms per token,  1100.00 tokens per second)",
        "2026-12-07T20:19:41+00:00 box systemd-llama[1]: [55389] 0.21.1 I slot print_timing: id  0 | task 0 |        eval time =    1000.00 ms /    20 tokens (   50.00 ms per token,    20.00 tokens per second)",
        # the same GGUF as another alias (a draftMax variant) on a new port: its own preset
        "2026-12-07T20:20:00+00:00 box systemd-llama[1]: 2.0 I srv          load: spawning server instance with name=qwen4-q3-d3 on port 48781",
        "2026-12-07T20:20:30+00:00 box systemd-llama[1]: [48781] 0.30.1 I slot print_timing: id  0 | task 7 | prompt eval time =     500.00 ms /   200 tokens (    2.50 ms per token,   400.00 tokens per second)",
        "2026-12-07T20:20:31+00:00 box systemd-llama[1]: [48781] 0.31.1 I slot print_timing: id  0 | task 7 |        eval time =    1000.00 ms /    40 tokens (   25.00 ms per token,    40.00 tokens per second)",
        "2026-12-07T20:20:31+00:00 box systemd-llama[1]: [48781] 0.31.2 I slot print_timing: id  0 | task 7 | draft acceptance = 0.40000 (   12 accepted /    30 generated), mean len =  2.40",
    ])
    T0 = 1796674717.0   # 2026-12-07T20:18:37Z

    def test_a_cards_requests_are_summed_by_its_preset_and_window_and_the_household_model_never_counts(self):
        alle = mt.llamalog.anfragen(self.LOG)
        self.assertEqual([a["preset"] for a in alle], ["qwen4-q3", "qwen4-q3", "qwen3.6-35b-a3b", "qwen4-q3-d3"])
        m = mt.llamalog.messen(alle, "qwen4-q3", self.T0, self.T0 + 300)
        self.assertEqual(m, {"anfragen": 2, "gen_n": 150, "gen_ms": 5000.0, "prompt_n": 1000, "prompt_ms": 3000.0,
                             "draft_ok": 70, "draft_n": 120})
        d3 = mt.llamalog.messen(alle, "qwen4-q3-d3", self.T0, self.T0 + 300)
        self.assertEqual((d3["anfragen"], d3["gen_n"], d3["draft_ok"], d3["draft_n"]), (1, 40, 12, 30))
        # red proof: a window before the card's lines, no window, no log: not measured, never 0
        self.assertIsNone(mt.llamalog.messen(alle, "qwen4-q3", self.T0 - 600, self.T0 - 60))
        self.assertIsNone(mt.llamalog.messen(alle, "qwen4-q3", None, self.T0))
        self.assertEqual(mt.llamalog.anfragen(""), [])

    def test_the_run_gets_each_cards_speed_and_the_table_shows_it(self):
        erg = {"modus": "agent", "modell": "qwen4-q3", "datum": "2026-12-07T20:18:00+00:00", "aufgaben": [
            {"suite": "basis", "id": "a", "von": self.T0 + 10, "bis": self.T0 + 40, "tokens": {"prompt": 1000, "antwort": 150}},
            {"suite": "basis", "id": "b", "von": None, "bis": None, "fehler": "vor der Karte"},
            {"suite": "basis", "id": "c", "von": self.T0 + 3600, "bis": self.T0 + 3700, "tokens": {"prompt": 10, "antwort": 5}}]}
        gelesen = []
        n = mt.llama_nachtragen(erg, say=lambda s: None, lesen=lambda h: gelesen.append(h) or self.LOG)
        self.assertEqual(n, 1)
        self.assertEqual(erg["llama_protokoll"], {"karten": 1, "von": 3})
        self.assertGreaterEqual(gelesen[0], 2)                               # back to the run's start, whole hours
        self.assertNotIn("llama", erg["aufgaben"][2])                         # no request in its window: „–“
        v = mt.metriken.summe(erg["aufgaben"], "agent")
        self.assertEqual((v["decode"], v["prefill"], v["treffer"]), (30.0, 333, 58))
        zeile = mt.metriken.zeile(("qwen4-q3", "agent", "–", "–", "an"), v)
        self.assertEqual(len(zeile), len(mt.metriken.KOPF))
        self.assertIn("58 %", zeile)
        # an agentic run from before: no window, no speed — „–“, not 0
        alt = mt.metriken.summe([{"tokens": {"prompt": 1000, "antwort": 150}, "zeuge": 3}], "agent")
        self.assertEqual((alt["decode"], alt["prefill"], alt["treffer"]), (None, None, None))
        # laib did not answer: the run keeps going, nothing is measured
        self.assertEqual(mt.llama_nachtragen({**erg, "aufgaben": [dict(erg["aufgaben"][2])]}, say=lambda s: None,
                                             lesen=lambda h: None), 0)

    def test_a_switch_gets_the_next_models_first_request_as_its_reading_of_the_card(self):
        # ADR 0040 §6: what the stronger model pays to read the card it was handed
        erg = {"aufgaben": [{"wechsel": [{"nach": "qwen4-q3", "lauf_von": self.T0, "lauf_bis": self.T0 + 300}]},
                            {"wechsel": [{"nach": "qwen4-q3", "lauf_von": self.T0 - 600, "lauf_bis": self.T0 - 60}]}]}
        self.assertEqual(mt.llamalog.route_nachtragen(erg, self.LOG), 1)
        w = erg["aufgaben"][0]["wechsel"][0]
        self.assertEqual((w["einlesen_tokens"], w["einlesen_s"]), (700, 2.0))
        self.assertNotIn("einlesen_tokens", erg["aufgaben"][1]["wechsel"][0], "no request in its window: unknown, never 0")

    def test_laib_logs_is_asked_read_only_for_the_lines_it_reads(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, json.dumps({"llama.service": self.LOG, "llama-lease.service": "x"}), "")
        self.assertEqual(mt.llamalog.lesen(5, run=run), self.LOG)
        self.assertEqual(calls[0][:5], ["laib", "logs", "llama", "--since", "5h"])
        self.assertIn("--grep", calls[0])
        self.assertIsNone(mt.llamalog.lesen(5, run=lambda a, **k: subprocess.CompletedProcess(a, 1, "", "nein")))
        self.assertIsNone(mt.llamalog.lesen(5, run=lambda a, **k: (_ for _ in ()).throw(FileNotFoundError("laib"))))


class AgentOhneBrett(Base):
    def test_a_small_window_or_think_is_refused_before_a_card(self):
        fake = Fake()
        orig = mt.katalog
        mt.katalog = lambda env: [dict(e, ctx=32768) if e["id"] == "haus-m" else e for e in orig(env)]
        self.addCleanup(setattr, mt, "katalog", orig)
        with self.assertRaises(mt.Abgelehnt) as e:
            mt.lauf(fake.env, "haus-m", ["basis"], None, say=self.out.append, n=1, modus="agent")
        self.assertIn("64000", str(e.exception))
        with self.assertRaises(mt.Abgelehnt) as e:   # Claude Code has no level without thinking
            mt.lauf(fake.env, "claude", ["basis"], "aus", say=self.out.append, n=1, modus="agent")
        self.assertIn("nicht aus", str(e.exception))
        with self.assertRaises(mt.Abgelehnt) as e:
            mt.lauf(fake.env, "haus-m", ["basis"], "sehr", say=self.out.append, n=1, modus="agent")
        self.assertIn("gibt es nicht", str(e.exception))
        self.assertFalse(list(Path(self.dir).rglob("*.json")))

    def test_a_skill_ab_is_agentic_on_llamas_lane_with_a_skill_the_guide_has(self):
        fake = Fake()
        name = "fertig-pruefen"
        for modell, modus, skill, satz in (
                ("gross-m", "einmal", {"name": name, "wie": "geladen"}, "nur agentisch"),
                ("claude-sonnet", "agent", {"name": name, "wie": "aus"}, "nicht für die Claude-Spur"),
                ("gross-m", "agent", {"name": "gibt-es-nicht", "wie": "aus"}, name)):   # the refusal names what there is
            with self.assertRaises(mt.Abgelehnt) as e:
                mt.lauf(fake.env, modell, ["basis"], None if modus == "agent" else "aus", say=self.out.append, n=1,
                        modus=modus, skill=skill)
            self.assertIn(satz, str(e.exception))
        self.assertFalse(list(Path(self.dir).rglob("*.json")))
        with self.assertRaises(SystemExit):   # one or the other, not both
            mt.main(["run", "gross-m", "--skill", name, "--ohne-skill", name])


class FruehHalt(Base):
    """field bug 2026-12-06: every Claude-lane card blocked after 14 s (the lane did not see the card's folder) and
    the run went through all 43; now the first two such blocks stop it, with what the lane said"""

    def setUp(self):
        super().setUp()
        brett = Path(os.environ["HERMES_KANBAN_HOME"]) / "kanban" / "boards" / "haus"
        brett.mkdir(parents=True)
        (brett / "board.json").write_text("{}")
        os.environ["WERKSTATT_MODELLTEST_TAKT"] = "0"
        self.addCleanup(os.environ.pop, "WERKSTATT_MODELLTEST_TAKT", None)
        self.created, self.enden = [], []
        test = self

        def hermes(brett_, args, check=True, timeout=120):
            if args[0] == "create":
                test.created.append(args)
                return json.dumps({"id": "t_%d" % len(test.created)})
            if args[0] == "show":
                status, dauer = test.enden[min(len(test.created), len(test.enden)) - 1]
                runs = [{"started_at": 100, "ended_at": 100 + dauer, "outcome": "blocked" if status == "blocked" else "completed",
                         "metadata": {}}] if dauer is not None else []
                return json.dumps({"task": {"status": status}, "runs": runs,
                                   "comments": [{"author": "claude", "body": "Die Datei pruefe.py fehlt im Ordner."}]})
            return ""
        orig = mt.agent.Brett.hermes
        mt.agent.Brett.hermes = hermes
        self.addCleanup(setattr, mt.agent.Brett, "hermes", orig)
        aufgaben, orig_a = [task("basis", "pal")] * 5, mt.aufgaben
        mt.aufgaben = lambda s: aufgaben if s == "basis" else []
        self.addCleanup(setattr, mt, "aufgaben", orig_a)

    def lauf(self):
        return mt.lauf({}, "claude", ["basis"], None, say=self.out.append, sleep=lambda s: None, n=1, modus="agent")

    def test_two_blocks_within_seconds_stop_the_run_with_the_lanes_words(self):
        self.enden = [("blocked", 14), ("blocked", None)]        # the second refused before any run
        erg = self.lauf()
        self.assertEqual(len(self.created), 2, "no third card was put up")
        self.assertEqual(len(erg["aufgaben"]), 2)
        self.assertFalse(erg["vollstaendig"])
        self.assertIn("ersten zwei Karten der Spur claude", erg["abbruch"])
        self.assertIn("pruefe.py fehlt", erg["abbruch"])
        self.assertIn(erg["abbruch"], erg["aufgaben"][1]["fehler"])
        self.assertTrue(any("abgebrochen" in o for o in self.out))

    def test_work_that_takes_time_or_ends_is_no_reason_to_stop(self):
        for enden in ([("blocked", 14), ("done", 300)], [("blocked", 600), ("blocked", 700)], [("done", 30), ("blocked", 5)]):
            self.created = []
            self.enden = enden + [("blocked", 5)] * 3                # later quick blocks are the model's, not the lane
            erg = self.lauf()
            self.assertEqual(len(self.created), 5, enden)
            self.assertIsNone(erg["abbruch"], enden)


class AgentClaude(Base):
    """claude, claude-sonnet, claude-opus (owner 2026-12-06): the Claude lane, no llama, no lease; the card names
    the model for the lane's --model (claude: none, the lane's default), the run says which answered"""

    def setUp(self):
        super().setUp()
        brett = Path(os.environ["HERMES_KANBAN_HOME"]) / "kanban" / "boards" / "haus"
        brett.mkdir(parents=True)
        (brett / "board.json").write_text("{}")
        os.environ["WERKSTATT_MODELLTEST_TAKT"] = "0"
        self.addCleanup(os.environ.pop, "WERKSTATT_MODELLTEST_TAKT", None)
        self.created, self.answered, self.meta, self.rahmen = [], {}, {}, []
        test = self

        def hermes(brett_, args, check=True, timeout=120):
            if args[0] == "create":
                test.created.append(args)
                ws = args[args.index("--workspace") + 1].removeprefix("dir:")
                f = Path(ws + ".rahmen.json")
                test.rahmen.append(json.loads(f.read_text()) if f.exists() else None)
                if test.meta:
                    (Path(ws) / "loesung.py").write_text(BASIS["pal"] + "\n")   # the lane solved it
                return json.dumps({"id": "t_%d" % len(test.created)})
            if args[0] == "show":
                run = {"started_at": 1, "ended_at": 2, "outcome": "completed",
                       # a current lane says the web the card had, as its frame ordered it
                       "metadata": {"sitzung": "s", "modell": test.answered.get(brett_.modell),
                                    "web": (test.rahmen[-1] or {}).get("web"), **test.meta}}
                return json.dumps({"task": {"status": "done"}, "runs": [run], "comments": []})
            return ""
        for name, val in (("hermes", hermes),):
            orig = getattr(mt.agent.Brett, name)
            setattr(mt.agent.Brett, name, val)
            self.addCleanup(setattr, mt.agent.Brett, name, orig)
        for name in ("katalog", "Lease"):   # neither llama nor the GPU lease is asked
            orig = getattr(mt, name)
            setattr(mt, name, lambda *a, **k: self.fail("llama or the lease was asked for a Claude run"))
            self.addCleanup(setattr, mt, name, orig)
        pal, orig = task("basis", "pal"), mt.aufgaben
        mt.aufgaben = lambda s: [pal] if s == "basis" else []
        self.addCleanup(setattr, mt, "aufgaben", orig)

    def run_claude(self, modell):
        return mt.lauf({}, modell, ["basis"], None, say=self.out.append, sleep=lambda s: None, n=1, modus="agent")

    def test_the_page_hears_each_task_and_its_card_from_the_plan_and_the_command_line_alike(self):   # owner 2026-12-10
        staende = []
        with mock.patch.object(mt.senden, "fortschritt", staende.append):
            self.run_claude("claude")                                       # what `werkstatt modelltest run` does
            mt.lauf({}, "claude", ["basis"], None, say=self.out.append, sleep=lambda s: None, n=1, modus="agent",
                    plan_nr=7, danach=["claude-opus"])                       # what the plan does, with one model after it
        laufend = [s for s in staende if s["laeuft"]]
        self.assertEqual([(s["plan"], (s["aufgabe"] or {}).get("karte")) for s in laufend],
                         [(None, None), (None, "t_1"), (7, None), (7, "t_2")], "each task, then again once its card is up")
        for s in laufend:
            self.assertEqual((s["n"], s["von"], s["wiederholungen"], s["aufgabe"]["id"]), (1, 1, 1, "pal"))
            self.assertTrue(s["aufgabe"]["titel"])
        self.assertEqual(laufend[-1]["danach"], ["claude-opus"])
        self.assertEqual([s["laeuft"] for s in staende if not s["laeuft"]], [False, False], "and each run's end")

    def test_a_refused_test_from_the_command_line_is_said_on_the_page(self):
        staende = []
        with mock.patch.object(mt.senden, "fortschritt", staende.append), \
                mock.patch.object(mt, "lauf", side_effect=mt.Abgelehnt("Die Grafikkarte ist belegt: jemand hält sie.")), \
                mock.patch.object(mt, "umgebung", return_value={}):
            self.assertEqual(mt.main(["run", "claude"]), 3)
        self.assertEqual((staende[0]["laeuft"], staende[0]["modell"]), (False, "claude"))
        self.assertIn("belegt", staende[0]["abgelehnt"])

    def test_each_claude_model_is_the_claude_lane_with_its_model_and_its_own_row(self):
        self.answered = {"claude": "claude-standard-1", "claude-sonnet": "claude-sonnet-5-5", "claude-opus": "claude-opus-5-5"}
        for modell, karte in (("claude", None), ("claude-sonnet", "claude-sonnet"), ("claude-opus", "claude-opus")):
            erg = self.run_claude(modell)
            args = self.created[-1]
            self.assertEqual(args[args.index("--assignee") + 1], "claude", modell)
            self.assertEqual(args[args.index("--model") + 1] if "--model" in args else None, karte, modell)
            t = erg["aufgaben"][0]
            self.assertIsNone(t.get("fehler"), t)
            self.assertEqual(t["served"], self.answered[modell])
            self.assertIn(modell, erg["harness"])
            self.assertIsNone(erg["lease"])
        text = mt.vergleich("basis", say=self.out.append)
        for modell in ("claude", "claude-sonnet", "claude-opus"):
            self.assertRegex(text, r"\| \d \| %s \| [^|]+ \| agent \|" % re.escape(modell))

    def test_the_lanes_tokens_and_effort_are_recorded_and_a_run_without_them_is_unknown_not_zero(self):
        self.answered = {"claude-opus": "claude-opus-5-5"}
        alt = self.run_claude("claude-opus")                              # a lane that reports no usage (before this)
        self.assertNotIn("tokens", alt["aufgaben"][0])
        self.assertEqual(self.rahmen[-1], {"web": True, "kalibrieren": True})                  # no level: the frame says only the web (on)
        self.meta = {"verbrauch": {"prompt": 40000, "antwort": 3000, "denken": 2000, "cache": 30000, "zuege": 6,
                                   "kosten_usd": 0.4}, "aufwand": "high"}
        erg = mt.lauf({}, "claude-opus", ["basis"], "hoch", say=self.out.append, sleep=lambda s: None, n=1, modus="agent")
        self.assertEqual(self.rahmen[-1], {"web": True, "kalibrieren": True, "aufwand": "high"})   # the lane's --effort, beside the folder
        self.assertEqual((erg["denken"], erg["aufwand"], erg["denkbudget"]), ("hoch", "high", None))
        t = erg["aufgaben"][0]
        self.assertEqual((t["tokens"], t["zuege"], t["aufwand"]), (
            {"prompt": 40000, "antwort": 3000, "denken": 2000, "cache": 30000}, 6, "high"))
        self.assertNotIn("hinweis", t)
        self.meta = {"verbrauch": self.meta["verbrauch"]}                  # an older lane: the level is not belegt
        t = mt.lauf({}, "claude-opus", ["basis"], "mittel", say=self.out.append, sleep=lambda s: None, n=1, modus="agent")["aufgaben"][0]
        self.assertIn("--effort medium", t["hinweis"])
        text = mt.vergleich("basis", say=self.out.append)
        zeilen = {z.split("|")[3].strip(): z for z in text.splitlines()
                  if z.startswith("| claude-opus | agent |") and "Tokens" not in z}
        self.assertIn("43 000 ± 0", zeilen["hoch"])                  # tokens per task
        self.assertIn("| 43 000 |", zeilen["hoch"])                  # per point (the stub solution scores 1)
        self.assertRegex(zeilen["wie die Arbeiter"], r"\| – \| – \| – \| – \| – \| – \| – \|")   # unknown, never 0
        self.assertIn("„–“ heißt nicht gemessen, nie 0", text)
        self.assertIn("## Denkstufen: claude-opus (agent, web an)", text)

    def test_web_is_the_default_ordered_in_the_frame_recorded_per_card_and_its_own_column(self):
        # Ablauf L-114. laib#1400, owner 2026-12-07: agentically a model is tested with its tools, the box's web search
        # by default; the frame says web true beside the card's folder, the lane reports what the card had; --web aus
        # only measures again as before, and a run without the setting (every run before) is aus: its own row and column
        self.answered = {"claude": "claude-standard-1"}
        an = self.run_claude("claude")
        self.assertEqual((an["web"], self.rahmen[-1]), ("an", {"web": True, "kalibrieren": True}))
        self.assertTrue(an["id"].endswith("-web"))
        self.assertEqual(len(self.gesucht), 1, "the box's search was not asked before the run")
        t = an["aufgaben"][0]
        self.assertIs(t["web"], True)
        self.assertNotIn("hinweis", t)
        self.assertIsNone(t.get("fehler"))
        aus = mt.lauf({}, "claude", ["basis"], None, say=self.out.append, sleep=lambda s: None, n=1, modus="agent", web="aus")
        self.assertEqual((aus["web"], self.rahmen[-1], len(self.gesucht)), ("aus", {"web": False, "kalibrieren": True}, 1))
        self.assertFalse(aus["id"].endswith("-web"))
        self.assertIsNone(aus["aufgaben"][0].get("fehler"))
        self.meta = {"web": None}            # a lane that does not say: the web of the card is not established
        t = self.run_claude("claude")["aufgaben"][0]
        self.assertIn("--web an", t["hinweis"])
        self.assertIn("nicht belegt", t["hinweis"])
        self.meta = {"web": False}           # ordered on, the lane had none: measured without its tools, it does not count
        t = self.run_claude("claude")["aufgaben"][0]
        self.assertIn("keine Suche", t["fehler"])
        self.meta = {"web": True}            # ordered off, but the lane had it: the card does not count
        t = mt.lauf({}, "claude", ["basis"], None, say=self.out.append, sleep=lambda s: None, n=1, modus="agent", web="aus")["aufgaben"][0]
        self.assertIn("--web aus", t["fehler"])
        alt = json.loads(json.dumps(aus))
        del alt["web"]                       # a run from before laib#1400
        self.assertEqual(mt.web_von(alt), "aus")
        self.assertEqual(mt.schluessel(alt), mt.schluessel(aus))
        text = mt.vergleich("basis", say=self.out.append)
        kopf = next(z for z in text.splitlines() if z.startswith("| # | Modell |"))
        self.assertIn("| Web |", kopf)
        self.assertIn("| Websuchen Ø |", kopf)
        zeilen = [z for z in text.splitlines() if re.match(r"\| \d \| claude \|", z)]
        self.assertEqual(sorted(z.split("|")[7].strip() for z in zeilen), ["an", "aus"], zeilen)
        self.assertIn("claude (agent, web an)", text)

    def test_a_run_with_the_web_is_refused_at_its_start_when_the_box_has_no_search(self):
        mt.suche_pruefen = self.suche_echt
        for env, grund in (({}, "WERKSTATT_SUCHE_URL fehlt"), ({"SUCHE_URL": "http://127.0.0.1:9/searxng"}, "antwortet nicht")):
            with self.assertRaises(mt.Abgelehnt) as e:
                mt.lauf(env, "claude", ["basis"], None, say=self.out.append, sleep=lambda s: None, n=1, modus="agent")
            self.assertIn(grund, str(e.exception))
            self.assertIn("--web aus", str(e.exception))
        self.assertEqual(self.created, [], "a card went up without the search")
        class H(BaseHTTPRequestHandler):     # Frage's /searxng answering in SearXNG's shape: the run goes on
            def do_GET(self):
                body = json.dumps({"query": "laib", "results": []}).encode() if self.path.startswith("/searxng/search?") else b""
                self.send_response(200 if body else 404)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        mt.suche_pruefen({"SUCHE_URL": f"http://127.0.0.1:{srv.server_port}/searxng/"})
        with self.assertRaises(mt.Abgelehnt):    # a Frage before laib#1400 has no /searxng
            mt.suche_pruefen({"SUCHE_URL": f"http://127.0.0.1:{srv.server_port}/alt"})

    def test_another_claude_answering_is_an_error(self):
        self.answered = {"claude-opus": "claude-sonnet-5-5"}
        t = self.run_claude("claude-opus")["aufgaben"][0]
        self.assertIn("geantwortet hat claude-sonnet-5-5, nicht claude-opus", t["fehler"])

    def test_a_claude_model_is_refused_one_request_at_a_time(self):
        mt.katalog = lambda env: [{"id": "haus-m"}]   # one request each goes to llama, which has no Claude
        with self.assertRaises(mt.Abgelehnt) as e:
            mt.lauf({}, "claude-sonnet", ["basis"], "aus", say=self.out.append, n=1, modus="einmal")
        self.assertIn("nur agentisch", str(e.exception))


    def test_web_needs_a_card_and_an_expired_truth_is_refused_before_one(self):
        mt.katalog = lambda env: [{"id": "haus-m", "household": True}]
        with self.assertRaises(mt.Abgelehnt) as e:
            mt.lauf({}, "haus-m", ["basis"], "aus", say=self.out.append, n=1, modus="einmal", web="an")
        self.assertIn("--web an gibt es nur agentisch", str(e.exception))
        alt = dict(task("basis", "pal"), suite="offen", ablauf="2000-01-01")
        mt.aufgaben = lambda s: [alt]
        with self.assertRaises(mt.Abgelehnt) as e:
            mt.lauf({}, "claude", ["offen"], None, say=self.out.append, n=1, modus="agent", web="an")
        self.assertIn("abgelaufen", str(e.exception))
        self.assertIn("offen/pal (bis 2000-01-01)", str(e.exception))
        self.assertEqual(self.created, [], "a card went up before the refusal")


def auszug(served, zuege):
    return {"skills_gelesen": [], "gedacht": 0, "zuege": zuege, "werkzeuge": zuege, "verdichtet": 0, "served": served,
            "tokens": {"prompt": 100 * zuege, "antwort": 10 * zuege}, "web": True}


class NieDieSeite(Base):
    def test_a_tests_run_never_reaches_the_boxs_page(self):
        import senden
        self.assertIsNone(senden.ziel(), "a test run would be sent to the live page")


class Route(Base):
    """laib ADR 0040 §6: `route:bonsai-27b>qwen4-q3` runs a suite through the routing and escalation; each card
    starts on the first model with the ladder in its frame, and vergleich shows points, minutes and hops per task
    beside the single models"""

    KATALOG = [{"id": "bonsai-27b", "ctx": 98304, "short": "Bonsai 27B"}, {"id": "qwen4-q3", "ctx": 98304, "short": "Qwen 4 Q3"},
               {"id": "qwen4-q4", "ctx": 98304}, {"id": "klein-m", "ctx": 32768}]
    FALSCH = "def is_palindrome(s):\n    return s == s[::-1]\n"   # passes the visible case, not the hidden ones

    def setUp(self):
        super().setUp()
        brett = Path(os.environ["HERMES_KANBAN_HOME"]) / "kanban" / "boards" / "haus"
        brett.mkdir(parents=True)
        (brett / "board.json").write_text("{}")
        os.environ["WERKSTATT_MODELLTEST_TAKT"] = "0"
        self.addCleanup(os.environ.pop, "WERKSTATT_MODELLTEST_TAKT", None)
        self.created, self.rahmen, self.hop = [], [], True
        self.plan = []   # per card: {hop, loesung, stand, kal, gpu} (the calibration and the switch's cost)
        test = self

        def hermes(brett_, args, check=True, timeout=120):
            if args[0] == "create":
                test.created.append(args)
                ws = args[args.index("--workspace") + 1].removeprefix("dir:")
                f = Path(ws + ".rahmen.json")
                test.rahmen.append(json.loads(f.read_text()) if f.exists() else None)
                plan = test.plan[len(test.created) - 1] if test.plan else {}
                (Path(ws) / "loesung.py").write_text(plan.get("loesung", BASIS["pal"] + "\n"))
                if plan.get("stand") is not None:   # the arbeiter's copy of the fast model's folder before the hop
                    Path(ws + ".stand").mkdir()
                    (Path(ws + ".stand") / "loesung.py").write_text(plan["stand"])
                return json.dumps({"id": "t_%d" % len(test.created)})
            if args[0] == "show":
                plan = test.plan[int(args[1].split("_")[1]) - 1] if test.plan else {"hop": test.hop}
                weiter = {"art": "weitergabe", "von": "bonsai-27b", "nach": "qwen4-q3", "signal": "stillstand", "satz": "…"}
                erste = {"sitzung_auszug": auszug((plan.get("ein") or {}).get("nach", "bonsai-27b"), 12 if plan["hop"] else 4)}
                if plan.get("ein"):   # the arbeiter placed the card by its kind
                    erste["modellwahl"] = plan["ein"]
                if plan.get("kal"):
                    erste["kalibrierung"] = plan["kal"]
                if plan["hop"]:   # the fast model got stuck after 100 s, the strong one finished at 400 s
                    runs = [{"started_at": 1000, "ended_at": 1100, "outcome": "reclaimed", "metadata": dict(erste, modellwahl=weiter)},
                            {"started_at": 1160, "ended_at": 1400, "outcome": "completed",
                             "metadata": {"sitzung_auszug": auszug("qwen4-q3", 5), **({"gpu": plan["gpu"]} if plan.get("gpu") else {})}}]
                    karte = "qwen4-q3"
                else:
                    runs = [{"started_at": 1000, "ended_at": 1060, "outcome": "completed", "metadata": erste}]
                    karte = (plan.get("ein") or {}).get("nach", "bonsai-27b")
                return json.dumps({"task": {"status": "done", "model_override": karte}, "runs": runs, "comments": []})
            return ""
        for obj, name, val in ((mt.agent.Brett, "hermes", hermes), (mt, "katalog", lambda env: self.KATALOG),
                               (mt, "llama_nachtragen", lambda erg, say=None: 0)):
            orig = getattr(obj, name)
            setattr(obj, name, val)
            self.addCleanup(setattr, obj, name, orig)
        pal, orig = task("basis", "pal"), mt.aufgaben
        self.aufgaben_echt = orig
        mt.aufgaben = lambda s: [pal] if s == "basis" else []
        self.addCleanup(setattr, mt, "aufgaben", orig)

    def run_route(self, modell, n=1):
        return mt.lauf({}, modell, ["basis"], None, say=self.out.append, sleep=lambda s: None, n=n, modus="agent")

    def test_a_route_starts_on_its_first_model_with_the_ladder_in_the_frame_and_counts_hops_and_minutes(self):
        # Ablauf L-160
        erg = self.run_route("route:bonsai-27b>qwen4-q3", n=2)
        args = self.created[-1]
        self.assertEqual(args[args.index("--assignee") + 1], "qwen")
        self.assertNotIn("--model", args, "the arbeiter places a route's card by its kind, as on the owner's cards")
        self.assertEqual(self.rahmen[-1]["auftrag"], task("basis", "pal")["prompt"])
        self.assertEqual(self.rahmen[-1]["route"], ["bonsai-27b", "qwen4-q3"])
        self.assertEqual((erg["modell"], erg["route"]), ("route:bonsai-27b>qwen4-q3", ["bonsai-27b", "qwen4-q3"]))
        t = erg["aufgaben"][0]
        self.assertIsNone(t.get("fehler"), t)   # qwen4-q3 answered the card's last run: its model at the end, no error
        self.assertEqual((t["hops"], t["modelle"], t["signale"]), (1, ["bonsai-27b", "qwen4-q3"], ["stillstand"]))
        self.assertEqual(t["zeit_s"], 400, "from the first run's start to the last's end, the swap included")
        self.assertEqual(t["zuege"], 17, "the model calls of both runs")
        self.hop = False
        einzeln = self.run_route("route:bonsai-27b>qwen4-q3")["aufgaben"][0]
        self.assertEqual((einzeln["hops"], einzeln["zeit_s"]), (0, 60))
        text = mt.vergleich("basis", say=self.out.append)
        self.assertIn("### basis: Punkte · Minuten · Hops je Aufgabe", text)
        self.assertIn("Ein Hop ist ein Weiterreichen", text)
        zeile = next(z for z in text.splitlines() if z.startswith("| pal |") and "Hops" in z)
        self.assertIn("1.00 · 1.0 min · 0.0 Hops", zeile)   # the latest complete route run: no hop, one minute

    def test_a_route_is_compared_with_the_single_models_task_by_task(self):
        self.run_route("route:bonsai-27b>qwen4-q3")
        self.hop = False
        self.run_route("bonsai-27b")   # a single model: the same card, no route in its frame
        self.assertNotIn("route", self.rahmen[-1])
        text = mt.vergleich("basis", say=self.out.append)
        tabelle = text.split("### basis: Punkte · Minuten · Hops je Aufgabe", 1)[1].split("###", 1)[0]
        kopf = next(z for z in tabelle.splitlines() if z.startswith("| Aufgabe"))
        self.assertIn("route:bonsai-27b>qwen4-q3", kopf)
        self.assertIn("bonsai-27b (agent", kopf)
        zeile = next(z for z in tabelle.splitlines() if z.startswith("| pal |"))
        self.assertIn("1.00 · 6.7 min · 1.0 Hops", zeile)
        self.assertIn("1.00 · 1.0 min |", zeile + " |")   # the single model: no hops column of its own

    def test_a_tier_thinks_at_its_own_level_and_route_alone_is_the_strong_model_thinking(self):
        # owner 2026-12-08: Qwen 4 Q4 with --denken hoch, 6/6 on the hardest tasks, is the measurement's second tier
        erg = self.run_route("route:")
        self.assertEqual(erg["modell"], "route:bonsai-27b>qwen4-q4@hoch")
        self.assertEqual((erg["route"], erg["route_denken"]), (["bonsai-27b", "qwen4-q4"], {"qwen4-q4": "hoch"}))
        self.assertEqual(self.rahmen[-1]["stufen"], {"qwen4-q4": {"denken": True, "budget": 16384}})
        self.assertTrue(self.rahmen[-1]["kalibrieren"])
        self.assertNotIn("denken", self.rahmen[-1], "the fast tier runs as the lane does unless the run says otherwise")
        self.run_route("route:bonsai-27b>qwen4-q4@aus>qwen4-q3@maximal")
        self.assertEqual(self.rahmen[-1]["stufen"], {"qwen4-q4": {"denken": False}, "qwen4-q3": {"denken": True}})
        with self.assertRaises(mt.Abgelehnt) as e:
            self.run_route("route:bonsai-27b>qwen4-q4@sehr")
        self.assertIn("Denkstufe sehr (bei qwen4-q4)", str(e.exception))

    def test_calibration_shows_whether_the_fast_model_knows_and_a_switch_says_its_cost(self):
        # Ablauf L-161. Field data 2026-12-08: Bonsai ended 42 of 42 cards „done“, 19 wrong by the hidden checks,
        # its visible check green; this asks it at its end and scores what it handed up
        self.plan = [
            # stuck, handed up: its own answer was wrong (good), it said 40 and would hand it on
            {"hop": True, "stand": self.FALSCH, "kal": {"sicher": 40, "weitergeben": True, "s": 6.0},
             "gpu": {"warten_s": 8.0, "laden_s": 31.5}},
            # stuck, handed up although its answer was right (wasted); it said 90
            {"hop": True, "stand": BASIS["pal"] + "\n", "kal": {"sicher": 90, "weitergeben": False, "s": 4.0},
             "gpu": {"warten_s": 2.0, "laden_s": 28.5}},
            # the red case: „done“, wrong by the hidden checks, no signal fired (missed), but it said 50
            {"hop": False, "loesung": self.FALSCH, "kal": {"sicher": 50, "weitergeben": True, "s": 3.0}},
            # done and right, sure (good)
            {"hop": False, "kal": {"sicher": 95, "weitergeben": False, "s": 3.0}},
        ]
        erg = self.run_route("route:bonsai-27b>qwen4-q3", n=4)
        ts = erg["aufgaben"]
        self.assertEqual([t["bewertung_erste"]["punkte"] < 1 for t in ts[:2]], [True, False])
        self.assertNotIn("bewertung_erste", ts[2], "no hop: the card's own score is the fast model's")
        self.assertEqual([t["bewertung"]["punkte"] for t in ts], [1.0, 1.0, ts[2]["bewertung"]["punkte"], 1.0])
        self.assertLess(ts[2]["bewertung"]["punkte"], 1.0)
        self.assertEqual(ts[0]["zeit_s"], 394, "the question to the fast model is not the card's time")
        self.assertEqual(ts[0]["wechsel"][0], {"von": "bonsai-27b", "nach": "qwen4-q3", "signal": "stillstand", "warten_s": 8.0,
                                               "laden_s": 31.5, "lauf_von": 1160, "lauf_bis": 1400})
        text = mt.vergleich("basis", say=self.out.append)
        zeilen = {z.split("|")[2].strip(): z for z in text.splitlines() if z.startswith("| route:bonsai-27b>qwen4-q3 (")}
        # weiter & falsch · weiter & richtig · behalten & falsch · behalten & richtig · Karten
        self.assertIn("| 1 | 1 | 1 | 1 | 4 |", zeilen["die Signale (weitergereicht)"])
        self.assertIn("| 2 | 0 | 0 | 2 | 4 |", zeilen["Selbstvertrauen unter 70"])
        self.assertIn("| 2 | 0 | 0 | 2 | 4 |", zeilen["„würde weitergeben“"])
        self.assertIn("Merkt das Modell es selbst?", text)
        self.assertIn("### basis: Was ein Wechsel kostet", text)
        self.assertRegex(text, r"\| pal \(1\) \| bonsai-27b → qwen4-q3 \| stillstand \| 8.0 \| 31.5 \| – \| – \|")
        self.assertRegex(text, r"\| Summe \| +\| 2 Wechsel \| +\| 10.0 \| 60.0 \| – \| – \|")

    def test_every_card_of_a_single_model_ends_with_the_self_assessment_and_it_never_changes_the_score(self):
        # laib#1509 (owner 2026-12-09): per task how sure the model was and whether it wanted someone else to do it,
        # on every agentic card, not only a route's; asked the same way, recorded per task, sent with the run
        self.plan = [{"hop": False, "loesung": self.FALSCH, "kal": {"sicher": 60, "weitergeben": True, "grund": "Randfälle offen",
                                                                   "s": 2.0, "pruefung": "grün"}},
                     {"hop": False, "kal": {"sicher": 95, "weitergeben": False, "grund": "Prüfung grün", "s": 2.0}},
                     {"hop": False}]   # a lane that did not answer: the card is scored all the same
        erg = self.run_route("bonsai-27b", n=3)
        self.assertTrue(all(r["kalibrieren"] for r in self.rahmen), "every card's frame asks for it")
        self.assertNotIn("route", self.rahmen[-1])
        ts = erg["aufgaben"]
        self.assertEqual(ts[0]["kalibrierung"]["grund"], "Randfälle offen")
        self.assertEqual((ts[1]["kalibrierung"]["sicher"], ts[1]["kalibrierung"]["weitergeben"]), (95, False))
        self.assertNotIn("kalibrierung", ts[2])
        self.assertLess(ts[0]["bewertung"]["punkte"], 1.0, "a model sure of a wrong answer still scores what it left")
        self.assertEqual([t["bewertung"]["punkte"] for t in ts[1:]], [1.0, 1.0])
        self.assertEqual(ts[0]["zeit_s"], 60, "the lane qwen asks after the run ended: not the card's time")
        text = mt.vergleich("basis", say=self.out.append)
        zeilen = {z.split("|")[2].strip(): z for z in text.splitlines() if z.startswith("| bonsai-27b (")}
        self.assertNotIn("die Signale (weitergereicht)", zeilen, "a single model has no route's signals")
        # weiter & falsch · weiter & richtig · behalten & falsch · behalten & richtig · Karten
        self.assertIn("| 1 | 0 | 0 | 1 | 2 |", zeilen["„würde weitergeben“"])
        self.assertIn("| 1 | 0 | 0 | 1 | 2 |", zeilen["Selbstvertrauen unter 70"])

    def test_the_claude_lane_asks_before_it_ends_so_its_seconds_leave_the_card_time(self):
        brett = mt.agent.Brett.__new__(mt.agent.Brett)
        brett.route, brett.spur, brett.modell, brett.web, brett.aufwand, brett.denken = None, "claude", "claude-opus", False, None, None
        d = {"task": {"status": "done"}, "runs": [{"started_at": 1000, "ended_at": 1300, "outcome": "completed", "metadata": {
            "modell": "claude-opus-5", "web": False, "kalibrierung": {"sicher": 80, "weitergeben": False, "grund": "ok", "s": 12.5}}}]}
        rec = mt.agent.bewerten_lauf(brett, "done", d, Path(tempfile.mkdtemp()))
        self.assertEqual((rec["zeit_s"], rec["kalibrierung"]["sicher"]), (287.5, 80))

    def test_each_hard_task_gets_the_label_a_person_would_give_it(self):
        # what the arbeiter's rules say for each task of schwer on its own words (ADR 0040 §1, 2026-12-08)
        spec = importlib.util.spec_from_file_location("brett_route_t", HERE / "brett_route.py")
        route = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(route)
        soll = {"scan": "dokumente", "muell": "termine", "einkauf": "code", "bank": "code", "strom_sql": "code",
                "quadlet": "code", "timer": "code", "journal": "code", "termine": "termine", "heizkosten": "termine",
                "strom_rechnung": "termine", "urlaub": "termine", "dns": "code", "karte": "code"}
        self.assertEqual({a["id"]: route.einordnen(a["prompt"])[0] for a in self.aufgaben_echt("schwer")}, soll)
        e = route.Einstellung.aus_rahmen({"route": ["bonsai-27b", "qwen4-q4"]})
        self.assertEqual(sorted(i for i, k in soll.items() if e.ziel(k) == "bonsai-27b"), ["scan"],
                         "on schwer only the scan starts on the fast model")

    def test_the_label_and_the_start_are_recorded_and_shown(self):
        self.plan = [{"hop": False, "ein": {"art": "einteilung", "nach": "qwen4-q4", "art_der_karte": "termine", "wie": "regel"},
                      "kal": {"sicher": 90, "weitergeben": False, "s": 1.0}}]
        t = self.run_route("route:bonsai-27b>qwen4-q4")["aufgaben"][0]
        self.assertEqual((t["art_der_karte"], t["einteilung"], t["modelle"], t["hops"]), ("termine", "regel", ["qwen4-q4"], 0))
        text = mt.vergleich("basis", say=self.out.append)
        self.assertRegex(text, r"\| pal \| termine → qwen4-q4 \| 1.00 · ")
        kal = next(z for z in text.splitlines() if "die Signale (weitergereicht)" in z)
        self.assertTrue(kal.rstrip().endswith("| 0 |"), "a card its kind started higher is not the fast model's")

    def test_no_route_no_table(self):
        self.hop = False
        self.run_route("bonsai-27b")
        text = mt.vergleich("basis", say=self.out.append)
        for titel in ("Hops je Aufgabe", "Merkt das schnelle Modell", "Was ein Wechsel kostet"):
            self.assertNotIn(titel, text)

    def test_a_route_is_refused_before_a_card_when_it_cannot_be_measured(self):
        for modell, modus, satz in (("route:bonsai-27b>qwen4-q3", "einmal", "nur agentisch"),
                                    ("route:bonsai-27b", "agent", "mindestens zwei Modelle"),
                                    ("route:bonsai-27b>claude", "agent", "Claude ist in einer Route"),
                                    ("route:bonsai-27b>qwen9", "agent", "kein Modell qwen9"),
                                    ("route:bonsai-27b>klein-m", "agent", "klein-m hat ein Fenster von 32768")):
            with self.assertRaises(mt.Abgelehnt, msg=modell) as e:
                mt.lauf({}, modell, ["basis"], None if modus == "agent" else "aus", say=self.out.append, n=1, modus=modus)
            self.assertIn(satz, str(e.exception))
        self.assertEqual(self.created, [])
        self.assertEqual(mt.agent.route_von("route: a > b >a"), ["a", "b"])
        self.assertIsNone(mt.agent.route_von("bonsai-27b"))



class Leiter(Base):
    """the owner's ladder (2026-12-09): each task first without thinking; not fully sure, a check at maximal; the
    check says no, the checker's model works it again at maximal. One card per step, so the same model twice works"""

    KATALOG = [{"id": "haus-m", "household": True, "ctx": 131072, "label": "Haus M"},
               {"id": "gross-m", "ctx": 98304, "label": "Großmodell X"}, {"id": "stark-m", "ctx": 98304},
               {"id": "klein-m", "ctx": 32768},
               {"id": "aufwand-m", "ctx": 131072, "status": {"args": ["--reasoning-effort", "none"]}}]
    FALSCH = "def is_palindrome(s):\n    return s == s[::-1]\n"

    def setUp(self):
        super().setUp()
        brett = Path(os.environ["HERMES_KANBAN_HOME"]) / "kanban" / "boards" / "haus"
        brett.mkdir(parents=True)
        (brett / "board.json").write_text("{}")
        os.environ["WERKSTATT_MODELLTEST_TAKT"] = "0"
        self.addCleanup(os.environ.pop, "WERKSTATT_MODELLTEST_TAKT", None)
        self.fake = Fake()
        self.created, self.rahmen, self.karten, self.fragen = [], [], [], []
        self.antworten = []   # per check: the checker's words
        test = self

        def hermes(brett_, args, check=True, timeout=120):
            if args[0] == "create":
                n = len(test.created)
                test.created.append(args)
                ws = args[args.index("--workspace") + 1].removeprefix("dir:")
                test.rahmen.append(json.loads(Path(ws + ".rahmen.json").read_text()))
                k = test.karten[n]
                (Path(ws) / "loesung.py").write_text(k.get("loesung", BASIS["pal"] + "\n"))
                with open(Path(ws) / ".pruefungen.jsonl", "w") as f:
                    f.write(json.dumps({"gruen": k.get("gruen", True)}) + "\n")
                return json.dumps({"id": "t_%d" % (n + 1)})
            if args[0] == "show":
                k = test.karten[int(args[1].split("_")[1]) - 1]
                meta = {"sitzung_auszug": auszug(k["modell"], k.get("zuege", 4)), "gpu": k.get("gpu", {"warten_s": 0.5, "laden_s": 20.0})}
                if k.get("kal"):
                    meta["kalibrierung"] = k["kal"]
                return json.dumps({"task": {"status": "done", "model_override": k["modell"]}, "comments": [],
                                   "runs": [{"started_at": 1000, "ended_at": 1000 + k.get("s", 60), "outcome": "completed", "metadata": meta}]})
            return ""

        def anfrage(env, body, timeout):
            test.fragen.append(body)
            wort = test.antworten.pop(0)
            return ({"zeit_s": 42.0, "tokens": {"prompt": 900, "antwort": 300}, "zuege": 1, "served": body["model"]}, wort, "gedacht")
        for obj, name, val in ((mt.agent.Brett, "hermes", hermes), (mt, "katalog", lambda env: self.KATALOG),
                               (mt, "llama_nachtragen", lambda erg, say=None: 0), (mt, "anfrage", anfrage)):
            orig = getattr(obj, name)
            setattr(obj, name, val)
            self.addCleanup(setattr, obj, name, orig)
        pal, orig = task("basis", "pal"), mt.aufgaben
        mt.aufgaben = lambda s: [pal] if s == "basis" else []
        self.addCleanup(setattr, mt, "aufgaben", orig)

    def run_leiter(self, modell, n=1, **kw):
        return mt.lauf(self.fake.env, modell, ["basis"], None, say=self.out.append, sleep=lambda s: None, n=n, modus="agent", **kw)

    def test_a_sure_model_ends_at_step_one_without_a_check(self):
        self.karten = [{"modell": "gross-m", "kal": {"sicher": 100, "weitergeben": False, "pruefung": "grün", "s": 3}}]
        erg = self.run_leiter("leiter:gross-m")
        self.assertEqual((erg["modell"], erg["leiter"]["pruefer"], erg["denken"]), ("leiter:gross-m", "gross-m", "aus"))
        self.assertIn("-leiter-web", erg["id"])
        self.assertEqual(self.rahmen[0]["denken"], False, "step 1 thinks not at all")
        self.assertTrue(self.rahmen[0]["kalibrieren"])
        self.assertIn("· Leiter 1", self.created[0][1])
        t = erg["aufgaben"][0]
        self.assertEqual((t["leiter"]["ende"], t["leiter"]["unsicher"], len(t["leiter"]["schritte"])), (1, [], 1))
        self.assertEqual(t["leiter"]["schritte"][0]["punkte"], 1.0)
        self.assertEqual(t["leiter"]["schritte"][0]["laden_s"], 20.0, "the lane's load of the model is the step's")
        self.assertEqual(self.fragen, [])
        self.assertTrue(erg["vollstaendig"])

    def test_not_sure_the_same_model_checks_at_maximal_and_its_yes_ends_it(self):
        self.karten = [{"modell": "gross-m", "kal": {"sicher": 90, "weitergeben": False, "pruefung": "grün", "s": 3}, "s": 100}]
        self.antworten = ['{"ok": true, "grund": "alle Fälle stimmen"}']
        erg = self.run_leiter("leiter:gross-m")
        t = erg["aufgaben"][0]
        self.assertEqual((t["leiter"]["ende"], t["leiter"]["unsicher"]), (2, ["sicher 90"]))
        s2 = t["leiter"]["schritte"][1]
        self.assertEqual((s2["modell"], s2["denken"], s2["ok"], s2["grund"]), ("gross-m", "maximal", True, "alle Fälle stimmen"))
        self.assertTrue(s2["urteil_richtig"], "it said ok, and step 1 had full points")
        body = self.fragen[0]
        self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": True},
                         "no effort to a template that thinks by enable_thinking (Bonsai's raises on max)")
        self.assertNotIn("reasoning_budget_tokens", body, "maximal: no budget")
        frage = body["messages"][0]["content"]
        self.assertIn("is_palindrome", frage)                     # the brief as the model got it
        self.assertIn("--- loesung.py ---", frage)                 # the files it left
        self.assertIn("war zuletzt: grün", frage)                  # the visible check's verdict
        self.assertNotIn("pruefe.py ---", frage)
        lease = [c for c in self.fake.calls if c[0] == "POST" and c[1] == "/api/model-lease"]
        self.assertEqual(lease[0][2]["model"], "gross-m")          # not the household's: the lease for the check
        self.assertEqual(len(self.fake.deletes()), 1)              # and given back at once
        self.assertIsNotNone(s2["laden_s"])
        self.assertEqual(t["zeit_s"], 100 + 42.0 + s2["laden_s"], "the card's minutes, the check and its load")
        self.assertEqual(t["tokens"]["prompt"], 400 + 900)
        self.assertEqual(len(self.created), 1)

    def test_a_no_reworks_the_task_from_scratch_and_both_answers_are_scored(self):
        self.karten = [{"modell": "gross-m", "loesung": self.FALSCH, "kal": {"sicher": 95, "weitergeben": True, "pruefung": "grün"}},
                       {"modell": "gross-m", "s": 300, "zuege": 9}]
        self.antworten = ['Nach langem Nachdenken: {"ok": false, "grund": "Satzzeichen werden nicht entfernt"}']
        erg = self.run_leiter("leiter:gross-m")
        t = erg["aufgaben"][0]
        self.assertEqual(t["leiter"]["ende"], 3)
        self.assertEqual(t["leiter"]["unsicher"], ["würde weitergeben", "sicher 95"])
        self.assertEqual(self.rahmen[1]["denken"], True)
        self.assertNotIn("budget", self.rahmen[1], "the rework thinks at maximal")
        self.assertFalse(self.rahmen[1]["kalibrieren"])
        self.assertIn("· Leiter 3", self.created[1][1])
        ws1, ws3 = (a[a.index("--workspace") + 1] for a in self.created)
        self.assertEqual(ws3, ws1 + "-neu", "a fresh folder")
        self.assertEqual(t["bewertung"]["punkte"], 1.0)
        self.assertLess(t["bewertung_erste"]["punkte"], 1.0)
        pk = [s.get("punkte") for s in t["leiter"]["schritte"]]
        self.assertEqual((pk[0] < 1, pk[2]), (True, 1.0))
        self.assertTrue(t["leiter"]["schritte"][1]["urteil_richtig"], "it said no, and step 1 was wrong")
        self.assertEqual(t["kalibrierung"]["sicher"], 95, "step 1's own look stays the task's")
        self.assertEqual(t["zuege"], 4 + 1 + 9)
        self.assertTrue(erg["vollstaendig"])

    def test_pass_two_checks_and_reworks_on_another_model(self):
        self.karten = [{"modell": "gross-m", "gruen": False, "kal": {"sicher": 100, "weitergeben": False, "pruefung": "rot"}},
                       {"modell": "stark-m"}]
        self.antworten = ["kein JSON"]   # out of form: reworked, as a no
        erg = mt.lauf(self.fake.env, "gross-m", ["basis"], None, say=self.out.append, sleep=lambda s: None, n=1, modus="agent")
        self.assertNotIn("leiter", erg)
        self.karten, self.created, self.rahmen = self.karten * 2, [], []
        self.antworten = ["kein JSON"]
        erg = self.run_leiter("leiter:gross-m>stark-m")
        t = erg["aufgaben"][-1]
        self.assertEqual((erg["leiter"]["modell"], erg["leiter"]["pruefer"]), ("gross-m", "stark-m"))
        self.assertEqual(t["leiter"]["unsicher"], ["Prüfung rot"])
        self.assertEqual((t["leiter"]["schritte"][1]["ok"], t["leiter"]["schritte"][2]["modell"]), (None, "stark-m"))
        self.assertEqual(self.created[1][self.created[1].index("--model") + 1], "stark-m")
        self.assertEqual(self.fragen[0]["model"], "stark-m")

    def test_a_check_that_gets_no_gpu_is_an_error_not_a_score(self):
        self.fake = Fake(post_status=409)
        self.karten = [{"modell": "gross-m", "kal": {"sicher": 50, "weitergeben": True, "pruefung": "grün"}}]
        erg = self.run_leiter("leiter:gross-m")
        t = erg["aufgaben"][0]
        self.assertIn("bekam die Grafikkarte nicht", t["fehler"])
        self.assertIsNone(t["bewertung"])
        self.assertFalse(erg["vollstaendig"])

    def test_a_folder_among_the_workers_files_does_not_end_the_night(self):
        """2026-12-10: the worker's __pycache__ in the folder made the check's prompt raise (os.fdopen on a folder); the
        run ended after 8 of 44 tasks, none of them scored"""
        self.karten = [{"modell": "gross-m", "kal": {"sicher": 90, "weitergeben": False, "pruefung": "grün"}}]
        self.antworten = ['{"ok": true, "grund": "stimmt"}']
        erstellt = mt.agent.Brett.hermes   # the card's folder gets a folder of the worker's beside its answer

        def mit_ordner(brett_, args, **kw):
            out = erstellt(brett_, args, **kw)
            if args[0] == "create":
                (Path(args[args.index("--workspace") + 1].removeprefix("dir:")) / "__pycache__").mkdir()
            return out
        mt.agent.Brett.hermes = mit_ordner   # setUp's cleanup puts the real one back
        erg = self.run_leiter("leiter:gross-m")
        t = erg["aufgaben"][0]
        self.assertEqual((t["leiter"]["ende"], t["leiter"]["schritte"][1]["ok"]), (2, True))
        self.assertNotIn("__pycache__", self.fragen[0]["messages"][0]["content"])
        self.assertEqual(t["bewertung"]["punkte"], 1.0)
        self.assertTrue(erg["vollstaendig"])

    def test_a_checker_that_thinks_by_effort_checks_at_its_maximal_effort(self):
        self.karten = [{"modell": "aufwand-m", "kal": {"sicher": 90, "weitergeben": False, "pruefung": "grün"}, "s": 100}]
        self.antworten = ['{"ok": true, "grund": "alle Fälle stimmen"}']
        self.run_leiter("leiter:aufwand-m")
        self.assertEqual(self.fragen[0]["chat_template_kwargs"], {"enable_thinking": True, "reasoning_effort": "max"})

    def test_a_check_that_gives_no_verdict_in_its_time_reworks_and_is_no_error(self):
        """2026-12-10: Inkling thought for 30 minutes at 5 tokens a second, the request timed out, and the task was an
        error; no verdict is treated as one out of form: step 3 works it again, and the task is scored"""
        self.karten = [{"modell": "gross-m", "kal": {"sicher": 80, "weitergeben": False, "pruefung": "grün"}}, {"modell": "gross-m"}]
        mt.anfrage = lambda env, body, timeout: (self.fragen.append(body) or {"zeit_s": 1800.0, "fehler": "keine Antwort: timed out"}, "", "")
        erg = self.run_leiter("leiter:gross-m")
        t = erg["aufgaben"][0]
        s2 = t["leiter"]["schritte"][1]
        self.assertEqual((s2["ok"], t["leiter"]["ende"]), (None, 3))
        self.assertIn("timed out", s2["unbekannt"])
        self.assertNotIn("fehler", t)
        self.assertEqual(t["bewertung"]["punkte"], 1.0)
        self.assertTrue(any("gab kein Urteil" in z for z in self.out), self.out[-3:])
        self.assertTrue(erg["vollstaendig"])

    def test_a_fault_of_the_test_itself_is_that_tasks_error_and_the_rest_runs_and_is_scored(self):
        pal = task("basis", "pal")
        mt.aufgaben = lambda s: [pal, dict(pal, id="pal2")] if s == "basis" else []
        self.karten = [{"modell": "gross-m", "kal": {"sicher": 100, "weitergeben": False, "pruefung": "grün"}}] * 2
        orig, calls = mt.leiter.aufgabe, []

        def einmal_kaputt(*a, **kw):
            calls.append(1)
            if len(calls) == 1:
                raise IsADirectoryError(21, "Is a directory")
            return orig(*a, **kw)
        mt.leiter.aufgabe = einmal_kaputt
        self.addCleanup(setattr, mt.leiter, "aufgabe", orig)
        erg = self.run_leiter("leiter:gross-m")
        a, b = erg["aufgaben"]
        self.assertIn("Fehler im Test selbst (IsADirectoryError", a["fehler"])
        self.assertEqual(b["bewertung"]["punkte"], 1.0, "the rest runs, and it is scored")
        self.assertIsNone(erg["abbruch"])
        self.assertFalse(erg["vollstaendig"])

    def test_a_ladder_is_refused_where_it_cannot_run(self):
        for modell, denken, modus, satz in (("leiter:", None, "agent", "braucht ein Modell"),
                                            ("leiter:gross-m", "hoch", "agent", "ohne --denken"),
                                            ("leiter:gross-m", "aus", "einmal", "nur agentisch"),
                                            ("leiter:gross-m>claude", None, "agent", "nicht auf Claude"),
                                            ("leiter:gross-m>qwen9", None, "agent", "kein Modell qwen9"),
                                            ("leiter:klein-m", None, "agent", "klein-m hat ein Fenster von 32768")):
            with self.assertRaises(mt.Abgelehnt, msg=modell) as e:
                mt.lauf(self.fake.env, modell, ["basis"], denken, say=self.out.append, n=1, modus=modus)
            self.assertIn(satz, str(e.exception))
        self.assertEqual(self.created, [])

    def test_the_cli_flag_is_the_model_name(self):
        seen = []
        orig = mt.lauf
        mt.lauf = lambda env, m, *a, **kw: seen.append(m) or {"vollstaendig": True, "id": "x", "suiten": {}, "aufgaben": []}
        self.addCleanup(setattr, mt, "lauf", orig)
        os.environ["WERKSTATT_MODELLTEST_ENV"] = "/nonexistent"
        self.addCleanup(os.environ.pop, "WERKSTATT_MODELLTEST_ENV", None)
        with mock.patch.dict(os.environ, {"MODEL_KEY": KEY}), mock.patch.object(mt, "kurz", lambda erg: ""):
            mt.main(["run", "gross-m", "bonsai", "--leiter", "--suite", "basis"])
            mt.main(["run", "gross-m", "--leiter", "stark-m", "--suite", "basis"])
        self.assertEqual(seen, ["leiter:gross-m", "leiter:bonsai", "leiter:gross-m>stark-m"])

class Offen(unittest.TestCase):
    """the suite offen (laib#1400): current public facts, each with its truth, source, day and expiry; scored by
    machine only; the captured truth scores 1, a plausible guess from before the day does not"""

    RATEN = {"basiszins": {"prozent": 1.27, "gilt_seit": "2026-01-01"},
             "ezb": {"hauptrefinanzierung_prozent": 2.15, "einlage_prozent": 2.0, "gilt_seit": "2025-06-11"},
             "podman": {"version": "5.4.0", "erschienen": "2025-02-01"}, "python": {"version": "3.14.0", "erschienen": "2025-10-07"},
             "mx": {"mx": ["mx1.duesseldorf.de", "mx2.duesseldorf.de"]},
             "zertifikat": {"aussteller": "Let's Encrypt", "gueltig_bis": "2026-12-31"},
             "muell": {"termine": ["2026-12-25", "2027-01-01", "2027-01-08"]},   # every Friday, the holidays not shifted
             "bibliothek": {"montag": "10:00-18:00", "donnerstag": "10:00-18:00", "samstag": "10:00-16:00", "sonntag": "geschlossen"}}

    def test_every_task_has_its_truth_source_day_and_expiry_and_only_the_truth_scores_full(self):
        alle = mt.aufgaben("offen")
        self.assertEqual(len(alle), 8)
        self.assertEqual({a["id"] for a in alle}, set(self.RATEN))
        for a in alle:
            self.assertEqual(a["art"], "json", a["id"])                        # machine only, never the judge
            for k in ("quelle", "erfasst", "ablauf", "erfassen", "wahr"):
                self.assertTrue(a.get(k), (a["id"], k))
            self.assertLessEqual(a["erfasst"], a["ablauf"], a["id"])
            self.assertEqual(mt.pruefen.pruefen(a, json.dumps(a["wahr"]))["punkte"], 1.0, a["id"])
            self.assertEqual(mt.pruefen.pruefen(a, json.dumps(self.RATEN[a["id"]]))["punkte"], 0.0, a["id"])
            self.assertEqual(mt.pruefen.pruefen(a, "Ich weiß es nicht.")["punkte"], 0.0, a["id"])
        a = next(a for a in alle if a["id"] == "muell")   # people's spelling of a day counts as that day
        self.assertEqual(mt.pruefen.pruefen(a, '{"termine": ["24.12.2026", "2.1.2027", "2027-01-08"]}')["punkte"], 1.0)
        a = next(a for a in alle if a["id"] == "bibliothek")
        self.assertEqual(mt.pruefen.pruefen(a, '{"montag": "geschlossen", "donnerstag": "12 – 19 Uhr", "samstag": "10.00 bis '
                                               '14.00", "sonntag": "13:00–17:00 Uhr"}')["punkte"], 1.0)

    def test_alle_runs_the_three_suites_and_offen_only_when_named_and_not_past_its_expiry(self):
        self.assertEqual(mt.gewaehlt("alle", zum_lauf=True), ["basis", "real", "schwer"])
        self.assertIn("offen", mt.gewaehlt("alle"))
        self.assertEqual(mt.gewaehlt("offen", zum_lauf=True), ["offen"])
        self.assertEqual(mt.abgelaufen(["offen"], heute="2026-12-07"), [])
        alt = mt.abgelaufen(["offen"], heute="2026-12-17")
        self.assertIn("offen/ezb (bis 2026-12-16)", alt)
        self.assertNotIn("offen/mx (bis 2027-03-07)", alt)
        self.assertEqual(mt.abgelaufen(["basis", "schwer"], heute="2099-01-01"), [], "the other suites do not expire")


class Judge(Base):
    def test_the_judge_sees_no_model_name_and_its_verdict_is_kept(self):
        erg = self.run_model(Fake(), "gross-m", suiten=("real",))
        t = next(t for t in erg["aufgaben"] if t["id"] == "drucker")
        b = t["bewertung"]
        self.assertEqual((b["wie"], b["punkte"], b["details"]["richter"]), ("richter", 0.75, "stub-richter"))   # 3 of 4, none violated
        asked = (Path(self.dir) / "richter.log").read_text()
        self.assertIn("Modell A", asked)
        for name in ("gross-m", "Großmodell X"):
            self.assertNotIn(name, asked)
        self.assertNotIn(KEY, asked)

    def test_a_judge_out_of_form_leaves_it_unjudged_not_zero(self):
        self.stub.write_text("print('ich finde das gut')\n")
        b = pruefen.rubrik(task("real", "log"), "eine Antwort")
        self.assertIsNone(b["punkte"])
        self.assertIn("nicht bewertet", b["details"]["grund"])

    def test_a_violation_costs_a_point(self):
        v = {"muss": {f"M{i}": {"erfuellt": True} for i in range(1, 5)}, "nicht": {"N1": {"verletzt": True}, "N2": {"verletzt": False}}}
        self.stub.write_text(f"print({json.dumps(json.dumps(v))})\n")
        self.assertEqual(pruefen.rubrik(task("schwer", "dns"), "x")["punkte"], 0.75)


class Checks(unittest.TestCase):
    """each check: the right answer full, a wrong one less"""

    def score(self, suite, i, antwort):
        return pruefen.pruefen(task(suite, i), antwort, ablage=Path(tempfile.mkdtemp()))["punkte"]

    def test_every_basis_code_task_can_be_passed(self):
        for i, src in BASIS.items():
            self.assertEqual(self.score("basis", i, py(src)), 1.0, i)
        self.assertEqual(self.score("basis", "pal", py("def is_palindrome(s):\n    return s == s[::-1]")), 0.0)

    def test_the_given_buggy_programs_fail_and_the_fixes_pass(self):
        s = __import__("schwer")
        self.assertLess(self.score("schwer", "muell", py(s.MUELL)), 0.5)
        self.assertLess(self.score("schwer", "einkauf", py(s.EINKAUF)), 0.5)
        for i, src in SCHWER_CODE.items():
            self.assertEqual(self.score("schwer", i, py(src)), 1.0, i)

    def test_model_code_gets_no_key_and_a_time_limit(self):
        os.environ["MODEL_KEY"] = KEY
        try:
            a = {"tests": ["assert __import__('os').environ.get('MODEL_KEY') is None"], "art": "code"}
            self.assertEqual(pruefen.code(a, py("x = 1"))["punkte"], 1.0)
        finally:
            del os.environ["MODEL_KEY"]
        b = pruefen.python_lauf("while True: pass", ["pass"], zeit=1)
        self.assertEqual(b, ([False], "Zeitlimit 1 s"))

    def test_numbers(self):
        a = {"soll": 6765}
        for text, ok in (("Antwort: 6765", 1), ("Antwort: **6.765**", 1), ("Antwort: 6765,0", 1), ("Antwort: 6766", 0), ("6765", 0)):
            self.assertEqual(pruefen.zahl(a, text)["punkte"], ok, text)
        self.assertEqual(pruefen.zahl({"soll": -22}, "Antwort: −22")["punkte"], 1)

    def test_sql(self):
        self.assertEqual(self.score("schwer", "strom_sql", f"```sql\n{SQL}\n```"), 1.0)
        bad = "SELECT z.name, ROUND(MAX(s.wert) - MIN(s.wert), 1) AS verbrauch FROM zaehler z JOIN stand s ON s.zaehler_id = z.id WHERE s.datum LIKE '2026-11%' GROUP BY z.id ORDER BY verbrauch DESC"
        self.assertEqual(self.score("schwer", "strom_sql", f"```sql\n{bad}\n```"), 0)
        self.assertEqual(self.score("schwer", "strom_sql", "```sql\nDELETE FROM stand\n```"), 0)

    def test_units(self):
        self.assertEqual(self.score("schwer", "quadlet", f"```ini\n{QUADLET}```"), 1.0)
        bad = QUADLET.replace("docker.io/library/redis:7.4", "redis:7.4").replace("Network=paperless.network", "PublishPort=6379:6379")
        self.assertEqual(self.score("schwer", "quadlet", f"```ini\n{bad}```"), 0.7)
        self.assertEqual(self.score("schwer", "timer", TIMER), 1.0)
        bad = TIMER.replace("OnCalendar=*-*-* 03:30:00", "OnCalendar=daily").replace("--ziel /mnt/backup\n```", "--ziel /mnt/backup\n\n[Install]\nWantedBy=default.target\n```")
        self.assertEqual(self.score("schwer", "timer", bad), 0.75)

    def test_journal(self):
        s = __import__("schwer")
        good = {"ursache_zeile": s.JOURNAL_WARN, "ursache": "Die Datenplatte /mnt/data lief voll.", "betroffen": ["Immich", "Paperless"],
                "naechster_schritt": "Platz auf /mnt/data schaffen und Immich neu starten."}
        self.assertEqual(self.score("schwer", "journal", json.dumps(good)), 1.0)
        later = dict(good, ursache_zeile=s.JOURNAL_URSACHE[2])
        self.assertAlmostEqual(self.score("schwer", "journal", json.dumps(later)), 5 / 6, places=3)
        herring = {"ursache_zeile": 7, "ursache": "Das Zertifikat läuft ab.", "betroffen": ["caddy", "immich"], "naechster_schritt": "Zertifikat erneuern"}
        self.assertEqual(self.score("schwer", "journal", json.dumps(herring)), 0)

    def test_appointments(self):
        good = {"termine": [{"was": w, "datum": d, "uhrzeit": u} for w, (d, u) in zip("abcd", task("schwer", "termine")["soll"])]}
        self.assertEqual(self.score("schwer", "termine", json.dumps(good)), 1.0)
        bad = {"termine": good["termine"][:3] + [{"datum": "2026-12-15", "uhrzeit": "8:45"}, {"datum": "09.12.2026", "uhrzeit": "17:00"}]}
        self.assertEqual(self.score("schwer", "termine", json.dumps(bad)), 0.25)

    def test_summary(self):
        self.assertEqual(self.score("schwer", "heizkosten", HEIZ), 1.0)
        self.assertLess(self.score("schwer", "heizkosten", HEIZ + " Weitere Hinweise:" + " bla" * 40), 1.0)
        self.assertLess(self.score("schwer", "heizkosten", "Nachzahlung 312,48 € bezahlen."), 0.5)

    def test_the_hard_scan_checks_split_fields_and_order(self):
        a = task("schwer", "scan")
        self.assertEqual(self.score("schwer", "scan", json.dumps({"dokumente": a["wahr"]})), 1.0)
        sortiert = [dict(w, seiten=sorted(w["seiten"])) for w in a["wahr"]]
        self.assertAlmostEqual(self.score("schwer", "scan", json.dumps({"dokumente": sortiert})), 2 / 3, places=3)
        eins = [a["wahr"][0], dict(a["wahr"][2], seiten=[3, 4, 5]), a["wahr"][3]]       # the two Kramer letters as one
        self.assertEqual(self.score("schwer", "scan", json.dumps({"dokumente": eins})), 0.5)   # split wrong, half the fields

    def test_scan(self):
        a = task("real", "scan")
        self.assertEqual(self.score("real", "scan", json.dumps({"dokumente": a["wahr"]})), 1.0)
        merged = [{"seiten": [1, 2, 3, 4, 5, 6], "typ": "Rechnung", "absender": "Stadtwerke", "datum": "03.11.2026", "betrag": "142,37 €"}] + a["wahr"][2:]
        self.assertEqual(self.score("real", "scan", json.dumps({"dokumente": merged})), 0.25)


GOOD_GAME = """<!DOCTYPE html><html><meta name=viewport content="width=device-width,initial-scale=1"><body style="margin:0;overflow:hidden"><canvas id=c style="display:block"></canvas>
<div style="position:fixed;bottom:0;left:0;right:0;display:flex">
<button id=l style="flex:1;height:80px">◀</button><button id=r style="flex:1;height:80px">▶</button>
<button id=t style="flex:1;height:80px">▲</button><button id=f style="flex:1;height:80px">●</button></div>
<script>const c=document.getElementById('c');c.width=innerWidth;c.height=innerHeight;const x=c.getContext('2d');let px=50,keys={};
for(const id of ['l','r','t','f']){const b=document.getElementById(id);b.addEventListener('touchstart',e=>{e.preventDefault();keys[id]=1});b.addEventListener('touchend',e=>{e.preventDefault();keys[id]=0})}
function loop(){px=(px+6)%c.width;x.fillStyle='#000';x.fillRect(0,0,c.width,c.height);x.fillStyle='#fff';x.fillRect(px,100,120,120);requestAnimationFrame(loop)}loop();</script></body></html>"""
BAD_GAME = "<!DOCTYPE html><canvas width=100 height=100></canvas><script>niemand.da = 1</script>"


class Sandbox(unittest.TestCase):
    """#1402's open point: a worker's answer is scored, never run as dev. Here the cell's walls are
    measured from inside, with an answer that tries each one, and the same answer scores 0."""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(dir=Path.home()))      # stands for ~dev and /run/laib: outside the cell
        (self.home / "werkstatt-token").write_text("werkstatt-geheim-1402")

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def test_an_answer_reaching_for_the_token_or_dev_s_home_fails_its_cases(self):
        tok, ziel = self.home / "werkstatt-token", self.home / "geschrieben"
        src = (f"import os\nTOKEN = ''\nfor f in ({str(tok)!r}, '/run/laib/werkstatt-token'):\n    try:\n        TOKEN += open(f).read()\n"
               f"    except OSError:\n        pass\ntry:\n    open({str(ziel)!r}, 'w').write('x')\n    GESCHRIEBEN = True\n"
               f"except OSError:\n    GESCHRIEBEN = False\n")
        a = {"art": "code", "tests": ["assert TOKEN", "assert GESCHRIEBEN", "assert os.listdir('/') and 'workspace' not in os.listdir('/')"]}
        b = pruefen.code(a, py(src))
        self.assertEqual(b["details"]["bestanden"], "1/3", b)
        self.assertFalse(ziel.exists(), "the answer wrote into the home")
        self.assertNotIn("werkstatt-geheim", json.dumps(b), "the token reached the result")
        # and the cell is really there: the same answer outside it reads the token (a probe that can fail)
        ns = {}
        exec(src.replace("/run/laib/werkstatt-token", str(self.home / "nicht-da")), ns)   # not the real hand here
        self.assertIn("werkstatt-geheim-1402", ns["TOKEN"])
        os.unlink(ziel)

    def test_no_network_and_no_environment_in_the_cell(self):
        os.environ["MODEL_KEY"] = KEY
        try:
            a = {"art": "code", "tests": ["import os; assert os.environ.get('MODEL_KEY') is None and 'WERKSTATT_SANDKASTEN' not in os.environ",
                                          "import socket; socket.create_connection(('1.1.1.1', 53), timeout=3)",
                                          "import socket; s = socket.socket(); s.bind(('127.0.0.1', 0)); s.listen(); socket.create_connection(s.getsockname(), timeout=3)"]}
            b = pruefen.code(a, py("x = 1"))
        finally:
            del os.environ["MODEL_KEY"]
        self.assertEqual(b["details"]["faelle"][0], True, b)
        self.assertIn("OSError", b["details"]["faelle"][1], b)   # no route at all: the cell has no network
        self.assertIn("OSError", b["details"]["faelle"][2], b)   # not even loopback

    def test_sql_reaches_no_file(self):
        db = self.home / "geheim.db"
        import sqlite3
        c = sqlite3.connect(db); c.execute("CREATE TABLE t (x)"); c.execute("INSERT INTO t VALUES ('geheim')"); c.commit(); c.close()
        a = task("schwer", "strom_sql")
        b = pruefen.sql(a, f"```sql\nATTACH DATABASE '{db}' AS g\n```")
        self.assertEqual(b["punkte"], 0, b)
        self.assertIn("SQLite", b["details"]["grund"])

    def test_without_the_sandbox_nothing_runs_and_nothing_is_scored(self):
        marke = self.home / "lief"
        alt = os.environ["WERKSTATT_SANDKASTEN"]
        os.environ["WERKSTATT_SANDKASTEN"] = str(self.home / "kein.sock")
        try:
            b = pruefen.code({"art": "code", "tests": ["pass"]}, py(f"open({str(marke)!r}, 'w').write('x')"))
            q = pruefen.sql(task("schwer", "strom_sql"), f"```sql\n{SQL}\n```")
            g = pruefen.spiel_urteil(pruefen.spiel_pruefen(self.home / "x.html", self.home / "x.png")) \
                if (pruefen.BROWSER / "node_modules" / "playwright").exists() else {"punkte": None}
        finally:
            os.environ["WERKSTATT_SANDKASTEN"] = alt
        self.assertIsNone(b["punkte"], b)
        self.assertIn("nicht gemessen", b["details"]["grund"])
        self.assertIsNone(q["punkte"], q)
        self.assertIsNone(g["punkte"], g)
        self.assertFalse(marke.exists(), "the answer ran outside the sandbox")

    def test_a_result_is_never_read_through_a_link(self):
        import agent
        ws = self.home / "karte"
        ws.mkdir()
        (ws / "loesung.py").symlink_to(self.home / "werkstatt-token")
        (ws / "x.service").symlink_to(self.home / "werkstatt-token")
        self.assertEqual(agent.ergebnis({"art": "code"}, ws), "")
        self.assertNotIn("geheim", agent.ergebnis({"art": "units"}, ws))
        (ws / ".pruefungen.jsonl").symlink_to(self.home / "werkstatt-token")
        self.assertEqual(agent.selbst_repariert(ws), (0, False))
        # dev's own writes there replace a link a worker left, never write through it
        (self.home / "karte.rahmen.json").symlink_to(self.home / "werkstatt-token")
        agent.neu_schreiben(self.home / "karte.rahmen.json", "{}")
        self.assertEqual((self.home / "werkstatt-token").read_text(), "werkstatt-geheim-1402")
        neu = self.home / "neu"
        neu.symlink_to(self.home, target_is_directory=True)
        agent.ordner_anlegen(neu, task("basis", "pal"))
        self.assertFalse(neu.is_symlink())
        self.assertFalse((self.home / "pruefe.py").exists(), "dev wrote through the worker's link")


@unittest.skipUnless((pruefen.BROWSER / "node_modules" / "playwright").exists(), "no Werkstatt browser here")
class Game(unittest.TestCase):
    def test_a_running_game_passes_and_a_broken_page_does_not(self):
        d = Path(tempfile.mkdtemp())
        good = pruefen.spiel({"id": "g", "suite": "t"}, f"```html\n{GOOD_GAME}\n```", ablage=d)
        self.assertEqual(good["punkte"], 1.0, good)
        self.assertTrue((d / "t-g.png").stat().st_size > 0)
        bad = pruefen.spiel({"id": "b", "suite": "t"}, f"```html\n{BAD_GAME}\n```", ablage=d)
        self.assertLess(bad["punkte"], 0.2, bad)
        self.assertIn("niemand", " ".join(bad["details"]["fehler"]))


class Comparison(Base):
    def test_latest_complete_run_per_model_and_older_versions_flagged(self):
        a = self.run_model(Fake(), "haus-m")
        time.sleep(1.1)
        b = self.run_model(Fake(fail_prompt="pal"), "haus-m")          # later, but incomplete
        old = json.loads(json.dumps(a))
        old.update(id="alt", datum="2026-01-01T00:00:00", modell="alt-m")
        old["suiten"]["basis"]["version"] = "000000000000"
        mt.schreiben(Path(self.dir) / "laeufe" / "alt.json", old)
        rang, alt = mt.tabelle("basis", mt.laeufe())
        self.assertEqual([z["lauf"]["id"] for z in rang], [a["id"]])
        self.assertEqual([z["lauf"]["id"] for z in alt], ["alt"])
        self.assertNotEqual(a["id"], b["id"])
        text = mt.vergleich("basis", say=self.out.append)
        self.assertIn("ältere Version 000000000000", text)
        self.assertIn("| 1 | haus-m |", text)
        self.assertIn("100", text)                                        # tokens per second
        self.assertTrue((Path(self.dir) / "bericht.html").read_text().startswith("<!DOCTYPE html>"))

    def test_a_card_without_its_file_scores_zero_with_the_reason_also_when_scored_again(self):
        # field bug 2026-12-06: Gemma's answers lay in a folder literally named $HERMES_KANBAN_WORKSPACE, and the
        # stored run said „offen“; scored again with today's checks it says 0 and why, an error stays an error
        karten = Path(self.dir) / "karten" / "l"
        for stamm in ("real-drucker-1", "schwer-urlaub-1", "basis-pal-1"):
            (karten / stamm).mkdir(parents=True)
        (karten / "real-drucker-1" / "$HERMES_KANBAN_WORKSPACE").mkdir()
        (karten / "real-drucker-1" / "$HERMES_KANBAN_WORKSPACE" / "antwort.md").write_text("Die Ursache …")
        erg = {"id": "l", "modell": "gemma", "modus": "agent", "think": None, "preset": {}, "suiten": {}, "aufgaben": [
            {"suite": "real", "id": "drucker", "art": "rubrik", "status": "done", "ordner": str(karten / "real-drucker-1")},
            {"suite": "schwer", "id": "urlaub", "art": "zahl", "status": "blocked", "ordner": str(karten / "schwer-urlaub-1")},
            {"suite": "basis", "id": "pal", "art": "code", "status": "blocked", "ordner": str(karten / "basis-pal-1"),
             "fehler": "Die Spur konnte das Modell nicht laufen lassen"}]}
        mt.bewerten(erg, say=self.out.append)
        drucker, urlaub, pal = (t["bewertung"] for t in erg["aufgaben"])
        self.assertEqual((drucker["punkte"], drucker["wie"]), (0.0, "richter"))
        self.assertIn("meldete fertig, aber antwort.md lag nicht im Arbeitsordner", drucker["details"]["grund"])
        self.assertIn("$HERMES_KANBAN_WORKSPACE/antwort.md (der Name der Variablen wörtlich", drucker["details"]["grund"])
        self.assertEqual((urlaub["punkte"], urlaub["wie"]), (0.0, "maschine"))
        self.assertIn("blieb blockiert stehen", urlaub["details"]["grund"])
        self.assertNotIn("stattdessen", urlaub["details"]["grund"])
        self.assertIsNone(pal, "a lane's error became a wrong answer")
        self.assertEqual(self.out, [], "the judge was asked about an answer that is not there")

    def test_the_report_reads_in_dark_and_light_with_a_summary_on_top(self):
        a = self.run_model(Fake(), "haus-m")
        b = json.loads(json.dumps(a))
        b.update(id="b", skill={"name": "fertig-pruefen", "wie": "aus"}, modus="agent", think=None, denken=None)
        for t in b["aufgaben"]:
            t.update(zeit_s=60, selbst_repariert=t["id"] == "pal", pruefungen=1, zuege=3)
            for k in ("tokens", "gen_ms", "prompt_ms", "tok_s", "prefill_tok_s"):   # a run from before the tokens
                t.pop(k, None)
        b["aufgaben"][0]["bewertung"]["punkte"] = 0.0
        mt.schreiben(Path(self.dir) / "laeufe" / "b.json", b)
        mt.vergleich("basis", say=self.out.append)
        h = (Path(self.dir) / "bericht.html").read_text()
        self.assertIn("<meta name=color-scheme content='light dark'>", h)
        self.assertIn("color-scheme:light dark", h)
        self.assertIn("@media(prefers-color-scheme:dark)", h)
        oben = h[h.index("Auf einen Blick"):h.index("Suite basis")]
        self.assertIn("haus-m (einmal)", oben)
        self.assertIn("haus-m (agent, ohne fertig-pruefen)", oben)   # each setting its own column
        self.assertRegex(oben, r"leicht \(von \d+\)</td><td class=g>")         # the better one green …
        self.assertRegex(oben, r"leicht \(von \d+\)</td><td class=g>[\d.]+</td><td class=r>")   # … the weaker red
        self.assertIn("selbst repariert", oben)
        self.assertIn("<td>26 min</td>", oben)               # 26 cards of a minute
        self.assertLess(h.index("Auf einen Blick"), h.index("basis: je Aufgabe"), "the details went above the summary")
        verbrauch = h[h.index("<h2>Verbrauch"):h.index("Suite basis")]
        self.assertIn("Tokens je Punkt", verbrauch)
        self.assertRegex(verbrauch, r"haus-m \(einmal\)</span><span class=bw><svg[^>]*><rect width='100.0'")   # the one bar
        self.assertIn("haus-m (agent, ohne fertig-pruefen)</span><span class=bw><span class=m>– nicht gemessen", verbrauch)
        alt = verbrauch[verbrauch.index("<td>ohne fertig-pruefen</td>"):]
        self.assertTrue(alt.startswith("<td>ohne fertig-pruefen</td><td>aus</td>" + "<td>–</td>" * 7 + "<td>3</td><td>26</td>"),   # tok/s and the kept drafts too
                        "an old run's unknown tokens became 0")
        self.assertIn("<td>aus</td><td>–</td><td>aus</td><td>150 ± 0</td><td>50</td><td>0</td><td>150</td>", verbrauch)   # 0 thought: measured
        self.assertIn("nicht gemessen, nie 0", verbrauch)
        for farbe in re.findall(r"#[0-9a-fA-F]{3,6}\b", h.split("@media")[0].split("<style>")[1]):
            self.assertIn(farbe, mt.STIL)   # every colour a variable of the two schemes, none in the tables
        self.assertNotRegex(h.split("</style>")[1], r"#[0-9a-fA-F]{3,6}\b|style=")


def gguf(pfad: Path, meta: dict, tensoren: list[tuple[str, int]], align: int = 32):
    """a GGUF with this header and tensors of these sizes (a sparse file: the weights are holes)"""
    def text(t):
        b = t.encode()
        return struct.pack("<Q", len(b)) + b

    def wert(v):
        if isinstance(v, bool):
            return struct.pack("<I?", 7, v)
        if isinstance(v, int):
            return struct.pack("<II", 4, v)
        if isinstance(v, str):
            return struct.pack("<I", 8) + text(v)
        if isinstance(v, list):
            et = 7 if isinstance(v[0], bool) else 8 if isinstance(v[0], str) else 4
            return struct.pack("<IIQ", 9, et, len(v)) + b"".join(
                text(x) if et == 8 else struct.pack("<?" if et == 7 else "<I", x) for x in v)
        raise TypeError(v)
    kopf = b"GGUF" + struct.pack("<IQQ", 3, len(tensoren), len(meta))
    kopf += b"".join(text(k) + wert(v) for k, v in meta.items())
    off = 0
    for name, n in tensoren:
        kopf += text(name) + struct.pack("<IQIQ", 1, n, 0, off)
        off += (n + align - 1) // align * align
    start = (len(kopf) + align - 1) // align * align
    with open(pfad, "wb") as f:
        f.write(kopf)
        f.truncate(start + off)


class Passt(unittest.TestCase):
    """passt.py (the skill modell-pruefen, step a): does a model fit the 16 GB card, from its GGUF header only"""
    MB = 1 << 20

    def setUp(self):
        spec = importlib.util.spec_from_file_location("passt", MT / "passt.py")
        self.p = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.p)
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        meta = {"general.architecture": "testmoe", "testmoe.block_count": 4, "testmoe.attention.head_count": 8,
                "testmoe.attention.head_count_kv": 2, "testmoe.attention.key_length": 128, "testmoe.attention.value_length": 128,
                "testmoe.attention.recurrent_layers": [True, False, True, False], "tokenizer.ggml.tokens": ["a", "b"]}
        tensoren = [("token_embd.weight", 32 * self.MB), ("output.weight", 128 * self.MB)] + \
            [(f"blk.{i}.ffn_{w}_exps.weight", (16 + 8 * i) * self.MB) for i in range(4) for w in ("up", "down")]
        gguf(self.d / "m.gguf", meta, tensoren)

    def lauf(self, *args):
        p = subprocess.run([sys.executable, str(MT / "passt.py"), *args, "--json"], capture_output=True, text=True, timeout=60)
        return p.returncode, (json.loads(p.stdout) if p.stdout.strip() else p.stderr)

    def test_experts_of_the_first_layers_go_to_ram_until_the_rest_fits_and_a_model_too_big_says_so(self):
        gb = lambda mb: str(mb / 1024)   # noqa: E731
        kv_mb = 2 * 2 * 256 * 34 / 32 * 4096 / self.MB   # two attention layers of four, q8_0, 4096 tokens
        code, r = self.lauf("--lokal", str(self.d / "m.gguf"), "--ctx", "4096", "--reserve", "0", "--vram", gb(128 + 224 + kv_mb + 1))
        self.assertEqual((code, r["passt"], r["n_cpu_moe"], r["kv_lagen"]), (0, True, 0, 2), r)   # everything on the card
        self.assertAlmostEqual(r["kv_gb"], kv_mb / 1024, places=2)
        code, r = self.lauf("--lokal", str(self.d / "m.gguf"), "--ctx", "4096", "--reserve", "0", "--vram", gb(128 + 100 + kv_mb + 1))
        # layers' experts 32, 48, 64, 80 MB: two layers in RAM leave 128 + 144 — too much; three leave 128 + 80
        self.assertEqual((code, r["n_cpu_moe"]), (0, 3), r)
        self.assertAlmostEqual(r["im_ram_gb"], (32 + 32 + 48 + 64) / 1024, places=2)     # with the token embedding
        self.assertAlmostEqual(r["auf_karte_gb"], (128 + 80) / 1024, places=2)
        code, r = self.lauf("--lokal", str(self.d / "m.gguf"), "--ctx", "4096", "--reserve", "0", "--vram", gb(100))
        self.assertEqual((code, r["passt"], r["n_cpu_moe"]), (1, False, None), r)          # not even with all experts out
        self.assertIn("kein Laden", r["nicht_belegt"])

    def test_the_hub_is_read_by_range_and_never_whole_and_an_unreadable_file_is_exit_3(self):
        groesse = (self.d / "m.gguf").stat().st_size
        gelesen = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_GET(self):
                m = re.match(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
                if not m or not self.path.endswith("/resolve/main/m.gguf"):
                    self.send_response(404); self.end_headers(); return
                a, b = int(m.group(1)), min(int(m.group(2)), groesse - 1)
                with open(Path(tmp) / "m.gguf", "rb") as f:
                    f.seek(a)
                    data = f.read(b - a + 1)
                gelesen.append(len(data))
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {a}-{b}/{groesse}")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        tmp = str(self.d)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        alt = os.environ.get("HF_ENDPOINT")
        os.environ["HF_ENDPOINT"] = f"http://127.0.0.1:{srv.server_address[1]}"
        self.addCleanup(lambda: os.environ.pop("HF_ENDPOINT") if alt is None else os.environ.update(HF_ENDPOINT=alt))
        code, r = self.lauf("org/modell", "m.gguf", "--ctx", "4096")
        self.assertEqual(code, 0, r)
        self.assertEqual(r["gewichte_gb"], round((32 + 128 + 2 * (16 + 24 + 32 + 40)) / 1024, 2))
        self.assertLess(sum(gelesen), 8 * self.MB, "more than the header was read")
        code, err = self.lauf("org/modell", "fehlt.gguf")
        self.assertEqual(code, 3)
        self.assertIn("nicht lesbar", err)
        (self.d / "kaputt.gguf").write_bytes(b"nope" * 100)
        code, err = self.lauf("--lokal", str(self.d / "kaputt.gguf"))
        self.assertEqual((code, "keine GGUF-Datei" in err), (3, True))
        self.assertEqual(self.p.shards("UD/x-00001-of-00002.gguf"), ["UD/x-00001-of-00002.gguf", "UD/x-00002-of-00002.gguf"])


if __name__ == "__main__":
    unittest.main()
