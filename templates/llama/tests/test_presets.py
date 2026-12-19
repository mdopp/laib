"""#423: llama.cpp removed --draft-max (it is --spec-draft-n-max now), and
the router refused every preset with a drafter after an image update:
"failed to load", the model gone. presets.ini uses the current name, and the
image is pinned by tag and digest (ADR 0019 §4), so an upstream rename
reaches the box only as a proposal someone looks at."""
import json, os, re, subprocess, sys, tempfile, time, unittest
from pathlib import Path

T = Path(__file__).resolve().parent.parent


def render(presets, **values):
    """Runs pre-start on presets, with values.yml's values as laib hands them to a hook, and returns presets.ini."""
    with tempfile.TemporaryDirectory() as d:
        models = Path(d, "llama", "models")
        models.mkdir(parents=True)
        hook = Path(d, "hook")
        hook.mkdir()
        (hook / "pre-start").write_text((T / "pre-start").read_text())
        (hook / "presets.json").write_text(json.dumps(presets))
        r = subprocess.run([sys.executable, str(hook / "pre-start")], env=dict(os.environ, LAIB_DATA_DIR=d, **values), capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise AssertionError(r.stdout + r.stderr)
        copy = json.loads(Path(d, "llama", "presets", "presets.json").read_text())
        if presets.get("presets") and not values and copy != presets:
            raise AssertionError("the lease's copy of presets.json differs")
        render.copy = copy
        return (models / "presets.ini").read_text()


def hook_dir(d, presets):
    """post-deploy as laib runs it: the service folder with laden.py and presets.json beside it."""
    hook = Path(d, "hook")
    hook.mkdir()
    for f in ("post-deploy", "laden.py"):
        (hook / f).write_text((T / f).read_text())
    (hook / "presets.json").write_text(json.dumps(presets))
    return hook


def sections(ini):
    out, name = {}, None
    for line in ini.splitlines():
        if line.startswith("["):
            name = line.strip("[]"); out[name] = {}
        elif " = " in line:
            k, v = line.split(" = ", 1); out[name][k] = v
    return out


class Presets(unittest.TestCase):
    def test_presets_ini_is_written_before_the_router_starts(self):
        """#512: post-deploy wrote presets.ini after apply had restarted llama,
        so the router ran on the old file (thinking stayed on) until a second
        restart. The router reads it only when it starts: pre-start writes
        it, and post-deploy, which runs after the start, does not."""
        self.assertIn("presets.ini", (T / "pre-start").read_text())
        for f in ("post-deploy", "laden.py"):
            self.assertNotIn("presets.ini\"", (T / f).read_text())
            self.assertNotIn("open(os.path.join(MODELS, \"presets.ini", (T / f).read_text())
        self.assertTrue(os.access(T / "pre-start", os.X_OK), "pre-start must be executable")


    def test_the_lease_reads_presets_from_the_data_folder(self):
        """#106: a container may not read laib's config folder under SELinux;
        the lease died on open /presets.json: permission denied."""
        c = (T / "llama-lease.container").read_text()
        self.assertIn("Volume=${DATA_DIR}/llama/presets:/presets:ro,z", c)
        self.assertIn("PRESETS_FILE=/presets/presets.json", c)
        self.assertNotIn("%h/.config", c)

    def test_presets_ini_names_the_current_drafter_flag(self):
        presets = json.loads((T / "presets.json").read_text())
        ini = render(presets)
        self.assertNotIn("draft-max", ini.replace("spec-draft-n-max", ""), "llama.cpp refuses --draft-max")
        drafters = [p for p in presets["presets"] if p.get("draft") or p.get("mtp")]
        self.assertEqual(len(re.findall(r"(?m)^spec-draft-n-max = \d+$", ini)), len(drafters), ini)
        self.assertIn("spec-draft-n-max = 8", ini, "qwen3.8-27b's draftMax 8 is lost")

    def test_thinking_is_off_unless_a_preset_opts_in(self):
        """#501: Qwen thought before every answer (17 s instead of 1.8 s on the
        Kraftwerk) because Frage, the Operator and the Werkstatt send no
        chat_template_kwargs. The router's default is "off" per preset;
        `"thinking": true` in presets.json is the opt-in. `reasoning` is the
        b11723 flag (`--reasoning off` sets enable_thinking=false as the
        server's template default; --chat-template-kwargs with
        enable_thinking is deprecated there, and --reasoning-budget 0 would
        cut a thinking request off too)."""
        shipped = json.loads((T / "presets.json").read_text())
        got = sections(render(shipped))
        for p in shipped["presets"]:
            self.assertEqual(got[p["alias"]].get("reasoning"), "on" if p.get("thinking") else "off", p["alias"])
        self.assertFalse(shipped["presets"][[p["alias"] for p in shipped["presets"]].index(shipped["household"])].get("thinking"),
                         "the household preset thinks by default: every Frage answer waits for it")
        one = {"household": "a", "presets": [{"alias": "a", "repo": "r", "file": "a.gguf"}, {"alias": "b", "repo": "r", "file": "b.gguf", "thinking": True}]}
        got = sections(render(one))
        self.assertEqual((got["a"]["reasoning"], got["b"]["reasoning"]), ("off", "on"))

    def test_the_bote_still_asks_for_thinking_per_request(self):
        """With the server default off, /model denken thinks only because its
        provider sends enable_thinking:true on every request (#476); llama.cpp
        merges a request's chat_template_kwargs over the server default
        (tools/server/server-common.cpp at b11723). Losing that kwarg would
        silently make denken a second fast model."""
        hook = (T.parent / "bote" / "post-deploy").read_text()
        self.assertRegex(hook, r"- name: denken\n\s+base_url: \$\{MODEL_URL\}\n\s+extra_body: \{chat_template_kwargs: \{enable_thinking: true\}\}")

    def test_the_image_is_pinned_by_tag_and_digest(self):
        image = re.search(r"(?m)^IMAGE: (\S+)$", (T / "values.example.yml").read_text()).group(1)
        self.assertRegex(image, r"^ghcr\.io/ggml-org/llama\.cpp:server-cuda-b\d+@sha256:[0-9a-f]{64}$")
        for unit in ("llama.container", "llama-embed.container"):
            self.assertNotIn("AutoUpdate=registry", (T / unit).read_text(), f"{unit}: a pinned image is changed by proposal, not by auto-update")

    def test_prompt_eval_knobs_are_per_preset(self):
        """#525: Qwen 35B-A3B read prompts at ~300-400 t/s on the 16 GB card.
        batch, ubatch, flash-attn, n-gpu-layers, n-cpu-moe and the slots are
        presets.json keys the box can measure and pick; an unset key leaves
        llama.cpp's default, so the other presets do not change."""
        one = {"household": "a", "presets": [
            {"alias": "a", "repo": "r", "file": "a.gguf", "batch": 4096, "ubatch": 2048, "flashAttn": True, "ngl": 99, "nCpuMoe": 0, "parallel": 2},
            {"alias": "b", "repo": "r", "file": "b.gguf", "flashAttn": "auto"}]}
        got = sections(render(one))
        self.assertEqual({k: got["a"][k] for k in ("batch-size", "ubatch-size", "flash-attn", "n-gpu-layers", "n-cpu-moe", "parallel")},
                         {"batch-size": "4096", "ubatch-size": "2048", "flash-attn": "on", "n-gpu-layers": "99", "n-cpu-moe": "0", "parallel": "2"})
        self.assertEqual(got["b"]["flash-attn"], "auto")
        self.assertFalse({"batch-size", "n-gpu-layers", "n-cpu-moe", "parallel"} & set(got["b"]), got["b"])
        shipped = json.loads((T / "presets.json").read_text())
        q = sections(render(shipped))[shipped["household"]]
        self.assertEqual((q.get("batch-size"), q.get("ubatch-size"), q.get("flash-attn")), ("4096", "2048", "on"), q)


    def test_an_effort_template_starts_without_thinking(self):
        """#501 for Inkling 2 Mini: its chat template ignores enable_thinking
        and thinks at effort 0.9 ("high") unless reasoning_effort says
        otherwise, so `reasoning = off` alone left it thinking before every
        answer. The preset sets the server's default effort to none; a
        request's reasoning_effort (none … max) overrides it in llama.cpp
        b12973 (server-common.cpp merges the request's kwargs over the
        server's)."""
        shipped = json.loads((T / "presets.json").read_text())
        got = sections(render(shipped))
        self.assertEqual((got["inkling-2-mini"].get("reasoning-effort"), got["inkling-2-mini"]["reasoning"]), ("none", "off"))
        self.assertEqual(got["inkling-2-mini"].get("mmproj"), "/models/mmproj-F16.gguf")
        self.assertNotIn("reasoning-effort", got[shipped["household"]])

    def test_gemma_12b_reads_images(self):
        """#697: Homes reads a record's catalogue number off 1-4 photos. Gemma 4
        12B is multimodal, but without an mmproj the router loads it text only
        and an image_url is refused. The mmproj comes from the preset's own
        repo (post-deploy fetches it from there) and is rendered into
        presets.ini, as gemma-4-e4b's is."""
        shipped = json.loads((T / "presets.json").read_text())
        p = {x["alias"]: x for x in shipped["presets"]}["gemma-4-12b"]
        self.assertEqual(p.get("mmproj"), "mmproj-gemma-4-12B-it-Q8_0.gguf", p)
        self.assertEqual(p["repo"], "ggml-org/gemma-4-12B-it-GGUF")
        self.assertEqual(sections(render(shipped))["gemma-4-12b"].get("mmproj"), "/models/mmproj-gemma-4-12B-it-Q8_0.gguf")

    def test_the_readme_names_the_presets_that_read_images(self):
        """#697: consumers (Homes) pick an image model by the README's list;
        it is the presets with an mmproj, no more and no fewer."""
        shipped = json.loads((T / "presets.json").read_text())
        want = sorted(x["alias"] for x in shipped["presets"] if x.get("mmproj"))
        m = re.search(r"(?m)^Presets that read images: (.+)\.$", (T / "README.md").read_text())
        self.assertIsNotNone(m, "README.md needs the line 'Presets that read images: `a`, `b`.'")
        self.assertEqual(sorted(re.findall(r"`([^`]+)`", m.group(1))), want)


    def test_qwen4_is_a_test_preset_only_a_lease_reaches(self):
        """Qwen 4 35B-A3B is on the box to be measured against the household
        model, not to replace it: it is no household model and in no window
        that lists its presets, so only `full` (every preset) loads it, for
        a named holder. Its weights are a split file in a folder of the repo:
        presets.ini names the first shard where post-deploy put it, and
        llama-server finds the second next to it. Its MTP head is in the
        weights: draft-mtp without a drafter file."""
        shipped = json.loads((T / "presets.json").read_text())
        p = {x["alias"]: x for x in shipped["presets"]}["qwen4-35b-a3b"]
        self.assertNotEqual(shipped["household"], "qwen4-35b-a3b")
        self.assertEqual([m for m, w in shipped["modes"].items() if "qwen4-35b-a3b" in w["presets"] or not w["presets"]], ["full"])
        self.assertTrue(p["file"].startswith("UD-IQ2_XXS/") and p["file"].endswith("-00001-of-00002.gguf"), p["file"])
        q = sections(render(shipped))["qwen4-35b-a3b"]
        self.assertEqual(q["model"], "/models/UD-IQ2_XXS/Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf")
        self.assertEqual((q.get("spec-type"), q.get("model-draft")), ("draft-mtp", None), q)
        self.assertEqual((q["ctx-size"], q["cache-type-k"], q["cache-type-v"], q["flash-attn"], q["reasoning"]), ("98304", "q8_0", "q8_0", "on", "off"), q)


    def test_qwen4_q4_and_q3_are_test_presets_like_q2(self):
        """Owner 2026-12-06: Qwen 4 at Q4 measured against Q2 and Q3. UD-IQ4_XS
        (20.5 GB + the same 11.5 GB n-gram table) does not fit the card: 22 of
        its 41 expert layers (0.436 GB each) stay in RAM, which leaves ~10.9
        GB of weights on the card, as much as Q2 with 4 (11.0) and Q3 with
        20 (10.8) that loaded at 98304. Q3 stays until the owner decides."""
        shipped = json.loads((T / "presets.json").read_text())
        by = {x["alias"]: x for x in shipped["presets"]}
        got = sections(render(shipped))
        for alias, folder, ncpumoe in (("qwen4-q4", "UD-IQ4_XS", "22"), ("qwen4-q3", "UD-IQ3_XXS", "20")):
            self.assertNotEqual(shipped["household"], alias)
            self.assertEqual([m for m, w in shipped["modes"].items() if alias in w["presets"] or not w["presets"]], ["full"])
            self.assertEqual(by[alias]["repo"], "unsloth/Qwen4-35B-A3B-GGUF")
            q = got[alias]
            self.assertEqual(q["model"], f"/models/{folder}/Qwen4-35B-A3B-{folder}-00001-of-00002.gguf")
            self.assertEqual((q["n-cpu-moe"], q["ctx-size"], q.get("spec-type"), q["spec-draft-n-max"], q["cache-type-k"], q["flash-attn"]),
                             (ncpumoe, "98304", "draft-mtp", "2", "q8_0", "on"), alias)
        self.assertEqual(shipped["household"], "qwen3.6-35b-a3b", "the household model does not change with a test preset")


class Measure(unittest.TestCase):
    """#525: measure.py is how the box compares a preset before and after."""

    def setUp(self):
        sys.path.insert(0, str(T))
        import measure
        self.m = measure

    def test_reads_where_the_weights_sit_from_the_llama_log(self):
        log = "\n".join([
            "load_tensors: offloaded 30/41 layers to GPU",
            "load_tensors:   CPU_Mapped model buffer size =  4100.50 MiB",
            "load_tensors:        CUDA0 model buffer size =  9000.00 MiB",
            "llama_context: n_batch       = 2048", "llama_context: n_ubatch      = 512",
            "llama_context: flash_attn    = auto", "llama_context: n_seq_max     = 4",
            "load_tensors: offloaded 41/41 layers to GPU"])
        got = self.m.from_log(log)
        self.assertEqual(got["offloaded"], "41/41", "the last load counts")
        self.assertEqual((got["cpu_mapped"], got["n_ubatch"], got["flash_attn"], got["n_seq_max"]), ("4100.50 MiB", "512", "auto", "4"))

    def test_one_run_is_prompt_eval_only(self):
        import http.server, threading
        seen = {}

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                seen.update(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                b = json.dumps({"timings": {"prompt_n": 14000, "prompt_ms": 7000.0, "prompt_per_second": 2000.0}}).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            r = self.m.once(f"http://127.0.0.1:{srv.server_port}", "qwen", self.m.prompt(14000))
        finally:
            srv.shutdown()
        self.assertEqual((seen["max_tokens"], seen["cache_prompt"], seen["model"]), (1, False, "qwen"))
        self.assertEqual(r["prompt_per_second"], 2000.0)
        self.assertGreater(len(seen["messages"][0]["content"].split()), 5000)



class BoxPresets(unittest.TestCase):
    """ADR 0041: a new model is one card, not a Laib release. values.yml's
    PRESET_<ALIAS> holds a preset as JSON (laib checks it at load against
    laib.yml's entries); pre-start merges it into the list the router, the
    lease and llama-laden read."""
    NEW = {"alias": "qwen5-27b", "label": "Qwen 5 27B (Test)", "repo": "unsloth/Qwen5-27B-GGUF",
           "file": "Qwen5-27B-Q4_K_M.gguf", "ctx": 98304, "cacheK": "q8_0", "cacheV": "q8_0", "flashAttn": True, "mtp": True}

    def test_a_box_preset_is_added_and_one_with_a_known_alias_replaces_it(self):
        presets = json.loads((T / "presets.json").read_text())
        own = dict(presets["presets"][0], ctx=65536, label="Gemma klein")
        ini = sections(render(presets, PRESET_QWEN5_27B=json.dumps(self.NEW), PRESET_GEMMA_4_E4B=json.dumps(own), PRESET_LEER=""))
        self.assertEqual(ini["qwen5-27b"]["model"], "/models/Qwen5-27B-Q4_K_M.gguf")
        self.assertEqual((ini["qwen5-27b"]["ctx-size"], ini["qwen5-27b"]["spec-type"], ini["qwen5-27b"]["flash-attn"]), ("98304", "draft-mtp", "on"))
        self.assertEqual(ini["gemma-4-e4b"]["ctx-size"], "65536")
        aliases = [p["alias"] for p in render.copy["presets"]]
        self.assertEqual(aliases, [p["alias"] for p in presets["presets"]] + ["qwen5-27b"], "the template's order, the new one last, the replaced one in its place")
        self.assertEqual(render.copy["presets"][0]["label"], "Gemma klein", "the lease shows the box's label")
        self.assertEqual((render.copy["household"], render.copy["modes"]), (presets["household"], presets["modes"]))

    def test_the_weights_of_a_box_preset_are_fetched_from_the_merged_list(self):
        """post-deploy and llama-laden.service read pre-start's merged copy: a box preset's weights come like any other's"""
        with tempfile.TemporaryDirectory() as d:
            hook = hook_dir(d, {"household": "h", "presets": []})
            copy = Path(d, "llama", "presets", "presets.json")
            copy.parent.mkdir(parents=True)
            copy.write_text(json.dumps({"household": "h", "presets": [self.NEW]}))
            env = dict(os.environ, LAIB_DATA_DIR=d, HF_ENDPOINT="http://127.0.0.1:9", LLAMA_DOWNLOAD_STALL_SECONDS="5")
            r = subprocess.run([sys.executable, str(hook / "post-deploy")], env=env, capture_output=True, text=True, timeout=60)
            self.assertIn("download Qwen5-27B-Q4_K_M.gguf from unsloth/Qwen5-27B-GGUF", r.stdout)

    def test_laib_knows_every_key_pre_start_reads(self):
        """laib refuses a field its entries do not name: every key pre-start and presets.json use is there, of the kind they use"""
        laib = (T / "laib.yml").read_text()
        fields = dict(re.findall(r"(\w+): ([\w/|]+)", laib[laib.index("fields: {"):laib.index("ENTFERNT_:")]))
        pre = (T / "pre-start").read_text()
        read = set(re.findall(r"p(?:\.get\(|\[)[\"'](\w+)[\"']", pre)) | set(re.findall(r'\("(\w+)", "[a-z-]+"\)', pre))
        used = {k for p in json.loads((T / "presets.json").read_text())["presets"] for k in p}
        self.assertGreater(len(read), 15, read)
        self.assertEqual(sorted((read | used) - set(fields)), [], "a key laib.yml's entries lack: a box preset could not set it")
        self.assertEqual(sorted(set(fields) - read - {"label", "short", "repo", "draftRepo"}), [], "a field nobody reads")
        for k in ("alias", "label", "repo", "file", "ctx"):
            self.assertIn(k, re.search(r"required: \[(.*)\]", laib).group(1))
        self.assertIn("min: {ctx: 64000}", laib)


class Removal(unittest.TestCase):
    """owner 2026-12-11: „Und Modell löschen sollte auch noch möglich sein.“ ENTFERNT_<ALIAS> takes a preset off the
    box, the template's or the box's; its weights go with it, unless another preset or the embedding model reads them;
    the household's preset stays."""

    def run_(self, presets, files, **values):
        with tempfile.TemporaryDirectory() as d:
            models = Path(d, "llama", "models")
            for f in files:
                (models / f).parent.mkdir(parents=True, exist_ok=True)
                (models / f).write_bytes(b"x")
            hook = Path(d, "hook")
            hook.mkdir()
            (hook / "pre-start").write_text((T / "pre-start").read_text())
            (hook / "presets.json").write_text(json.dumps(presets))
            r = subprocess.run([sys.executable, str(hook / "pre-start")], env=dict(os.environ, LAIB_DATA_DIR=d, **values),
                               capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            left = sorted(str(p.relative_to(models)) for p in models.rglob("*") if p.is_file() and p.suffix in (".gguf", ".part"))
            ini = sections((models / "presets.ini").read_text())
            copy = json.loads(Path(d, "llama", "presets", "presets.json").read_text())
            return ini, copy, left, r.stdout

    PRESETS = {"household": "haus", "modes": {"shared": {"label": "geteilt", "presets": ["klein", "weg"]}},
               "presets": [{"alias": "haus", "repo": "r/h", "file": "haus.gguf"},
                           {"alias": "weg", "repo": "r/w", "file": "W/weg-00001-of-00002.gguf", "mmproj": "geteilt.gguf"},
                           {"alias": "klein", "repo": "r/k", "file": "klein.gguf", "mmproj": "geteilt.gguf"}]}
    FILES = ["haus.gguf", "W/weg-00001-of-00002.gguf", "W/weg-00002-of-00002.gguf", "geteilt.gguf", "klein.gguf", "halb.gguf.part"]

    def test_a_removed_preset_leaves_the_list_and_the_modes_and_only_its_own_files_go(self):
        ini, copy, left, out = self.run_(self.PRESETS, self.FILES, ENTFERNT_WEG=json.dumps({"alias": "weg", "label": "Weg"}))
        self.assertEqual(sorted(ini), ["haus", "klein"])
        self.assertEqual([p["alias"] for p in copy["presets"]], ["haus", "klein"], "the lease and llama-laden read the same list")
        self.assertEqual(copy["modes"]["shared"]["presets"], ["klein"])
        self.assertEqual(left, ["geteilt.gguf", "halb.gguf.part", "haus.gguf", "klein.gguf"], "both shards gone, the shared projector kept")
        self.assertIn("deleted W/weg-00001-of-00002.gguf", out)

    def test_a_half_download_of_a_removed_preset_goes_too_and_another_presets_file_stays(self):
        presets = dict(self.PRESETS, presets=self.PRESETS["presets"] + [{"alias": "zwilling", "repo": "r/z", "file": "klein.gguf"}])
        _, copy, left, _ = self.run_(presets, ["klein.gguf", "haus.gguf", "W/weg-00001-of-00002.gguf.part"],
                                     ENTFERNT_KLEIN=json.dumps({"alias": "klein", "label": "Klein"}),
                                     ENTFERNT_WEG=json.dumps({"alias": "weg", "label": "Weg"}))
        self.assertEqual(left, ["haus.gguf", "klein.gguf"], "zwilling still reads klein.gguf; the .part of weg is gone")
        self.assertEqual([p["alias"] for p in copy["presets"]], ["haus", "zwilling"])

    def test_the_household_and_the_embedding_model_stay(self):
        ini, _, left, out = self.run_(self.PRESETS, ["haus.gguf", "klein.gguf"], EMBED_FILE="klein.gguf",
                                      ENTFERNT_HAUS=json.dumps({"alias": "haus", "label": "Haus"}),
                                      ENTFERNT_KLEIN=json.dumps({"alias": "klein", "label": "Klein"}))
        self.assertIn("haus", ini)
        self.assertNotIn("klein", ini)
        self.assertIn("is the household's: it stays", out)
        self.assertEqual(left, ["haus.gguf", "klein.gguf"], "the embedding model reads klein.gguf")

    def test_a_removed_box_preset_and_no_removal_at_all(self):
        neu = {"alias": "neu", "label": "Neu", "repo": "r/n", "file": "neu.gguf", "ctx": 98304}
        ini, _, left, _ = self.run_(self.PRESETS, ["neu.gguf"], PRESET_NEU=json.dumps(neu),
                                    ENTFERNT_NEU=json.dumps({"alias": "neu", "label": "Neu"}), ENTFERNT_LEER="")
        self.assertNotIn("neu", ini)
        self.assertEqual(left, [])
        ini, copy, left, _ = self.run_(self.PRESETS, self.FILES)
        self.assertEqual(len(ini), 3)
        self.assertEqual(copy, self.PRESETS, "without a removal the lease's copy is presets.json")
        self.assertEqual(len(left), len(self.FILES))

    def test_the_removal_is_an_entry_the_kernel_checks(self):
        laib = (T / "laib.yml").read_text()
        block = laib[laib.index("ENTFERNT_:"):]
        self.assertIn("required: [alias, label]", block)
        self.assertIn("fields: {alias: name, label: text}", block, "an alias is a name: no path, no .. into models/")
        self.assertIn("wird von der Box gelöscht", block)


class EmbedWeights(unittest.TestCase):
    def test_post_deploy_fetches_the_embedding_model(self):
        """llama-embed's model arrives with its apply (embeddinggemma, haus#13), not by hand"""
        with tempfile.TemporaryDirectory() as d:
            hook = hook_dir(d, {"household": "x", "presets": []})
            env = dict(os.environ, LAIB_DATA_DIR=d, EMBED_REPO="ggml-org/embeddinggemma-300M-GGUF", EMBED_FILE="embeddinggemma-300M-Q8_0.gguf",
                       HTTPS_PROXY="http://127.0.0.1:9", https_proxy="http://127.0.0.1:9")
            r = subprocess.run([sys.executable, str(hook / "post-deploy")], env=env, capture_output=True, text=True, timeout=60)
            self.assertIn("embeddinggemma-300M-Q8_0.gguf", r.stdout + r.stderr)
            self.assertNotEqual(r.returncode, 0, "a failed embed download must fail the hook")
            Path(d, "llama", "models", "embeddinggemma-300M-Q8_0.gguf").write_text("w")
            r = subprocess.run([sys.executable, str(hook / "post-deploy")], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_post_deploy_fetches_every_shard_into_its_folder(self):
        """A split GGUF in a folder of its repo (unsloth's Qwen 4): every shard
        lands under models/<folder>/ beside the first, which presets.ini names;
        a shard already there is not fetched again, a missing one is, and a
        failed shard fails the hook."""
        import http.server, threading
        seen, missing = [], set()

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0]
                seen.append(path)
                b = path.encode()
                self.send_response(404 if path in missing else 200)
                self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        first = "Q/M-Q-00001-of-00002.gguf"
        presets = {"household": "s", "presets": [{"alias": "s", "repo": "o/r", "file": first}, {"alias": "p", "repo": "o/r", "file": "plain.gguf"}]}
        try:
            with tempfile.TemporaryDirectory() as d:
                hook = hook_dir(d, presets)
                env = {k: v for k, v in os.environ.items() if k not in ("EMBED_REPO", "EMBED_FILE")}
                env.update(LAIB_DATA_DIR=d, HF_ENDPOINT=f"http://127.0.0.1:{srv.server_port}", NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")
                run = lambda: subprocess.run([sys.executable, str(hook / "post-deploy")], env=env, capture_output=True, text=True, timeout=60)
                models = Path(d, "llama", "models")

                r = run()
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(sorted(seen), ["/o/r/resolve/main/Q/M-Q-00001-of-00002.gguf", "/o/r/resolve/main/Q/M-Q-00002-of-00002.gguf", "/o/r/resolve/main/plain.gguf"])
                self.assertEqual((models / "Q" / "M-Q-00002-of-00002.gguf").read_text(), "/o/r/resolve/main/Q/M-Q-00002-of-00002.gguf")

                seen.clear()
                self.assertEqual(run().returncode, 0)
                self.assertEqual(seen, [], "a shard already on disk is fetched again")

                (models / "Q" / "M-Q-00002-of-00002.gguf").unlink()
                missing.add("/o/r/resolve/main/Q/M-Q-00002-of-00002.gguf")
                r = run()
                self.assertNotEqual(r.returncode, 0, "a failed shard must fail the hook")
                self.assertEqual(seen, ["/o/r/resolve/main/Q/M-Q-00002-of-00002.gguf"])
                self.assertFalse((models / "Q" / "M-Q-00002-of-00002.gguf.part").exists())

                seen.clear(); missing.clear()
                self.assertEqual(run().returncode, 0)
                self.assertEqual(seen, ["/o/r/resolve/main/Q/M-Q-00002-of-00002.gguf"])
        finally:
            srv.shutdown(); srv.server_close()

    def serve(self, body, slow=0.0, cut=None):
        """A fake hub for one file: Range answered with 206; cut sends only the first cut bytes of
        what it announces and closes; slow sleeps between 1 MiB pieces."""
        import http.server, threading
        seen = []

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                rng = self.headers.get("Range")
                seen.append(rng)
                start = int(rng.split("=")[1].rstrip("-")) if rng else 0
                part = body[start:]
                self.send_response(206 if rng else 200)
                if rng:
                    self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
                self.send_header("Content-Length", str(len(part))); self.send_header("Connection", "close"); self.end_headers()
                out = part[:cut] if cut is not None else part
                for i in range(0, len(out), 1 << 20):
                    self.wfile.write(out[i:i + (1 << 20)]); self.wfile.flush()
                    time.sleep(slow)

            def log_message(self, *a):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        return f"http://127.0.0.1:{srv.server_port}", seen

    def hook(self, d, url, presets, **extra):
        hook = hook_dir(tempfile.mkdtemp(dir=d), presets)  # a fresh service folder each time, the same data folder
        env = {k: v for k, v in os.environ.items() if k not in ("EMBED_REPO", "EMBED_FILE")}
        env.update(LAIB_DATA_DIR=d, HF_ENDPOINT=url, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1", **extra)
        return lambda: subprocess.run([sys.executable, str(hook / "post-deploy")], env=env, capture_output=True, text=True, timeout=60)

    def test_a_cut_download_is_kept_and_resumed_never_renamed_half(self):
        """A connection that ends early used to be renamed as the model (only a
        stall was caught): the router then loaded half a file. Now a file is
        renamed only with every byte the hub announced; the .part stays and
        the next run asks for the rest with a Range, not from byte 0."""
        body = bytes(range(256)) * 8192  # 2 MiB
        url, seen = self.serve(body, cut=1 << 20)
        with tempfile.TemporaryDirectory() as d:
            run = self.hook(d, url, {"household": "s", "presets": [{"alias": "s", "repo": "o/r", "file": "m.gguf"}]})
            models = Path(d, "llama", "models")
            r = run()
            self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertFalse((models / "m.gguf").exists(), "half a file was renamed as the model")
            self.assertEqual((models / "m.gguf.part").stat().st_size, 1 << 20)
            url2, seen2 = self.serve(body)
            run = self.hook(d, url2, {"household": "s", "presets": [{"alias": "s", "repo": "o/r", "file": "m.gguf"}]})
            r = run()
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(seen2, [f"bytes={1 << 20}-"], "the rest was not asked for with a Range")
            self.assertEqual((models / "m.gguf").read_bytes(), body)
            self.assertFalse((models / "m.gguf.part").exists())

    def test_a_large_test_preset_waits_for_the_timer_the_household_does_not(self):
        """#733, #734: Qwen 4 Q3's 29 GB did not come in a hook's ten minutes;
        the hook was killed, the run red, the change rolled back. The hook now
        stops at its budget: a preset the house does not need waits for
        llama-laden.service (green, the .part kept), the household model
        out of time is red, as before."""
        body = b"x" * (3 << 20)
        url, _ = self.serve(body, slow=0.7)
        with tempfile.TemporaryDirectory() as d:
            presets = {"household": "h", "presets": [{"alias": "h", "repo": "o/r", "file": "h.gguf"}, {"alias": "t", "repo": "o/r", "file": "t.gguf"}]}
            Path(d, "llama", "models").mkdir(parents=True)
            Path(d, "llama", "models", "h.gguf").write_text("w")
            r = self.hook(d, url, presets, LLAMA_DOWNLOAD_BUDGET_SECONDS="1")()
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("still downloading, in llama-laden.service: t", r.stdout)
            self.assertFalse(Path(d, "llama", "models", "t.gguf").exists())
            self.assertGreater(Path(d, "llama", "models", "t.gguf.part").stat().st_size, 0)

            Path(d, "llama", "models", "h.gguf").unlink()
            r = self.hook(d, url, presets, LLAMA_DOWNLOAD_BUDGET_SECONDS="1")()
            self.assertNotEqual(r.returncode, 0, "the household model out of time must stay red")
            self.assertIn("still downloading, in llama-laden.service: h", r.stdout)

    def test_the_timer_runs_the_same_program_without_a_budget(self):
        """llama-laden.service finishes what the hook left: laden.py from the
        quadlet folder (an asset), in llama's pinned image, no budget, the
        presets from pre-start's copy. It is a oneshot its timer fires (no
        [Install]), so it only helps llama (state.Helper)."""
        unit = (T / "llama-laden.service").read_text()
        self.assertIn("StandardInput=file:%h/.config/containers/systemd/llama/laden.py", unit)
        self.assertIn("--entrypoint python3", unit)
        self.assertIn("-e LLAMA_DOWNLOAD_BUDGET_SECONDS=0", unit)
        self.assertIn("-e LLAMA_PRESETS=${DATA_DIR}/llama/presets/presets.json", unit)
        self.assertRegex(unit, r"\$\{IMAGE\} -\n")
        self.assertNotIn("[Install]", unit)
        self.assertIn("OnUnitActiveSec=30min", (T / "llama-laden.timer").read_text())
        self.assertIn('os.path.join(here, "laden.py")', (T / "post-deploy").read_text())

    def test_the_default_embedding_model_reads_german(self):
        v = (T / "values.example.yml").read_text()
        self.assertIn("EMBED_ALIAS: embeddinggemma", v)
        self.assertIn("--ubatch-size 2048", (T / "llama-embed.container").read_text())


class SameProjectorName(unittest.TestCase):
    """Repos name their projector alike (Inkling 2 Mini's and Qwen 4's are both mmproj-F16.gguf); every file is saved
    as models/<name> and one already there is not fetched again, so a second preset's projector of that name was the
    first's: the wrong model's, garbage or a crash. mmprojAs names the local file; without it nothing moves."""
    INKLING = {"alias": "inkling", "repo": "unsloth/Inkling-2-Mini-GGUF", "file": "inkling.gguf", "mmproj": "mmproj-F16.gguf", "ctx": 98304}
    QWEN = {"alias": "qwen4-sehen", "repo": "unsloth/Qwen4-35B-A3B-GGUF", "file": "qwen.gguf", "mmproj": "mmproj-F16.gguf",
            "mmprojAs": "mmproj-Qwen4-35B-A3B-F16.gguf", "ctx": 98304}

    def test_two_presets_with_one_projector_name_read_two_files(self):
        presets = {"household": "inkling", "presets": [self.INKLING]}
        ini = sections(render(presets, PRESET_QWEN4_SEHEN=json.dumps(self.QWEN)))
        self.assertEqual(ini["inkling"]["mmproj"], "/models/mmproj-F16.gguf", "an existing preset's projector moved")
        self.assertEqual(ini["qwen4-sehen"]["mmproj"], "/models/mmproj-Qwen4-35B-A3B-F16.gguf")
        shipped = sections(render(json.loads((T / "presets.json").read_text())))
        self.assertEqual(shipped["inkling-2-mini"]["mmproj"], "/models/mmproj-F16.gguf", "Inkling's file on the box is fetched anew")

    def test_each_projector_comes_from_its_own_repo_and_the_one_on_disk_stays(self):
        import http.server, threading
        seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0]
                seen.append(path)
                b = path.encode()
                self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        with tempfile.TemporaryDirectory() as d:
            models = Path(d, "llama", "models")
            models.mkdir(parents=True)
            for f in ("inkling.gguf", "qwen.gguf"):
                (models / f).write_text("w")
            (models / "mmproj-F16.gguf").write_text("Inkling's")
            hook = hook_dir(d, {"household": "inkling", "presets": [self.INKLING, self.QWEN]})
            env = {k: v for k, v in os.environ.items() if k not in ("EMBED_REPO", "EMBED_FILE")}
            env.update(LAIB_DATA_DIR=d, HF_ENDPOINT=f"http://127.0.0.1:{srv.server_port}", NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")
            r = subprocess.run([sys.executable, str(hook / "post-deploy")], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(seen, ["/unsloth/Qwen4-35B-A3B-GGUF/resolve/main/mmproj-F16.gguf"], "Inkling's projector fetched again, or Qwen's not")
            self.assertEqual((models / "mmproj-F16.gguf").read_text(), "Inkling's")
            self.assertEqual((models / "mmproj-Qwen4-35B-A3B-F16.gguf").read_text(), "/unsloth/Qwen4-35B-A3B-GGUF/resolve/main/mmproj-F16.gguf")
            self.assertIn("download mmproj-F16.gguf from unsloth/Qwen4-35B-A3B-GGUF as mmproj-Qwen4-35B-A3B-F16.gguf", r.stdout)

    def test_a_removed_preset_deletes_its_projector_under_its_local_name(self):
        presets = {"household": "inkling", "presets": [self.INKLING, self.QWEN]}
        with tempfile.TemporaryDirectory() as d:
            models = Path(d, "llama", "models")
            models.mkdir(parents=True)
            for f in ("inkling.gguf", "qwen.gguf", "mmproj-F16.gguf", "mmproj-Qwen4-35B-A3B-F16.gguf"):
                (models / f).write_text("w")
            hook = Path(d, "hook"); hook.mkdir()
            (hook / "pre-start").write_text((T / "pre-start").read_text())
            (hook / "presets.json").write_text(json.dumps(presets))
            env = dict(os.environ, LAIB_DATA_DIR=d, ENTFERNT_QWEN4_SEHEN=json.dumps({"alias": "qwen4-sehen", "label": "Q"}))
            r = subprocess.run([sys.executable, str(hook / "pre-start")], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(sorted(f.name for f in models.glob("*.gguf")), ["inkling.gguf", "mmproj-F16.gguf"], "Inkling's projector went with Qwen's")

if __name__ == "__main__":
    unittest.main()
