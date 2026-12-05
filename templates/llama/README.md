# llama — the model role (ADR 0011)

**Ported, not yet verified on the GPU box.** The policy proxy and the lease
are `cmd/laib-lease`, in its container (ADR 0027; Go, tested with a fake router: household only,
a foreign preset refused without a lease, a named holder, 409 with the holder named, the
catalogue marked, exclusive, release by holder). The pre-start hook
writes the router's `presets.ini` from `presets.json` before every start
(the router reads it only then, #512); the post-deploy hook fetches every
preset's weights idempotently. The broker and the expiry unit of the
old script are gone: the sidecar is a long-running process and expires
leases itself. What the GPU box must still confirm (issue #18): llama-server's
router flags (`--models-preset`), speculative decoding active, the voice
units reading `voice-device.env`, and the 1.3 s turn.

## What goes where

| solarisbay today | Laib |
|---|---|
| Pod YAML with `hostNetwork: true`, `nvidia.com/gpu` limit, GPU Quadlet fallback written by the hook | `llama.container` with `AddDevice=nvidia.com/gpu=all`; `hostNetwork: true` in laib.yml and the carve-out in `box.yml` |
| `post-deploy.py download_model / ensure_preset_weights` | `post-deploy` hook: idempotent download of the preset files into `${DATA_DIR}/llama/models` |
| `write_presets`, `render_presets` | `presets.json` next to the units, rendered by the `pre-start` hook into the router's models directory before the router starts (#512) |
| `proxy_run`, `make_proxy_server`, `allowed_presets`, `canonical_mode` | `laib-lease` in `llama-lease.container` (ADR 0027): the policy proxy on `PORT` |
| `lease_acquire / lease_release / schedule_expiry`, the broker units and `gpu_lease_request.json` | the same `laib-lease`: `POST/GET/DELETE /api/model-lease` with Laib's lease contract (ADR 0011, amendment 2026-10-14); no broker, consumers speak HTTP |
| `install_embed_unit` | `llama-embed.container` |
| `register_http_check` against ServiceBay's API | `health:` in laib.yml |
| `set_voice_device` (voice stack to CPU in heavy modes) | the lease itself: a window with `voice: cpu` writes `voice-device.env` in its folder, and laib's `pause --restart` restarts the voice units |

Consumers: the Werkstatt's pi and
foundry-chronicle. All address `127.0.0.1:<PORT>` from host services and
`host.containers.internal:<PORT>` from isolated pods (ServiceBay ADR 0007).

## The lease (#42)

- **Modes name roles and containers, not unit names.** `presets.json`
  `modes.<name>.stops` and `voiceUnits` are `role/container` refs
  (`voice/whisper`, `model/embed`); the sidecar resolves them through
  laib's state to `stimme-whisper.service`, `llama-embed.service` at
  start and refuses to start on a ref nothing provides, naming the
  service and the units it has. A renamed template fails loudly, not by
  leaving a unit on the GPU.
- **The API wants the model key.** `POST`/`DELETE /api/model-lease` take
  `Authorization: Bearer <MODEL_KEY>` — the same key consumers already
  send the proxy; 401 without it. On this box the key is the secret
  `MODEL_API_KEY` the template declares (generated on the first apply,
  builtin `${MODEL_KEY}`); a peer box sets the same value by hand
  (`laib secret set MODEL_API_KEY`, `box.yml model.keySecret`). `GET` and
  `/health` stay open. The proxy's `/v1` stays reachable from the LAN
  (operator decision, solarisbay #1420).
- **Narrowest mode.** Acquiring by preset takes the narrowest mode that
  allows it (`gemma-4-12b` → `shared`, not `full`). Consumers ask by
  preset; the windows are named for what they do to the card (ADR 0011,
  amendment 2026-10-14).
- **Renew or lose the card.** The answer carries `renew_after` (a third
  of the ttl, at most half of `LEASE_RENEW`, 10 min) and `expires_at` (the
  ttl asked for). A holder that misses two renewals is released, not after
  four hours.
- **No window by request (#522).** Without a lease the proxy answers the
  household model only; a request for another preset is a 409 that names
  the household model and the lease API. Before, such a request took
  `full` itself as holder `router`: one call from Solaris for Gemma
  evicted Qwen (`--models-max 1`), stopped Whisper and put the voice on
  the CPU for 45 minutes, and nothing said so. A preset outside the
  household is a named holder's lease, which it renews and gives back. A
  `router` window left in `lease.json` is given back when laib-lease starts.
  Redirecting to the household model was the alternative; it was not
  taken because the caller would get an answer from a model it did not
  ask for and never learn that its configuration is wrong.
- **A standing lease is yellow.** While any window other than the
  household's stands, `lease/laib-status.json` carries a yellow finding
  with the holder, the window, what it stopped and when it ends, so
  `laib status` and `laib diag` say why Qwen has to reload.
- **Starvation is visible.** Every service whose units the lease stops
  carries the pause marker (`laib status`, `/ready`, the Box page) with
  the reason in German: „Grafikkarte reserviert für bote („qwen3.6-35b-a3b“):
  Sprache läuft langsamer, bis 15:30“. A window older than
  `LEASE_WARN_AFTER` (20 min) gets one line in laib's journal (`laib note`).
- **In its container, through laib (ADR 0027).** `llama-lease.container`
  runs `ghcr.io/mdopp/laib-lease` — the template names `:latest`, laib puts
  in the digest its release built — with the lease folder and
  `presets.json` read-only as its only mounts and the model key and
  `LLAMA_LAIB_TOKEN` (minted for the `lease` hand: status, pause, resume,
  note) as podman secrets. It stops no unit: it finds a role's units in
  `laib status` and asks `laib pause <service> --until … --stop <unit>
  --restart <unit> "<grund>"` over MCP; laib writes the marker and acts,
  `laib resume` brings back what the pause held. While laib serve does not
  answer the proxy serves the household, the status file says the lease
  cannot pause anything, and a window that would stop units is refused.
- **The presets, nothing else.** `/v1/models` through the proxy lists the
  presets, the household's first, each marked `allowed_in_mode`; the router
  also lists every GGUF file in its models dir, and those are left out. A
  request for a raw file id is a 404 (`model_not_found`) naming the
  presets (#395).
- **Embeddings through the proxy (#567).** `POST /v1/embeddings` goes to
  llama-embed (laib-lease's `EMBED_URL`, default `127.0.0.1:11436`),
  whatever model it names, so a pod (Paperless) embeds at
  `host.containers.internal:11435` and llama-embed's own port stays on the
  host's loopback (owner, 2026-10-24: no port opened to pods). While a
  window that stops `model/embed` stands, it is a 409 naming the holder and
  the end; an embedding never counts as a person asking (#550).
- **A pinned llama.cpp (#423).** `IMAGE` is a build tag with its digest
  (`server-cuda-bNNNNN@sha256:…`), and the units have no `AutoUpdate`:
  llama.cpp renames flags between builds (`--draft-max` became
  `--spec-draft-n-max`), and a floating `server-cuda` took every drafter
  preset down after an image update. A newer build is a proposal: set the
  tag and digest, apply, and check that every preset loads.
- **No thinking by default (#501).** Every preset renders `reasoning = off`
  into `presets.ini` (llama.cpp's `--reasoning off`: the server's template
  default becomes `enable_thinking=false`), so Frage, the Operator, pi and
  Homes answer without a thinking pass none of them asked for. A preset
  opts in with `"thinking": true` in `presets.json`. A request that wants
  thinking says so: `chat_template_kwargs: {enable_thinking: true}`
  overrides the server default per request (the Bote's `/model denken`).
- **One port.** The lease answers on the proxy's port (`PORT`, 11435):
  `http://<gpu-box>:11435/api/model-lease`.
- **A missing role degrades, it does not stop the lease (#374).** A mode
  that stops a role nobody provides (`voice/whisper` before Stimme is on
  the box) leaves it out; laib-lease names each one in its status file
  (`lease/laib-status.json`, gelb in `laib status` and diag). A container
  the providing service does not have is still refused at start.

## The presets

| Preset | Weights | Window | Note |
|---|---|---|---|
| `qwen3.6-35b-a3b` | `Qwen3.6-35B-A3B-UD-IQ3_XXS.gguf` (13.2 GB) + MTP drafter | household | the household model |
| `gemma-4-e4b` | `gemma-4-E4B-it-Q4_0.gguf` (4.6 GB) + drafter + mmproj | `shared` | reads images |
| `gemma-4-12b` | `gemma-4-12B-it-Q4_0.gguf` (7.2 GB) + drafter + mmproj | `shared` | reads images |
| `qwen3.8-27b` | `Qwen3.8-27B-UD-IQ3_XXS.gguf` + MTP drafter | `full` | the Werkstatt's coding model |
| `qwen4-35b-a3b` | `UD-IQ2_XXS/Qwen4-35B-A3B-UD-IQ2_XXS-0000{1,2}-of-00002.gguf` (11.9 + 11.5 GB) | `full` | **test only**, to measure against the household model |

`qwen4-35b-a3b` (Qwen 4 35B-A3B, Apache 2.0) is on the box to be compared,
not to replace the household model: a holder takes the `full` window for
it (`POST /api/model-lease {"model":"qwen4-35b-a3b",…}`), measures
(`measure.py --model qwen4-35b-a3b` while the lease stands, then the same
against `qwen3.6-35b-a3b` in the household window) and gives the card
back. It needs llama.cpp with ggml-org/llama.cpp#33626 (`qwen4`, in
b12969 and later; the template's default `IMAGE` is b12973). A box whose
own `IMAGE` is older fails to load this preset only; moving the box's
`IMAGE` is a proposal (ADR 0034), checked by loading every preset. Its file is split:
`file` names the first shard in its repo folder, post-deploy fetches every
shard into the same folder under `models/`, and llama-server loads the
rest from beside the first. The second shard is only the per-layer n-gram
table (unsloth's `engram/README.md`); llama.cpp keeps it on the CPU
(an input tensor, memory-mapped), so it costs RAM pages, not VRAM. The MTP
head is in the weights (`"mtp": true`: `spec-type = draft-mtp` with no
drafter file). `nCpuMoe 4` keeps the experts of 4 of its 41 layers in RAM
(~0.9 GB) as headroom on the 16 GB card next to the 32k q8_0 cache: an
estimate from the file's tensor sizes, not a measurement — the llama log's
`CUDA0` and `CPU_Mapped` buffers are the answer, and a lower `nCpuMoe` is
faster if it fits.

**Qwen 4's window is 32768 by guess, not measured (laib#1348).** Qwen 4
takes 1M natively, and its hybrid linear attention keeps the KV cache
small, so 131072 may fit the 16 GB card; the Werkstatt's workers use
whatever `ctx` says (werkstatt `brett.py` `profil`), so the number must be
measured, on the box, where only the GPU answers (CI has none):

1. A proposal sets `"ctx": 131072` on `qwen4-35b-a3b` in `presets.json`
   (the owner's yes, `llama` applied: pre-start renders `presets.ini`).
2. Take the card: `POST host.containers.internal:11435/api/model-lease
   {"model":"qwen4-35b-a3b","holder":"messung","ttl_s":1800}` with the
   model key (the voice's Whisper stops, the voice goes to the CPU), and
   wait for `"state":"ready"` (GET the same path).
3. `MODEL_KEY=… python3 ~/.config/containers/systemd/llama/measure.py
   --model qwen4-35b-a3b --tokens 120000 --runs 2 --gen 256 --since -15m
   --label qwen4-128k`: prompt eval and generation in t/s, and from the
   llama log `offloaded`, `CUDA0 model/compute` and `CPU_Mapped`. Then the
   same with `--tokens 14000` to compare with the 32k numbers.
4. It fits when the load says all layers offloaded and the run answers;
   it does not when llama logs an out-of-memory or the router answers 500.
   Then `nCpuMoe` up by 4 (more experts in RAM, slower) and again, or
   `ctx` down to 98304, then 65536. The largest window that loads with
   about 1 GB of the card left (`CUDA0` model + compute + KV against 16 GB)
   is the number; it goes into `presets.json` with its measured line here.
5. `DELETE …/api/model-lease {"holder":"messung"}`.

Until then the preset says 32768 and every worker on it sees 32768.

## Images (#697)

Presets that read images: `gemma-4-12b`, `gemma-4-e4b`.

A preset reads images when it has an `mmproj` in `presets.json` (the
vision projector, from the preset's own repo; post-deploy fetches it,
pre-start renders `mmproj = /models/…` into `presets.ini`). The others
are text only here, and the router refuses an `image_url` for them.

| Preset | Weights | mmproj |
|---|---|---|
| `gemma-4-12b` | `gemma-4-12B-it-Q4_0.gguf` (7.2 GB) + drafter `mtp-gemma-4-12B-it-Q8_0.gguf` (465 MB) | `mmproj-gemma-4-12B-it-Q8_0.gguf` (159 MB) |
| `gemma-4-e4b` | `gemma-4-E4B-it-Q4_0.gguf` (4.6 GB) + drafter (99 MB) | `mmproj-gemma-4-E4B-it-Q8_0.gguf` (560 MB) |

Neither is the household model, so a consumer takes a lease for it
first, sends the images, renews while it works and gives the card back
(the household model reloads afterwards; `--models-max 1` keeps one model
loaded). The lease loads it itself (#931): when its measurement, at start
and every 15 minutes, finds the household model unloaded in the household
window, it sends it one request — after a window, and after llama restarts,
when nothing else would (a look of the Operator never wakes it). `gemma-4-12b` takes the `shared` window: nothing is stopped,
the voice stays on the GPU. From a pod, with the model key:

```
POST host.containers.internal:11435/api/model-lease   {"model":"gemma-4-12b","holder":"homes","ttl_s":900}
POST ${MODEL_URL}/chat/completions   {"model":"gemma-4-12b","messages":[{"role":"user","content":[
       {"type":"text","text":"Katalognummer, Label, Künstler, Titel?"},
       {"type":"image_url","image_url":{"url":"data:image/jpeg;base64,…"}}]}]}
DELETE host.containers.internal:11435/api/model-lease   {"holder":"homes"}
```

Without the lease the request is a 409 naming the household model.
Whether the 12B with its projector, the drafter and a 128k q8_0 cache
fits the 16 GB card, and how fast it reads a photo, only the box can say:
an estimate (weights 7.9 GB, KV ~1.3 GB at 128k) leaves room, a measured
load (`offloaded`, `CUDA0` in the llama log) is the answer.

## Prompt eval: the knobs and how to measure them (#525)

Qwen 3.6 35B-A3B read prompts at ~270–410 t/s on the Kraftwerk's 16 GB
card; the Bote's first turn is ~14,500 tokens. Each preset in
`presets.json` may set, rendered into `presets.ini` by pre-start (an
unset key keeps llama.cpp's default):

| Key | presets.ini | What it changes |
|---|---|---|
| `batch` | `batch-size` | logical batch per prompt step |
| `ubatch` | `ubatch-size` | physical batch: larger is faster prompt eval, costs compute buffer on the card |
| `flashAttn` | `flash-attn` | `true`/`false`/`"auto"`; a quantized V cache (`cacheV`) needs it on |
| `ngl` | `n-gpu-layers` | layers on the GPU; unset lets llama.cpp fit them to free memory |
| `nCpuMoe` | `n-cpu-moe` | MoE expert layers kept on the CPU; `0` asks for all on the GPU |
| `mtp` | `spec-type = draft-mtp` | `true`: the MTP head inside the weights drafts, no `draft` file |
| `parallel` | `parallel` | slots; `ctx` is shared among them |

The household preset ships `batch 4096, ubatch 2048, flashAttn true`.
That is the starting point to measure, **not a measured result**: whether
it is faster, and whether the larger compute buffer still fits next to
the weights without pushing layers to the CPU, only the box can say. The
target is ≥ 1,500 t/s (~10 s for the Bote's cold start).

Measure on the box, same prompt before and after (`measure.py` is
installed next to `presets.json`):

```
python3 ~/.config/containers/systemd/llama/measure.py --label before
# change presets.json, laib apply llama (pre-start rewrites presets.ini, the router restarts)
python3 ~/.config/containers/systemd/llama/measure.py --label after
```

It sends a ~14k-token prompt three times with `cache_prompt: false` and
`max_tokens: 1` through the proxy, prints the router's own
`prompt_per_second` per run, and the last llama log lines that say where
the weights sit: `offloaded N/M layers to GPU`, the `CPU_Mapped` and
`CUDA0` buffer sizes, `n_batch`, `n_ubatch`, `flash_attn`, `n_seq_max`.
`offloaded` below M, or a large `CPU_Mapped` buffer, means layers or
experts run on the CPU; try a smaller `ubatch`, fewer `parallel` slots, a
smaller `ctx`, or `nCpuMoe` explicitly. The last line is JSON, so two
runs compare side by side. The first run after a start includes the cold
load in its wall time; `prompt_per_second` does not.
