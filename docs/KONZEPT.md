# Laib — the whole concept

State of the decisions on 2026-10-10. One sentence: **a box that keeps
itself in the state its owner declared, an operator agent that repairs
it, a messenger agent the family talks to, Home Assistant for the house
and the voice, and pages with cards for everything you look at or
switch.** Humans decide the irreversible; everything else happens and is
written down.

## The constructs

| Construct | What it is | Repo | Runs as |
|---|---|---|---|
| **Laib** | the control plane: state repo, plan/apply/converge, proxy, SSO, DNS, model role, backup, journal, inbox, `/mcp` | `mdopp/laib` | one binary, user service |
| **Operator** | the box's admin agent: watches, inspects, corrects inside the envelope, escalates, writes the morning report (ADR 0013) | `mdopp/laib` `operator/` | template `operator` |
| **Bote** | the agent you talk to: Signal (later Matrix, Telegram), the Sprechen field in Homes; house and questions for everyone, the box for the admin's number only; one memory shared by everyone who talks to it, not kept apart per person (#884); approves nothing (ADR 0016, #778, #863); files the owner's wishes as cards on the Auftragsbrett and nudges him with a link, no conversation about a card on Signal (ADR 0038) | Hermes, stock, configured by a template | template `bote` |
| **Homes** | the surface: pages and cards, companion API for the phone, push, favorites, energy, the memory library (ADR 0014) | `mdopp/homes` | template `homes` |
| **Homes-Android** | the phone: TWA of Homes plus native widgets and the quick-settings tile | `mdopp/homes-android` | app |
| **Home Assistant** | the house brain: devices, automations, Assist (intents, timers, media via Music Assistant) | upstream | template `home-assistant` |
| **Stimme** | the Wyoming set Assist speaks: wake word, Whisper, the Martin voice (ADR 0015); the wake word is a pretrained one, box.yml `wakeword` („Okay Nabu“ by default, ADR 0030) | household registry | templates |
| **Frage** | search + summary for "was ist …": Assist's conversation agent and a Bote tool | household registry (~300 lines) | template `frage` |
| **llama** | the model role: router, policy proxy, lease, embeddings (ADR 0011) | `mdopp/laib` template | template `llama` |
| **Werkstatt** | where things get built: the Auftragsbrett (Hermes Kanban, one card per wish, ADR 0038) and its workers (Qwen 4 on the box first, Claude Code as escalation lane), tickets, transcripts; pi and its autoloop are retired (ADR 0038 §3) | `mdopp/laib` `werkstatt/` | template `werkstatt` |
| **Household registry** | every template the family uses, one Git repo with `laib template lint` in CI | `mdopp/laib-templates` | files |

Retired: ServiceBay (one migration), Solaris as an agent (its memory lives
on in Homes), the speaker-identity gatekeeper, pi and its web page (ADR 0038 §3), the web chat as a primary surface.

## Division of labour

| Task | Who | How it shows up |
|---|---|---|
| Keep the box in the declared state | Laib (converge, systemd) | drift reverted, units restarted, journal |
| Install, update, roll back, back up | Laib | proposals and the dial, timers, journal |
| Notice a red, look inside, fix it, learn | Operator | `inspect`, `exec`, `restart`, values, journal; morning report |
| Escalate what it cannot fix | Operator → Werkstatt (Claude) | ticket with context bundle; result as PR or journal line |
| Talk with the family, answer, tell the admin of a proposal (deciding is the Inbox's, #778) | Bote | Signal; Sprechen field; cards in Homes |
| Switch, time, play, answer "was ist" by voice | Home Assistant Assist + Stimme + Frage | the speaker answers; no LLM for intents |
| Show state, switch by tap, pin favorites | Homes + Homes-Android | pages, widgets, tile |
| Build a template, a migration, a fix nobody has | Werkstatt: the Auftragsbrett's lane `qwen` first, the Claude lane for the hard ones (ADR 0038) | PR to the household registry; human merges |
| Decide the irreversible | the human | the Inbox (behind Authelia's second factor) or the host shell: remove, reboot, public route, money, external secrets (#778) |
| Keep the knowledge | the journal (facts), the Homes memory (household), the Laib docs and ADRs (decisions), the Werkstatt transcripts (how) | all searchable |

## Hands, tiers, tokens

| Hand | Who | Ceiling | May | Never |
|---|---|---|---|---|
| resident | family through Homes | read | see status cards | change the box |
| bote | the Bote | read + propose | read box state and journal; propose; everything in the house via HA; Frage; escalate, which lands with the owner as a Box-Aufgabe (#863) | approve; file a ticket in a repo |
| ops | the Operator | apply | all of class 1 and 2 (ADR 0013) inside the envelope | remove, reboot, public routes, secrets, tokens |
| pi | nobody: the Werkstatt's local coder is retired (ADR 0038 §3), the kernel's hand follows | propose | propose template updates and values | apply |
| claude | Claude in the Werkstatt | apply, TTL | everything ops may, plus writing templates and migrations | class 3 |
| human | you, in the Inbox or on the host shell | destroy | everything | — |

Tokens come from `laib token mint <hand>` by a human. No token approves
what only a human may; an agent hand with `approve` in its ceiling (ops,
claude) may approve a proposal that is not human-class and not its own
(ADR 0019 (e), amended 2026-10-28, #865).

## Interfaces by user group

### Family (Bewohner)

- **Voice at home:** wake word, then: Wecker und Timer · "spiele Einslive"
  · "spiele Musik von …" / a playlist · "was ist …" · Schalter, Licht,
  Szenen. Guest mode for everyone: nobody is recognised, nobody needs to be.
- **Homes on the phone and in the browser:** Start (Jetzt, Favoriten,
  Haushalt, Häufig), Räume, Energie, Medien, Notizen & Dokumente,
  Kalender. The Sprechen field on every page talks to the Bote; the reply
  is a card.
- **Widgets:** Geräte, Energie, Kamera, Schloss, Aktive Geräte,
  Mitteilungen; the quick-settings tile opens Sprechen.
- **Signal (optional per family member):** the Bote; house and questions,
  no box: its directory and its help offer the box to the admin's number
  only (#863). Its memory and its past conversations are one for the
  whole house, not kept apart per person (#884); what is personal goes
  into the person's Haushalt (calendar, notes). A question it cannot
  answer about a service goes to the owner as a Box-Aufgabe, never
  out of the house.

### Guests

- Voice, the same five intents. No pages, no Signal, no memory.

### Admin

- **Signal with the Bote:** "was gibt's Neues" (the morning report), "wie
  geht's der Box"; a question the Bote cannot answer becomes a Box-Aufgabe
  (#863), and Claude is asked in the Werkstatt; a new proposal arrives as
  „Freigabe #17: … · <Inbox link>“ and is decided in the Inbox (#778).
- **Box page** `laib.<domain>`: Status, Inbox with Freigeben/Ablehnen,
  Journal. Also as cards on Homes's Box page: Operator "was ich gerade tue",
  Was läuft by purpose, Werkstatt tickets, Wakeword training, resident
  onboarding against LLDAP.
- **Werkstatt** `dev.<domain>` and the Claude Code mobile app: watch the Auftragsbrett's
  workers and Claude work, take over, build yourself.
- **Host shell as `core`:** the human hand; `laib` with every verb.

### Agents

- **Operator:** Laib MCP as `ops`; wakes on the webhook, the ten-minute
  tick and the nightly report; llama household preset.
- **Bote (Hermes):** Signal gateway; HA integration; Laib MCP as `bote`;
  the Homes MCP source "Haushalt" (calendar, contacts, notes, documents,
  memory) and Frage as tools; reminders are calendar entries, not cron. Because nothing
  here is latency-critical, the Bote may ask the lease for the
  large preset (qwen3.6-35b-a3b, 131k context, MTP drafter) for a
  hard question and fall back to the household preset when the card is
  busy.
- **Claude:** through the Werkstatt as `claude`; receives the Operator's escalations
  with `laib context`; answers come back as PRs, journal lines and, via
  the Bote, on Signal.
- **Auftragsbrett workers (ADR 0038):** cards on the board in the Werkstatt; Qwen 4 on the box first, Claude Code for what it cannot finish; they end every card with done, a reason or a question, and a change to the box ends in a Laib proposal.
- Inside the Werkstatt, `laib` is a shell command (laibctl over the MCP,
  token from a 0600 file) for Claude Code and a human alike. pi, the local
  coder that worked `pi:ready` tickets, is retired (ADR 0038 §3).

### Template authors

- A folder: Quadlet units, `laib.yml` (routes, secrets, data, health,
  ports, provides, after, hostNetwork), `values.example.yml`, optional
  `post-deploy` hook. `laib template lint` is the contract. `podlet` turns
  an upstream compose file into units.

## Where the data lives (ADR 0017)

| Data | Store | Written by | Read by | Surface |
|---|---|---|---|---|
| Appointments | Radicale (CalDAV) | you on the phone, the Bote, imports | HA (CalDAV integration), Homes Kalender, the Bote | phone calendar via DAVx⁵, Homes |
| Contacts | Radicale (CardDAV) | you, imports | the Bote, Homes | phone contacts, Homes |
| Reminders | calendar entries with alarms in Radicale | the Bote | HA rings, Homes push, phone | the same |
| Timers, alarms | Home Assistant | voice | HA | the speaker |
| Notes | Markdown files in the file share (Syncthing) | you with any app, the Bote | Homes search (memory library), the Bote | Homes Notizen, any phone app |
| Documents | Paperless | scanner, import | Homes, the Bote | Paperless, Homes |
| What the Bote knows about you | what it noted and past conversations, one store for the whole house, not per person (#884; `templates/bote/README.md`, "Memory") | the Bote (Hermes `memory`, `session_search`) | the Bote, for everyone who talks to it | — |

Agents reach all of it through one MCP source, **Haushalt**, served by
Homes (calendar, contacts, notes, document search, memory search); Claude
mounts the same source in the Werkstatt. The Bote's own memory is shared
by everyone who talks to it (#884); what is personal, it puts in the
person's Haushalt.

## Models and the card

One llama-server in router mode, four presets, the lease decides who
holds the card (ADR 0011):

| Preset | Used by | Why |
|---|---|---|
| household (qwen3.6-35b-a3b, MTP, 131k; owner 2026-10-17, #285) | Operator, Frage, Bote, Homes by default | always resident, the card never switches between them |
| qwen3.6-35b-a3b (MTP, 131k), window `full` | Bote for hard questions, long documents | text waits happily two seconds |
| qwen4-35b-a3b (or a card's own preset), under the lease | Werkstatt (the Auftragsbrett's lane `qwen`, ADR 0038) | the window is a timer; the Bote can propose to move it ("heute Filmabend") |
| gemma-4-12b, window `shared` | foundry-chronicle | fits beside the voice stack |

Consumers ask the lease for a preset; the windows are named for what they
do to the card (ADR 0011, amendment 2026-10-14).

Voice has no LLM in its path; the card is free for the agents.

## One box, and a trial box

The end state is one box, the Kraftwerk (the GPU box). The Intel NUC is
the proving ground for the kernel, the agents and Homes: no GPU, so
`box.yml model.url` points at the Kraftwerk's model proxy; wiped after
the trial. Two boxes with fixed roles would work (ADR 0018, parked) but
are not the plan. What runs now is `docs/ZIELBILD.md`; the way there was #23 and #160.

## Three days in the life

**A wish on the road.** You write the Bote: "Paperless für die Familie,
nur intern." It knows the template exists, proposes with `--add` as
`bote`, and sends you the card. (A wish with no template behind it goes
through `laib wish` instead: a GitHub issue with the `wunsch` label that a
person cuts into a ticket, #56.) You tap the link and approve #17 in the
Inbox, with the second factor (#778); Laib merges, applies, verifies, the hook creates the admin user, the
journal is green, the Bote writes "Läuft unter paperless.deinedomain, SSO
ist drauf."

**A red at three in the morning.** Auto-update pulls a new Immich;
`diag --journal` finds the health red; the red line reaches the
Operator through the webhook (or its ten-minute tick does); it
inspects, reads the log, sees a changed config key, writes the fix into
the service's config (envelope: snapshot first), restarts, verify green,
journal: what it did and why. The morning report says it in two lines.
Had it failed twice, `escalate` would have handed Claude the bundle and
the Bote would tell you "Claude schaut sich Immich an".

**A better tool.** The weekly Werkstatt ticket "Fotos: gibt es Besseres
als Immich?" gets a short report from Claude in the journal. If it
convinces, the next ticket builds the template, a PR, you merge, the
Bote asks whether to propose it. `provides: [photos]` makes the
duplication a HINWEIS on the card. Nothing installs itself.

## What is gone, in one list

ServiceBay's dashboard and 64 tools · Solaris the agent, its soul, skills,
sessions and chat · the speaker-identity gatekeeper · pi and pi-web
· the Verlauf page (your Signal history is the Verlauf) · the model lease
inside Solaris · Nginx Proxy Manager · 28 JSON stores · a second agent
runtime for voice (Hermes serves text only, as stock).

## Where the decisions live

ADR 0001 (state repo, one verb, repair in two halves) · 0002 (Quadlet,
one binary) · 0006 (identities) · 0007 (Caddy) · 0011 (model role) · 0012
(approval surfaces, trust boundary) · 0013 (the agent is the operator) ·
0014 (Operator, Solaris, Homes are three programs; Solaris since retired) · 0015 (voice is
Assist; Solaris retired) · 0016 (the Bote; Hermes as stock).
