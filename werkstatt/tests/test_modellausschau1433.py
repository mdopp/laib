"""laib#1433: the Modellausschau — the fit, the diff, no card when nothing is new, only the allowed sources."""
import importlib.util, json, subprocess, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
ORDNER = HERE.parent / "skills" / "modellausschau"   # laib's skills/, wer: werkstatt (ADR 0039, Addendum 3)
spec = importlib.util.spec_from_file_location("modellausschau", ORDNER / "run.py")
ma = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ma)

GIB = 1 << 30
JETZT = datetime(2026, 12, 7, 7, 0, tzinfo=timezone.utc)

# a Qwen-like MoE: 40 layers, every 4th full attention, 2 KV heads of 256, 128 experts
MOE_CFG = {"num_hidden_layers": 40, "num_attention_heads": 16, "num_key_value_heads": 2, "head_dim": 256, "hidden_size": 2048,
           "full_attention_interval": 4, "num_experts": 128, "moe_intermediate_size": 512}
PRESETS = {"household": "qwen3.6-35b-a3b", "presets": [
    {"alias": "qwen3.6-35b-a3b", "repo": "unsloth/Qwen3.6-35B-A3B-GGUF", "file": "Qwen3.6-35B-A3B-UD-IQ3_XXS.gguf", "ctx": 131072, "cacheK": "q8_0", "cacheV": "q8_0"},
    {"alias": "gemma-4-12b", "repo": "ggml-org/gemma-4-12B-it-GGUF", "file": "gemma-4-12B-it-Q4_0.gguf", "ctx": 131072}]}


def gguf(*dateien):
    return [{"type": "file", "path": p, "size": 100, "lfs": {"size": int(g * GIB)}} for p, g in dateien]


def web(neu_datum="2026-12-03T10:00:00.000Z"):
    """Hugging Face and GitHub as fixtures: a new Qwen 4.1 GGUF repo, the household's repo, two engines"""
    return {
        "https://huggingface.co/api/models?author=unsloth&sort=createdAt&direction=-1&limit=50": [
            {"id": "unsloth/Qwen4.1-35B-A3B-GGUF", "createdAt": neu_datum},
            {"id": "unsloth/Llama-5-8B-GGUF", "createdAt": neu_datum},          # not a family of the box
            {"id": "unsloth/Qwen4.1-35B-A3B-MLX-4bit", "createdAt": neu_datum},  # Apple's format
            {"id": "unsloth/Qwen4-35B-A3B-GGUF", "createdAt": "2026-10-01T00:00:00.000Z"}],   # older than the window
        "https://huggingface.co/api/models/unsloth/Qwen4.1-35B-A3B-GGUF": {"createdAt": neu_datum, "gguf": {"total": 35 * 10**9},
                                                                           "cardData": {"base_model": "Qwen/Qwen4.1-35B-A3B"}},
        "https://huggingface.co/api/models/unsloth/Qwen4.1-35B-A3B-GGUF/tree/main?recursive=true": gguf(
            ("Qwen4.1-35B-A3B-UD-IQ2_XXS.gguf", 9.5),
            ("UD-Q4_K_XL/Qwen4.1-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf", 11.0),
            ("UD-Q4_K_XL/Qwen4.1-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf", 9.0),
            ("BF16/Qwen4.1-35B-A3B-BF16-00001-of-00002.gguf", 40.0),
            ("BF16/Qwen4.1-35B-A3B-BF16-00002-of-00002.gguf", 30.0),
            ("mtp-Qwen4.1-35B-A3B-Q8_0.gguf", 0.4), ("mmproj-F16.gguf", 0.9)),
        "https://huggingface.co/Qwen/Qwen4.1-35B-A3B/raw/main/config.json": MOE_CFG,
        "https://huggingface.co/api/models/unsloth/Qwen3.6-35B-A3B-GGUF": {"gguf": {"total": 35 * 10**9}, "cardData": {"base_model": "Qwen/Qwen3.6-35B-A3B"}},
        "https://huggingface.co/api/models/unsloth/Qwen3.6-35B-A3B-GGUF/tree/main?recursive=true": gguf(("Qwen3.6-35B-A3B-UD-IQ3_XXS.gguf", 12.0)),
        "https://huggingface.co/Qwen/Qwen3.6-35B-A3B/raw/main/config.json": MOE_CFG,
        "https://huggingface.co/unsloth/Qwen4.1-35B-A3B-GGUF/raw/main/README.md": "# Qwen4.1 GGUF\ntemperature=0.7",
        "https://huggingface.co/Qwen/Qwen4.1-35B-A3B/raw/main/README.md": "# Qwen4.1\nenable_thinking",
        ma.Q["trend"]["url"]: [{"id": "someone/Wunder-7B", "likes": 900, "createdAt": neu_datum}],
        "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=15": [
            {"tag_name": "b13001", "published_at": "2026-12-05T00:00:00Z", "name": "b13001", "body": "server: MTP for qwen4 moe", "html_url": "https://github.com/ggml-org/llama.cpp/releases/tag/b13001"},
            {"tag_name": "b13000", "published_at": "2026-12-04T00:00:00Z", "name": "b13000", "body": "ci: fix", "html_url": "x"}],
        "https://api.github.com/repos/vllm-project/vllm/releases?per_page=15": [
            {"tag_name": "v0.30.0", "published_at": "2026-12-02T00:00:00Z", "name": "v0.30.0", "body": "FP8 and EAGLE drafters", "html_url": "y"}],
    }


class Netz:
    """holen against the fixtures; every address it is asked for must pass erlaubt(), as the real one"""
    def __init__(self, daten):
        self.daten, self.gefragt = daten, []

    def __call__(self, url, roh=False):
        self.gefragt.append(url)
        if not ma.erlaubt(url):
            raise ma.NichtErlaubt(url)
        if url not in self.daten:
            raise OSError("404 " + url)
        return self.daten[url]


class Brett:
    def __init__(self):
        self.karten, self.anhaenge = {}, {}

    def __call__(self, *args):
        if args[0] == "create":
            key = args[args.index("--idempotency-key") + 1]
            self.karten.setdefault(key, {"id": "t_%d" % len(self.karten), "title": args[1], "body": args[args.index("--body") + 1],
                                         "assignee": args[args.index("--assignee") + 1]})
            return json.dumps(self.karten[key])
        if args[0] == "attachments":
            return json.dumps([{"filename": n} for n in self.anhaenge.get(args[1], {})])
        if args[0] == "attach":
            self.anhaenge.setdefault(args[1], {})[Path(args[2]).name] = Path(args[2]).read_text()
        return ""


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        ma.STATE = Path(self.tmp.name) / "state.json"
        ma.BERICHT = Path(self.tmp.name) / "bericht.md"
        self.presets = json.loads(json.dumps(PRESETS))
        self.notizen = []

    def tearDown(self):
        self.tmp.cleanup()

    def lauf(self, netz, brett=None):
        return ma.durchgang(JETZT, holen=netz, hermes=brett or Brett(), notiz=self.notizen.append, presets=lambda: self.presets)


class Passung(Grund):
    def test_kv_cache_counts_only_full_attention_layers(self):
        # 10 full layers × 131072 tokens × 2 heads × 256 × (K q8_0 + V q8_0)
        self.assertEqual(ma.kv_bytes(MOE_CFG, 131072, "q8_0", "q8_0"), int(10 * 131072 * 2 * 256 * 2 * 34 / 32))
        sliding = {"num_hidden_layers": 4, "num_attention_heads": 8, "num_key_value_heads": 4, "head_dim": 128, "sliding_window": 1024,
                   "layer_types": ["sliding_attention"] * 3 + ["full_attention"]}
        self.assertEqual(ma.kv_bytes({"text_config": sliding}, 8192, "f16", "f16"), (8192 + 3 * 1024) * 4 * 128 * 4)
        self.assertIsNone(ma.kv_bytes({}, 8192, "f16", "f16"))

    def test_fit_on_fixture_gguf_sizes(self):
        m = ma.modell("unsloth/Qwen4.1-35B-A3B-GGUF", PRESETS, Netz(web()))
        f = m["formate"]
        self.assertEqual(sorted(f), ["GGUF BF16", "GGUF UD-IQ2_XXS", "GGUF UD-Q4_K_XL"])   # shards summed, drafter and mmproj apart
        self.assertEqual(f["GGUF UD-Q4_K_XL"]["gewichte_gib"], 20.0)
        self.assertEqual(f["GGUF UD-IQ2_XXS"]["passt"], "ganz im VRAM")
        self.assertEqual(f["GGUF UD-Q4_K_XL"]["passt"], "mit CPU-MoE-Offload")
        self.assertGreater(f["GGUF UD-Q4_K_XL"]["experten_im_ram_gib"], 4)
        self.assertTrue(f["GGUF BF16"]["passt"].startswith("nein"))
        self.assertEqual(m["kontext"]["ctx"], 131072)   # the family's preset ctx
        self.assertEqual(m["drafter_mmproj"], ["mtp-Qwen4.1-35B-A3B-Q8_0.gguf", "mmproj-F16.gguf"])
        self.assertTrue(all(x["geschaetzt"] for x in f.values()))
        self.assertIn("GGUF", f["GGUF UD-IQ2_XXS"]["ada"])

    def test_exl3_by_bitrate_and_no_calibration_files(self):
        d = web()
        d["https://huggingface.co/api/models/turboderp/Qwen4.1-35B-A3B-exl3"] = {"cardData": {"base_model": "Qwen/Qwen4.1-35B-A3B"}}
        d["https://huggingface.co/api/models/turboderp/Qwen4.1-35B-A3B-exl3/tree/main?recursive=true"] = [
            {"path": "cal_trace.json", "size": 11 << 20}, {"path": "model.safetensors", "size": 3 << 30}]
        d["https://huggingface.co/api/models/Qwen/Qwen4.1-35B-A3B"] = {"safetensors": {"total": 32 * 10**9}}
        d["https://huggingface.co/api/models/turboderp/Qwen4.1-35B-A3B-exl3/refs"] = {"branches": [{"name": "main"}, {"name": "3.5bpw_h6"}]}
        f = ma.modell("turboderp/Qwen4.1-35B-A3B-exl3", PRESETS, Netz(d))["formate"]
        self.assertEqual(list(f), ["EXL3 3.5bpw"], "the main branch's files are no quant")
        self.assertEqual(f["EXL3 3.5bpw"]["gewichte_gib"], round(32 * 10**9 * 3.5 / 8 / GIB, 2))
        self.assertEqual(ma.formate([{"path": "imatrix-x.gguf", "size": 1}], "a/b-GGUF"), ({}, []))

    def test_red_proof_a_dense_model_gets_no_offload(self):
        # the same 20 GiB without experts: offload must not rescue it
        self.assertEqual(ma.passt(20 * GIB, 2 * GIB, None)["passt"], "nein")
        self.assertEqual(ma.passt(20 * GIB, 2 * GIB, 0.9)["passt"], "mit CPU-MoE-Offload")
        self.assertEqual(ma.passt(20 * GIB, 2 * GIB, 0.9, offload=False)["passt"], "nein", "no expert offload outside GGUF")
        self.assertEqual(ma.passt(14 * GIB, 0, None)["passt"], "ganz im VRAM")
        self.assertEqual(ma.passt(15 * GIB, 0, None)["passt"], "nein")   # 16380 MiB minus reserve and buffers

    def test_beside_the_household_model(self):
        self.assertTrue(ma.passt(1 * GIB, 0, None, haushalt=12 * GIB)["neben_haushaltsmodell"])
        self.assertFalse(ma.passt(4 * GIB, 0, None, haushalt=12 * GIB)["neben_haushaltsmodell"])

    def test_ada_and_fp4(self):
        self.assertTrue(ma.ada("safetensors NVFP4").startswith("nicht nativ"))
        self.assertTrue(ma.ada("safetensors FP8").startswith("ja"))
        self.assertTrue(ma.ada("GGUF UD-IQ3_XXS").startswith("ja"))


class Diff(Grund):
    def test_a_new_model_that_fits_lays_one_card(self):
        # Ablauf L-113
        brett, netz = Brett(), Netz(web())
        out = self.lauf(netz, brett)
        self.assertEqual(len(brett.karten), 1)
        karte = next(iter(brett.karten.values()))
        self.assertEqual(karte["assignee"], "claude")
        self.assertIn("wahl:", karte["body"])
        self.assertIn("Qwen4.1-35B-A3B", karte["body"])
        anh = brett.anhaenge[karte["id"]]
        self.assertIn("fakten.json", anh)
        self.assertIn("modellkarte-Qwen--Qwen4.1-35B-A3B.md", anh)
        f = json.loads(anh["fakten.json"])
        self.assertEqual([m["id"] for m in f["modelle"]], ["unsloth/Qwen4.1-35B-A3B-GGUF"])   # Llama and the old Qwen 4 left out
        self.assertEqual(f["haushalt_gib"], round((12 * GIB + ma.kv_bytes(MOE_CFG, 131072, "q8_0", "q8_0") + 700 * (1 << 20)) / GIB, 2))
        self.assertIn("nicht_belegt", f["messung"])
        self.assertTrue(any("llama.cpp b13001: MTP" in g for g in out["gruende"]))
        self.assertTrue(any(e["name"] == "Basalt" and e["ada"] == "nein" for e in f["engines"]))
        self.assertEqual(len(self.notizen), 1)

    def test_a_repo_the_presets_use_is_no_news(self):
        self.presets["presets"].append({"alias": "qwen4.1", "repo": "unsloth/Qwen4.1-35B-A3B-GGUF", "file": "x-UD-IQ2_XXS.gguf", "ctx": 98304})
        out = self.lauf(Netz(web()))
        self.assertFalse(any("Qwen4.1" in g for g in out["gruende"]), out["gruende"])

    def test_only_new_things_the_second_week(self):
        self.lauf(Netz(web()))
        st = json.loads(ma.STATE.read_text())
        self.assertIn("unsloth/Qwen4.1-35B-A3B-GGUF", st["modelle"])
        self.assertIn("b13001", st["engines"]["llama.cpp"])
        brett = Brett()
        self.notizen.clear()
        out = self.lauf(Netz(web()), brett)
        self.assertEqual(brett.karten, {}, "the same things again lay no card")
        self.assertEqual(out["gruende"], [])
        self.assertEqual(len(self.notizen), 1)
        self.assertIn("nichts Neues", self.notizen[0])

    def test_no_card_when_nothing_is_new(self):
        # Ablauf L-113: nothing new, only the note
        d = web(neu_datum="2026-10-01T00:00:00.000Z")   # everything older than the window
        for u in list(d):
            if "releases" in u:
                d[u] = []
        brett = Brett()
        out = self.lauf(Netz(d), brett)
        self.assertEqual(brett.karten, {})
        self.assertEqual(out["karte"], "")
        self.assertIn("nichts Neues", self.notizen[0])

    def test_an_engine_release_alone_lays_a_card_only_with_a_card_technique(self):
        d = web(neu_datum="2026-10-01T00:00:00.000Z")
        brett = Brett()
        d["https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=15"] = [
            {"tag_name": "b13002", "published_at": "2026-12-05T00:00:00Z", "body": "ci: speed up"}]
        self.lauf(Netz(d), brett)
        self.assertEqual(brett.karten, {}, "vLLM's FP8 and drafters ride along, they lay no card alone")

    def test_unreachable_lists_fail_and_keep_the_state(self):
        with self.assertRaises(RuntimeError):
            self.lauf(Netz({}))
        self.assertFalse(ma.STATE.exists())
        self.assertEqual(self.notizen, [])


class Quellen(unittest.TestCase):
    def test_only_the_allowed_list(self):
        ok = ["https://huggingface.co/api/models?author=Qwen&sort=createdAt",
              "https://huggingface.co/api/models/google/gemma-5-9b/tree/main?recursive=true",
              "https://huggingface.co/bartowski/x-GGUF/raw/main/README.md",
              "https://api.github.com/repos/ggml-org/llama.cpp/releases",
              ma.Q["trend"]["url"]]
        nein = ["https://huggingface.co/api/models?author=evil&sort=createdAt",
                "https://huggingface.co/api/models?sort=createdAt",
                "https://huggingface.co/api/models/evil/x/tree/main",
                "https://huggingface.co/evil/x/raw/main/README.md",
                "https://huggingface.co/Qwen/x/resolve/main/model.gguf",   # a download, never
                "http://huggingface.co/api/models?author=Qwen",
                "https://huggingface.co.evil.net/api/models?author=Qwen",
                "https://user@huggingface.co/api/models?author=Qwen",
                "https://api.github.com/repos/evil/x/releases",
                "https://github.com/ggml-org/llama.cpp/releases",
                "https://example.com/"]
        for u in ok:
            self.assertTrue(ma.erlaubt(u), u)
        for u in nein:
            self.assertFalse(ma.erlaubt(u), u)

    def test_holen_refuses_before_it_opens(self):
        geoeffnet = []
        with self.assertRaises(ma.NichtErlaubt):
            ma.holen("https://example.com/x", oeffnen=lambda *a, **k: geoeffnet.append(a))
        self.assertEqual(geoeffnet, [])

    def test_a_run_asks_only_allowed_addresses(self):
        d = web()
        d["https://huggingface.co/api/models/unsloth/Qwen4.1-35B-A3B-GGUF"]["cardData"]["base_model"] = "evil/Base"
        netz = Netz(d)
        with tempfile.TemporaryDirectory() as t:
            ma.STATE, ma.BERICHT = Path(t) / "s.json", Path(t) / "b.md"
            ma.durchgang(JETZT, holen=netz, hermes=Brett(), notiz=lambda t: None, presets=lambda: PRESETS)
        self.assertTrue(netz.gefragt)
        self.assertEqual([u for u in netz.gefragt if not ma.erlaubt(u)], [], "a base model outside the orgs is never fetched")

    def test_every_engine_repo_is_in_the_list(self):
        for e in ma.Q["engines"]:
            if e.get("repo"):
                self.assertTrue(ma.erlaubt(f"https://api.github.com/repos/{e['repo']}/releases?per_page=15"), e["name"])


class Presets(unittest.TestCase):
    """the box's presets through laib read; a box with another DATA_DIR is found by the path Laib names"""
    def test_read_and_the_other_data_dir(self):
        gefragt = []

        def laib(cmd, **kw):
            gefragt.append(cmd[3])
            if cmd[3] == "/srv/x/llama/presets/presets.json":
                return subprocess.CompletedProcess(cmd, 0, json.dumps({"content": json.dumps(PRESETS)}), "")
            return subprocess.CompletedProcess(cmd, 3, "", f"laib: {cmd[3]} is outside llama's data paths (/srv/x/llama/models, /srv/x/llama/lease, /srv/x/llama/presets)")
        self.assertEqual(ma.presets(laib)["household"], "qwen3.6-35b-a3b")
        self.assertEqual(gefragt, ["/mnt/data/stacks/llama/presets/presets.json", "/srv/x/llama/presets/presets.json"])

    def test_unreadable_presets_fail_the_run(self):
        with self.assertRaises(RuntimeError):
            ma.presets(lambda cmd, **kw: subprocess.CompletedProcess(cmd, 3, "", "laib: kaputt"))


class Datei(unittest.TestCase):
    def test_skill_md(self):
        kopf = (ORDNER / "SKILL.md").read_text().split("\n---\n", 1)[0]
        self.assertIn("name: modellausschau\n", kopf)
        self.assertIn('  trigger: "0 7 * * 1"\n', kopf)
        body = ma.anleitung()
        for wort in ("Mit ‚Modell prüfen‘ testen", "Beobachten", "Nicht interessant", "modell-pruefen", "kanban_block", "geschätzt"):
            self.assertIn(wort, body)
        self.assertNotIn("---", body.splitlines()[0])


if __name__ == "__main__":
    unittest.main()
