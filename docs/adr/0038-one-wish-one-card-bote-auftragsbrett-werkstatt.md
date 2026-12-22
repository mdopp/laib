# ADR 0038 — One wish, one card: the Bote, the Auftragsbrett, the Werkstatt

Applies when you turn a wish of the owner into work for an agent: a page or
small app built and published from one sentence (epic #1341), a task the
owner gives on Signal or in Homes, a question a worker has to ask back, a
worker lane (Qwen on the box, Claude Code), the Homes app's Aufträge, or the
host the household's small pages live under.

- **Status:** Proposed 2026-12-04, Accepted 2026-12-04 by the owner's
  decisions of that day. Amended 2026-12-04 (the door, §4 and „Homes reads
  and writes the board“): Homes reaches the board through Hermes' own
  Kanban API behind a door in the bote pod, not through Laib; laib#1350
  (`laib_auftrag`) was closed unmerged. The owner: „Baue die Verbindung
  um … lass uns das durch Tests absichern. Laib muss sicher und stabil
  sein.“
  Amended 2026-12-05 (the card's model, §4 and the door): a card works on
  any model llama offers, or Claude, and waits for the GPU instead of
  falling back (below, „Amendment 2026-12-05“). Amended 2026-12-05 again
  (Besprechung als Normalfall): every new card is first talked through
  with the household model and goes to work only on „Los“ (below,
  „Amendment 2026-12-05: Besprechung“). Amended 2026-12-06 (#1402): the
  workers reach Laib only as the hand `arbeiter` (read and propose), the
  lane qwen as its own user (below, „the workers read and propose“).
  Amended 2026-12-06 (#1429): an Inbox entry talked through on a card
  (below, „Mit der Box besprechen“). Amended 2026-12-07 (#1400): the
  workers search the web through the box's SearXNG (below, „the workers'
  web“). Amended 2026-12-07 again (#1489): what the workers can do, per
  lane, behind which gate (below, „what the Werkstatt can do“).
- **Deciders:** the owner (mdopp), 2026-12-04: „Schlage vor, was wir
  anpassen müssen, damit solche Anforderungen einfach umzusetzen sind“
  (#1341), option „a“ for the Claude lane, one host with paths („kein
  DNS-Umzug“), the host `apps.<domain>`, and on Homes' part: „bauen wir
  gerade einen mächtigen Client?“ — Homes stays thin (§4); the interface is
  the Homes app, not a web page: „ich habe meinen Rechner schon ewig nicht
  mehr angemacht (für Homes) und die Webseite nutze ich nur noch um die
  Inbox frei zu geben.“
- **Builds on:** ADR 0014 (three programs), 0016 (the Bote, Hermes as
  stock), 0032 (agents stay out of the family's data), 0036 (the choice
  card), 0037 (updates apply themselves). **Amends:** `docs/KONZEPT.md`'s
  rows for the Bote, the Werkstatt and pi.

## Context

The owner has two wishes that turn out to be one system:

1. **One prompt, one page.** „Erstelle ein Weltraumspiel und veröffentliche
   es auf der Box“ should end in a page that runs, measured, after one tap
   (epic #1341, tickets #1330–#1340). Today it takes a Strato record, a
   GitHub merge, a package made public and an Inbox approval.
2. **A chat that makes tasks.** The owner says what he wants; it becomes a
   task that is worked off with its own context; he can talk with each task
   while it runs and afterwards.

What exists: the Bote (Hermes, stock, ADR 0016) on Signal; the Werkstatt
with pi and Claude Code, the autoloop and GitHub tickets; Laib's Inbox and
Box-Aufgaben; Homes' Box page. What is missing is a place where a task
lives with its context, state and history, which several workers can take
and which the owner can see and answer. Signal is not that place: it has
one history per chat, and several tasks talking at once make it a mess.

Hermes ships that place: Kanban (`hermes kanban`, the `kanban_*` tools, a
dispatcher in the gateway, notify subscriptions per chat, goal-mode
workers judged against the card's acceptance criteria). Measured on
2026-12-04 against the upstream repo: it is in the tag the Bote runs,
v0.22.2 (`hermes_cli/kanban*.py`, `tools/kanban_tools.py`,
`gateway/kanban_watchers_*.py`, docs `kanban*.md`, `goals.md`), and the
CLI's commands are the same in v0.23.6.

## Decision

### 1. Roles

| Who | Is | Does | Never |
|---|---|---|---|
| **Bote** | the mouth | takes a wish on Signal and files it as a card; sends short nudges with a link („Auftrag #12 fragt: … · <link>“, „Auftrag #12 fertig · <link>“) | holds a conversation about a card on Signal; works a card |
| **Auftragsbrett** | Hermes Kanban, stock, in the Werkstatt | holds every task as a card: its context, acceptance criteria, state, comments (the thread), attachments, runs and events | decides anything on the box |
| **Werkstatt** | the hands | runs the workers: repos, tools, the browser (#1334), Mermaid to SVG | applies a change to the box itself (Werkstatt rule 1) |
| **Laib** | the only one that changes the box | Inbox, apply, measure, rollback, as today | — |
| **Aufträge in the Homes app** | the owner's view (a native screen in mdopp/homes-android, admins only; Homes' server passes it through `/napi`) | lists cards and the existing Box-Aufgaben, opens one, shows its thread, sends a message, an image or a sketch | holds state or logic of its own; decides (§4) |

The owner's words on Signal: only short nudges with a link, „Signal's
single history gets messy“. The conversation about a card happens on the
card, in Homes.

### 2. One card per wish

A wish becomes one card with: the owner's sentence, the context the worker
needs (repo, files, links, what was tried), acceptance criteria that can be
measured (for a page: `laib-app check` exits 0, the look skill's screenshot
on a phone viewport, no console error), its state, and its history. A card
that ends in a change to the box ends in a Laib proposal; the card links
to the Inbox card and waits for it, and Laib's result comes back to the
card (#1332: one wish, one card, approve merges and installs).

**Build orders only from the box's admins.** The Bote files a card only
for a message from a verified Signal number of a person in the `admins`
group (box.yml `people:` gives the numbers, LLDAP the group); for anyone
else it answers that it cannot. Not a fixed number: the owner, 2026-12-04,
„Admins. Das muss auch sein, allein wenn mal jemand anders die Software wo
anders installiert“ — the same rule as the Inbox (admins with a second
factor decide). Today the only admin is the owner. The check is code (the
Bote's plugin or its config), not a sentence in the SOUL (owner confirmed
2026-12-04).

### 3. Workers

- **Qwen 4 on the box first.** Trial 2026-12-04: pi with Qwen 4 nearly
  finished a seven-file change (two tests red at the end); Qwen 3.6 gave up
  or answered wrong. A Hermes profile lane on the box's model is the
  default assignee.
- **Claude Code is the escalation lane**, through a lane of its own on the
  board (owner's option „a“, over Hermes calling the Claude API: strongest
  for code, and the existing subscription pays for it). A card moves to it
  when the Qwen lane blocks or gives up, or when the owner assigns it.
- **pi is retired** once a Hermes worker on the box passes the same two
  trial tasks of 2026-12-04 at least as well. Until then pi and the
  autoloop stay as they are.
  *Amendment 2026-12-05:* the removal is prepared as draft PR #1383:
  the image's pi, pi-web-ui and their wrapper
  and extension, the autoloop and its unit, `pi.<domain>`, and the
  template's pi secrets. It merges only after the trial: a worker of the
  lane `qwen` passes the wake-count question and the „Okay Nabu“ Homes
  change at least as well as pi did on 2026-12-04. The trial has not run
  yet (the board on the box worked only from #1375). The kernel's hand
  `pi` goes in a follow-up.
  *Amendment 2026-12-18:* the owner: „Eigentlich sollte pi doch schon weg
  sein.“ His word replaces the trial, which never ran as a pair of cards;
  the lanes `qwen` and Claude have worked the board since, and `werkstatt
  modelltest` measures the box's models agentically as cards. The removal
  #1383 prepared lands in #1620, rebased on the
  Werkstatt of today; pi.<domain> goes with the next Laib release, the
  image's pi with the next Werkstatt image. The kernel's hand `pi`
  (`DefaultPolicy`, the box's `policy.yml`) still goes in a follow-up: a
  change of the box's policy is the owner's card.
- **Every worker** works until the acceptance criteria are green (goal
  mode), always ends with a sentence — done, failed with the reason, or a
  question — never touches the family's data (ADR 0032: the board holds
  the owner's text, a worker gets no Einblick through a card), and takes
  orders only from cards (§2).

### 4. The Homes app is the interface, and it is thin

Owner, 2026-12-04, measured by his own use: „ich habe meinen Rechner schon
ewig nicht mehr angemacht (für Homes) und die Webseite nutze ich nur noch
um die Inbox frei zu geben.“ The interface is a native **„Aufträge“
screen in the Homes app** (mdopp/homes-android), admins only:

- the list of cards and Box-Aufgaben; tap into one; its thread as a chat;
  send a message, an image, or a sketch drawn with finger or S Pen (sent
  as an image);
- „Teilen → an einen Auftrag“ from Android's share sheet: a screenshot, a
  link or a text goes to a new or an existing card;
- SVG and images shown as the board holds them: Mermaid is rendered to SVG
  in the Werkstatt, the app loads nothing from elsewhere;
- Fold-aware: folded one pane, unfolded the list and the card side by
  side;
- links to Laib's Inbox for every decision;
- **who works on it**, per card: Qwen 4 on the box or Claude Code. The
  switch is a board operation (the card is reassigned to the other lane);
  the app only sends it, and the card says the effect: Qwen 4 takes the
  GPU window (the voice answers slower meanwhile), Claude leaves the
  house and uses the subscription;
- **how full the card's context is**: tokens used against the worker's
  window, and when Hermes compressed it, as a gauge; the board or the
  worker reports the numbers, the app only draws them;
- **dictation**: a microphone button that records and transcribes with
  the box's own Whisper, so the voice stays in the house; the recording
  is not kept, only the text (owner confirmed 2026-12-04) (Android's
  keyboard dictation works anyway);
- **attachments**: photos, screenshots, files (PDF and others) and links,
  by a button and by Android's share sheet; they land on the card, where
  the worker reads them.

Homes' server adds only thin `/napi` routes that pass cards and messages
through to the board (one call of the board's door each, see the shape below). **No
web page for now**; a web view may come later if it is needed.

Owner, 2026-12-04: „bauen wir gerade einen mächtigen Client?“ No. The app
and Homes keep **no state and no logic** of a card: no status machine, no
routing, no retry, no worker choice, no summary of their own. The board
and the workers hold all state and all intelligence; what the app shows is
what the board says, and what it sends is the owner's message, as he
typed, shared or drew it. A rule the app would need to decide something
belongs on the board or in a worker. **Decisions stay in Laib's Inbox:**
`/napi` gets no approve or deny (haus#1); a card that waits for one links
to the Inbox card.

### 5. The household's pages live under one host with paths

Owner: one host, paths under it, no DNS move. The host is a box.yml value
and is **`apps.<domain>`** (owner, 2026-12-04): `apps.dopp.cloud/<name>/`.
One Strato record, once; each page or app is a path with its own login
rule (#1330).

### 6. Stages

1. **Durchstich:** the board in the Werkstatt, a card filed from Signal,
   a worker's question back to Signal as a nudge with a link, the Homes
   app's Aufträge list (and the `/napi` routes behind it); #1330 (the `apps.` host), #1333 (the `site` kind),
   #1334 (the browser and the look skill).
2. **Ein Tipp:** #1331 (private images with a read token), #1332 (one
   card: approve merges and installs), #1335 (`laib-app check` measures
   the page), #1336 (preview at home first, public as a second card).
3. **Verlässliche Arbeiter:** full context on every card, the check loop
   (goal mode against the criteria), a skill „which question → which
   command“, the hand-off from Qwen to Claude, Qwen 4's vision part for
   screenshots and sketches.
4. **Betrieb:** #1337 (visits counted), #1338 (public writes limited),
   #1339 (own groups), #1340 (the scaffold's look and states).

## Shapes this ADR proposes (to be measured in stage 1)

These follow from the decision; none is built or measured on the box yet.

**The board and the two containers.** The board is a folder on the box,
`${DATA_DIR}/werkstatt/brett`, mounted into the Werkstatt and into
`bote-hermes` at the same path, `HERMES_KANBAN_HOME` set in both. Hermes
supports this as its multi-gateway posture: one gateway owns the
dispatcher (the Werkstatt's, `kanban.dispatch_in_gateway: true`; workers
must run where the tools are), every other sets it `false` (the Bote's)
and only delivers the notifications for the subscriptions of its own
profile — so a card filed from Signal is subscribed to the owner's chat
and its `blocked`/`done` reaches him through the Bote. What crosses a
container boundary is one SQLite file (WAL) and its attachments folder,
on the same host and filesystem; no port, no token. Both run the same
Hermes tag (the schema migrates). The Werkstatt installs Hermes from the
same tag as the Bote's image (PyPI's `hermes-agent` stops at 0.19.0).

**The Claude lane** uses the stock path for an assignee that is not a
Hermes profile: the dispatcher leaves such a card in `ready`
(`skipped_nonspawnable`, „a control-plane lane that pulls via
`claim_task`“). A small runner in the Werkstatt (a script, the autoloop's
size) polls `hermes kanban list --assignee claude --status ready --json`,
`claim`s one with a TTL as long as its maximum run, runs `claude -p` in
the claimed workspace with `hermes kanban context <id>` as the prompt,
and ends the run with `hermes kanban complete`, `block` (a question) or
`comment` + `block` (failed, with the reason). Hermes' `spawn_fn` is not
registrable from a plugin for the gateway's dispatcher, so the „plugin
lane“ of `kanban-worker-lanes.md` would mean patching Hermes; the pull
runner needs no change to Hermes (ADR 0016 §2).

**What Hermes Kanban already gives the app's per-card parts** (read in
v0.22.2's code, not tried on the box):

- *Reassign:* `hermes kanban assign <id> <profile>` and `reassign <id>
  <profile> --reclaim` (a running card is released first), and `set-model`
  for a model override on the next dispatch. (Used since the amendment of 2026-12-05 for the card's model.) The lane switch is one of
  these, through the door below (`reassign`, a running card released
  first).
- *Context accounting:* the board keeps none. `task_runs` has `summary`
  and `metadata`, no token columns; `tasks.session_id` is the session that
  *created* the card, not the worker's. Hermes' sessions count tokens and
  its compressor marks compressions (`agent/context_compressor*.py`), and
  v0.23.6 speaks of „the card's session“, but a run → session link was not
  found in v0.22.2. So the gauge needs a report: the worker writes
  `tokens`, `window`, `compressed_at` into its run's metadata (heartbeat or
  terminating call), and the Claude runner reads them from `claude -p
  --output-format json`. Unverified until stage 3.
- *Attachments:* `hermes kanban attach <id> <file>` (also the
  `kanban_*` tools and the dashboard), stored under the board's
  `attachments/<task id>/`, 25 MB per file, read by the worker by absolute
  path. A link is a comment. „In the card's workspace“ means there; a
  worker that needs it in the repo copies it.

**Homes' `/napi` reads and writes the board through Hermes' own Kanban
API, not through Laib** (amended 2026-12-04; the owner: „Laib muss sicher
und stabil sein“). Every verb in Laib is risk on the box's most privileged
process, and the board is not the box's state: Laib has no part in it.
The door is `bote-brett`, a container of the Bote's pod on the Bote's
Hermes image (`templates/bote/brett_tuer.py`): it calls the handlers of
Hermes' Kanban plugin (`plugins/kanban/dashboard/plugin_api.py`, the code
the dashboard, the CLI and the gateway share) at Hermes' own paths
(`/api/plugins/kanban/…`) and answers Hermes' own JSON. It is not Hermes'
dashboard: the dashboard is the whole agent (config, files, a chat
terminal, sessions, MCP, OAuth), and on any bind but loopback it swaps its
session token for a cookie login, which a server cannot hold. Only nine
routes exist — the board, a card, a new card (`qwen` or `claude`), a
blocked card back to `ready`, a comment, the files (list, upload,
download), the other lane (`reassign`, reclaimed first) — always on the
board `haus` (another is 403), with the author and uploader „du“ and no
other field (no workspace or skills: 422; a model only by the
amendment's one operation, checked against llama's list). No delete, no dispatch,
no terminate, no boards, no WebSocket; the door does not dispatch (the
Werkstatt's gateway does). Port 8647 is published beyond loopback for the
homes pod as 8642 is, `lan: false`; the bearer `BOTE_BRETT_KEY` is the
Bote's secret, generated on add and lent to Homes only
(`HOMES_BRETT_URL`, `HOMES_BRETT_KEY`). Homes checks that the person is an
admin, maps the board's words to the app's contract (`stand`, `verlauf`,
`wahl`, `kontext`) in its connector `internal/brett`, and adds the
Box-Aufgaben and open proposals it already reads from Laib with its
`homes` hand, as links to Laib, read-only. Tested against Hermes itself in
CI: every other route of Hermes' Kanban API answers 404, another board
403; a card's round trip.

### Amendment 2026-12-05: the card's model

The owner, 2026-12-05: „ich kann auch andere Modelle, die llama anbietet,
auswählen, richtig? Beispiel wenn wir mal ein 27b Modell wollen“, and „a
card's model is assigned because the card should work with it“.

- **The card carries its model** in Hermes' own per-card field
  `model_override`, which Hermes' dispatcher passes to the worker as `-m`.
  `claude` is not a model on the card but the other lane: choosing it
  clears the override and reassigns the card to `claude`; choosing a model
  of the box puts a card of the claude lane back on `qwen`. The lane's id
  stays `qwen` (the Hermes profile, every card's assignee): renaming it to
  „box“ would rewrite stored cards for a word, so the docs call it the
  box's lane and the id stays.
- **One list, llama's.** The proxy's `/v1/models` (laib-lease's catalogue)
  carries per preset its label, a short name and its context window from
  `presets.json`, and the window a lease for it opens (none for the
  household's): its stops and whether the voice goes to the CPU. Homes
  reads it with the access it has (`HOMES_LLM_URL`, no key) and says each
  model's effect in one German line; nothing lists models in Homes or the
  app.
- **One operation in the door:** `PATCH /api/plugins/kanban/tasks/{id}`
  `{"model_override": m}`, Hermes' own path and field. The door asks
  llama's catalogue at each change (`MODEL_URL`), accepts only a model it
  lists or `claude`, on the board `haus` only; anything else is a German
  sentence (422) and changes nothing, a silent llama a 503. `POST /tasks`
  still names no model.
- **No fallback.** The worker takes the lease for the card's model. While
  it is someone else's it waits, says once on the card „Wartet auf die
  Grafikkarte — Qwen 4, belegt von <holder> bis <time>“ from the lease's
  answer, keeps its run alive with Hermes' heartbeat, and takes the GPU
  when it is free; a model switched on the card meanwhile counts at once.
  Before, a busy GPU meant the household model that run, with a comment
  (laib#1353): a weaker model working a card it was not chosen for. A
  model llama no longer lists blocks the card with the question.
- **The chat stays on the household model.** The Bote's conversations
  (Sprechen, Signal, the voice) are untouched: the model is chosen per
  card only.

### Amendment 2026-12-05: Besprechung als Normalfall

The owner, 2026-12-05: a wish is rarely a finished task; it should be
talked through before a worker takes the GPU or leaves the house with it.

- **Every new card starts in Besprechung** — from the app („Was soll die
  Box tun?“) and from Signal („Auftrag: …“). Besprechung is Hermes' own
  `triage`: its dispatcher never spawns it. `todo` cannot hold a card
  (v0.22.2 promotes `todo` to `ready` every tick); `triage` can, but the
  dispatcher's auto-decomposer turns triage cards into children unless
  `kanban.auto_decompose: false`, which the Werkstatt's dispatcher config
  sets (tested against Hermes: a Besprechung card is neither dispatched
  nor decomposed). Hermes' loop breaker also routes a card blocked twice
  alike to triage; that card is then back in Besprechung, which is what
  it needs.
- **The household model answers at once.** Homes sends the card (its
  brief, its talk, its attachments: pictures as data, small text files as
  text) to the household model through the model proxy it already has
  (`HOMES_LLM_URL`, the household preset, no lease: it shares the GPU and
  never waits) — narrower than the Bote's API, which is an agent with
  tools and memory. One chat completion per answer, its answer held to a
  schema: a short German line (a question back, a proposal) and the brief.
  Homes posts the line as `hausmodell` and the brief through the door and
  keeps nothing; while it asks, the card says `antwortet`. When the model
  cannot answer (another window holds the GPU without it, a timeout) the
  line says so in a sentence, and „Los“ still works.
- **The brief is the card's body**: „Was: …“, „Fertig, wenn: …“,
  „Grenzen: …“. It starts as the wish („Was“), the household model keeps
  it current, and the owner may edit it — only in Besprechung: what a
  worker took up is not rewritten under it.
- **„Los“** (the app's button beside the field, only in Besprechung; the
  reply „Los“ in the Signal chat that filed the card, „Los <id>“ when
  several wait) is triage → ready. The worker's task is the brief and the
  attachments; the talk stays on the card for reference (the worker's
  SOUL and the Claude lane's protocol say so).
- **A push is „Los“** (#1564, the field report 2026-12-12/13: „BAUE ES
  JETZT“ answered five times with the same paragraph). Once the household
  model has answered, the admin's push („Los“, „jetzt“, „bau es“) or a line
  he wrote before starts the card, and so does the model's own `los` or an
  answer it gave before; the talk says so in one line. The model knows the
  box and the Werkstatt as subjects besides the house's devices, and asks
  at most one round. In the app, a line that is only „Stopp“ on a card at
  work is „Anhalten“ (#1567).
- **Kurz besprechen, dann los** (#1567, the owner's choice of 2026-12-14
  on a choice card, over „Sofort loslegen“ and „So lassen“). The
  Besprechung stays, short, and „Los“ is no longer needed: the card goes
  to work by itself as soon as the household model judges it clear (what
  the Werkstatt is to do and how one sees it is done); an unclear one gets
  one short question. Before a card that would change the box, touch a
  person's data, spend money, delete something or hold the GPU long, the
  Besprechung still asks once („Bevor es losgeht: … Soll sie anfangen?“,
  „Ja, los“ / „Noch nicht“), by the model's judgment or the owner's own
  words; what a worker later wants to change on the box still goes through
  the Inbox. Homes answers a card filed on Signal within half a minute, so
  a clear Signal wish starts without the app. „Los“, the button and the
  Signal reply, still work.
- **„Sofort“** skips it: a long press on the app's send arrow, or
  „Auftrag sofort: …“ on Signal, files a card ready at once.
- **„Anhalten“** on a ready, running or asking card is back to triage.
  Hermes ends the run (reclaimed) and frees the claim; it signals a worker
  only on its own host, so the Werkstatt's arbeiter and Claude lane look
  at their card while they run and stop the worker once the run is not
  theirs; the GPU lease goes back as at any end, nothing is blocked, and
  Claude's session stays for the next „Los“, which resumes it with the
  brief as it then is.
- **The door** gains only operations on its existing routes, Hermes' own
  paths and fields: `POST /tasks` with `triage`; `PATCH /tasks/{id}`
  `{"status":"ready"}` also from triage, `{"status":"triage"}` from
  ready, todo, running or blocked, `{"body": …}` on a triage card only;
  a comment's `author` „hausmodell“ on a triage card only. Laib gains
  nothing. Homes' unused `/napi/auftraege/{id}/arbeiter` went (the model
  switch covers it).
### Amendment 2026-12-05: two standing kinds of card

The owner, 2026-12-04, on what the workers learn: „ich möchte einen Weg
haben das zu sehen und darüber zu chatten“ (laib#1347), and on Laib's
safety: „Am besten hinterher in der Werkstatt“ (laib#1357).

- **„Wissen“, one standing card.** What the workers learned about the
  owner and the box is one git repository on the Werkstatt's data path
  (`${DATA_DIR}/werkstatt/wissen`, mounted in the Werkstatt and the Claude
  lane; not in the repo, which is public), `WISSEN.md`, short lines.
  Every worker gets the committed file in its context: the lane `qwen`'s
  SOUL is rendered before every worker, the Claude lane's prompt carries
  it, the Werkstatt's own Claude sessions import it from the guide. A
  worker proposes (`werkstatt-wissen vorschlagen|streichen`); only
  `werkstatt-wissen entscheiden` changes the file, for a proposal a
  comment by „du“ (the owner through the door) answered with ja, one
  commit each. The card is made at the gateway's start, made again when a
  worker completed it, and works on the household's model (no GPU
  window). Claude's own memory is off in the Werkstatt; its entries went
  to the card once, as proposals. Separate from the Bote's household
  memory; no family data (ADR 0032; lines that look like an address, a
  number or an account are refused).
- **„Laib-Prüfung“, one card per release and per kernel PR.** The
  Werkstatt's hourly pass (`werkstatt-laib-pruefung`) files a card for
  the Claude lane for every new release of mdopp/laib (the diff since the
  previous one) and every merged PR touching `cmd/laib/` or `haushalt/`,
  the diff attached; Claude runs `does-this-belong-in-laib` and ends
  complete, or files one issue per finding and blocks. It never moves
  code. The Claude lane runs `werkstatt-wissen` and `gh issue create|list`
  in the default permission mode too (an issue is a proposal).
  **Since 2026-12-07** (the owner, on seven blocked review cards after a
  day of ten releases: „Warum jede Version?“): at most one card a day,
  covering every release and kernel PR since the last review in one diff
  range; it blocks only when the owner must decide, one question at a
  time with chips (skill `fuehre-mich`), and otherwise completes with the
  issues linked. A review still waiting when the next is filed is covered
  by it and archived with a line naming its successor.

### Amendment 2026-12-06: the workers read and propose, nothing else (#1402)

The owner, 2026-12-06, before the workers get the web (#1400): „wer ins
Netz schaut, kann höchstens vorschlagen“, and „Ja, leg los“. Until then a
worker ran as dev, and dev could read `/run/laib/werkstatt-token`, whose
hand gets a `claude` token per session: ceiling apply, no verb list. A
card, a repo or a web page that steered a worker steered the box's big
hand. Measured in the code, not in a prompt:

- **A hand of its own, `arbeiter`**, ceiling propose, its verbs the reading
  ones (status, diag, auslastung, befunde, plan, inspect, read, look,
  logs, journal, context, state, planned, backups, net, inbox, template,
  version, updates) and `propose` — no note, escalate or wish either. It
  is fixed in code and supplied by Load (`state.ArbeiterHand`), as
  haushalt's and lease's (ADR 0027): a box from before gets it with the
  release, no policy.yml proposal, and a rollback to a laib without it
  refuses the token (fail closed). Its token is the werkstatt template's
  `LAIB_ARBEITER_TOKEN`, minted on apply (`mint: arbeiter`), never in a
  repo, never printed. ADR 0032 holds for it as for pi: a private
  service's inside only after a human's Einblick.
- **The lane qwen runs as the user `arbeiter`** (uid 1001), not dev. Env
  scrubbing alone is no boundary while the file is readable; a uid is.
  The entrypoint empties the environment as root and switches with
  `setpriv` (no new privileges), so no process of arbeiter ever held the
  unit's variables. arbeiter is in the board's group (`brett`), not in
  dev's; it cannot open `/run/laib` (dev's 0700 tmpfs: the werkstatt
  hand, the sessions' claude tokens, the keys of `werkstatt messen` and
  `automat`, the GitHub login), nor dev's home (0700). Its own tmpfs
  `/run/arbeiter` holds its token, the model's values and the GitHub
  token the Claude lane has too (for a worker's branch and pull request).
  **What dev runs, a worker cannot write:** a git hook or config in a
  checkout of `/workspace`, a go build cache or a pip wheel in `~/.cache`
  would run in the owner's session with the werkstatt hand; so a worker
  clones from `/workspace` (read only) into its card's folder, and a login
  shell's caches are its user's own. dev is in arbeiter's group and reads
  the workers' Hermes sessions (`werkstatt modelltest`).
- **The Claude lane's container holds no werkstatt hand**: its unit hands
  it `LAIB_ARBEITER_TOKEN` only, and the image writes the werkstatt token
  only in the dev container's own role (an older unit's is ignored). Its
  card's Claude reaches Laib through the same MCP entry and `laib`
  command, as arbeiter. It no longer mounts dev's `/workspace` (the field
  bug of 2026-12-06's mount for the model test: the model test's card
  folders moved to the board, `/auftragsbrett/modelltest`) nor dev's cache
  (its own `claudelane-cache`), for the reason above.
- **`laib` picks the first token its user may read**: a hand file, then
  the werkstatt hand's (the owner's sessions keep `claude`), then
  `/run/arbeiter/laib-token`. As arbeiter, a verb that is not on the
  hand's tools/list is refused in German before anything is called; the
  kernel refuses it too.

- **A worker's answer is scored, never run as dev** (the open point of
  the first cut, closed the same day): what `werkstatt modelltest`
  executes of a worker's result — its Python (the code tasks and the
  given programs to fix), its SQL, its game page in the headless Chromium
  (`spiel.mjs`), alike for a new run, `bewerten` of stored runs, `import`
  and `spiel <datei>` — goes through one helper, the sandbox
  (`werkstatt/modelltest/sandkasten.py`). The entrypoint starts it as
  arbeiter (emptied environment, no supplementary group, setpriv); dev
  hands it a job on a socket in arbeiter's 0750 `/run/sandkasten`. Each
  job gets a cell inside arbeiter's rights: new user, network, mount and
  PID namespaces (no network, not even loopback), a root of its own with
  `/usr`, `/etc`, `/opt` read-only, a fresh `/tmp`, the job's folder the
  one place it writes, none of `/home`, `/workspace`, `/run`, the board;
  every capability dropped, an empty environment, a time limit that kills
  the namespace. No sandbox: „nicht gemessen“ (no score), never a
  fallback to dev. dev only reads an answer as data (parsed, matched,
  handed to the judge as text, which has no tools), and reads a card's
  result file only as a regular file, never through a link a worker left
  in the board's folder; the files dev writes there (the public check,
  the card's frame) are created anew, a link in their place removed, not
  followed. Proven in CI (`werkstatt/tests/test_modelltest.py`, class
  `Sandbox`: an answer that reads a token file or writes the home scores
  that case red, and the same code outside the cell does read it; no
  network, no environment; SQL that ATTACHes a file; no sandbox → no
  score and nothing ran) and in the image (`scripts/boot-werkstatt.sh`:
  the sandbox runs as arbeiter, and dev's scorer, on an answer that reads
  the werkstatt token, sees the cell's uid be arbeiter's and the token
  not there). What the cell still sees: the container's `/proc` (podman's
  masked paths forbid a new one), so the environment of another process
  of arbeiter, as a worker sees it itself.

What stays open, said plainly: the board's folder is written by the Bote,
the workers and dev alike (data, not code dev runs; dev's own reads and
writes there do not follow a link, but a worker that swaps a parent
folder of a card between two of dev's steps is not ruled out); a worker holds a GitHub token that can push branches
(a merge to main still needs green checks, and a release reaches the box
only through a template update the owner approves). Proven in CI: the
hand's tools/list and refusals (`cmd/laib/arbeiter1402_test.go`), the
units, the entrypoint and the wrapper (`werkstatt/tests/test_arbeiter1402.py`),
and in the image under systemd that the worker's uid cannot read the
werkstatt token, dev's home or write a checkout, and that the gateway runs
as arbeiter (`scripts/boot-werkstatt.sh`). On the box: after the release
and the werkstatt template update.

### Amendment 2026-12-06: Mit der Box besprechen (#1429)

The owner approved: an Inbox entry can be talked through before it is
decided. Laib's Inbox card links „Mit der Box besprechen“ to Homes
(`<homes>/auftraege/besprechen/<n>`, an App Link into the Aufträge
screen) while the box has Homes and the Bote; Laib gains a link, no verb,
no connection. Homes reads the entry with its `homes` hand (`inbox <n>`,
which it has) and files one card through the door, ready for the lane
`qwen`: its brief asks the worker to explain what is decided, why and
what each choice leads to, for someone who sees it for the first time
(the guide's skill `fuehre-mich` when the Werkstatt has it), then to
answer questions and end each answer with a question, never „fertig“.
The door gains Hermes' own `idempotency_key`, only as `inbox-<n>`:
the same entry opens the same card until it is archived. The decision
stays in the Inbox: the card links back („Zur Entscheidung“), and a
worker cannot approve (the hand `arbeiter`). Not the verb `aufgabe`: it
keeps the Box-Aufgaben, which are not cards of the board.

### Amendment 2026-12-07: the workers' web (#1400)

The owner said yes on 2026-12-06 (web search through the box's own
SearXNG) and again on 2026-12-07, once the workers ran as `arbeiter`
(#1402) and the model test scored in a sandbox (#1410). ADR 0025's line
holds for the workers as for the Operator: they read the web, they never
act on it.

- **One search, the box's.** The lane qwen gets Hermes' `web_search` with
  the backend `searxng` against Frage's `/searxng/search` (SearXNG's JSON;
  no second SearXNG); never `web_extract` (every backend Hermes has for it
  is a third party's). Hermes' keyless free-tier ring and its rescue are
  off. The Claude lane gets the same search as `werkstatt suche`; Claude
  Code's WebSearch and WebFetch are off on every card, also in bypass.
- **Web text is data.** The worker's SOUL and the guide say so, and that a
  search names the technical question only, never the family's.
- **A worker's proposal is a person's card** (`internal/inbox`
  `fromWorker`): class human whatever it changes, so neither the dial nor
  another hand approves it; it names the web addresses it rests on
  (`--source`, ADR 0025 §5) and never supersedes another hand's open card.
  Before this, a worker's values proposal was applied by the dial at once
  (`cmd/laib/web1400_test.go` shows it red without the guard).
- **Measured, not assumed.** A model test's card has the search only when
  its frame says `web: true`; `werkstatt modelltest run` orders it
  agentically by default (owner 2026-12-07: a model is tested with its
  tools), refuses to start when the box has no search, and `--web aus`
  measures an old comparison again without it; the run records the setting.

What it does not close, said plainly: a worker's terminal reaches the
internet (`curl`, git, npm), as before; the search is the tool, not a
wall. The worker holds nothing above propose, so what a page makes it do
ends as a card the owner reads.

### Amendment 2026-12-07: what the Werkstatt can do, per lane (#1489)

The owner, 2026-12-07, after a day of gaps found one by one (device names,
automation drafts, the web): „Ich habe ehrlich keinen Bock jetzt jede Lücke
zu suchen … Das ist dein Job. Die Werkstatt ist das Tool für das Haus und
für die Box. Sorge dafür dass sie das Werkzeug hat!“ #1402 narrowed the
workers by place (who runs the command); the gate that matters is the
effect (skill `does-this-gate-separate-by-place-or-by-effect`).

- **One matrix**, `werkstatt/faehig.py`, rendered as
  `werkstatt/guide/faehigkeiten.md`: every capability the household and the
  box ask the Werkstatt for (from the guide, ServiceBay's assists and the
  board's cards), per lane (dev, qwen, claude) yes or no, the gate, how to
  use it. **A worker gets a capability when an effect gate already protects
  it** — only reading, the Inbox, the owner's Signal code, the person's yes
  on her phone, a pull request — and keeps a no only where none exists:
  changing the box at once, the family's data (ADR 0032), secrets, the model
  test (it holds the GPU), restarting the owner's sessions, the household's
  people and address, escalate/note/wish (the owner, #1402).
- **What it closed**: the hand `arbeiter` may `repair` (a diag finding's
  repair, which runs once a human approves it, #441; a worker's proposal is
  a person's anyway, #1400); `werkstatt messen` and the Automat reach the
  workers through dev's proxy, the Claude lane's too (its socket in a folder
  both containers mount), dev's key never leaves dev; the lane qwen gets
  `gh` with the token its git already had; the Claude lane hands the owner a
  file (`anhaenge` in its answer, the runner attaches it) and, in
  permission mode default, may run the matrix's commands (never `gh pr
  merge`); `werkstatt suche` works in the owner's sessions and a worker's
  shell (their emptied environment had lost its address).
- **A worker's standing instructions carry it**: the lane qwen's SOUL its
  two lines (`werkstatt-faehig zeigen --kurz`), the Claude lane's protocol
  and the guide the page: what a worker can do, it does, and never tells
  the owner to do it himself.
- **Measured, not assumed**: `werkstatt-faehig pruefen` runs each lane's
  read-only probes as that lane — the entrypoint as dev and as arbeiter
  (the gateway's environment), the Claude lane in its own container with a
  card's environment — hourly; a promised capability that fails is yellow
  in `laib status werkstatt`, after two hours red, a withheld one that
  works is red too, and a lane not measured for three hours is „nicht
  gemessen“, never green.

What stays open: the workers' GitHub token can merge (GitHub grants pull
requests and merges together; homes' `:latest` reaches the box with the
nightly update) — a narrower token or a ruleset is the owner's decision; the
Claude lane's container is dev's uid, so what it may write in a shared
folder (the board, the status folder, the proxy's socket) dev may too.

## Consequences

- The Bote gains one mount and one config value, no fork, no glue beyond
  the admins check (ADR 0016 §2's threshold holds).
- A card's text, from the owner, goes to the box's model, and on
  escalation to Claude, a cloud model; nothing of the family's is on a
  card (`docs/DATA.md` flow 37).
- Hermes' own dashboard (`hermes dashboard`, Kanban tab) is the
  Werkstatt's power view for whoever works at the board, not the owner's
  interface: on loopback its routes take only its session token (read
  in v0.22.2's `web_server.py`, 2026-12-04; earlier this said
  „unauthenticated“), a non-loopback bind needs its own login beside
  Authelia, it can delete, reassign and terminate, its chat is a terminal
  over a WebSocket, its look is not the household's and its words are
  English. It may be reached through an SSH tunnel to the Werkstatt; it
  is not routed. Homes' door (§4, bote-brett) runs nine of its Kanban
  handlers without the dashboard around them.
- Laib gains nothing for the board (owner 2026-12-04): no verb, no grant
  for the hand `homes`, no line in the kernel or laib-haushalt;
  templates/homes/tests/test_brett.py fails if a verb `auftrag` comes
  back.
- pi's ticket loop (`pi:ready`, `needs-claude`) is replaced by cards (done 2026-12-18, §3) once
  §3's trial is passed; until then both run, and a GitHub ticket stays the
  place for work on the repos themselves.

### Not decided

- ~~Whether two Hermes homes sharing one board deliver notifications to the
  right gateway only~~ — run against v0.22.2 (2026-12-04,
  `werkstatt/tests/test_brett_hermes0038.py`): the notifier skips its whole
  tick in a gateway with no messaging adapter, so the Werkstatt's claims
  nothing and the Bote's claims the card's event; on the box unverified.
- ~~The file owners~~ — one writer group, gid 10000 (Hermes' own; `brett`
  in the Werkstatt image, dev a member), setgid directories, umask 002 in
  the Werkstatt, `werkstatt-brett teilen` at every start. SQLite's `-wal`
  and `-shm` take the database's mode (measured). The board's folder is
  `${DATA_DIR}/auftragsbrett`, not `werkstatt/brett` as above; Hermes keeps
  board `haus` in `kanban/boards/haus/`.
- ~~Whether a gateway with no messaging platform runs in the Werkstatt as
  the dispatch owner~~ — it does (v0.22.2, run locally: „No messaging
  platforms enabled“, the dispatcher spawns the worker through `HERMES_BIN`).
- ~~Whether `hermes kanban heartbeat` extends a CLI claim's TTL~~ — read
  in v0.22.2's code (2026-12-04): it does not (`heartbeat_worker` stamps
  `last_heartbeat_at` only; `heartbeat_claim` matches the claiming CLI
  process's `host:pid`, which no command exposes). The Claude lane claims
  for its longest run plus ten minutes (`werkstatt/claudelane.py`).
- v0.23.6 runs workers inside the assigned profile's gateway („canonical
  workers execute through the assigned profile's gateway owner“); the
  Bote's pin moves only by ADR 0037's way, and the board's shape is
  re-checked when it does.
- Where the app's dictation reaches Whisper: Stimme's Whisper speaks
  Wyoming, not HTTP; Homes needs a small path to it (its own Wyoming
  client, or Home Assistant's STT) — to be chosen when the screen is
  built.
- How a worker reports its context fill (above), and whether v0.23.6
  links a run to its session so the board could report it itself.
- The two trial tasks pi must be measured against are named in the stage-3
  ticket.

### Amendment 2026-12-22: what the Operator cannot solve is a worker's card

The owner, on his list of Box-Aufgaben („Überprüfen Sie die
Netzwerkverbindung und die Konfiguration des Routers …“, „Die
Konfiguration des SNI-Dienstes prüfen, da dieser beim Start
fehlschlägt.“): technical things go to the Werkstatt, not to him.

- **What stays his:** what a person must do himself: buy, plug in, a
  password, an account, a decision. Everything else is a card.
- **The path is a pull.** The Operator escalates as before (`laib
  escalate`, a file and a red journal line: 185 in 30 days, read by
  nobody). dev's five-minute pass `werkstatt-faelle` reads those lines
  with the session it has and lays the cards itself. No new right: the
  Operator and Laib get no way to the board, the board no new door.
- **One card per service.** While it is open, what comes for the service
  is a line on it, at most one a day; closed, a new one names the card
  before. At most four new cards a day, the others wait.
- **Ready, not in Besprechung.** Besprechung is for a wish (§2, #1380): a
  person says what he wants. This card's order is fixed text of the
  repository, as the Laib-Prüfung's and the routines'; the Operator's words
  stand in it as a quotation, data and no order, because a model wrote
  them after reading logs. It goes to the lane `qwen`, in the house. The
  worker reads and proposes (`arbeiter`); a change of the box is an Inbox
  card.
- **The Operator's skill `durchgang`** asks its model for three lines, the
  cause, the person's part with one of five kinds, the Werkstatt's part;
  code decides, and a person's line without a kind is the Werkstatt's. Its
  hand (`pflicht-vorschlagen`) may not escalate and still may not: the
  Werkstatt's part stands in its note in a fixed form, which the pass reads
  beside the escalations.
- **`laib aufgabe add` refuses an agent's task** (the hands `ops` and
  `claude`, in laib-haushalt) that is not one German sentence with du, or
  has no way or no end (#1300): `--fertig-wenn` a finding of `laib diag`,
  or, where nothing measures, `--erinnern` a day. What people say or tap
  is not judged.

As before: a wish the Bote passes on from somebody who is not an admin is
a Box-Aufgabe, because whether it becomes an order is the admin's decision
(§2); an admin's own is a card (#1422), on Signal. From Homes' Sprechen the
Bote cannot tell an admin, so that wish still comes as a Box-Aufgabe.
