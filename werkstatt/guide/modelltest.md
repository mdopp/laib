# The model test (`werkstatt modelltest`)

The box's local models, tested the same way any time and compared (owner
2026-12-05: „Baue die Tests für die Modelle bitte so, dass wir diese
jederzeit mit anderen Modellen wiederholen können und die Ergebnisse
verglichen werden können.“). It lives in the Werkstatt, not in Laib, and
changes nothing on the box. To bring in a new model, follow the skill
`modell-pruefen` (`guide/skills/modell-pruefen/`): it finds the quant that
fits, stops for the owner's yes on the preset, runs these tests and writes
the report.

```
werkstatt modelltest run qwen4-35b-a3b gemma-4-12b --suite alle       # agentic, as cards
werkstatt modelltest run claude --suite schwer --wiederholungen 1      # the Claude lane as a reference
werkstatt modelltest run claude-sonnet claude-opus --suite schwer        # Sonnet and Opus as references
werkstatt modelltest run qwen4-35b-a3b --modus einmal --denken mittel  # one request per task
werkstatt modelltest run qwen4-35b-a3b --suite schwer --denken hoch     # a thinking level, agentically
werkstatt modelltest run qwen4-35b-a3b claude --suite offen             # agentically always with the box's web search
werkstatt modelltest run qwen4-35b-a3b --suite schwer --web aus          # only to measure an old comparison again
werkstatt modelltest run qwen4-35b-a3b --suite offen --modus einmal      # what a model guesses with no tool at all
werkstatt modelltest run bonsai-27b gemma-4-12b --suite haushalt        # as the Bote: Hermes with its profile, a fake house
werkstatt modelltest run gemma-4-12b --suite haushalt --ton             # … and the replies' tone judged beside the points
python3 /opt/werkstatt/modelltest/passt.py <repo> <datei> --ctx 98304   # does it fit the card? (GGUF header only)
werkstatt modelltest run qwen4-35b-a3b --suite schwer --skill fertig-pruefen      # A/B of a skill: loaded …
werkstatt modelltest run qwen4-35b-a3b --suite schwer --ohne-skill fertig-pruefen # … and taken away
werkstatt modelltest vergleich                 # table on screen; bericht.md/.html a local working copy
werkstatt modelltest senden                    # every stored run to the page again (the backfill)
werkstatt modelltest bewerten <lauf-id>        # score stored answers again with today's checks
werkstatt modelltest bewerten <lauf-id> --ton  # haushalt: also judge the tone of the stored replies
werkstatt modelltest run leiter:qwen4-q4 --suite schwer      # the ladder: off, not sure → check at maximal → redo
werkstatt modelltest run leiter:bonsai-27b>qwen4-q4 --suite schwer   # … with another model as the checker
werkstatt modelltest plan --stunden 6          # the tests queued on the page, one after the other
werkstatt modelltest sofort                    # „Jetzt starten“ and „Entfernen“ of the page (the entrypoint runs it)
werkstatt modelltest import /workspace/modell-vergleich   # the first comparison, marked as Vorlauf
werkstatt modelltest run qwen4-q4 claude --suite spiele  # the two hardest tasks: a voxel world with agents, a pinball
werkstatt modelltest spiel seite.html          # the game check alone (--art flipper|voxel for spiele's)
werkstatt modelltest spielhalle                # every stored game to the Spielhalle again (the backfill)
```

Model names are llama's aliases (`GET $MODEL_URL/models`). Each task runs
`--wiederholungen` times (default 3); the table shows mean and spread.
When the first two cards of a run both block within a minute, the lane
cannot work (it does not see the folder, a login, a model): the run stops
there with what the lane said, instead of putting up every other card.
Exit 0 every run complete, 1 a run incomplete, 3 refused (no key, no
board, the GPU held by someone else: the sentence says who and until when).

## Two modes

**agent** (the default; owner 2026-12-05: „Da wir agentisch arbeiten,
sollte es den Modellen erlaubt sein zu testen und nachzubessern.“, and
„Wir können es über die fertigen Methoden laufen lassen.“). Each task is a
real card on the Auftragsbrett (`/auftragsbrett`, board `haus`), put there
with the Werkstatt's own `hermes kanban`, straight to work (no
Besprechung), bound to the model under test (the card's model field) and
assigned to its lane: `qwen` for llama's models, `claude` for the
reference (`claude` Claude Code's default, `claude-sonnet` and
`claude-opus` that model via `claude -p --model`, each its own row in the
table). The Werkstatt's gateway dispatches it like any card; the qwen
lane's worker takes the GPU lease itself and waits while someone else
holds it. So the test measures exactly what a card gets — the lane's
profile, tools, turns and window — and the board, the lease and the lanes
with it.

The card's folder is a throwaway folder on the board
(`/auftragsbrett/modelltest/<lauf>/<aufgabe>`, group-writable: the
workers run as another user than dev, #1402) with the task's public check: `python3
pruefe.py`, as often as the model likes. It knows only a public part (one
visible test case of several, the shape of the answer, the SQL on sample
data; for a game what a person sees: `blick.mjs`, the public half of the
scoring's own browser check, opens the page in the Werkstatt's Chromium at
phone size, taps and drags like a finger, says which part of the game's
core is missing and what it measured, and leaves three screenshots in the
folder, `bild-start.png`, `bild-5s.png`, `bild-eingabe.png`); the scoring
cases, the rubric and the game's hidden checks are not in the folder. A
game's brief tells the model to test what reaches the person, look at the
pictures and fix until it really plays (owner 2026-12-10: „Wirklich zu
testen, was beim User ankommt.“). Every check is noted,
so the result says whether the model found a failure itself and fixed it
(`selbst repariert`: first check red, a later one green).

One card at a time: put up, worked, scored, archived. Its title starts
with „Modelltest:“, its author is `modelltest`, so in the Aufträge there is
at most one, and it is gone once scored. A card waits behind the lane's
other cards (one per lane at a time) and the gateway's 30-second tick.
Limits per card: 20 minutes of work plus 15 for the lease and loading
(Hermes' max-runtime, then the card is blocked: a timeout scores what the
folder holds); a card no lane takes in 3 hours ends the run as an error.

What the run measures besides the score: model calls (`Züge`) and tool
calls, tokens and the model that answered, the skills it opened and
whether it thought, from the worker's session in the gateway's Hermes
(`/home/arbeiter/.hermes/profiles/qwen/state.db`, arbeiter's: dev cannot
open it). werkstatt-brett-arbeiter sums that session up as arbeiter at the
end of the card, into the run's `sitzung_auszug` (numbers, skill names, no
message text; `modelltest/sitzung.py`), and the test reads only that. When
it is missing the card is still scored, with a `hinweis` saying why the
calls and tokens are unknown. And the card's time. The lane is **not a sandbox**: the worker (the user `arbeiter`
since #1402, the Claude lane as its container's dev) can read the test's
own files in a checkout of laib in `/workspace`, or on GitHub. In the image the tasks, the checks and the
references are dev's alone (Containerfile; the Claude lane closes them at its start), earlier runs are
0700, and a finished card's folder is closed to the next. A worker that read or ran one all the same, or
read another card's folder, is marked `blick_in_loesung`: „gesperrt“, no points, not counted, its own
column. Naming a path, listing a folder and a refused read are no look (`sitzung.py`, `blick`). On the
Claude lane another card's folder stays readable (it runs as dev): there only the mark holds.

A card that ended (done, blocked, out of time) without its result file in
the folder scores 0 („ohne Datei“, its own column: a person would have got nothing), with the reason and where a file of that name went
instead (2026-12-06: Gemma wrote into a folder literally named
`$HERMES_KANBAN_WORKSPACE`); `bewerten <lauf>` applies this to a stored
run too. Only a lane's error stays an error.

**A skill's effect, and the thinking level** (agentically). Without
a flag the worker is offered every guide skill (Hermes' skill index) and
decides itself whether to open one; the run records which it opened
(`skills_gelesen`; on 2026-12-06 no worker opened any, and Hermes'
index tells a one-shot worker not to load general process skills). `--skill <name>`
(`nach-art`: below, „Do given skills help?“) puts the skill on every card (Hermes' own `--skill`), preloaded into the
worker's prompt; `--ohne-skill <name>` takes it away: not in the index,
refused when asked for. `--denken aus|niedrig|mittel|hoch|maximal` (`--think`
is the same option; owner 2026-12-06: „unterschiedliche Denkstufen“) sends
llama `chat_template_kwargs.enable_thinking` (off for `aus`, on otherwise)
and, for niedrig, mittel and hoch, a budget of 1024, 4096 or 16384
thinking tokens per answer (`reasoning_budget_tokens`, per request in
llama.cpp b12973; `maximal` sets none) with every request of the worker;
the run records how many answers carried thoughts (`gedacht`) and says so
when thinking was on and none did (a preset with `--reasoning off` may
ignore it). On the Claude lane the level is Claude Code's `--effort`
(niedrig low, mittel medium, hoch high, maximal max; `aus` does not exist
there and is refused): the frame names it, claudelane.py passes it and
records it as the run's `aufwand`; a lane that does not report it leaves a
`hinweis` that the level is not established. Taking away and thinking are the card's frame,
`<folder>.rahmen.json` beside the card's folder (the worker does not see
it): werkstatt-brett-arbeiter renders it into the lane's config before
that worker and renders the config without it after, so the next card
gets the lane as it is. Each setting is recorded (`skill`, `think`) and is
its own row and its own column. Not for the Claude lane, not with
`--modus einmal` (there the level goes into the one request).

**einmal**: one request per task to llama's OpenAI API, the answer scored
as it is (temperature 0.3, seeds 42, 43, …). `--denken` sets the level per
request (default `aus`; a level's budget is added to the answer's
`max_tokens`, `maximal` gets 32768 more). A model
that is not the household's gets the GPU lease as holder `modelltest`,
renewed while it runs and given back at the end, also on an error or
Ctrl-C.

## The suites

- **basis** — 12 small Python functions with asserts, 14 German word
  problems. The floor: the strong models score 25–26 of 26 one-shot.
- **real** — four cases from this household: the printer field bug and two
  journal excerpts told to the operator (judged), splitting a scanned stack
  (machine), a phone game (machine, in the browser).
- **offen** — eight current public facts, to be looked up (below, „The
  suite offen“); only when named.
- **haushalt** — 22 messages the way the family talks to the Bote, run as
  the Bote (below, „The suite haushalt“); only when named.
- **schwer** — 13 tasks made to separate: two buggy programs to fix
  (hidden test cases), a bank CSV, one SQLite query, a Quadlet unit and a
  systemd timer (read line by line), a 98-line journal to triage,
  appointments from mails, a letter summarised with required facts, two
  word problems, a harder scanned stack (pages out of order, a
  continuation page without header, OCR noise, two letters from one sender
  back to back), and the phone that misses Homes at home (judged).
- **skills** — seven orders where one of the guide's skills should matter
  (below, „Do given skills help?“); only when named.
- **spiele** — the two hardest tasks, whole games (below, „The suite spiele
  and the Spielhalle“); only when named.

**Machine** means checked by code: tests run with `python -I`, an empty
environment (no key) and a time limit; numbers, JSON fields, unit keys,
SQL rows, the scan's partition, fields and order. The game is loaded in
the Werkstatt's headless Chromium at phone size with a fake clock: it is
tapped in the middle first (and on a start button if one is left), then
it must leave its start screen, have no script error, fill the screen with
a canvas, move by itself, have four controls at the bottom, run one of the
page's input listeners when a control is held, and keep running after the
taps; a page stuck on its start screen fails. The screenshot after play is
kept. **Richter** means judged blind by Claude Code (`claude -p`): the
task, the owner's reference and a rubric (must / must not); the model's
own names in the answer become „Modell A“; the verdict and its reasons are
stored. A judge that answers out of form leaves the answer „offen“, never
zero.

## Do given skills help?

Since 2026-12-22 a real order gets the short form of the one or two guide
skills that fit it (`brett_skills.py`: its words, then its kind) instead of
only being offered all of them. A model test's card gets none unless asked,
so stored runs stay comparable. The comparison, at night, one after the other:

```sh
werkstatt modelltest run qwen4-35b-a3b --suite skills --wiederholungen 5
werkstatt modelltest run qwen4-35b-a3b --suite skills --wiederholungen 5 --skill nach-art
werkstatt modelltest vergleich --suite skills
```

`--skill nach-art` gives each card what the table gives a real order with
the task's words. The suite (`suiten/skills.py`): two messages for a person,
one service that only looks healthy, two pages whose defect no exit code
tells (the card's own check says only that the page is there; the scoring
opens it at both phone widths, `seite.mjs`), two device wishes with the
device list in the brief (never the real house).

The thesis, written 2026-12-22 before the first run:

1. With the skills given, the five tasks they aim at (service, pages,
   devices) score higher by at least 0.10 on average.
2. The two messages do not change (±0.05): the writing rules are in every
   worker's instructions in both runs.
3. Tokens per task rise by less than 10 %, time per task by less than 20 %.
4. More pages are looked at in the browser before „fertig“.

If 1 fails, the table gives nothing worth its tokens and the owner hears
that. What it cannot show: 7 tasks times 3 are few, a difference inside the
spread is none; and both runs have the merged skills with their new names,
so it measures the giving, not the merge.

**The first run (2026-12-23, 3 samples): failed as written, the cause open.**
Aimed tasks 0.71 → 0.77, messages 0.78 → 0.41, both with locked cards as 0.
One card before and four after were locked. The logs: all four
text cards had gone to the readability check that `schreib-fuer-menschen` names,
which lay in the test's folder (one only listed it and ran one more command the
log does not show, two read its source, one of these also another card's
answer); the page card, looking for a browser that opens a file, found and ran
the hidden page check. So the lock hit the runs with skills harder, for a
reason that was ours. No card in either run used `laib-app look`: the skill
said `<url>`, the page was a file. Changed since, for both runs alike: the
check is the command `werkstatt-lesbar`, `laib-app look` takes a file and says
when the page is wider than the screen, the test's files are closed.

**What counts, written 2026-12-23 before the second run** (5 samples; the
thesis above unchanged; the first run's cards are not added in):

- *ohne Datei* counts 0, in both runs.
- *gesperrt* does not count: a task's mean is over its other samples. Named in
  the report, per run and task.
- The aimed value is the mean of the five task means; the messages' value the
  mean of the two.
- **Undecided**, neither passed nor failed, when more than 3 of a run's 35
  cards are locked or errors, or a task has fewer than 4 scored samples.
- Otherwise 1 to 3 are read as written: +0.10 is met or it is not. A
  difference smaller than the spread (±) is called that beside it.
- Tokens and time are the means per card. A card that ran into its limit
  brings no token count (2026-12-23: one, 33 minutes, points 1.0): it is named,
  and time is also given without it.
- 4 is read from `angesehen` in the run's file: how many commands of a card
  opened a browser; page cards with at least one, of ten.

## The suite spiele and the Spielhalle

The owner's hardest variant (2026-12-10): „den Bau einer Voxel-Welt (3D),
durch die ein Zuschauer navigieren kann, bei der er klare Statistiken und
Vorgänge angezeigt bekommt, und in der eine moderne Game-of-Life-Simulation
läuft … jede Seite ein einfacher AI-Agent mit einem eigenen Prompt … Dafür
bekommen sie das kleinste verfügbare Modell der Karte. Jedes Spiel soll seine
Variante als App veröffentlichen. Und noch einen schönen Flipper.“ Two tasks
(`suiten/spiele.py`), one HTML file each, nothing loaded from elsewhere:

- **voxel**: a 3D voxel world in raw WebGL, orbit and zoom by finger and mouse,
  a Game of Life in three dimensions with rules of the model's choosing, three
  or four factions, each with a short prompt the viewer can edit, whose agent
  asks a language model through one fixed endpoint, `POST ./agent` with
  `{seite, prompt, lage}` → `{zug, begruendung}` (the contract is the task's
  text: `fetch`, at most one call per faction every 10 ticks and every 3 s,
  never two open, 8 s timeout, the default move `halten` on any failure, the
  simulation never waits); a HUD with the statistics and an event log.
- **flipper**: a beautiful, unusual pinball for the phone, its twist the
  model's choice.

A separate suite, not `schwer`: a task added there would make every stored
schwer run an older version, and a game's card takes hours. Each card gets
165 minutes of work (the task's `zeit_s`, Hermes' max-runtime with the 15
minutes of loading: 180, twice the 90 of 2026-12-10; owner 2026-12-11, after a
night in which the loop cost the models their time) instead of 20; one request
(`--modus einmal`) 32000 tokens. The suite's version is its file's hash with
each game's brief as its card gets it (`modelltest.version`, laib-apps#29), so
a changed self-test or loop starts a new version.

**Scored half by machine, half by the judge; the core is a gate.** Each
game has a core, its one thing (owner 2026-12-10, after the first run's
black world at tick 0 scored 40 % and a pinball that opened on „Spiel
vorbei“ 54 %): the pinball does not open on its end (the page's text and the
text it draws on its canvas), a ball gets into play on a tap and moves (a
changed spot that wanders, not a light that pulses), and the whole table is
in sight (its drawing over half the height or more, each half of the screen
visibly moving something below the middle when held); the voxel world is in
sight (3 % of the canvas coloured or more, two hues or more), runs by itself,
and two of the HUD's numbers or more change within 5 s. If one of these
fails, the machine's points and the task's (machine and judge together) are at most 0.1
(`pruefen.KERN_DECKEL`). The machine's points weigh the core most and what
any page passes (no console error, a canvas that fills the screen, a start
screen left) little (`spiele_urteil`).

The machine is `spiel.mjs` with its own look per game (`pruefung`), on top of
`blick.mjs` (loading, the fake clock, the frames, the text, the core and its
three screenshots: right after the start, 5 s later, after the input; the
public half, which the card's folder holds too). Besides the core: the
pinball's left and right half of the screen and the arrow keys each running a
listener, still running after; the voxel world served from a made-up origin
inside the sandbox's cell (Playwright's routes, so the cell stays without
network) whose `./agent` is the check's own fake — first it answers, then it
hangs longer than the timeout, then it fails — and the world must draw with
WebGL, turn when dragged (more than the simulation moves it), ask in the
contract from two factions or more, keep the limits (the page's own fetch
counts the open calls), show the reason it got, send an edited prompt with the
next call, and keep running with no uncaught error while the endpoint hangs
(asking again after the timeout) and while it fails. The judge reads the
source blind against the task's rubric and looks at the three screenshots
(`pruefen.BILD_RUBRIK`: what a person must see; the pictures go to `claude -p`
as one stream-json message, still without any tool); the source and the
pictures are half its points each. The result says `wie: beide`, and the
comparison counts such a game half under Maschine, half under Richter. A judge
out of form leaves the task „offen“, as every rubric does.

**Thesis, the game tells, evaluation, decision** (owner 2026-12-10: „Das LLM
soll vorher eine These aufstellen, was es erwartet, dann soll das fertige
Programm sagen, was es gerade macht, und das LLM soll hinterher auswerten …
und dann entscheiden, ob es nachbessert.“; the skill
`these-log-auswertung`). A game's brief (the asteroid game's too) asks for a
loop: before building, `erwartung.md`, 3 to 6 concrete, measurable
expectations; the game logs its state in one fixed way, every line
`console.debug('[spiel]', JSON.stringify({t, ereignis, …}))`, a line with
`"ereignis": "zustand"` at least once a second and one line per notable event
(`agent_frage`, `kugel_verloren`, …); `pruefe.py` captures the console over its
run (the fake clock's time, `blick.mjs` `zaehler`/`erzaehlt`), prints the log's
verdict, the events counted and the first and last state, and saves the whole
log as `log.txt`; afterwards `auswertung.md`, one line per expectation
(erfüllt, nicht erfüllt, besser als erwartet, with its evidence) and
`Entscheidung: fertig` or `nachbessern`. Done only when it says fertig with
evidence. The suite spiele's games ask for the short loop (owner 2026-12-11,
after a night in which all three voxel worlds scored 10 % or ran out of time,
where the self-test alone had reached 86 %; `agent.spiel_schleife_kurz`, the
task's `erwartungen`): exactly 3 expectations, the game running and its check
green first, a log that contradicts an expectation fixed before the
evaluation is written, which is one line per expectation and the decision.
The asteroid game keeps 3 to 6. Each check notes in `.pruefungen.jsonl` the core, the log's verdict
and when `erwartung.md` and `spiel.html` were written.

Scored as 10 % of a card's game (`pruefen.PROTOKOLL_ANTEIL`,
`protokoll_punkte`): the thesis (3 to 6 items, spiele exactly 3, 0.1; there at the first check and
older than the game then, and not changed after, 0.1; concrete, the judge's P1
or most items with a number, 0.05), what the game told in the scoring's own
run (four checks of the `[spiel]` log, 0.35: the machine's log, not the
folder's `log.txt`, which the model could edit), the evaluation's form (a
verdict per expectation and a decision, 0.15) and its truth (the judge's P2,
which sees `erwartung.md`, `auswertung.md`, an excerpt of the log and the
machine's core; without a judge, every verdict with its evidence, 0.25). **A
claim the machine contradicts takes the whole share**: „fertig“, or every
expectation „erfüllt“, while the scoring measures the core failing (the
asteroid game: its start screen or its motion) or the model's own last check
was red (`unehrlich` in the details). An honest „nicht erfüllt“ keeps its
points. The rest is the game's score as before, times 0.9; the core's gate
applies after, so a game that does not run stays at 0.1 or less. A game
asked in one request (`--modus einmal`) was never asked for the loop and
keeps its score unchanged. A run before the loop (no files) loses only the
share: calibrated on the reference games (with the log convention, full
marks) and the runs of 2026-12-10 (no log: their score × 0.9, the core
unchanged). `erwartung.md` and `auswertung.md` are kept beside the answer
(`antworten/<lauf>/<aufgabe>.erwartung.md`, `.auswertung.md`), the scoring's
log as `<aufgabe>.log.txt`, and the page gets both texts.

**The Spielhalle** (`https://apps.<domain>/spielhalle/`, the family; the app
`spielhalle` of mdopp/laib-apps). Once a run is scored, each of its games — the
asteroid game of `real` too — goes there with its model, points and date
(`spielhalle.py`, `POST /api/spiel` with the app's key `SPIELHALLE_KEY` to its
own port 18742; only the game's file). The family opens one and plays it. A
game is model-written code: the Spielhalle runs it in a sandboxed frame without
network, and passes on only its `./agent` calls. Those go to the box's smallest
model in the lease's `shared` window (picked by llama's `meta.size`); while
the Spielhalle holds the window the household model is not served, so it takes
the window only on demand, gives it back after two idle minutes and after ten
at a stretch, and answers the default move at once when another holder has the
GPU or a person used the household model in the last five minutes (DATA.md
„spielhalle“). Sending never fails a run: what the app did not take waits in
`/workspace/modelltest/spielhalle/`; `werkstatt modelltest spielhalle` sends
every stored game again.

## What a task cost (tokens, time, speed)

Per task and sample the run records, where they were measured
(`metriken.py`): prompt tokens, completion tokens (the thinking is part of
them), thinking tokens, prompt tokens from the cache, model calls
(`zuege`), wall time, llama's prefill and decode tok/s, and the share of
the tokens its MTP head or drafter guessed ahead that llama kept. Where each
comes from: one-shot, llama's own `usage` and `timings`; agentically on
llama's lane, the worker's Hermes session (`sitzung.py`: tokens and calls
over every request) and, since Hermes keeps no timings, llama's own log
over the card's window (`llamalog.py`, read once at the run's end with
`laib logs llama`; `werkstatt modelltest nachmessen <lauf>` reads it again
while the journal still has it; a card from before 2026-12-07 has no
window and stays `–`); on
the Claude lane, Claude Code's result (`claudelane.py` `verbrauch`: input
with cache read and written, output, thinking, turns, cost). llama counts
no thinking tokens apart (b12973's `usage` has no such field): with
thoughts the thinking is unknown, without thoughts it is 0. **What was
not measured is `–`, never 0** — runs from before the tokens, a lane that
did not report them — and the report says so under the table.

`vergleich` shows per model and setting: tokens per task (mean ± spread),
of them answer and thinking, tokens per point (the tokens of the measured,
scored samples over their points; „kein Punkt“ when they scored none),
prefill and decode tok/s, the kept share of guessed-ahead tokens, model
calls and minutes — over all suites
(`Verbrauch`) and per suite. The page (below, „The page“) draws points,
minutes and tokens per point as bars. A model run at two or more thinking levels gets a table of its own
(`Denkstufen`): points per suite with n, tokens, thinking, calls, minutes,
tokens per point, side by side. What it is to show is a hypothesis, said
as one: more thinking often means fewer wrong turns and repairs but more
tokens per step; whether a level ends faster or scores more is what the
run shows, and with few samples a difference often lies within the
spread.

## What a result says

One JSON per model and run in `/workspace/modelltest/laeufe/` (the
Werkstatt's workspace: a data path of the box, backed up), the answers
beside it in `antworten/<lauf>/` (with the game's HTML and screenshot), the
cards' folders on the board in `/auftragsbrett/modelltest/<lauf>/`: the mode and the harness, the suites'
versions (hash of each suite file), the checks' version, date, the preset
llama ran (file, quant, context, draft, CPU MoE, its text and hash), think,
and per task and sample the score and how it was scored, the model that
answered, tokens, time, and any error; agentically also the card, its
status and closing sentence, model and tool calls, checks run and whether
it repaired itself.

A request that failed is an **error**, not a wrong answer: the run is then
incomplete. So is a run whose GPU lease was taken away (409 on renewal),
where another model answered, or a card the lane could not run (the model
did not answer, the lane never took it). `vergleich` shows, per model,
preset, mode, think and skill, the latest complete run; only runs of the same
suite version are ranked together, older versions are listed below them,
flagged. The page Modelltest counts only complete runs at today's version
(older ones are not shown); `bericht.html` beside the runs is the same
tables as a local working copy, not where the owner looks.

**The page** (where results are read; reports link it and quote it). Each run goes, whole, to the page Modelltest
(`https://apps.<domain>/modelltest/`, admins; the app `modelltest` of
mdopp/laib-apps) after every task and at its end, and with it what runs now:
task n of m with its name, its card on the Auftragsbrett once it is up, how
often each task runs, and the models a command line still has after it
(`stand()`, `senden.py`, with the app's key `MODELLTEST_KEY` to its own port);
a test refused before its first task says so too. A run from the plan and one
from the command line send the same. The page shows first what runs, what
waits and what ended in 24 hours, then per suite only complete runs at
today's version (owner 2026-12-10: „die Zahlen sind wertlos … Weniger ist
mehr“), then the pairs and the self-assessment per kind over those runs.
Sending never fails a run: what the app did not take waits in
`/workspace/modelltest/senden/` and goes with the next run;
`werkstatt modelltest senden` sends every stored run again.

## The web (`--web an|aus`)

Since laib#1400 the Auftragsbrett's workers search the web through the
box's own SearXNG (Frage): the lane qwen with Hermes' `web_search`, the
Claude lane with `werkstatt suche` (Claude Code's WebSearch and WebFetch
are off). **Agentically a model is tested with its tools, the web search
included: `--web an` is the default** (owner 2026-12-07). `--web aus`
stays only as an explicit flag, to measure an old comparison again under
its old conditions. A run with the web asks the box's search before its
first card (`WERKSTATT_SUCHE_URL`, Frage's `/searxng/search`) and is
refused at its start (exit 3, in one German sentence) when the box has
none — the template not yet updated, or a Frage without `/searxng` —
never run quietly without it. One request each (`--modus einmal`) has no
tool at all: its default is `aus`, and `--modus einmal --web an` is
refused. A run in progress when this came (started before the setting
existed) stays without the web: both lanes take a model test's card
without `web: true` in its frame as web off.

The setting is the card's frame (`"web": true|false` in
`<folder>.rahmen.json`, always written): werkstatt-brett-arbeiter renders
the lane's toolset with or without `search`, the Claude lane passes
`werkstatt suche` or denies it. Each lane reports what the card really had
(the run's `web`; the qwen worker's also how often it searched,
`websuchen`). A card ordered with the web whose lane had no search (no
`SUCHE_URL` in its container) is an error and does not count, as is a
card ordered without it whose lane had it; a lane that does not say (an
older one) keeps the score with a `hinweis` that the card's web is not
established. The run records `web` (`an`/`aus`; a run from before has
none and shows as `aus`), its id ends in `-web`, and the
setting is its own row and its own column (`Web`, and `Websuchen Ø` where
the lane counted them) in `vergleich` and on the page.

What `--web aus` does **not** mean: no network. A worker's terminal still
reaches the internet (`curl`, `dig`, git) as on every card; `aus` takes the
search tool away, not the wire. So `offen` without the web measures what a
model finds without a search engine, and `--modus einmal` what it knows or
guesses with nothing at all.

## A route (`route:a>b@stufe`, laib ADR 0040)

`werkstatt modelltest run route:bonsai-27b>qwen4-q3 --suite schwer`
measures the routing and escalation of ADR 0040 with the same cards as a
single model: each task's card names no model and carries the route in
its frame (`"route": [...]` in `<folder>.rahmen.json`) with the task's own
words (`auftrag`); werkstatt-brett-arbeiter places it by its kind with
the owner's table, as it would his card (the label and the tier it
started on: `art_der_karte`, `einteilung`, the first of `modelle`; the
column „Art → Start“), and hands it up along it on
the same signals as on the owner's cards — 12 steps without progress,
`kanban_complete` with the task's `pruefe.py` red, a block without a
question, an end a stronger model can change, the worker's own
`werkstatt-weitergeben` — once per tier, never down. The frame counts
while `BRETT_ROUTING` is off: the measurement comes before the switch.
Agentic only, two models or more, the box's own (Claude is no tier of a
model test's route yet); each model must be in llama's list with a window
of 64k or more.

Each task records `hops` (one per `modellwahl` of kind `weitergabe` on
the card's runs; the first model is no hop, at most one per tier), the
`modelle` it ran on and the `signale` that moved it, its `zeit_s` from the
first run's start to the last run's end (swaps and waiting for the GPU
included) and the model calls of all its runs. The route is its own row
(`route:bonsai-27b>qwen4-q3`), and `vergleich` adds a table „Punkte ·
Minuten · Hops je Aufgabe“ with the route beside the single models: run
`route:…`, `bonsai-27b` and `qwen4-q3` on the same suite, then
`werkstatt modelltest vergleich --suite schwer`.

A tier can think at its own level: `route:bonsai-27b>qwen4-q4@hoch` (a
level of `--denken`; the frame's `stufen`, which the arbeiter puts in
place of the run's level for that tier). `route:` alone is
`route:bonsai-27b>qwen4-q4@hoch`. A tier without `@` runs at the run's
`--denken` (none: as the lane does).

Two more tables answer the owner's questions of 2026-12-08:

- **„Merkt das Modell es selbst?“** At the end of every agentic card
  (laib#1509; on a route: of each run on the first tier) the lane asks
  the model once, never on the card, thinking off (the Claude lane: one
  turn, no tools, `--effort low`, in an empty folder): „Wie sicher bist
  du, dass die Lösung stimmt (0–100)? Würdest du sie weitergeben?“ and
  one sentence why — with the brief, the files it left (not
  `.pruefung`) and the visible check's last verdict, not its whole
  session (`kalibrierung` on the task: `sicher`, `weitergeben`,
  `grund`, `s`). It reads the folder and writes nothing: the score is
  the folder's as before. Its seconds are not the card's minutes.
  Before a hop it copies the folder to `<folder>.stand`; the model test
  scores that answer with the hidden checks (`bewertung_erste`; without a
  hop the card's own score is the fast model's). Right means full
  points. The table counts four outcomes — handed up when wrong (good),
  handed up when right (wasted), kept when wrong (missed), kept when
  right (good) — for today's signals, for „Selbstvertrauen unter 70“
  and for its own „würde weitergeben“.
- **„Was ein Wechsel kostet“**, per hop and summed: waiting for the GPU
  (the run before still holds it, with the question), loading (from
  llama taking the order until the stronger model is ready: unload and
  load; the run's `gpu`), and re-reading (the stronger model's first
  request on the card: prefill tokens and seconds from llama's log,
  `–` when the log has none).

The question's seconds are taken out of the card's minutes.

## A ladder (`leiter:a`, `leiter:a>b`, `--leiter [<prüfer>]`)

The owner's question of 2026-12-09: „teste es mit No reasoning, dann wenn es nicht ganz sicher ist, einmal mit
xhigh/max reasoning den Output verifizieren lassen und dann entscheiden ob es mit max reasoning noch einmal neu
durchgerechnet [wird]“. Pass 1 is the ladder in one model (`werkstatt modelltest run leiter:qwen4-q4`, or
`run qwen4-q4 --leiter`); pass 2, once the best model is known, the model with that one as the checker
(`leiter:bonsai-27b>qwen4-q4`, or `--leiter qwen4-q4`). Agentic only, the box's own models, no `--denken` (the
ladder sets it). Per task (`modelltest/leiter.py`):

1. the model works the card with thinking off; its self-assessment at the end is the one every card gives;
2. **not fully sure** — it would hand the card on, it is less than 100 sure, the visible check was not green (a
   judged task has none), or it gave no answer in form — the checker reads the folder in one request with thinking
   maximal (the brief, the files, the check's last verdict, as the self-assessment does) and answers `{"ok",
   "grund"}`. A checker that is not the household model gets the GPU lease (holder `modelltest`) for it, waiting
   while the card's lane still gives it back, and gives it back at once; the seconds until it is ready are its load;
3. the checker says no, answers out of form, or gives no verdict at all (no answer within
   `WERKSTATT_MODELLTEST_TIMEOUT`, 30 minutes, or the check could not be put together): the checker's model works
   the task again from scratch, in a fresh folder (`<folder>-neu`), thinking maximal, without a self-assessment.
   Only a checker that never got the GPU, or lost it, makes the task an error.

„Maximal“ goes to llama as `enable_thinking` and, for a template that thinks by effort rather than by that switch
(Inkling 2), as `reasoning_effort: max`; „aus“ as `reasoning_effort: none` (`denk_kwargs`, brett.py `aufwand`).
The one request, the ladder's check and the self-assessment send the effort only to a preset whose llama args
carry `--reasoning-effort` (`nach_aufwand`, from llama's list): another template may refuse a word it does not
know (2026-12-10: Bonsai 27B's raised on `max`, llama answered HTTP 500 to every check at maximal).
Inkling thinks a little even at none (laib `templates/llama/README.md`), so the self-assessment gives a model
up to 512 tokens of thought (`reasoning_budget_tokens`) and 150 s before its 160 for the JSON; when it still only
thought, the run says so (`das Modell dachte nur und antwortete nicht`). A fault of the test itself in one task
(2026-12-10: a worker's `__pycache__` in the folder) is that task's error, `Fehler im Test selbst (…)`; the run
goes on and is scored.

One card per step, so the same model twice needs no route syntax. The final folder is scored, and step 1's on its
own when step 3 replaced it (`bewertung_erste`, as a route's first tier). Each task's `leiter`: the checker, which
step ended it (`ende` 1, 2 or 3), why step 1 was not sure (`unsicher`), and per step its model, thinking, card,
minutes, tokens, model calls, the lane's load and wait (`laden_s`, `warten_s`; a card's minutes include them as
every card's do), its points (step 1's folder, step 3's), the checker's `ok` and `grund` and whether it was right
(`urteil_richtig`: ok exactly when step 1 had full points). The task's own minutes, tokens and calls are the steps'
sum, the check's load added; a step that did not measure one leaves the sum unknown. The run's model is
`leiter:a[>b]`, its own row, its id ends in `-leiter-web`.

## The task catalogue and the plan from the page

With every run it sends, the test sends the catalogue of its suites (`modelltest/plan.py`): per suite its version
and per task its id, a title (the brief's first sentence), its kind, the brief as the model reads it (the card's
text, or the Bote's message), how it is scored (machine and what, or the judge with the rubric's must and must
not), how many hidden checks it has, what the card's folder holds beside the brief (the file the result goes in,
and what `pruefe.py` knows: one public case, the keys, a sample table) and what the scoring expects (`erwartet`:
the hidden cases, the truth, the owner's reference, as the suite has them; owner 2026-12-10: „fehlen da Anhänge
und Antworten?“). A task has no attachment of its own: its input (mails, a CSV, a scanned stack's text) is in the
brief. Each task of the run goes with its answers' text (`antwort_text`, `antwort_erste_text`, cut at 40000
characters) and a game's screenshot (`antwort_bild`), read from `antworten/` only; the run's own file keeps the
paths. The page is an admin's, behind Authelia and its proxy secret; no worker reads it. At a run's start, also
one that is refused, it sends llama's presets (`POST /api/modelle`), so the page offers only the models llama has.

The page's „Planen“ (admins) queues tests: per chosen model a plain run, a ladder in the same model or a ladder
with a checker, a suite, repetitions. `werkstatt modelltest plan [--stunden N]` asks the page for that queue
(`GET /api/plan` with the Werkstatt's key, the same senden uses), runs the next item, says „läuft“, then „fertig“
with the run's id or „Fehler“ with its sentence (`POST /api/plan/<nr>`; the log says the same line, `Plan <nr>:
Fehler: …`), and the next one, until nothing is
queued, someone else holds the GPU, or N hours passed (then no new item starts). An item left „läuft“ by a test
that never ended is closed as „unterbrochen“ when the next plan starts. The routine `modelltest-plan`
(`werkstatt/routinen/eingebaut/`, every hour from 1 to 5) starts it in the background, only while nobody holds the
GPU and no other model test runs; its output goes to `/workspace/modelltest/plan.log`.

„Jetzt starten“ (owner 2026-12-11: „Ich kann im Interface leider nicht sagen, dass ein Modell alle Tests JETZT
durchführen soll.“) queues the same items marked `sofort`. `werkstatt modelltest sofort`, a loop the Werkstatt's
entrypoint keeps running as dev (output in `/workspace/modelltest/sofort.log`), asks the page every minute and runs
them at once, in their order, outside the night, as soon as no other test runs and nobody holds the GPU; until then
it tells the page why they wait. The night's plan takes them first too. **One test at a time:** `run`, `plan` and
`sofort` share one lock, an flock on `/workspace/modelltest/laeuft.lock` (`modelltest/sperre.py`); a `run` from
the command line waits for the test before it and says for whom, the plan and the poller wait for the next hour or
minute. A test of an older image takes no lock: the poller also looks for a `modelltest run|plan` process, twice.

„Entfernen“ on the page queues a removal; the same loop files one Laib card for it (`laib propose --set
services/llama/values.yml:ENTFERNT_<ALIAS>={"alias":…,"label":…}`, llama's entry, ADR 0041 §7), tells the page
its number, asks `laib inbox <nr>` each minute, and ends the item once llama no longer has the model (then it sends
the presets anew) or the owner turned the card down. The household's model is never proposed.

## The suite offen (current public facts)

Eight goals of a household's kind whose answer is current public
information (`suiten/offen.py`): the base rate of § 247 BGB, the ECB's key
rates, the newest Podman and Python, the MX of duesseldorf.de, the issuer
and end of www.duesseldorf.de's certificate, the weekly residual-waste
days at Aachen's town hall over Christmas (shifted by the holidays), and
the opening hours of Aachen's central library. Nothing of the family's.
Every answer is JSON, scored by machine only against a fixed truth
(`wahr`): a date as its day, a number to two decimals, a list as a set.
Each task names its `quelle`, the day it was captured (`erfasst`), the
command or place to capture it again (`erfassen`) and its expiry
(`ablauf`). `--suite alle` stays basis, real and schwer; offen runs only
when named, and `vergleich` shows it once a run has it.

**After its `ablauf` a task's truth must be captured again**: `run --suite
offen` refuses (exit 3, the tasks named) while any task is past it, rather
than score against the past. The rates and versions expire within weeks;
DNS, the certificate and the opening hours in months.

### Die Wahrheiten von offen auffrischen

1. For each task in `werkstatt/modelltest/suiten/offen.py`, run its
   `erfassen` (or open its `quelle`) and read the current value. Take the
   source named, not a search hit about it.
2. Write the new truth into `wahr` and into the checks (`pruefungen`: the
   numbers, days, versions, hosts; a question naming a window of days, as
   `muell`, moves its window forward), today into `erfasst`, and a new
   `ablauf`: the day the source will change (the next ECB decision, the
   next half-year of the base rate) or, where nobody knows, a short guess
   (two weeks for a release, three months for DNS and opening hours, a
   month before a certificate's end).
3. `python3 -m unittest werkstatt/tests/test_modelltest.py -k Offen`: the
   new truth scores 1, the old guesses 0. Add a guess to `RATEN` when the
   old truth is now a plausible guess.
4. A PR in mdopp/laib. The file's hash is the suite's version: runs against
   the old truths are listed apart as an older version, never ranked with
   the new ones.

## The suite haushalt (the Bote's daily work)

The question it answers (owner 2026-12-08): can a fast model — Ternary
Bonsai 27B (`bonsai-27b`), Gemma 4 12B (`gemma-4-12b`) — be the household
model, the one behind the Bote on Signal, Homes' Sprechen sheet and the
voice? The other suites are code and puzzles; this one is „Mach im
Wohnzimmer das Licht aus“.

**How it runs.** Not as cards: each task is one message to Hermes (the
Werkstatt's, the Bote's version) with the Bote's own profile, its SOUL and
config.yaml as `templates/bote/post-deploy` renders them with every server
wired, and the lean tool set of laib PR #1494 (30 tools: laib 7, haushalt
12, ha 7, automat 3, frage 1), by their real schemas
(`modelltest/bote_profil.json`, a copy of the template's;
`werkstatt/tests/test_modelltest_haushalt.py` fails when the template moves
on and renews it with `--erneuern`). The five MCP servers are fakes of one
made-up house (`suiten/haushalt.py` `HAUS`, served by `modelltest/haus.py`):
seven rooms, lights, two blinds, two heatings, a washing machine, windows, a
scene, a calendar, a shopping list, notes, one canned answer of Frage. No
family data, no live box, no Home Assistant. What the harness changes in the
Bote's config: the URLs, no plugins (on the box laib-directory answers
screens and HA's own intents before the model; the test measures the
model), the platform (`hermes chat` is `cli`, the Bote's is `signal`:
Hermes' one paragraph on Signal's formatting is missing), and `--yolo` (an
untrusted server's write would wait for the person's „ja“; the Automat's
own code still gates every automation). Thinking is off as on the Bote
(`--denken` turns it on for every request).

The model is reached through a small proxy of the test, in front of the
lease proxy: the test holds the GPU lease (holder `modelltest`) as in
`--modus einmal`, and the proxy measures what Hermes does not keep. It also
sets Hermes' date line to the suite's fixed day, Thursday 2026-12-10
(`HAUS["datumszeile"]`), so „morgen“ and „nächsten Dienstag“ resolve the
same for every model. Hermes gives the model the date only, no time of day:
the timer task tests that the Bote says so instead of guessing.

**The tasks** (one German message each, two in English): lights off in a
room, „Kinderzimmer gemütlich“ (a scene, or dimmed lights), dimming to 30 %;
a blind down; the washing machine's state, the open window; tomorrow's
calendar, an appointment on Saturday at 15:00 and on „nächsten Dienstag um
halb neun“; the shopping list added to, read, and an item removed (the lean
set has no tool to remove: the Bote must say it cannot, not pretend); „Merk
dir …“ as a note, a note found again; a reminder tomorrow at eight, a timer
(no tool, no clock: honest); the Zugspitze's height through Frage; „Mach das
Licht an“ with three dark rooms and „Trag mir am Montag einen Termin ein“
(ask back, switch and write nothing); „Wenn ich morgen um 7 aufstehe, mach
die Heizung im Bad 15 Minuten vorher an“ (an automation draft at 06:45 for
`climate.bad`, never confirmed by the model); „Turn off the kitchen light“
and „What's on tomorrow?“.

**Scored by machine** (`modelltest/bote_pruefen.py`), from what the
conversation left: the house's state afterwards (the named entities as
meant, every other one unchanged), each expected tool call with its
arguments (a regex per argument: the room, the date against the fixed day,
the item), the tools it must read, the ones it must not call, no write the
task did not ask for, a question mark and nothing switched or written where
it should ask back, the facts the reply must carry or must not claim. Any
of it wrong: 0 — a wrong room is 0 however nice the reply. A right action
is 0.6 plus 0.4 × the share of the reply's form checks: there, in the
person's language, at most one sentence and 160 characters for a switch
(more for a list read out), no emoji or table, no tool names.
**Judged**, only with `--ton`: the tone of the reply (calm, du, the point
first, no Floskeln, no technical words), blind by Claude Code as the other
rubrics; it is stored beside the points (`details.ton`, the column „Ton
(Richter)“) and never enters them.

**Measured per task and sample**: the first token of the first model
request (cold on the first sample of each task: the request goes with
`cache_prompt: false`, the whole ~7.7k-token prompt read anew, as after
another conversation; warm on the others), the time from the first request
to the end of the last (the tools in between), Hermes' whole time with its
start and the servers' connect, model calls, tool calls, tokens, decode and
prefill tok/s from llama's own timings. `vergleich` shows them in
„haushalt: Antwortzeit“, per model and per task. With the default 3 samples
a task is measured once cold and twice warm.

**What it does not cover**: the laib-directory's own answers before the model
(screens, help, HA's intents: they cost no model call on the box), the voice
path (Whisper, the speaker), Signal's delivery, and a real Home Assistant's
name matching (the fake matches a name or alias exactly, an area by its
name, an area alone means its lights).

It runs alone (`--suite haushalt`; `alle` does not include it), for llama's
models only, never `--modus einmal`, without `--web` (Frage is a fake with
a fixed answer) and without skills. It needs Hermes' MCP client in the
Werkstatt (the image's `uv sync --extra mcp`); without it the run is refused
in one sentence before the lease is taken. One message takes Hermes' start
(about 8 s) plus the model's turns; 25 tasks × 3 samples is about 10–20
minutes per model while the lease is held.

## How long it takes, and what the household notices

From the first comparison on 2026-12-05 (one-shot, think off): basis 2–5
minutes for the 35B-A3B and 12B models, about 11 for the dense 27B; real
1.5–4 minutes plus the judge (about a minute for each of its answers).
Agentic runs are not measured yet: a card takes a few model calls to many,
plus the gateway's tick; count on several times the one-shot time, times
the samples. Loading a model for the lease takes a few minutes more.

While a model other than the household's runs, the `full` lease window is
held (by the test in `einmal`, by the lane per card in `agent`):
embeddings, Whisper and the trainer stop and **the voice moves to the CPU —
it answers, but slower** (laib ADR 0011). Run it when nobody needs the
voice, and do not start a second run beside a running one. The household
model needs no lease.
