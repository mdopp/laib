---
name: modell-pruefen
titel: Neues Sprachmodell prüfen
description: "Testing a new local model or quant, comparing models. Bringing a new local model to the box and testing it: the owner names a model or quant („probier Qwen 5“, „ist Q4 besser?“, „welches Modell für was?“) or asks to compare thinking levels. Read this before you write a preset, download anything or start werkstatt modelltest: you find the quant that fits the 16 GB card, the preset is a box change the owner approves, then the same tests as always, scored by the scripts and against Claude as the reference, and a report a visitor understands."
---

# Prüfen, ob ein neues Modell taugt

## Kurz

- Jeder Test hält die Grafikkarte: die Sprache antwortet so lange langsamer. Nie neben einem laufenden Test, nie am Tag ohne sein Ja.
- Passt es auf die Karte? `python3 /opt/werkstatt/modelltest/passt.py <repo> <datei> --ctx <fenster>` liest nur den Kopf der Datei.
- Ein neues Modell ist eine Änderung der Box: eine Karte (`laib propose`), er gibt sie frei; du lädst nichts selbst herunter.
- Dann dieselben Aufgaben wie immer: `werkstatt modelltest run <modell> --suite schwer`, danach `vergleich`.
- Der Bericht nennt Anzahl, Streuung und was nicht gemessen wurde. Liegt ein Unterschied in der Streuung, sag das.

**Answer first:** the fixed parts are scripts — `passt.py` says what fits
the card, `werkstatt modelltest` runs, scores and compares, `vergleich`
writes the report. You orchestrate and judge: which quant to try, when to
stop for the owner, what the numbers do and do not say. You never
download, switch or load a model by yourself: a preset is a box change,
and **every test holds the GPU** (below).

The reference for all of it: `/opt/werkstatt/guide/modelltest.md` (suites,
modes, what a result says) and laib's `templates/llama/README.md` (the
presets, their keys, the measurements on the box).

## Before you start: what a test costs the household

A model that is not the household's (`qwen3.6-35b-a3b`) runs under the
`full` lease: embeddings, Whisper and the trainer stop, and **the voice
moves to the CPU — it answers, but slower** (laib ADR 0011). One agentic
suite with three repetitions takes hours; real + schwer for one model is
an evening. Say so to the owner in German before step c, with the time
you expect, and run it when nobody needs the voice. Never start a run
beside a running one (`--modus einmal` refuses while someone holds the
GPU, agentic cards just wait behind it: look at the board's „Modelltest:“
cards first) and never touch a run that is going.

## a. Which quant fits

1. Find the GGUF repo (`ggml-org/…`, `unsloth/…`) and its quants, and the
   model's licence; for an MoE model several quants are candidates.
2. For each candidate, from its header only (a few MB, no download):

   ```
   python3 /opt/werkstatt/modelltest/passt.py <repo> <datei> --ctx 98304 [--cache q8_0] [--extra <GB drafter+mmproj>]
   ```

   It says the weights on the card and in RAM, the KV cache, and the
   `nCpuMoe` (expert layers in RAM) that still fits 16 GB; exit 1 means it
   does not fit even then, 3 that it could not read the file. Its reserve
   (4.6 GB beside weights and KV) is measured on this box with Qwen 4;
   another architecture may need less. It is an estimate, and its
   `nicht_belegt` field says what it does not show: the llama log of the
   first load (`CUDA0`, `CPU_Mapped`, `offloaded N/M`) is the answer.
3. The window: at least 64000 tokens, or the agentic test cannot run
   (Hermes' worker refuses less); the household model has 131072. Watch
   `ram_knapp`: experts in RAM beyond ~17 GB are read from the NVMe again.
4. Disk: the weights stay on the box beside the household model and every
   other preset (that is what „kept“ means: the household model is not
   replaced, only unloaded while the test runs). Name the download size.

## b. The preset — one card, stop here for the owner

A preset is a box setting, not a template change (laib ADR 0041): one
value in llama's values.yml, `PRESET_<ALIAS>` (the alias upper-cased,
every other sign `_`), holding the preset as JSON on one line. Propose it,
one line:

```
laib propose "Qwen 5 27B zum Testen" --set 'services/llama/values.yml:PRESET_QWEN5_27B={"alias":"qwen5-27b","label":"Qwen 5 27B (Test)","repo":"unsloth/Qwen5-27B-GGUF","file":"Qwen5-27B-Q4_K_M.gguf","ctx":98304,"cacheK":"q8_0","cacheV":"q8_0","flashAttn":true,"mtp":true}'
```

- **The fields** are llama's `laib.yml` `entries: PRESET_` (and the
  template's README): `alias`, `label` with „(Test)“, `repo`, `file`,
  `ctx` (≥ 64000, step a) must be there; `cacheK`/`cacheV`, `flashAttn`,
  `nCpuMoe` from step a, `mtp` or `draft` (+ `draftRepo`), `mmproj`,
  `thinking`, `reasoningEffort` as the model needs. Another quant or
  window of a preset the box has: the same alias, the whole preset again.
- **Laib checks it when you propose.** A wrong field, kind, missing key or
  a window under 64000 is no card: `laib propose` answers in German what
  is wrong; fix it and propose again.
- **The card** says „Sprachmodell: Modell „…“ kommt dazu“ and that the
  box loads the weights in the background; only the owner approves it.
  The reason (`schreib-fuer-menschen`) says what the test is for, in one
  sentence.
- **After the yes** llama restarts and the weights download in the
  background (`llama-laden`, every 30 minutes; 30 GB take about 45
  minutes at the box's ~12 MB/s); wait for `laib logs llama --grep
  download` to say `weights for … presets complete: True`, and for the
  alias in llama's `/models`.
- **A preset worth keeping for every box** goes into
  `templates/llama/presets.json` by a pull request (the preset table in
  the README, a line in `news`); its `PRESET_` value then comes off the
  box with an empty value. That is the exception, not step b.

Then **stop and ask**, in German, one sentence per step, with the
options: which quant (and why: fits / tighter but more exact), the
download size, the time the tests will take and that the voice is slower
meanwhile; „Freigeben“ in the Inbox or „lass es“. Do not guess around a
missing yes, and do not test a preset the box has not loaded once.

## c. The tests, the same sequence as always

After the yes, the card applied and the weights complete:

```
werkstatt modelltest run <alias> --suite real   --wiederholungen 3
werkstatt modelltest run <alias> --suite schwer --wiederholungen 3
werkstatt modelltest run <alias> --modus einmal --suite basis --wiederholungen 1   # speed: llama's prefill and decode tok/s
```

Agentically the run reads llama's own log at its end (`laib logs llama`):
decode and prefill tok/s and how many of the guessed-ahead tokens (MTP,
`draftMax`) llama kept, per card over its window; a run from before
2026-12-07 has no window and stays `–`. The short one-shot run measures
the same on one request each, without tools.

- **With the tools, the web search included** (owner 2026-12-07): the
  agentic runs above have the box's web search by default (`--web an`);
  never add `--web aus` to a new test. A run is refused at its start when
  the box has no search yet (the werkstatt template without `SUCHE_URL`,
  a Frage without `/searxng`): tell the owner that in one German sentence
  and wait, do not fall back to `--web aus`. `--web aus` is only for
  measuring an old comparison again; older runs show as „aus“ in
  `vergleich`, so compare a new run with the web against a reference run
  with the web, not against one from before.
- **What a model finds on the web**, when asked: `--suite offen` (current
  public facts; a task past its `ablauf` is refused until its truth is
  captured again, guide/modelltest.md).

- **The reference.** The household model is the baseline, Claude the top
  line: `werkstatt modelltest run qwen3.6-35b-a3b claude-opus claude-sonnet
  --suite real` (and `schwer`), **only** where `vergleich` has no complete
  run at today's suite version — a reference run costs Claude tokens and
  hours of the board.
- **A skill's effect**, only when asked: `--skill <name>` against
  `--ohne-skill <name>` on the same suite.
- **Denkstufen vergleichen** (owner 2026-12-06), when asked or when the
  model thinks: the same model and suite at two or more levels, e.g.
  `--denken aus` and `--denken hoch`, or `maximal` for the big tasks
  (`--suite schwer`). llama: thinking off, or on with 1k/4k/16k tokens per
  answer or no limit; the Claude lane: `--effort low…max` (no `aus`).
  Before the run write down the hypothesis and what decides: more thinking
  often means fewer wrong turns but more tokens per step; the level wins
  only if its points rise beyond the spread, and it is „faster“ only if
  its minutes drop.

Exit 0 complete, 1 incomplete (an error is no wrong answer; read the
run's `abbruch`), 3 refused (the sentence says who holds the GPU until
when). An incomplete run is reported as incomplete, never as a result.

## d. Score and compare

```
werkstatt modelltest bewerten <lauf-id>…   # only if the checks changed since the run
werkstatt modelltest vergleich             # the tables on screen (bericht.md/.html: a local working copy only)
```

**The page is where results live: https://apps.<domain>/modelltest/**
(the app `modelltest` of mdopp/laib-apps, admins). Every run sends itself
there (`senden.py`): after every task and at its end, and its progress.
The page shows what runs now (model, task n of m), each finished task
(start, end, duration, tokens, tok/s, steps, hand-overs, score), the
comparison per suite with its charts, „Welches Modell für mich?“, and the
history with filters. Nothing to run for it.

**When sending fails** the run is not harmed: what the app did not take
waits in `/workspace/modelltest/senden/` (the newest copy of each run) and
goes first with the next send. Check it: `ls /workspace/modelltest/senden/`
is empty when everything arrived; the run's id is on the page under
Verlauf. If files stay there, `werkstatt modelltest senden` sends every
stored run again and names each one the app refused (no key in this
Werkstatt: „Keine Seite eingerichtet“; the app away: its status).

**A new suite or a new metric** is a change in two places: the runner
(mdopp/laib `werkstatt/modelltest/`, which records it in the run) and, if
the page is to show it, the app (mdopp/laib-apps `apps/modelltest/`,
`auswertung.py` for the numbers, `seite.py` for the page). The app reads
the run as the runner writes it (format 1); a new field is shown nowhere
until the app learns it.

Two scorers, both in every number: **machine** (code with hidden tests,
numbers, JSON, units, SQL, the game in Chromium) and the **judge** (Claude
Code, blind, against the owner's reference and a rubric). The judge is
Claude: say so where a Claude row is compared with a local one. Read per
model and setting: points ± spread / of how many, per suite; errors and
„offen“; tokens per task, tokens per point, decode tok/s, the kept
share of guessed-ahead tokens („Vorausgeraten: behalten“), minutes;
self-repairs. `–` is „nicht gemessen“, never 0. Look at the page as the
owner will (`laib-app look https://apps.<domain>/modelltest/ --phone`;
behind the login that is Authelia's page, so check that the run arrived:
the `senden/` queue is empty): it is what the owner reads.

## e. The report for the owner

A short German text a CEO or CTO who drops by understands. It links the
page, https://apps.<domain>/modelltest/ (complete runs only; a run's
answers are on `…/modelltest/aufgaben`), and every score in it is quoted from
there, with its number of tasks, never from bericht.md or bericht.html, so the
owner finds the same figures where he looks. The page shows no costs since
2026-12-10; minutes and tokens come from `werkstatt modelltest vergleich` and
the report says so. It says:

- **Which model for which job**: household (Bote, voice, cards), code
  cards, documents and scans, „nur zum Vergleich“ — one line each, with
  the points that carry it, against Claude's line and the household
  model's.
- **What it costs**: minutes per suite, tokens per point, decode tok/s,
  how long the GPU is held and that the voice is slower meanwhile; the
  disk the weights take.
- **The limits, as fields, not a closing sentence**
  (`fertig-pruefen`, „For a number“): n (samples per task, tasks per
  suite), the spread and whether a difference is inside it, the suite
  version, what was judged by Claude, what was not measured (`–`), and
  `passt.py`'s estimate against the measured load.
- **The decision it supports**, as a choice for the owner: keep the
  preset as a test, make it the household model (its own proposal), or
  remove it (the same `--set` with an empty value, one card; nothing
  deletes the weights on disk by itself, so name their size and ask).

Close with the measurement, not with „done“: a preset is in use only when
the box loaded it and a run is complete.
