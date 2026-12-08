# ADR 0039 — Pflichten: the Operator's skills become Agent Skills, their time in one field Laib reads

Applies when you add or move one of the Operator's built-in skills, change
when one runs, give the Werkstatt a routine that runs by the clock, touch
`internal/skill`'s registry, the leaf `trigger/`, the Operator's runner
(`operator/skill.go` `Due`, `Step`; `operator/pflicht.go`) or the content
review of `skills/` in the state repo, bind a skill to a hand in
`policy.yml`, or list skills for Homes — or when you are tempted to let a
file's prose decide what an agent may do.

- **Status:** vorgeschlagen (proposed), 2026-12-06. The owner's decision of
  the evening, to be approved as written here: the built-in skills become
  standard Agent Skills, „Pflichten“ to him; the trigger goes into the
  skill, in a `metadata` field, cron-like, and Laib evaluates it itself
  without a model; Laib reads only that field and the name; the same format
  serves the Werkstatt's routines; a new or changed trigger is a box change
  and a proposal, with a minimum interval; what a skill may do stays the
  hand's verbs in `policy.yml`, `allowed-tools` is description, never a
  grant; fixed rules stay code or a script in the skill's folder. His
  addendum the same evening: no skill is hard-wired, Laib's ten only ship
  with it and the box overrides them; privilege is not a property of the
  file — each skill runs under a hand, the binding in `policy.yml`; safety
  rules stay in verbs and code; Laib serves the Werkstatt's guide skills
  too, for a Skills area in Homes. Addendum 2: the box's own skills, written
  with the owner on a card, one proposal with folder and binding, kept in
  the state; Laib's skills are defaults a box skill overrides, a release
  that changes an overridden one is a card with the diff; above `propose`
  only with an explicit yes, `destroy` never; Laib's part is store, list,
  bind, evaluate the trigger. The line caps lifted for this work: „Ja
  darfst du für die ganze Aktion“. Addendum 3 (owner, 2026-12-08, „ein
  Ort für alle Skills“): one folder for every built-in skill, one loader,
  `metadata.wer` says who runs it (§8).
- **One deliberate step beside „Laib reads only that field“** (the
  coordinator, before the owner decides: the PR must make nothing weaker):
  the kernel also reads `allowed-tools`, but only as a narrowing — a
  skill's grant is `allowed-tools` ∩ the hand's verbs, as ADR 0023's
  `tools` were, so a file narrows and never widens (3). Without it, moving
  a skill would have dropped the kernel's per-skill limit until each skill
  has its own hand. The owner decides this with the ADR.
- **Amends:** ADR 0023 (§§ on the skill file: a Pflicht is its second form;
  its grant stays the intersection with the hand, see 3). **Builds on:** ADR 0001 (no LLM code
  in the kernel), ADR 0019 (gates by effect), ADR 0027 (the Operator is a
  container of its own), ADR 0035 (what Laib holds).
- **Pilot:** `aktualisierung`, moved in the same PR, behaviour unchanged.

## Context

The Operator's work comes in skills (ADR 0023): a folder under `skills/`
with a `skill.yml` — `description`, `trigger` (`every`, `daily`, `weekly`,
`event`), `tools`, `more`, `limits`, `updates`, `lessons`, `context`,
`output`, `modell`, `run`, `prompt` — and, built in, a `run.py` for the
steps that must always happen (#839). The kernel parses every field, checks
it against the skill vocabulary and grants each skill the tools it names
that the hand `ops` reaches; the Operator's runner schedules by the trigger
and offers the model the granted tools.

That worked, and it is a format of our own. Meanwhile the Werkstatt's
guide skills (`werkstatt/guide/skills/*/SKILL.md`) are already the
[Agent Skills](https://agentskills.io/specification) standard — a folder,
a `SKILL.md` with `name` and `description` in its frontmatter, the
instructions as its body, scripts allowed — which Claude Code, pi and
Hermes load as they are. Two formats for one idea, and a third mechanism
for the Werkstatt's own routines: `werkstatt/entrypoint.sh` runs
`werkstatt-boxcheck`, `werkstatt-docprobe` and `werkstatt-laib-pruefung`
(which lays a card on the Auftragsbrett) from a shell loop, hourly, with a
week kept in a script's own file.

`skill.yml` also mixes three kinds of thing: when it runs (the box's
concern), what it may do (the kernel's), and the rules of the work (limits,
where the model decides — the Operator's). The owner, 2026-12-06: one
format, the time in the file, Laib reads one field.

What was there before (CLAUDE.md, „weigh a change against what worked
before“): the `skill.yml` table, ADR 0023's kernel narrowing per skill, the
Operator's `Due` for every/daily/weekly. What gets better: one format the
agents already read, one place for a Pflicht's time that the owner sees on
a card, the kernel reading three fields instead of thirteen. Nothing gets
weaker: the kernel keeps narrowing each skill to the tools its file names
(3), and the Operator's `RULES` are a second fence behind it.

## Decision

### 1. A Pflicht is an Agent Skill

A Pflicht is a folder `skills/<name>/` with a `SKILL.md` in the standard's
form: frontmatter with the standard's fields only (`name`, `description`,
`license`, `compatibility`, `metadata`, `allowed-tools`; any other field is
refused), the body the instructions — the model's text, as `prompt:` was.
Built in, the folder may carry its script, `run.py`, run by the Operator's
runner through `skills/laibskill.py` as before (#839). „Pflicht“ is the
owner's word for the Operator's scheduled work (glossary, ADR 0021);
„skill“ stays the name of the file format and of the Werkstatt's guide
skills.

### 2. The time is in the file, one field, and Laib evaluates it without a model

`metadata.trigger` (the standard's `metadata` is a string map) holds when
the Pflicht runs, in one of four forms (`berichtszeit` added by the Migration's decision):

| Form | Example | Means |
|---|---|---|
| cron, five fields | `"30 5 * * *"`, `"0 10 * * 6"` | minute hour day-of-month month day-of-week on the box's clock; lists, ranges, steps; both day fields restricted means either, as cron reads it |
| `takt` | `takt` | every tick of the Operator (`box.yml operator.tick`), as `every: ${TICK}` was |
| `berichtszeit` | `berichtszeit` | daily at the box's report hour (`box.yml operator.reportAt`, 07:00 by default), as `daily: ${REPORT_AT}` was; the hour is a box setting, not the file's (Migration) |
| `ereignis: <name>` | `"ereignis: rot"` | when Laib raises the event: `rot` (a red journal line, or a red a look sees first), what `event: red` was; `durchgang-rot`, raised besides `rot` by the red line of a Durchgang — an `apply` whose reason is Laib's run of approvals („Freigaben #3, #4 (…)“) — which `durchgang` listens to (before, it ran on every red and its script ended idle on any other); a new event comes with the code that raises it |

One parser for both sides, the shared leaf `trigger/` (it imports nothing
of laib, like `atomicfile/`): the kernel checks the field when it lists a
skill and refuses a Pflicht whose trigger is none, never fires, or fires
more often than **every ten minutes** (`trigger.MinGap`; what must run more
often is `takt`'s); the Operator decides when it is due and never runs a
cron Pflicht sooner than ten minutes after its last run. A Pflicht seen
for the first time waits for its next time. A slot a busy model skipped is
tried again at the next step, as daily and weekly ones were (#550).

**Laib reads three fields: `name` (which must be the folder's),
`metadata.trigger` (when) and `allowed-tools` (which narrows, 3).**
`description` is shown by `laib skill list`; the body is handed to the
model; nothing else of the file is interpreted.

### 3. Every skill runs under a hand; the binding is the owner's

Addendum of the owner, 2026-12-06: **no skill is hard-wired any more.**

- All skills are equal and share one format. Laib's ten are only the ones
  that ship with Laib — source `laib`, as a built-in template is — and the
  box overrides any of them by a proposal (a state repo folder of its
  name). Nothing in the code treats a shipped skill as special.
- **Privilege is not a property of the skill file.** A skill cannot
  declare itself privileged: not in its frontmatter, not in
  `allowed-tools`, not in its prose, not in its script.
- **Each skill runs under a hand, and the binding skill → hand is in
  `policy.yml`**: the owner's decision, changed only through the Inbox like
  every other line of `policy.yml`. The hand's verbs are the most the skill
  can do; within them the kernel keeps ADR 0023's per-skill narrowing (next
  point). No verb outside the skill vocabulary (`approve`, `rollback`,
  `restore`, `remove`, `token`, any of tier `destroy`) is ever granted,
  whatever the hand's ceiling. „Privilegierte Skills“ are therefore skills bound
  to a stronger hand — for example a hand that reads and notes, one that
  proposes, and `ops`, which repairs and restarts. Until the binding
  exists every skill is bound to `ops`, as today.
- **`allowed-tools` narrows and never widens.** The kernel grants a skill
  `allowed-tools` ∩ the hand's verbs, exactly as a `skill.yml`'s `tools`
  (ADR 0023, `internal/mcp/skill.go` `SkillsFor`), and its per-call gate
  (`X-Laib-Skill`) refuses every other call in the skill's name. A verb the
  file names that the hand lacks stays denied; a verb the hand has that the
  file does not name is never granted; a name that is not `laib_<verb>` of
  the vocabulary, or a list without `laib_note`, refuses the file. So a file
  can make a skill smaller than its hand, never larger. Any menu in the
  prose is only text.
- A skill's script may **narrow** what its session is offered: its
  `RULES`, a Python dict beside `run()` with `skill.yml`'s old field names
  (`tools`, `limits`, `updates`, `lessons`, `modell`, `output`, `context`),
  read by the Operator through the scripts' door (`laibskill.py --rules`:
  the guard on, no token, no address). That keeps a judgement's menu short
  and a session's calls counted — a **second fence** in the Operator behind
  the kernel's; it never widens the grant, and it is **not where safety
  lives**.
- **Safety rules that must hold whatever the text says stay in verbs and
  kernel code** — `propose --routine`'s checks (ADR 0037), the backup's,
  the envelope's own-proposal rule for `apply`, the content review's class
  human — never in a skill's prose or in its `run.py` alone. A rule that
  only a skill's script enforces is a convenience; if breaking it would
  hurt, it moves into the verb.

`granted` stays the intersection of the skill's tools and the hand's verbs
(`internal/mcp/skill.go` `SkillsFor`), for a Pflicht with `allowed-tools`
as its tools. **Until each skill is bound to its own hand, that per-skill
narrowing is the in-kernel limit**: the pilot runs under `ops` (ceiling
apply), and the kernel still refuses `restart`, `apply`, `exec` and `write`
in `aktualisierung`'s name (`cmd/laib/pflicht0039_gate_test.go`, through
the MCP handler with the ops token). The Operator's `RULES` narrow once
more (`operator/pflicht.go`, `operator/pflicht0039_test.go`, which also
shows they hold if the kernel's grant were wider). The binding to a
narrower hand is the next step, and makes the hand itself as small as the
work: `aktualisierung` belongs under a hand that proposes and notes.

**Counts and patch-only are the Operator's, on purpose** (#1443). A
`skill.yml`'s `limits` and `updates: patch` were checked by the kernel
(#376); a Pflicht's are its `RULES`, held by the Operator
(`operator/bounds376_test.go`: `aktualisierung` files at most three
proposals, patches only). The kernel does not repeat them: the hand's
ceiling is `propose`, and every proposal still waits for a person's yes, so
what the kernel would add is a refused fourth card, not a refused change.
A Pflicht the owner sets on the box has no script and so no `RULES`; the
Operator gives it three proposals of each kind (`propose`, `repair`,
`wish`) a session (`operator/pflicht.go`, `TestABoxPflichtProposesAtMostThreeTimes`),
and the card that brings it or changes it names its tools before and after,
or says its head no longer parses (#1442, `internal/review`).

### 4. A new or changed time is a box change, gated by effect

- A Pflicht in the state repo (`skills/<name>/SKILL.md`) is added or
  changed only by a proposal, class human like every file under `skills/`
  (ADR 0023). The content review names its time on the card: „gibt dem
  Operator die Pflicht x, Zeit „0 10 * * 6““, „ändert die Zeit der Pflicht
  x: „0 10 * * 6“ → „0 9 * * 6““, or „ändert den Text …, nicht ihre Zeit“
  (Ablauf L-108). A state repo's Pflicht brings no script (refused, #839).
- A shipped Pflicht's (source `laib`) time is code: it changes in a pull
  request of this repo, under its CI, and reaches the box with a Laib
  release. The box overrides it by a proposal: a state repo `SKILL.md` of
  its name replaces it (3), its time named on the card — and, today, loses
  its script; a time-only override waits until someone needs it.
- Binding a skill to a hand, or to another hand, is a change of
  `policy.yml`: class human, the owner's in the Inbox (3).
- The minimum interval is the kernel's (2), not the file's.

### 5. The Werkstatt's routines take the same form

A Werkstatt routine — „lay a card on the Auftragsbrett“ on a time — is a
`SKILL.md` with `metadata.trigger`, the body the card's text. One grammar,
one parser: the Werkstatt evaluates the time with the same `trigger/` leaf
(a small command built from this repo into the Werkstatt image), and lays
the card itself with its own access to the board, as it does today. **Laib
does not run them and gets no Auftragsbrett client** (the skill
`does-this-belong-in-laib`: that would be a relay). What is Laib's is the
gate: a routine the owner sets on the box lives in the state repo
(`routinen/<name>/SKILL.md`), enters by proposal with its time on the card,
and the Werkstatt reads it with a read verb. The Werkstatt's built-in
routines (boxcheck, docprobe, laib-pruefung) move out of the shell loop
into that form in the Werkstatt's own PR. This ADR fixes the format and the
grammar; the Werkstatt's runner is its own issue.

**Built (2026-12-07):** the runner is `werkstatt-routinen`, Go in
`werkstatt/routinen` (its own line cap; of laib it imports only the leaf
`trigger/`, and nothing imports it), built from this repo before every
Werkstatt image and copied into it. The Werkstatt's five-minute loop
(`werkstatt/entrypoint.sh`) calls it on every pass, as dev, on the box's
clock (`WERKSTATT_TZ`): a slot fires within five minutes of its time. A
routine is a cron time only (`takt` and the events stay the Operator's),
`metadata.lane` names the lane (`claude` by default); its card has the
description as the title, the body as the text, and the key
`routine:<name>:<slot>`, so a pass that died after the card files it once.
The same rules as a Pflicht: at most every ten minutes after its last run,
seen first it waits for its next time, a failed card keeps the slot for the
next pass. It reads the image's `/opt/werkstatt/routinen` and the box's
`routinen/` (`laib state`), the box's winning by name; the content review
names a routine's time on its card (L-112). Why the Werkstatt and not the
kernel: Laib would need a client of the Auftragsbrett and a scheduler for
another program's work — a relay; Laib keeps only the file and the gate.
boxcheck, docprobe and laib-pruefung stay in the hourly pass: they run
checks and attach diffs rather than lay a card at a time, so they are not
routines of this form; no routine is built in yet.

### 6. Laib serves the Werkstatt's guide skills too, so Homes can list them

The owner, 2026-12-06: Homes' Aufträge screen gets a Skills area, read-only
first. Laib serves every skill it knows in one list — its Pflichten
(source `laib` or the box's), and the Werkstatt's guide skills
(`werkstatt/guide/skills/*/SKILL.md`, which ship in this repo) — with name,
description, source, the time where there is one and the hand it is bound
to, through a read verb Homes' hand may call (`laib skill list` grows a
source; no second registry). Homes never edits a skill: an edit or a trial
becomes a card on the Auftragsbrett, and its change reaches the box as any
change does, by a proposal. **A trial's proposals are marked „Probe“ and
change nothing**: the Inbox shows them as a trial's, and no approval
applies them (built: the inbox entry's `probe: true`, set by `laib propose
--probe`, the MCP argument `probe` or the header `X-Laib-Probe` that the
Werkstatt's `laib` sends in a session with `LAIB_PROBE`; `ApproveChecked`
refuses it for every caller, Ablauf L-120; the trial's card carries it as
the Bote's door's `metadata: {"probe": true}`, kept as the card's Hermes
`tenant` `probe`, and both lanes run such a card with `LAIB_PROBE=1`). Serving the guide skills is reading files Laib ships, not a
relay of another service (`does-this-belong-in-laib`); the Skills area,
the „Probe“ mark and the verb's new source are their own PRs.
**Built (2026-12-07), the contract for Homes:** `laib skill list` gives each
entry `kind` (pflicht, grundsatz, wissen), `source` (laib, box), `hand`,
`body`, `trigger_text`, `last_run`, `next_run` (docs/INTERFACE.md). The guide
skills are embedded from `werkstatt/guide/skills` (the minimal way: files of
this repo, no call to the Werkstatt); the Werkstatt's knowledge is read as
`laib read` reads, inside its declared data path — a read of another
service's file for a client, which the owner weighs against Homes asking
the Werkstatt itself (`does-this-belong-in-laib`). The hand `homes` gets
`skill` in the default policy (the box's has it already).

### 7. The box's own skills, independent of any Laib release

Addendum 2 of the owner, 2026-12-06:

- **A new skill is written with the owner on a card** (Homes' Skills area,
  „Neuer Skill“), and the owner picks its hand from the hands that exist.
  The result is **one proposal** in the Inbox: the skill's folder plus its
  binding in `policy.yml`. Approved, it lives in the box's state — the state
  repo, versioned like `box.yml` and the values, in the nightly backup —
  not in Laib's repo or image, and no Laib release touches it.
- **Laib's own skills are the defaults.** A box skill of the same name
  overrides one deliberately. When a Laib release changes a skill the box
  overrides, the owner gets a card with the diff between the shipped
  version he overrode and the new one — never a silent overwrite, and the
  box's version stays until he decides.
- **A new hand is a policy change**, so it is a proposal too.
- **Bounds no card can lift by accident:** a box skill is never bound to a
  hand whose ceiling is above `propose` unless the human's approval says so
  explicitly (the card names the ceiling, and the approval of that binding
  is its own tap, not one of „Alle freigeben“); and **no skill ever gets
  `destroy`** — no verb of tier `destroy` is in the skill vocabulary,
  whatever the hand's ceiling, as `approve` and `rollback` are not
  (`cmd/laib/pflicht0039_test.go` holds that today), and a proposal of
  class `destroy` stays a human's (ADR 0019). Both bounds are kernel code:
  the vocabulary now, the ceiling check when the binding is built.
- **Built (2026-12-07):** `laib propose --skill <name> --hand <hand>
  [--decke apply]`, the `SKILL.md` on stdin, is the one card (folder +
  `policy.yml skillHands`, a new `proposal.Edit.Files` that writes whole
  files only under `skills/`); a hand above propose needs `--decke` and the
  card says so; an override keeps the shipped version in
  `skills/<name>/.laib/`, and `laib updates --run` files the release's diff
  card (`inbox.ProposeOverrides`), once per shipped version.
- **Laib's part stays minimal: store, list, bind, evaluate the trigger.**
  Laib stores the folder (the state repo), lists every skill with its
  source, time and hand, holds the binding in `policy.yml`, evaluates
  `metadata.trigger`. Writing a skill with the owner is the Werkstatt's
  card; running it is the Operator's (or the Werkstatt's, for a routine).

### 8. One place for all skills, one loader, and who runs it in the file

Addendum 3 of the owner, 2026-12-08, approved on the design page „Ein Ort
für alle Skills“. **Why:** the skills already had one format, but four
folders (laib `skills/`, the box's `skills/`, `werkstatt/guide/skills/`,
`werkstatt/routinen/`) and three readers (`skill.Load`, `skill.Guide`,
werkstatt-routinen's own). The folder added last, the Werkstatt's
routines, was never joined to the list: the owner found no weekly
Modellausschau in the Homes app's Skills area.

- **One folder.** Every built-in skill is `skills/<name>/SKILL.md` in this
  repo: the Operator's Pflichten, the Werkstatt's routines and the
  Werkstatt's guide skills. The box's own stay the state repo's `skills/`,
  same format. `werkstatt/guide/skills/` and `werkstatt/routinen/eingebaut/`
  are gone, and so is the state repo's `routinen/`.
- **Who runs it is in the file:** `metadata.wer` — `laib` (the Operator),
  `werkstatt` (werkstatt-routinen lays its card for `metadata.lane`) or
  `lesen` (nobody: a Grundsatz the Werkstatt's agents read). Required; a
  skill without it is refused. The Operator is handed only `wer: laib`
  (`SkillsFor`), werkstatt-routinen takes only `wer: werkstatt` and passes
  over the rest without a problem.
- **One loader:** `skill.Load` reads both folders for everyone; `Guide`
  is gone. `laib skill list` gives Homes the Operator's Pflichten, with a
  Werkstatt on the box its Pflichten (kind `pflicht`, hand = its lane, its
  last run from werkstatt-routinen's `routinen.json` in dev's home, read
  inside that data path as the knowledge is), the Grundsätze (kind
  `grundsatz`) and the knowledge (kind `wissen`, still its own entry). The
  app needs no change.
- **One time notation** stays the leaf `trigger/`'s (cron, `takt`,
  `berichtszeit`, `ereignis: …`), which the Operator and werkstatt-routinen
  already shared: Modellausschau's `0 7 * * 1` is the same notation as
  aktualisierung's `0 10 * * 6`. Nothing is converted.
- **The Werkstatt's image** carries laib's `skills/` as
  `/opt/werkstatt/skills` (copied into the build context before the
  image) and links every skill for Claude Code and pi as it linked the
  guide's; the image is rebuilt when `skills/` changes.
- **A box routine** is proposed like any box skill (`laib propose --skill`
  with `wer: werkstatt`), without a hand: it runs in its lane, not under a
  hand of Laib's; the content review names its time (L-112).
- **No compatibility path** (owner 2026-11-28): `laib serve` rewrites the
  state repo once at start (`skill.Umzug`): each `routinen/<name>/` moves to
  `skills/<name>/` with `wer: werkstatt`, each `skills/<name>/SKILL.md`
  without `wer` gets `wer: laib`, committed and journaled; a second start
  finds nothing.

## What stays out of Laib

Laib parses a name, one field for the time and `allowed-tools` as a
narrowing (never a grant). It does not interpret the prose, the
description, `compatibility` or any other `metadata` key;
it runs no model to decide when or whether a Pflicht runs; it takes no
privilege from a skill's file, only from the hand `policy.yml` binds it to;
it holds no scheduler for the Werkstatt and no client of the Auftragsbrett. The
`trigger/` leaf is about 200 lines: a cron parser, `takt`, the event names,
the minimum interval.

## Migration

- The built-in skills move one at a time, each in its own PR, behaviour
  unchanged and proven by the tests it already has: `skill.yml` becomes
  `SKILL.md` (description, `metadata.trigger`, the prompt as the body), its
  mechanics become `run.py`'s `RULES`. A skill without a script gets a
  `run.py` of `RULES` alone or waits until it has one. Until a skill moves,
  its `skill.yml` stays and the kernel reads it as before; a folder with
  both is refused.
- Mapping of the old triggers: `every: ${TICK}` → `takt`; `daily: "05:30"`
  → `"30 5 * * *"`; `daily: ${REPORT_AT}` → `berichtszeit` (decided
  2026-12-07, below); `weekly: "Sa 10:00"` → `"0 10 * * 6"`;
  `event: red` → `"ereignis: rot"`.
- **The report hour's form, decided:** a word in the file, the hour stays a
  box setting. `metadata.trigger: berichtszeit` means daily at
  `box.yml operator.reportAt` (`OPERATOR_REPORT_AT`, 07:00 by default); the
  leaf resolves it to a daily cron at that hour (`trigger.T.At`), the
  Operator does so before `Due`, and the minimum interval holds as for any
  cron. A fixed time in the file would have dropped the box's setting, and
  changing it would then have meant overriding the Pflicht — which today
  loses its script; a placeholder inside a cron expression would have been
  a second grammar. `morgenbericht` and `lehre` take it.
- The pilot, `aktualisierung`: `"0 10 * * 6"`, its `RULES` as its fields
  were (tools `updates propose note inbox diag`, `limits {propose: 3}`,
  `updates: patch`, `modell: urteil`, `output: propose`); its runner tests
  (#287, #376, #528, #544 web, #859) pass unchanged; its key in the
  Operator's `last-run.json` is its name, so its clock carries over.
- Next, before the second skill moves: the binding skill → hand in
  `policy.yml` (3) and the hands it needs (one that reads and notes, one
  that proposes), each binding a card for the owner; `aktualisierung` then
  moves from `ops` to the proposing hand. `builtin` becomes the source
  `laib` in `laib skill list`.
  **Built (2026-12-07):** `policy.yml skillHands: {<skill>: <hand>}`, the
  hands `pflicht-lesen` (status diag journal inbox note: `morgenbericht`) and
  `pflicht-vorschlagen` (the union of the proposing Pflichten' tools: all
  others but `vorfall`), `vorfall` under `ops`; in `state.DefaultPolicy`, so a
  new box has them. The Operator keeps one token (ops): the binding is a
  reach, not a caller — the kernel's skill gate holds a call in a skill's
  name to bound hand ∩ caller's hand ∩ `allowed-tools`. Every built-in
  Pflicht's grant is the same as under ops (`cmd/laib/hand0039_test.go`);
  a running box gets the hands and the binding by one proposal of
  `policy.yml`, the owner's.
- When the last `skill.yml` is gone, the old trigger forms, `check()`'s
  fields and `Due`'s every/daily/weekly go with it.

## Consequences

- One format for every agent instruction in the household: the Operator's
  Pflichten and the Werkstatt's guide skills and routines are folders with
  a `SKILL.md`; any Agent Skills client can read them.
- The owner sees when a Pflicht runs on the card that changes it and on
  Laib's Status page („Pflicht, Zeit „0 10 * * 6““), and can read it in the
  file; nothing about when or what is left to a model.
- diag's „Fähigkeit x braucht y“ finding and the Inbox's grant card (#575)
  read a skill's tools, for a Pflicht its `allowed-tools`, and work as
  before.
- The kernel reads less (three fields instead of thirteen); the Operator
  reads a script's `RULES` once per session (one short Python process).
- No skill is special: Laib's ten are shipped defaults the box can
  override, and what a skill can do is the hand `policy.yml` binds it to,
  never its text or its script. A stronger skill is a skill bound to a
  stronger hand, and that binding is always the owner's tap.
- Safety that must hold whatever a skill says lives in verbs and kernel
  code; a skill's `RULES` only narrow.
- Nothing gets weaker by moving: the kernel's per-skill narrowing of ADR
  0023 holds for a Pflicht through its `allowed-tools`, and the Operator's
  `RULES` are a second fence. The binding to its own hand then narrows the
  hand itself (3).
- The box grows its own skills without a Laib release: written on a card,
  one proposal with the folder and the binding, kept and backed up in the
  state repo; an override of a shipped skill is deliberate, and a release
  that changes it shows the owner the diff on a card (7).
- A box skill above `propose` needs an explicit yes for that ceiling; no
  skill ever gets `destroy` (7).
- Homes can list every skill — Laib's, the box's, the Werkstatt's guide
  skills — read-only; edits and trials go through cards, and a trial's
  proposals („Probe“) change nothing (6).
- Lines: the kernel 24,756 → 24,921, the Operator 3,302 → 3,405, the leaf
  `trigger/` 197 (its own cap, 220), each raised under the owner's yes for
  this work.
- Open: a time-only override of a shipped Pflicht. Built (2026-12-07): the binding
  skill → hand and its hands (3), the Werkstatt's runner (5), Laib's side of the
  Skills area and „Probe“ (6), „Neuer Skill“ as one card, the release-diff card for
  an override and the bound on binding above propose (7); `durchgang` listens to
  its own event, `durchgang-rot`.
