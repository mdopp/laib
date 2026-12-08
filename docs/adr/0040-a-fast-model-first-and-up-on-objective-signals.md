# ADR 0040 — A fast model first, and up a tier on objective signals

Applies when a card of the Auftragsbrett gets its model without the owner
choosing one, when a card moves to a stronger model or to the Claude lane
by itself, when the Bote turns a heavy request into a card, and when
`werkstatt modelltest` measures such a ladder.

- **Status:** vorgeschlagen, 2026-12-08. Built behind a setting that is
  **off** (`BRETT_ROUTING: aus`); the owner switches it on after the
  measurement (§6).
- **Deciders:** the owner (mdopp), 2026-12-08: „Messen und dann bauen“ —
  a fast model does most of the work, and a task that needs more goes to
  a stronger model automatically, the way a coordinator hands work to
  agents.
- **Builds on:** ADR 0038 (one wish, one card; the lanes; the card's
  model, amendment 2026-12-05; no fallback), ADR 0011 (the lease), ADR
  0032 (no family data on a card), laib#1500 (a failed run's sentence and
  its kinds), laib#1497 (one interim line on Signal).

## Context

One 16 GB GPU (RTX 2000 Ada), 32 GB RAM. Presets in
`templates/llama/presets.json`. Measured on the hard suite with web on
2026-12-08: Qwen 4 Q4 88 %, Ternary Bonsai 2.5 27B 69 %, Qwen 4 Q3
without web 96 %. Bonsai sits whole on the card (about 46 tok/s decode,
3–10× faster per task than Qwen 4, whose experts are half on the CPU),
and is weak where the suite needs care: writing configuration (quadlet),
date arithmetic (termine), debugging (muell) and DNS. It also finishes
fast and wrong without noticing: its own „fertig“ cannot be trusted
alone. A model swap on the one GPU costs 20–60 s.

Today a card works on the model the owner chose, else the lane's preset
(`BRETT_PRESET`, Qwen 4), and „Arbeiter wechseln“ moves it to Claude by
hand. Nothing moves a card up by itself; a weak run ends in a block the
owner has to read.

## Decision

### 1. At a card's first run: its kind, then the owner's table

A card of the lane `qwen` that names no model gets one at its first run
(werkstatt-brett-arbeiter; Besprechung stays the household model's, and
a model the owner chose is his: it is never routed). The kind comes from
a fixed set — `code` (configuration, programs, debugging, the box's net),
`termine` (date and calendar arithmetic), `recherche` (finding out on
the web), `dokumente` (scans, letters, invoices), `haushalt` (devices,
shopping, everyday), `plaudern` (chit-chat) — by **rules** on the card's
title and brief (`werkstatt/brett_route.py` `REGELN`: the kind with the
most matching words, a tie to the earlier, stronger kind; a frame's `art`
first). Only when no rule matches, **one short question to the household
model** with the same set (thinking off, eight tokens, 20 s), and only
while no window holds the GPU — not to the fast model as first said: the
household model is loaded anyway, a question to the fast model would
cost a swap whenever the answer is „the strong one“. No answer: the
first tier.

The kind maps to a tier of the ladder by a small table the owner edits,
two values of the werkstatt template:

| Value | Default |
|---|---|
| `BRETT_ROUTING_LEITER` | `bonsai-27b>qwen4-q3>claude` |
| `BRETT_ROUTING_TABELLE` | `code=claude,termine=stark,recherche=schnell,dokumente=schnell,haushalt=schnell,plaudern=schnell` |

The table names a tier by its place: `schnell` is the ladder's first
tier, `stark` the box's top tier, `claude` the Claude lane; a model's own
name still counts where it is on the ladder. So a new ladder keeps the
table (field bug 2026-12-08: `termine=qwen4-q3` on a ladder with
qwen4-q4 sent every date card to the first tier). The rules count each
kind's *different* matching words, so a word repeated in pasted data (a
journal naming paperless 19 times) does not outvote the task.

The fast model's measured weak spots start on the top tier. **Claude is a
tier only with the owner's yes** (`BRETT_ROUTING_CLAUDE: an`): a card's
text and folder going to the Claude lane is a flow to a third party
(`docs/DATA.md` flow 37), allowed today only where he chose it. Without
the yes the ladder ends at the box's top tier, and a kind the table sends
to `claude` starts there (so `code` starts on `stark`). A table entry
that is not on the ladder starts at the first tier.

### 2. Up a tier during the run, on objective signals

The arbeiter watches the run (every 15 s, as for „Anhalten“) and ends it
when one signal fires; one is enough:

| Signal | Measured by |
|---|---|
| `stillstand` | 12 tool calls (laib-kontext's `stand.schritte`) with no progress: no file of the card's folder changed, no new green check (`.pruefungen.jsonl`), no new line of the worker on the card |
| `pruefung` | `kanban_complete` while the card's own check (`pruefe.py` in its folder) is red — the red case: the fast model claims „fertig“ and the check fails. laib-kontext's gate runs the check before the call and vetoes it |
| `block_ohne_frage` | `kanban_block` whose reason asks nothing (no „?“, no `wahl`); the gate vetoes it — a question to the owner still blocks |
| `fehler` | the run ended with a kind of laib#1500 a stronger model can change: `kontext` (context full), `absturz`, `ohne` (stopped without a word), `unbekannt`; never `verbindung`, `belegt`, `verweigert`, `zeit` or `fenster`, which a stronger model does not fix |
| `weitergeben` | the worker's own `werkstatt-weitergeben "<Grund>"`, named in its SOUL while a tier is above it; one signal among the others |

The self-assessment is never trusted alone: `weitergeben` is the only
signal the model gives, and `pruefung` overrules its „fertig“.

**The hop** (`Karte.an`): the run is reclaimed (Hermes' `reclaim_task`;
the worker is the arbeiter's child, so Hermes signals nothing), the card
gets the next tier's model (`model_override`) or, for `claude`, the
Claude lane with no model, keeps its comments, runs and attachments —
Hermes' `kanban context` gives the next worker all of them — and is
`ready` again for the dispatcher. **At most one hop per tier, never
down:** the next tier is the one above the card's model that the card
has not been on (each run's `modellwahl` records `von` and `nach`); a
card at the top, or on a model the owner chose, never goes up. The top
tier is never stopped by a signal: its end is laib#1500's as before.

### 3. Visible on the card, in one sentence

Every choice is one comment of the Werkstatt, written by the skill
schreib-fuer-menschen (checked by `modelltest/lesbar.py` in the tests):

- first: „Bonsai 27B arbeitet daran (Recherche). Kommt es nicht weiter,
  übernimmt Qwen 4 Q3.“
- a hop: „An Qwen 4 Q3 übergeben: Konfiguration und Code – Bonsai 27B
  kam nach 12 Schritten nicht weiter.“ To Claude it adds „Die Aufgabe
  verlässt damit das Haus.“

The same sentence is the run's `metadata.modellwahl.satz`; Homes'
`/napi/auftraege` carries the newest as the card's `modell_grund`
(additive), beside `modell` and `modell_name`, so the app can show who
works now and why above the thread; until the app reads it, the comment
in the thread says it.

### 4. The Bote: heavy requests become a routed card (designed, stage 2)

The chat stays on the household model (ADR 0038, amendment 2026-12-05).
A request of an admin the Bote judges heavy — by rules in laib-auftrag
(`post_gateway_admission`, before the model: long, or asking for research,
a comparison, a script, a configuration) or by its model's own signal
(the existing `laib_wish` turned into a card, #1422) — becomes a card
filed ready, which the routing of §1 places, and the Bote answers at once
„Das schaue ich mir gründlich an – die Antwort kommt als Nachricht.“; the
card's end reaches the chat as its nudge (ADR 0038 §1), and the live line
of laib#1497 / homes#474 shows the steps meanwhile. Not built in this
change; it comes behind the same setting once the measurement says the
ladder is worth it.

### 5. The GPU: batches, not ping-pong; the lease as it is

- A hopped card's priority sinks by one: the cards still waiting for the
  model on the GPU go first, and the hopped ones then run one after
  another on the stronger model — one swap for the batch, not one per
  card (the dispatcher takes one card at a time per lane, priority
  first).
- When a run ends and another ready card waits for the same model, the
  arbeiter keeps that model on the GPU for two more minutes (a lease
  POST with a short TTL instead of the DELETE) instead of letting the
  household mode load in between; nobody else's lease is touched, and
  when no card comes, the lease's own TTL ends it.
- Every run still takes the lease for its model as the holder `werkstatt`
  and waits while someone else holds it (ADR 0038, amendment 2026-12-05,
  no fallback).

### 6. Measuring it before it is switched on

`werkstatt modelltest run route:bonsai-27b>qwen4-q3 --suite schwer` runs
a suite through the same routing and escalation: each task's card names
no model and carries the ladder in its frame (`route`) and the task's own
words (`auftrag`), which the arbeiter applies even while the setting is
off — placed by its kind with the owner's table, as his card would be
(the brief's bookkeeping, pruefe.py and „nichts zu installieren“, is not
classified: it would make every card `code`). The
public check `pruefe.py` of every task is the check of `pruefung`.
`werkstatt modelltest vergleich` then shows, per task, points, minutes
and hops for the route next to the single models.

**How hops are counted:** one hop is one `modellwahl` record of kind
`weitergabe` on any run of the task's card; the first choice is not a
hop. A task's hops are the mean over its samples; a ladder of two tiers
has at most one hop per card, of three at most two. Minutes are the
card's wall time from its first run's start to its last run's end,
swaps and waiting for the GPU included.

**Does the fast model know?** (owner 2026-12-08, after Bonsai ended 42 of
42 cards of `schwer` „done“, 19 wrong by the hidden checks, its visible
`pruefe.py` green — so the red-check signal did not fire.) A model test's
route also asks the first tier one question at the end of each run,
while it still holds the GPU and never on the card: „Wie sicher bist du,
dass die Lösung stimmt (0–100)? Würdest du sie weitergeben?“, with the
brief, the files it left and the visible check's last verdict. Before a
hop the arbeiter keeps its folder beside the card's (`<ws>.stand`), and
the model test scores that answer with the hidden checks too. `vergleich`
counts, for the signals that hand up today and for „Selbstvertrauen
unter 70“ and „würde weitergeben“: handed up when wrong (good), handed up
when right (wasted), kept when wrong (missed), kept when right (good).
Whether confidence becomes a signal is decided on those numbers, not
here.

**What a switch costs:** per hop, the GPU's wait (the run before still
holding it, the question included), its load (from llama taking the
order until the stronger model is ready: unload and load), and the
stronger model's first request (it reads the card with its history:
prefill tokens and seconds from llama's log). Per hop and summed.

**A tier's thinking:** `route:bonsai-27b>qwen4-q4@hoch` gives a tier its
own level (the frame's `stufen`); `route:` alone is that ladder, the
strong model thinking (Qwen 4 Q4 with `hoch`, 6/6 on the hardest tasks so
far).

### The switch

Off by default, in the werkstatt template: `BRETT_ROUTING: aus`. Off
means exactly the behaviour before: no kind, no table, no watch, no gate,
no hop; a card without a model gets the lane's preset. The owner switches
it on with one proposal he approves in the Inbox: `laib propose "…" --set
services/werkstatt/values.yml:BRETT_ROUTING=an` (and, if he wants Claude
as the top tier, `BRETT_ROUTING_CLAUDE=an`).

## Consequences

- Most cards run on the fast model and finish in a fraction of the time;
  the ones it cannot do cost one swap and the fast model's attempt more
  than starting on the strong one. The measurement says whether that
  trade is good, per kind; the table is where the owner moves a kind.
- A hop is visible in one sentence, never silent; the card keeps
  everything that was tried.
- The Claude lane is reached by itself only with the owner's yes; the
  ADR adds no new data flow without it (`docs/DATA.md` flow 37 names the
  automatic path).
- Laib gains nothing: the routing is the Werkstatt's (arbeiter, plugin,
  template values); no verb, no hand.

## Not decided

- The thresholds (12 steps, two minutes) are first guesses; the
  measurement sets them.
- Whether the Bote's part (§4) is wanted once the measurement is in.
- A card's check beyond `pruefe.py` (the brief's „Fertig, wenn …“ is no
  machine check): a worker or the owner may put a `pruefe.py` in a card's
  folder; nothing writes one by itself yet.
