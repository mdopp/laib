# The Operator's skills — who triggers what, what it leaves, who reads it

A skill is a folder under `skills/`: `skill.yml` (trigger, tools, prompt,
where the model decides) and, where steps must always happen, one `run.py`
(ADR 0023, its amendments #839 and #978). Since ADR 0039 the skills become
**Pflichten** one by one: a `SKILL.md` in the Agent Skills form, its time in
`metadata.trigger` (a cron expression, `takt` or `ereignis: rot`), the body
the model's text, the fixed rules its `run.py`'s `RULES`; `aktualisierung`
is the first. This page is how the ten play
together; each `skill.yml` says the rest. The README's table
(`scripts/architektur.sh`) lists them with their lines.

```mermaid
flowchart LR
  tick((alle 10 min)) --> routineblick
  red((rot: Journal oder Blick)) --> vorfall
  run((Durchgang rot: Freigaben #…)) --> durchgang
  morning((06:30)) --> durchsicht
  report((Berichtsstunde)) --> morgenbericht
  report --> lehre
  week((wöchentlich)) --> nutzung
  week --> aktualisierung
  night((05:30)) --> versionen
  week --> sicherung

  routineblick -- "ein Rot" --> vorfall
  routineblick -- repair --> inbox[(Inbox)]
  vorfall -- "gelöst, gemessen" --> lehre
  vorfall -- "propose, repair, wahl" --> inbox
  vorfall -- escalate --> owner([Admin])
  durchgang -- "Ursache auf die Karten, Unbeteiligtes einzeln neu" --> inbox
  durchgang -- "was nur der Owner kann: Box-Aufgabe" --> owner
  lehre -- "Lehre (class human)" --> inbox
  inbox -- "freigegebene Lehre" --> vorfall
  durchsicht -- "wish (1 je Woche, eine Zeile je Fund)" --> inbox
  nutzung -- "wish (≤ 3)" --> inbox
  aktualisierung -- "propose (Patch)" --> inbox
  versionen -- "Routine: spielt sich selbst ein; sonst eine Karte mit Grund" --> inbox
  inbox -- "freigegebener Wunsch: wishes/" --> durchsicht
  durchsicht -- "note: Aussortiert …" --> journal[(Journal)]
  sicherung -- note --> journal
  durchsicht -- "wish status: erledigt, verworfen" --> journal
  journal --> morgenbericht
  morgenbericht -- "note report" --> owner
  inbox --> owner

  planned{{laib planned}} -.-> durchsicht
  planned -.-> diag{{laib diag}}
  diag -.-> routineblick
```

Solid arrows are what a skill leaves and who reads it; dotted ones are the
kernel's answers the skills read (one source, below).

| Trigger | Skill | Produces | Read by |
|---|---|---|---|
| `takt` (every tick), a Pflicht | `routineblick` | a `watch` note when something changed; one `repair` proposal per diag finding that offers one; a red goes to `vorfall` | the Box page; the owner in the Inbox |
| `ereignis: rot`, a Pflicht: every red — a red journal line the kernel posts (a red Durchgang's too), or a red the look sees first | `vorfall` | first aid (its script: the service's last real error line, the restart diag offers, diag again), then the model: restart, `propose`, `repair`, `wahl` (one card when ways exclude each other, ADR 0036), `escalate`; an `incident` note | the owner (an incident note reaches the webhook); `lehre` |
| `ereignis: durchgang-rot`, a Pflicht: a red run, an apply of approvals („Freigaben #…“); laib takes it back and applies each approval again alone (#1209) | `durchgang` | its script waits until laib is through, reads the run's journal line and the failing service's error lines of that minute and asks the model for the cause and what only the owner can do; then the cause on the red cards and their follow-ups (`laib note --karten`), a red card that touches no failing service proposed again on its own, as it was, and one Box-Aufgabe for the owner unless laib's precondition filed one; an `incident` note. It never approves, rolls back or passes a consent | the owner in the Inbox and his Box-Aufgaben |
| `30 6 * * *` (daily 06:30), a Pflicht | `durchsicht` | a `watch` note: the error patterns, and once „Aussortiert, kein Wunsch: …“; once a week one wish, a row per pattern of the week (#1241); the status of the Operator's open log wishes (`laib wish status`) | the owner in the Inbox; `morgenbericht` |
| `berichtszeit` (daily, report hour), a Pflicht | `morgenbericht` | the `report` note: the night, red first, and the lines its script always adds (what applied itself last night, one line per service with „Zurücknehmen“, ADR 0037; the rate of the Operator's proposals, a lesson that keeps failing, due Box-Aufgaben, the model's day, durchsicht's „Aussortiert“, the wishes closed) | the owner: the Box page and the morning message |
| `berichtszeit` (daily, report hour), a Pflicht | `lehre` | a lesson per solved incident, `lessons/<probe>-<service>.md`, a class-human proposal | the owner in the Inbox; once let in, every session's context and `vorfall`'s first aid |
| `0 8 * * 1` (Monday 08:00), a Pflicht | `nutzung` | at most three wishes from the family's usage; a `watch` note | the owner in the Inbox |
| `30 5 * * *` (daily 05:30), a Pflicht | `versionen` | each new image digest judged (the script's rules, then the model: NORMAL or AUFPASSEN and a short summary); a normal one as `--routine`, one per service, which laib applies itself (ADR 0037) — a third party's after its soak, held when its issues pile up; the rest on one card „Neue Versionen“ with the reason first; once the pins of the floating values (ADR 0034); a `watch` note | laib for a routine, the owner in the Inbox for the rest |
| `0 10 * * 6` (Saturday 10:00), a Pflicht | `aktualisierung` | at most three patch proposals with their reason; a `watch` note | the owner in the Inbox |
| `0 5 * * 0` (Sunday 05:00), a Pflicht | `sicherung` | a note on the backup check and the canary restore | `morgenbericht` |

## A wish's way

A wish (`durchsicht`, `nutzung`) is a proposal adding `wishes/<time>.md`,
class human: only the owner lets it in. Once in, it stays in the state repo
with its status (`laib wish list`): **offen** until a hand closes it
**erledigt** or **verworfen**, with the reason, when and who, in the file
itself (#978). `durchsicht` re-checks the Operator's open log wishes a day
after they were filed: no error line of their services → erledigt;
only lines today's checks drop → verworfen („würde heute nicht gemeldet:
…“). The morning report says once what was closed; the Inbox's „Zuletzt
entschieden“ shows it. The status lives with the wish in the state repo,
not in a ticket.

## One source for a box fact

What is true of the box is the kernel's, read through a verb, never
decided again in a script (#978). „Is this stop planned?“: every action
that stops or starts services on purpose announces itself before it acts
with a maintenance marker — what it acts on, their dependents, until when —
and clears it at its end. While it holds, diag shows their reds as
expected, so `routineblick` and `vorfall`'s intake leave them alone, and
`durchsicht` drops the lines in its window; `laib planned <service>`
returns the markers, what the service depends on and its findings. A
marker not cleared by its until is a red finding of its own — only then
does `vorfall` analyse.

## The size rule

One file, one theme, at most 230 lines (220 until ADR 0039 moved each Pflicht's `RULES` in): a skill's `run.py`. What two
skills share lives in `skills/lib/` (`logzeilen.py`: how a journal line is
read and whether it is a real error) or in the scripts' door,
`skills/laibskill.py` (the channel, `when`, `hm`, `field`). A second file
in a skill's folder is a warning sign that its theme is two; `scripts/loc.sh`
warns on it and fails a file over 230 lines.

## The Werkstatt's routines

A routine of the Werkstatt (ADR 0039 §5) has the same form — a folder
with a `SKILL.md`, its time in `metadata.trigger` — but Laib does not run
it: `werkstatt-routinen` (`werkstatt/routinen/`) lays its card when its
time has come. An image routine may bring a `run.py` (laib#1433): the
runner then runs it instead, with the slot's key and the lane, and the
script lays the card itself or only notes; a box routine brings none.
The image's own routines live in `werkstatt/routinen/eingebaut/`.

| Trigger | Routine | Produces | Read by |
|---|---|---|---|
| `0 8 1 * *` (the first of the month, 08:00) | `rundgang` (owner 2026-12-28) | when the app changed since the last walk: one card „Rundgang MM/JJJJ“ for the Claude lane with a picture of every screen (`bilder.zip` of the app's newest dev build, sheets of eight) and of Laib's Status and Inbox; the worker walks by the skill `rundgang`, names every finding with a proposal and asks which to do. Otherwise a `watch` note. It reads GitHub only and rebuilds nothing | the owner on the Auftragsbrett; the journal |
| `0 7 * * 1` (Monday 07:00, the box's zone) | `modellausschau` (laib#1433) | only when a new model of the box's families or an engine release with MTP or Ada support fits the GPU: one card „Modellausschau KW …“ for the Claude lane (hand arbeiter), which ranks model+engine pairs and asks „Mit ‚Modell prüfen‘ testen“ / „Beobachten“ / „Nicht interessant“; otherwise a `watch` note. It fetches only what its `quellen.json` lists | the owner on the Auftragsbrett; the journal |
