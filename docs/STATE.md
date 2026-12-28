# Laib — the state repo

Path on the box: `/mnt/data/laib/state`, a Git repository owned by `core`.
Every file is YAML except `secrets.age` and the journal.

```
box.yml
policy.yml
secrets.age
services/
  <name>/
    laib.yml          the contract (copied from the template, may be edited)
    values.yml        the variables
    *.container       Quadlet units with ${VAR} placeholders (from the template)
    *.pod
    pre-start, post-deploy   hooks (from the template)
    .template/        the template's files as the last add or update copied them in (#511)
    rendered/         written only by laib: the files as they are on the box
skills/<name>/skill.yml  an Operator skill added or replaced on this box (ADR 0023, #839)
skills/<name>/SKILL.md   or a Pflicht in the Agent Skills form, its time in metadata.trigger (ADR 0039)
routinen/<name>/SKILL.md a Werkstatt routine: at its time one card on the Auftragsbrett (ADR 0039 §5)
wishes/<time>.md      an Operator's wish, added by its proposal once approved (#270),
                      and its status under a `---` trailer (status: offen|erledigt|verworfen, grund, am, von),
                      kept by `laib wish status`, one commit each; no trailer is offen (#978)
lessons/<name>.md     a lesson from a solved incident, proposed by the Operator, let in by a human; laib context carries it (#544)
ignore.yml            units on the box that are deliberately unmanaged; logs: shapes answered as harmless, with their reason (laib ignore --log, #915)
aufgaben.yml          the Box-Aufgaben (#667): the owner's to-dos on the box; laib aufgabe commits it on main, never a proposal
```

The journal is *not* in the repo: `/mnt/data/laib/journal/YYYY-MM-DD.jsonl`.

## box.yml

```yaml
domain: example.home
timezone: Europe/Berlin
zuhause:                          # the household's address (#561), all optional; templates read ZUHAUSE_*
  street: Musterweg 12
  postcode: "12345"
  city: Musterstadt
  country: DE                     # ISO 3166-1, two letters
  latitude: 52.1234               # degrees; latitude and longitude together or not at all
  longitude: 8.0456
  elevation: 63                   # whole metres, optional
dataDir: /mnt/data/stacks        # ${DATA_DIR} for templates
roles:                            # which service plays which platform role
  proxy: caddy
  sso: authelia
  identity: lldap
  dns: adguard
  model: llama                    # llama-server + lease, needs gpu.present (ADR 0011)
laib:                             # the box page and /mcp (ADR 0012); all optional
  host: laib                      # laib.<domain>, Authelia group below
  port: 5900
  listen: 127.0.0.1               # 0.0.0.0 so pods reach /mcp; the LAN is dropped by nftables
  enforce: [homes]                # optional (ADR 0042): services with reaches: whose other ports on the box are refused, not only reported
  group: admins
gpu:
  present: true
  owner: llama                    # the service that holds the lease (the model role, ADR 0011)
backup:
  repo: /mnt/data/backup/restic
  schedule: "03:00"
  offsite:                        # the copy off the data disk (#391): restic copy after each backup
    repo: rclone:nas:laib-restic  # rclone's backend, served by the rclone container (no host binary)
    env: {RCLONE_CONFIG_NAS_TYPE: ftp, RCLONE_CONFIG_NAS_HOST: 192.168.178.1, RCLONE_CONFIG_NAS_USER: laib,
          RCLONE_CONFIG_NAS_EXPLICIT_TLS: "true", RCLONE_CONFIG_NAS_NO_CHECK_CERTIFICATE: "true", RCLONE_CONFIG_NAS_CONCURRENCY: "2"}
    secrets: [RCLONE_CONFIG_NAS_PASS]   # rclone obscure's output, in secrets.age
    # objectLock: true            # an S3 bucket with Object Lock (repo: s3:https://…): only added to, never forget/prune (ADR 0033)
  keep: ["${DATA_DIR}/gesundheit"] # data folders no service declares any more, still backed up: a removed service's (its data stay until a human deletes them)
dns:                              # DNS-01: one wildcard certificate *.<domain> (#378); absent = HTTP-01 per name
  provider: desec                 # a module in ghcr.io/mdopp/laib-caddy (caddy/Containerfile)
  secretRef: DNS_API_TOKEN        # laib secret set DNS_API_TOKEN (stdin)
  challengeAlias: example-acme.dedyn.io   # only when _acme-challenge.<domain> is a CNAME into the provider's zone
hostNetwork: [caddy, llama]       # the closed carve-out list (#16)
registries:                       # Git repos whose template folders are installable (#14, #906)
  - name: laib                    # registries/<name>, synced by `laib template sync` and before each `laib template update`
    url: https://github.com/mdopp/laib
    ref: main                     # branch or tag; default main
    path: templates               # the folder of the template folders in the repo; default templates
                                  # with a registry the box page asks for two owner keys: GHCR_READ_TOKEN (private images, #1331)
                                  # and PR_BOT_TOKEN (a new page's pull request merged on the approve, #1332)
notify:
  url: http://127.0.0.1:8787/api/laib-events   # red results, proposals, readiness (#15)
  mail: owner@example.home        # laib's mails (#393): red for 10 min, once a week the updates; empty: the sso
                                  # service's OPERATOR_EMAIL. Sent with Authelia's SMTP_* values and AUTHELIA_SMTP_PASSWORD
  person: martin                  # the owner in people (#441): laib-notify tells them through the Bote first (incidents,
                                  # updates, each new proposal); mail only when no channel is reachable
updates:
  days: [Sat, Sun]                # laib-images.timer's nights (#528); empty = every night
  time: "04:30"                   # default: 90 minutes after backup.schedule
  laib: auto                      # Laib's own update in the same night, before the images (#547): auto, off, or v0.16.0 to hold
  auto: an                        # ADR 0037: a routine new image applies itself (default); aus = every new image a card
model:                            # a box without a model role (ADR 0018)
  url: http://192.168.1.20:11435/v1
  keySecret: MODEL_API_KEY        # only for a cloud API
  lease: http://192.168.1.20:11435/api/model-lease
operator:                         # laib-operator's container (ADR 0013, 0027); laib operator enable sets this
  enabled: true
  model: qwen3.6-35b-a3b
  reportAt: "07:00"
  tick: 10m
  contextWindow: 131072           # the model's window in tokens (#285); unset = llama-server's /props; budgets grow with it above 32k, a look's stays its own (#550)
peers:                            # the other boxes of the household
  kraftwerk: {lanIp: 192.168.1.20, laib: http://192.168.1.20:5900}
assistant: Homes                  # the name the family talks to: Bote, Homes, the app, the speakers' pipeline (ADR 0030); Homes when unset, one word
wakeword: okay_nabu               # what the speakers wake on (ADR 0030, 2026-12-04): okay_nabu, hey_jarvis or hey_mycroft, the models the Voice PE and openWakeWord ship; okay_nabu when unset
people:                           # the household's people and their chat channels, preferred first (ADR 0022 §3)
  mama: ["signal:+4917012345678", "telegram:123456789"]
  lena: ["matrix:!AbCdEf:example.org"]   # a room: the direct chat with the Bote
sites:                            # the household's small pages under one name (#1330): a route with path: is <host>.<domain>/<path>/
  host: apps                      # one DNS label, default apps; one Strato record for every page; rendered only once a route has a path
```

Builtins for units: `${LAIB_PAGE_URL}` is the box page,
`https://<laib.host>.<domain>/` (never a hard-coded `laib.<domain>`, #381).
`${APPS_URL}` is the apps' list, `https://<sites.host>.<domain>/` (Ablauf
L-164), empty while no route has a path.
`${PERSON}` is a person's instance's person (#986, "A template per
person" below), empty elsewhere. `${BASE_PATH}` is `/<path>` for an app
on a path of `sites.host` (#1330, "Pages under one name" below), empty
elsewhere.
Builtins for units and hooks: `${MODEL_URL}`, `${MODEL_KEY}`,
`${MODEL_LEASE}` resolve from the model role when present, else from
`model`. Units and hooks both read them inside a container, so the
model role's `127.0.0.1` becomes `host.containers.internal` (ADR 0007,
#198, #200), and both get the same `${MODEL_KEY}`. `${ASSISTANT}` is
`assistant`, the name the family talks to (ADR 0030); a hook gets it as
`LAIB_ASSISTANT`, and a news line's `${ASSISTANT}` is the name on the card.
`${NOTIFY_PERSON}` is
`notify.person`, whom a service tells when its values name nobody (the
scan service's closing message, #568). `${BOTE_SIGNAL}` is the number the
household writes to on Signal: the value a service names under
`channels.signal` (the Bote's `SIGNAL_ACCOUNT`), E.164 or empty; Homes shows
it on Willkommen as `HOMES_BOTE_SIGNAL` (haus#175). It is household data on
the box: a unit carries it, a repo or a test never (fakes like
`+4915100000000`).

`zuhause` is the household's address, once for every template that needs
it (#561): Home Assistant's home, a solar forecast, a waste calendar. The
loader checks it: every field one line, the postcode loose (letters, digits,
blanks, dashes, 2 to 10), the country two capitals, latitude (-90…90) and
longitude (-180…180) together, the elevation whole metres (-500…9000).
Units get `${ZUHAUSE_STREET}`, `${ZUHAUSE_POSTCODE}`, `${ZUHAUSE_CITY}`,
`${ZUHAUSE_COUNTRY}`, `${ZUHAUSE_LATITUDE}`, `${ZUHAUSE_LONGITUDE}`,
`${ZUHAUSE_ELEVATION}` (empty where unset) and `${ZUHAUSE_REV}`, which
changes with any of them: a unit that carries it is applied again on a
move, and its post-deploy runs. Hooks get the same `ZUHAUSE_*` variables,
but only for a service whose units name one; no other service sees the
address. Coordinates are entered, never looked up: Laib makes no call to a
geocoding service. An address without coordinates while a service reads
them is a plan warning, and that service leaves its location alone.
`laib zuhause set` (Homes's form calls `laib_zuhause`) changes the block as a
proposal of class human ("ändert die Adresse des Haushalts"); the owner
approves it, the caller never (docs/INTERFACE.md).

`people` names each person once (lowercase, like a service name) with the
channels a message to them goes out on, in order, as `hermes send` takes
them: `signal:`, `sms:` and `whatsapp:` with an E.164 number, `telegram:`
with a numeric chat id, `matrix:` with a room id `!room:server` (the
direct chat with the Bote; Hermes posts into a room, so a user id
`@user:server` is refused, #189),
`discord:` and `slack:` with a channel id, `email:` with an address that has a domain (Hermes' own target shapes; no Matrix thread suffix). A unit
that carries `${PEOPLE_REV}` (the Bote's `bote-notify`) gets
`/mnt/data/laib/render/people/people.json` (name → channels, mode 0600) to mount
read-only and is restarted when a person or a channel changes. A message is
addressed to a person by name, never to a free target. When a service
declares `channels` (below), every target must be on a platform one of them
has set; a `matrix:` target on a box whose Bote has no Matrix fails plan,
naming the value that would switch it on (#184).

A person's Signal number gets into `people` by a proposal, never by hand
(#596): `laib person invite … --signal +49…` (Homes's „Person einladen“) or
`laib person signal <user> +49…` (the person page; the Bote, when the owner
answers its notice about a dropped sender with who it was) sets that
person's `signal:` channel, in place or after their others, and adds the
person when they are not there yet. The review marks a `people` change class
human: who may write to the Bote is the owner's call. Once applied, the
Bote's pre-start lets the number talk (#586).

## host/image (optional, #368)

The host OS image, in two lines: `# tag: <tag>`, the tag it follows, then the
rebase reference by digest. For example:

```
# tag: stable-nvidia
ostree-unverified-registry:ghcr.io/ublue-os/ucore-minimal@sha256:a287759b…
```

`laib updates` reads it, and the Operator's weekly run proposes a newer digest
as a patch to this file. A change here is a human's call (the review).
`laib-host-image.timer` on the box stages the pinned image, and the reboot
goes through laib's reboot lock (ADR 0024). On a uCore box it is the one OS
update path; `install-box.sh` writes the file from the booted deployment when
it is missing and the box was rebased by tag (#486).

## policy.yml

`laib init` writes `state.DefaultPolicy`; a box from before a release gets
the built-in hands' new verbs and path grants as one proposal
(docs/INTERFACE.md, #575, #598), and a built-in hand that has no verb list
there while the defaults give it one gets that list in the same proposal,
said as „nur noch (…)“: it narrows the hand (#1365). A verb row's `Hands`
names the only hands a verb is for (automat, messen, the humans' add,
remove, operator, token, self), held in the tool list, `mcp.Call`, the
shell and an approved repair (#1366). An excerpt:

```yaml
tiers: [read, propose, apply, destroy]   # destroy covers reboot and exec
hands:
  resident: { ceiling: read, verbs: [status] }  # no token minted for it (#1365)
  ops:      { ceiling: apply }  # the operator (ADR 0013)
  laib:     { ceiling: propose, verbs: [backup, diag] }  # laib's own timers (#444): the nightly backup, its check, the snapshot before an image update; supplied when missing
  notify:   { ceiling: propose, verbs: [diag, updates, inbox, note] }  # laib-notify (#443, #441): the watchdog ping and the owner's messages; reads, journals a failed send; supplied when missing
  haushalt: { ceiling: propose, verbs: [propose] }  # laib-haushalt's call back from behind the verb door (ADR 0026, 0027): its proposals are never the dial's; supplied when missing
  lease:    { ceiling: apply, verbs: [status, pause, resume, note] }  # laib-lease in its container (ADR 0027): pauses and resumes what a GPU window stops, notes a long one; supplied when missing
  bote:     { ceiling: propose, verbs: [status, diag, inbox, journal, note, escalate, propose, wish, aufgabe, person_signal, scan] }  # what the Bote's SOUL and plugins call (#1365)
  homes:    { ceiling: apply, verbs: [status, inbox, zuhause, person_signal, …], paths: [zuhause, people.*.signal] }  # the family's pages
  claude:   { ceiling: apply, ttl: 8h }
  pflicht-lesen:       { ceiling: propose, verbs: [status, diag, journal, inbox, note] }  # ADR 0039 §3: a Pflicht that reads and notes
  pflicht-vorschlagen: { ceiling: propose, verbs: [status, diag, logs, journal, inbox, state, planned, updates, note, propose, repair, wish, aufgabe, backup] }  # one that also proposes
  human:    { ceiling: destroy }
skillHands:                     # ADR 0039 §3: the hand each skill runs under; absent = ops
  morgenbericht: pflicht-lesen
  aktualisierung: pflicht-vorschlagen   # and the other Pflichten that propose
  vorfall: ops                  # restarts, applies its own proposal
approvals:
  destroy: { by: human, snapshot: required }
envelope:                       # the class-2 envelope (docs/DESIGN.md "The envelope fails closed")
  snapshot: required            # required | optional: a pre-repair snapshot before the hour's first action
  budget: 8                     # mutating actions per service per hour, all hands together; a refused one does not count; data writes (`laib write`) have their own, ten times as large (#1641); an agent over it (not the Operator) gets a card that a human approves for as many again, for one hour
autonomy:                       # the repair dial (docs/DESIGN.md "Repair")
  converge: on                  # ten-minute loop: re-apply drift, restart inactive units, budget 3/h
  values: auto                  # auto | proposal; auto = laib applies a value the template leaves free: and rolls back on red
  template-update: auto
  patch: auto
  new-service: proposal         # adds surface: a human decides
  # remove is never auto; a public route is always a human's call
skills:                         # the Operator's skills (ADR 0023): absent = active
  routineblick: paused          # active | paused; laib skill enable|pause <name>
```

A hand's `paths` (#598) name where in box.yml it may propose a value
(`laib propose --path`, and the verbs built on it: `laib person invite
--signal` at `people.<user>.signal`; `laib zuhause` and `laib person signal`
are served by laib-haushalt behind the door since #677 and propose as the
built-in `haushalt` hand, which holds both paths in code). A pattern is a
dotted path, `*` stands for exactly one segment, and it names one path, not
the subtree under it; `services/*/values.yml:KEY` names a values.yml key.
Only a hand with a verb list is held to its paths; a hand without one and
a ceiling of at least `propose` (claude, the Bote) may propose a value
at any path. A path grant is a policy.yml change, so the owner decides it,
like a verb grant; `--set` is held to the same paths for a hand that has
any. What the proposal changes is still reviewed and
classed as any other (a box.yml change waits for a human).

`skillHands` (ADR 0039 §3) binds each skill to the hand it runs under, the
owner's decision like every line here. The Operator still calls with its own
token (ops), so the journal names ops; the kernel holds a call in the skill's
name (`X-Laib-Skill`) to what the bound hand reaches, the caller's hand
reaches and the skill's `allowed-tools` name — the three intersected, so a
binding narrows and never widens. A skill not named runs under ops, as before
the binding. A binding to a hand that does not exist or to `human` refuses
the policy. No token is minted for `pflicht-lesen` or `pflicht-vorschlagen`:
they are reaches, not callers. A box gets them, like any new hand, only by a
proposal of its own (they are not in the update run's proposal, which adds
verbs to hands the box has).

A hand never approves its own proposal. What only a human may approve —
`destroy`, a `human` or `remove` class, a tier with `approvals … by: human` —
waits for the Inbox or the host shell; an agent hand whose ceiling holds
`approve` may approve the rest (ADR 0019 (e), #865).

## skills/<name>/skill.yml (optional)

An Operator skill (ADR 0023) is a folder (#839): `skill.yml`, and for a
built-in skill, where it helps, `run.py`. A state repo's folder has no
script: only the Operator's image brings one, and a folder with a `run.py`
is refused, as is a file the old way, `skills/<name>.yml`, whose reason
names the new place. `skill.yml` has `description` (German, one sentence),
`trigger` (one of `every: 10m`, `daily: "07:00"`, `weekly: "Mo 08:00"`,
`event: red`; `${TICK}` and `${REPORT_AT}` are `box.yml operator.tick` and
`reportAt`), `tools` (kernel verbs from `status diag logs inspect look read
journal context inbox plan note escalate propose wish restart exec write
apply updates backup`; `note` required), `more` (tools only a capable model gets, checked
the same way, #286), `context` (`box`: the `laib context` bundle; `usage`:
usage-metrics' answers, read by the runner, handed to the script; `none`:
only what the script prepared), `output` (`note`, `report`, `propose`),
`prompt`, and two fields of #839: `run: run.py` (the skill's script, built-in
only) and `modell`, where the model decides — `frei` (the default: the
agentic loop with every granted tool, as before scripts; the incident and
the looks), `urteil` (one judgement on what the script prepared, offered
only the tools that write it: `note`, `wish`, `propose`, `repair`,
`escalate`) or `nein` (the script alone; it needs `run`). The owner, on
#839: „ich möchte, dass wir die Problemlösungskompetenzen eines LLMs
behalten“ — a script gathers, counts, compares, renders and guards; what is
open-ended stays the model's.

A script (`skills/<name>/run.py`, Python standard library only) defines
`run(s)` and, when its result names `checks`, `check(s, tool, args)`. It
reaches the box only through `s.call("laib_<verb>", **args)`: the runner
makes each call in the skill's name, refuses a tool the skill is not
granted and one over its `limits` (the script's count apart from the
model's), and records every call (`script`) and every refusal (`refused`)
in the session. It returns `laibskill.done(...)`: an `outcome` ends the
session without a model; otherwise `context` is what the model sees,
`human` is added to the note, `state` is kept for the next run unless the
session failed or waited, and `checks` names the tools whose model calls
`check` vets. `skills/laibskill.py` is its one door. The mechanics are fields the Operator's
runner and the skill's script enforce, never prompt prose (#376): `limits` (a cap per tool and
session, `{propose: 3}`) and, for an updates skill, `updates: patch` (its
proposals answer an update, not a finding, #544), and `lessons: vorfall`
(the runner hands the script that skill's sessions, from which it proposes
a lesson for each incident whose proposal laib measured as effective). An
interval skill granted `diag` is a look (#543): the runner reads diag
first, asks no model while the findings are the ones its last good session
saw, and, granted `repair`, proposes each non-red finding's repair once
until it changes. The prompt keeps the judgment. A file with a built-in's name
(`routineblick`, `morgenbericht`, `vorfall`, `nutzung`, `aktualisierung`, `sicherung`, `lehre`, `durchsicht`) replaces it. The
kernel grants only the tools the ops ceiling reaches; a file it cannot
accept is listed as `verweigert` with the reason and never runs. Adding or
changing one is class `human` in the review.

## skills/<name>/SKILL.md (optional) — a Pflicht (ADR 0039)

The new form, which the built-in skills take one by one (`aktualisierung`
first): a folder with a `SKILL.md` in the [Agent Skills](https://agentskills.io/specification)
form. Its frontmatter has the standard's fields only — `name` (the folder's),
`description` (at most 1024 characters, shown by `laib skill list`),
`license`, `compatibility`, `metadata`, `allowed-tools` — and its body is the
model's text. Laib reads three of them: `name`, `allowed-tools` (below) and
`metadata.trigger`, when the Pflicht runs, one of

```yaml
metadata:
  trigger: "30 5 * * *"     # cron: minute hour day month weekday, the box's clock, at most every 10 minutes
  # trigger: takt           # every tick of the Operator (box.yml operator.tick)
  # trigger: berichtszeit   # daily at the box's report hour (box.yml operator.reportAt, 07:00 by default)
  # trigger: "ereignis: rot" # a red journal line or a red a look sees first
  # trigger: "ereignis: durchgang-rot" # the red line of a Durchgang, Laib's run of approvals („Freigaben #…“)
```

Anything else is refused with its reason: an unknown field, a name that is
not the folder's, a trigger that is none, one that fires more often than
every ten minutes, a folder with both `SKILL.md` and `skill.yml`, a state
repo's `run.py`, an `allowed-tools` without `laib_note` or naming anything
but `laib_<verb>` of the skill vocabulary. `allowed-tools` narrows, never
grants: a Pflicht is granted `allowed-tools` ∩ the verbs of its hand in
`policy.yml` (`skillHands`, above), as a `skill.yml`'s `tools` are, and the kernel refuses every
other call in its name. A built-in one's script narrows its session once
more by its `RULES` (`tools`, `limits`, `updates`, `modell`, `output`,
`context`, `lessons`, as `skill.yml`'s fields were), a second fence in the
Operator. Adding one or changing it is class `human`; the card names its
time, before and after (Ablauf L-108).

**The box's own skills (ADR 0039 §7).** A skill written with the owner on a
card enters by one proposal, `laib propose --skill <name> --hand <hand>
[--decke apply] "<grund>"` with its `SKILL.md` on stdin (MCP: `skill`,
`hand`, `decke`, `stdin`): `skills/<name>/SKILL.md` and `policy.yml
skillHands.<name>: <hand>` in one card, class human, freed only on its own
(never by „Alle freigeben“). Laib refuses before any card a file it would
not run, a hand that does not exist or is `human`'s, a hand above `propose`
whose ceiling the proposer did not name (`--decke`), and `--skill` mixed
with another edit; no skill ever gets a verb of tier `destroy` (none is in
the vocabulary). It lives in the state repo — versioned like `box.yml` and
the values, in the nightly backup — and no Laib release touches it. A box
skill with the name of one Laib ships overrides it (and loses its script);
the proposal keeps the shipped version beside it, `skills/<name>/.laib/SKILL.md`.
When a release changes that shipped skill, `laib updates --run` files one
card whose diff is the shipped version the box overrode → the new one; its
approval records the new one as seen, the box's version stays (Ablauf L-151).

## routinen/<name>/SKILL.md (optional) — a Werkstatt routine (ADR 0039 §5)

A routine the owner gives the Werkstatt: at its time it lays one card on
the Auftragsbrett, the card's title the `description`, its text the body.
The same Agent Skills form and the same parser of the time as a Pflicht's
(the leaf `trigger/`), but only a cron time (`takt` and events are the
Operator's), and one more `metadata` key, `lane` (`claude`, the default, or
`qwen`):

```yaml
---
name: gartenblick
description: Wochenblick auf den Garten
metadata:
  trigger: "0 10 * * 6"     # Saturdays 10:00 on the box's clock, at most every 10 minutes
  lane: claude
---
Schau, was im Garten diese Woche ansteht, und schreib es auf die Karte.
```

Laib does not run it: it only keeps the file. Adding or changing one is class
`human` in the review, and the card names its time like a Pflicht's („gibt
der Werkstatt die Routine gartenblick, Zeit „0 10 * * 6““, L-112). The
Werkstatt reads the folder with `laib state` on every pass of its
five-minute loop (`werkstatt-routinen`, `templates/werkstatt/README.md`),
lays the card when the time has come since the routine's last run (one per
slot, by an idempotency key), and keeps each routine's last run in its own
home; a routine seen for the first time waits for its next time. A file it
cannot accept is skipped with its reason in the pass's output.

## services/<name>/laib.yml

```yaml
name: paperless
template: { registry: builtin, name: paperless, version: 3 }
routes:
  - host: paperless                 # paperless.<domain>; or path: <name> for <sites.host>.<domain>/<name>/ (#1330)
    port: 8000
    exposure: internal              # internal | public
    auth: one_factor                # none | one_factor | two_factor
    group: family                   # Authelia subject group, optional
    caddy: |                        # rare extra directives
      request_body { max_size 200MB }
secrets:
  - name: PAPERLESS_SECRET_KEY      # generated once, reused
  - name: PAPERLESS_ADMIN_PASSWORD
  - name: GITHUB_TOKEN
    external: true                  # operator-supplied, never generated
oidc:
  clientId: paperless
  redirectUris: ["https://paperless.${DOMAIN}/accounts/oidc/authelia/login/callback/"]
  tokenEndpointAuthMethod: client_secret_post   # only if the app sends its secret in the form body; default client_secret_basic
  # every client is one_factor, as ServiceBay registered the family's apps (#251)
data:
  - path: ${DATA_DIR}/paperless/data    # backed up
  - path: ${DATA_DIR}/paperless/media
    backup: false                       # bulk, skipped
health:
  http: http://127.0.0.1:8000/api/      # verify after apply
status:                                # what the service says about itself beyond up/down (#309), optional
  file: ${DATA_DIR}/paperless/laib-status.json   # {"at", "detail", "findings": [{severity, detail, fix}]}; further fields reach laib_status <service> as eigenes (#688)
  check: paperless-check.service        # optional: a oneshot that refreshes it
  stale: 5m                             # older than this, a look starts the check (default 5m)
  busy: {field: zustand, values: [scannt], grace: 30m}   # optional (#908): mid-work by its own word; see below
measure:                               # optional (ADR 0037 §9, field bug 2026-12-03): what still works, before and after an apply
  unit: paperless-messung.service       # a oneshot of the template, without [Install]; laib starts it and waits
  file: ${DATA_DIR}/paperless/laib-messung.json   # {"at", "version", "teile": {"<part>": {gesamt, kaputt, fehlgeschlagen, fehler, beispiel, version, quelle, update}}}
updates:                               # optional (ADR 0037 §9): how a new image of one value may come
  image: IMAGE                          # the value the two below are about
  auto: patch                           # only a patch step (2026.12.1) applies itself; 2026.12.0 is a card
  extensions: INSTALL                   # the value that installs the service's extensions, "<update>=<version>,…"
soak: 3                                # days a third party's new digest waits before it may apply itself (ADR 0037)
free: [LANGUAGE, MODULE_OFF]            # optional: the values the dial may apply without a person, while the new one is plain text (state.Plain); any other value is a person's card
reaches: [3890]                        # optional (ADR 0042): the box's ports its containers use that no unit or value shows as host.containers.internal:<port>; there, even empty, it puts the service behind the gate between the programs
entries:                               # optional (ADR 0041): values.yml keys with this prefix hold one JSON object each, an entry the box adds to a list the template ships
  PRESET_:                              # llama's presets: PRESET_QWEN5_27B: '{"alias": "qwen5-27b", …}'
    name: alias                         # the key's rest is this field upper-cased, every other sign _: a name is there once
    label: label                        # the field the card names it by: „Modell „Qwen 5 27B (Test)“ kommt dazu“
    word: Modell
    note: Die Box lädt die Gewichte im Hintergrund herunter …   # a fact on the card
    required: [alias, label, repo, file, ctx]
    min: {ctx: 64000}
    fields: {alias: name, label: text, repo: pfad, file: pfad, ctx: zahl, flashAttn: ja/nein|auto}   # text (one line), name ([a-z0-9._-]), pfad (relative, no ..), zahl (whole), ja/nein, a word, or several by |
ports:
  - { port: 8000, lan: false }          # nftables drop on physical interfaces
  - { port: 8025, lan: false, when: [MAIL_HOST] }   # only while MAIL_HOST is set (#190)
  - { port: 8443, lan: false, from: 443, devices: ROBOT_IP }   # laib#1593: the addresses in ROBOT_IP (IPv4, blank-separated) pass the drop, and their connections to the box's 443 land here (an nftables redirect); empty: a plain lan: false port
gpu: false
provides: [documents]            # purposes; a second service for one purpose is a HINWEIS in plan and Inbox
upstream: [https://github.com/paperless-ngx/paperless-ngx, https://docs.paperless-ngx.com/]   # repo, release notes, docs: where the Operator's web search looks first (#544); absent: the template's
after: [authelia]                # restarted and verified before this one
uses: [home-assistant]           # talks to these without after: (a box without them still loads it); their planned stops explain its errors (laib planned, #978)
when:                            # a unit exists only while one of its values is set (#184)
  paperless-mail.container: [MAIL_HOST]
requires:                        # a set value needs these set too (#184)
  MAIL_HOST: [MAIL_PASSWORD]
channels: {signal: SIGNAL_ACCOUNT}   # people platforms this service delivers on, each while its value is set
perPerson: false                 # true: installed once per person (#986), below
private: approval                # the family's data (ADR 0032): sealed = no look/read/exec/write for anyone; approval = an agent only for an hour after a human's Einblick; the journal keeps no output
credentials:                     # files among data: that hold logins, keys, sessions or tokens (ADR 0032 amendment, #1313): host paths or globs; an agent's read, look or exec naming one needs an Einblick as approval data does, the journal keeps no output
  - ${DATA_DIR}/auth/lldap/users.db*       # e.g.; a guard test fails on a data path named like an auth store without one
instances:                       # every person's instance of a per-person template, in one container (laib#1016), below
  - {template: archiv, unit: homes.container, url: HOMES_ARCHIV_INTERN, secret: ARCHIV_HOMES_SECRET, env: HOMES_ARCHIV_SECRET}
  - {template: reitti, unit: homes.container, url: HOMES_REITTI_URL, value: REITTI_URL}   # one plain service, a typed REITTI_URL wins (laib#1037)
```

`status` is a file the template keeps about itself. laib reads it fresh on
every `laib status`, `/ready` and `laib diag` (a file read, no watcher) and
shows its `detail` on the Box page and its `findings` in diag, each with its
age ("geprüft vor 12 min"). Until the file exists the line says "noch kein
Stand". A service that knows when its state changes
writes the file then (Stimme's stimme-names). One that cannot (Home Assistant
does not push its config) names a `check`: a `.service` of the template
without `[Install]`. laib starts it with `--no-block` when someone looks at
diag or the Box page and the file is older than `stale`. The page shows the
last state and reloads until the new one lands, and offers "jetzt prüfen".
A slow timer of the template keeps it fresh for the morning report. The
kernel names no template.

`busy` names a field of the status file and its values that say the
service is mid-work (scan: `zustand: scannt`, a stack it would lose). While
the file says so and is younger than `grace` (default 30m), diag shows its
unit and health reds as gelb, "wartet: scan scannt, längstens bis 18:26",
with no repair, and a hand's restart or stop waits with that journal line;
a person (the shell, the Inbox, Homes) restarts at once. A file that has said
"busy" for longer than the grace is stuck: the red is red again. In the
same way diag shows a red as info, wartet, while an apply activates the
service (the lock is held and its marker names it) or a pause holds it
(#907); the Operator's look leaves those alone.

`when` names a unit file and the values that switch it on. While none of
them is set, the unit is gone from the load: not rendered, not verified,
removed from the box like any unit the state no longer has, and its own
placeholders need no value. `laib plan` prints each such unit as `AUS:`
with the value it waits for. Errors: a name that is no unit of the
service, a value `values.yml` does not have, and turning off a unit that a
remaining one joins or requires (`Pod=`, `Requires=`, `BindsTo=`).

A port takes `when` too. While none of its values is set, the port is
neither declared (no nftables line) nor published:
every `PublishPort=` line of the service on that host port is dropped, so a
pod need not publish a port for a container that is off.

A value is **set** when it is a non-empty literal. `""`, blanks, `~` and
`null` are unset, and load (and render) as empty. `false` is text and
counts as set; write `""` to switch something off. A `!secret` never counts
as set, because a plain load does not know secrets.

`requires` maps a value to the values it needs once it is set. A literal
one that stays empty fails the load; a `!secret` one fails plan and apply,
which know secrets, before anything is written. Both sides must be values
of the service.

`channels` maps a `people` platform to the value that switches it on (the
Bote: `signal`, `matrix`, `telegram`). A service that declares channels
needs at least one of them set.

### Measured before and after an apply (ADR 0037 §9)

A green health check says a service runs, not that what it did before still
works: on 2026-12-03 Home Assistant 2026.12.0 answered 200 while the custom
integration meross_lan had crashed and the garage door was gone. A template
with `measure:` names a oneshot that writes, per part (Home Assistant: per
integration), how many entities it has and how many do not answer, whether
it could be set up, its error lines and, for an extension of its own, its
version, its GitHub repository and the update entity that installs it.
`laib apply` runs it before it restarts the service and again after (for up
to five minutes, until the parts are back): a part that answered before and
answers no more, or no more by half, or that cannot be set up any more, is a
red check `Messung`. An approval that goes red goes back as every red one
does (#609), the card says „zurückgenommen, weil <Teil> danach nicht mehr
funktionierte“, the journal holds a line `messung` (vorher, nachher, the
step back) that the morning report repeats, and the image that brought it
is kept in `rueckschritte.json` in laib's home: it never applies itself
again, and `laib updates` shows it with `broke` for the night's `versionen`,
which looks for the fix (ADR 0037 §9). A part the service could not measure
(it did not answer) is no step back.

`updates:` names one image value: `auto: patch` lets only a patch step of it
apply itself (Home Assistant's monthly release is always a card), and
`extensions:` the value that installs the service's own extensions — the
card that brings an extension's fix together with the new image sets both.

### A template per person

`perPerson: true` makes a template one a person gets for themselves (#986,
ADR 0029): `laib add <template> --person <p>` (an agent: `laib propose
--add <template> --person <p>`) installs it as the service
`<template>-<p>`, and nothing else installs it. The person must be in
`people`; their name is their Authelia login. Laib writes two lines after
the name, which no template carries and a template update keeps:

```yaml
name: msgvault-martin
person: martin      # whose instance this is: ${PERSON}, the Remote-User it serves
portOffset: 0       # its host ports are the template's plus this; the lowest one no other instance of the template has
```

The loader makes such an instance its own, so that two never meet:

- **Units:** a file named `<template>…` becomes `<service>…`
  (`msgvault.container` is `msgvault-martin.container`, its container
  `systemd-msgvault-martin`); units name each other through `${SERVICE}`
  (`Pod=${SERVICE}.pod`). Two services that make one unit fail the load.
- **Secrets:** each declared secret, and every `!secret` and
  `proxySecret` naming it, ends in `_<PERSON>` (`MSGVAULT_API_KEY_MARTIN`).
  A hook reads it through its value, not `LAIB_SECRET_<NAME>`. A secret's
  `account:` takes `${PERSON}` (`archiv-${PERSON}`): each instance its own
  directory account (laib#1009, "A service's own account"). A declaration
  with `shared: true` (external, no `owner:`) is the household's one value
  that another template makes or the owner sets, and keeps its name: the
  archive reads the document mailbox with Paperless'
  `PAPERLESS_MAIL_PASSWORD`, not a copy per person (laib#1549). A new value
  for it applies every instance that names it.
- **Ports:** every published host port, `ports`, the routes' `port` and
  the health probe's port move by `portOffset`.
- **Data:** `${SERVICE}` and `${PERSON}` render in `data` and
  `status.file` (for every template); two instances keeping one path fail
  the load. `${PERSON}` is a builtin for units, empty outside an
  instance; a hook gets `LAIB_PERSON`.
- **Purpose:** the instances of one template are one service for
  `provides`: no HINWEIS.

The instances' routes share their host (the box has no wildcard
certificate, so one name is one Strato record). Caddy renders one site for
it, `internal` behind the LAN check like any route. Where an instance's
`values.yml` sets `AGENT_PATH` (off by default, laib#1121),
`/p/<person>/` goes past Authelia (a bypass rule each) to that person's
instance with the prefix stripped and without its key: the instance checks
the key an agent sends. Without it the name has no way past the login. Everything else is behind Authelia, and a signed-in person reaches
their own instance by `Remote-User`, which only Authelia sets (the site
strips the client's `Remote-*` first), with the route's `proxySecret` as
`proxyHeader` (default `X-<Template>-Proxy`): the person never sees the
key. A signed-in person without an instance gets the denied page. Such a
route has a login (no `auth: none`) and no `bypass`; an instance has no
`oidc`. `laib net` shows the name once, with each switched-on person's path. Removing
an instance is a removal like any other: a human decides in the Inbox.

### A service that reaches every person's instance (laib#1016)

`instances:` lets a service talk to each person's instance of a
per-person template, without knowing who has one: Homes fetches a new
phone's WhatsApp media from the person's open archive. Each entry names
the `template`, a `.container` of the service as `unit`, and `url`; the
loader puts right after that unit's `[Container]`:

- `Environment="<url>=<person>=http://host.containers.internal:<port> …"`,
  every instance in name order, the port its first route's (with its
  `portOffset`), so the instance publishes that port on every address
  with `lan: false`, not on loopback alone;
- with `secret` and `env`: for each instance `Environment=<env>_<PERSON>=…`
  holding that instance's `<secret>_<PERSON>`, a secret the template
  declares. It is a value of the service like a `!secret` (`values.laib`
  names it, a hook gets it): it reaches the container as a podman secret,
  never in a file, and a new value applies the service again.

With `value: <KEY>` instead of `secret`/`env`, the entry names one service
of a plain template (not `perPerson`, laib#1037): the loader puts
`Environment=<url>=http://host.containers.internal:<port>` there, the port
its first route's, or `<url>=` when it is not installed; when values.yml
sets `<KEY>`, `<url>=${<KEY>}` instead, so an address typed by hand keeps
working (#215). Homes finds Reitti this way (`HOMES_REITTI_URL`).

Adding or removing an instance changes that unit, so the service applies
again with it. Each one more is another service's secret: the content
review puts it before a human. A name `values.yml` already has, a secret
the instance does not declare, an instance without a route or any other
shape fails the load.

`laib template lint` lints a per-person template as two instances, `a`
and `b`, side by side: a unit, container, pod, volume or network name or a
data path they would share is refused.

This file is what used to be `variables.json` + the subdomain, secret, port
and backup conventions spread over the ServiceBay codebase. It is the
irreducible part of a template: an agent writing Quadlet files from an upstream
compose file does not know on its own that port 8000 must never reach the WLAN.

## services/<name>/post-deploy (optional)

An executable. Runs after `laib apply` verified the service green, in the
service folder, with `LAIB_SERVICE`, `LAIB_DOMAIN`, `LAIB_DATA_DIR`,
`LAIB_TZ`, `LAIB_LAN_IP`, `LAIB_PERSON` (a person's instance, #986), `LAIB_START_URL` (where a login without a target
lands: Homes once installed, else the box page, #381), every `values.yml` key (secrets resolved) and
`LAIB_SECRET_<NAME>` for every declared secret in its environment. Ten-minute
timeout. Its output is journaled with secrets redacted; a non-zero exit turns
the apply red. A line `laib-secret: NAME=value` on stdout stores a credential
the hook created (an API token, a generated admin password) into
`secrets.age`, so it is never printed again and survives a reinstall. The
name may be another service's (Home Assistant mints Homes's and the Bote's
tokens, #349; Mosquitto the scan bridge's broker login `SCAN_MQTT_PASSWORD`,
homes ADR 0004 §6): every service that declares a handed-back secret is planned
again in the same apply and applied when its rendered output changed, so it
starts with the new value; a consumer that reads the secret only in a hook
should also render it into a unit, or it waits for its next change.

This is where ServiceBay's `post-deploy.py` work lives on: first-run
provisioning that only the app can do (Jellyfin's setup wizard, Immich's
admin sign-up, Home Assistant onboarding, AdGuard's admin user, LLDAP
seeding, a Mosquitto integration in Home Assistant). What those scripts also
did, Laib renders instead: proxy hosts, OIDC clients, Authelia rules, LAN
blocks, credential surfacing. A hook must be idempotent: it runs on every
apply that touches the service.

## values.yml

Plain `KEY: value`. Secrets are referenced, never written here:
`PAPERLESS_SECRET_KEY: !secret PAPERLESS_SECRET_KEY`. A value is text or
`!secret NAME`, nothing else: a mapping (`{secret: NAME}`), a list, a
`!secret` without a name or another `!tag` fails the load with the file,
line and key. A builtin inside a value renders as it does in a unit, for
the unit and for the hooks alike: `RADICALE_PUBLIC_URL:
https://caldav.${DOMAIN}` reaches the container as the box's own name
(#647). Only builtins: a value that names another value stays as written.

A key under a prefix the contract's `entries:` names (ADR 0041) holds one
JSON object on one line: the load checks it against those rules (only the
fields named, each of its kind, the required ones, a number's least, the
key its name makes) and fails with a German sentence per fault, so `laib
propose --set` refuses a wrong one before a card exists. An empty value is
no entry. Changing one is a person's card, never the dial's (`values:
auto`), said as what it is („Sprachmodell: Modell „…“ kommt dazu“); the
JSON is under Details. The template's hook reads it from its environment,
as every value.

`laib add` writes values.yml from the template's `values.example.yml`. A
template update keeps it and appends each key the new example has and
values.yml lacks, as the example's line writes it (#215); a value already
there is never changed. So a template that brings a new placeholder never
leaves an install with `${KEY} has no value`. A new key must be one line.

The other files a template update brings are merged three ways (#511):
the file on the box, the template as it was copied in last
(`services/<name>/.template/`) and the new template, line by line
(`git merge-file`). A line the owner changed keeps the owner's value. Where
the owner and the template changed the same lines, or a service from before
#511 has no `.template/` yet, the template's file is taken and the
proposal carries a warning that names the files, so nothing auto-approves
it and the diff shows what an approve would undo. A proposal that would
only record `.template/` is not made.

A template update that runs as before is no proposal either (#1239,
`proposal.ErrInert`): every file it changes is a unit (Quadlet or host
unit) equal but for its comment and blank lines (`#` and `;`, systemd's
rule), a `laib.yml` equal as YAML, the README, the news or a `.template/`
copy. The box keeps its copy, so nothing restarts; the journal says so
once (`template`, „die Vorlage von <svc> ändert nur Kommentare: keine
Karte, kein Neustart“), and the comments come along with the next change
that runs differently. A hook, a script or any other file counts byte by
byte: a comment there is a card, as before.

Without secrets (`laib template lint`, a review) a secret renders as
`${secret:NAME}`. Plan and apply render with the real values, and journal
and diffs show each one redacted back to that placeholder.

## secrets.age

A YAML map `KEY: value`, encrypted to the box's `age` identity. The identity
lives at `/mnt/data/laib/age.key` and once on paper. Backups include
`secrets.age`; the key is the one thing kept outside the box. A secret declared
in `laib.yml` without `external: true` is generated on first apply and never
regenerated.

## Journal line

```json
{"t":"2026-10-08T09:15:02Z","actor":"claude","verb":"apply","service":"media","reason":"Jellyfin 10.11","commit":"c81f2a","result":"green","ms":41200}
```

Actors: `human:<user>`, `resident`, `ops`, `claude`, `laib` (timers,
boot). A failed verify is `"result":"red"` with a `detail` field.
`"verb":"outcome"` (actor `laib`, #544) is what came of an approved
proposal that named a finding: `#N von ops wirksam: der Befund ist weg
(unit jellyfin)` or `… ohne Wirkung: der Befund ist noch da (…)`, once per
proposal; a `reject` line carries the owner's reason after the colon.
An `approve` line is the merge (`approve #N by …` on `main`); the apply
that carries it comes after, as one run for whatever was approved
meanwhile, with reason `Freigaben #4, #5, #6 (<from>..<to>)` — the
proposals and the state's commit range, also kept on each inbox entry as
`batch`. A red run's `rollback` lines name it per proposal (#609).
An approve of a proposal that still waits (#1194, inbox entry
`wartetAuf`) merges nothing: its `approve` line reads `#N von <hand>
freigegeben, wartet auf …`, the entry stays `open` with `freigabe: <who
approved>`, and the run that finds nothing missing any more approves it
as that person (a second `approve` line, the merge). A held one that
then does not merge is a red `approve` line by `laib`. An inbox entry with
`probe: true` is a trial's Probe (ADR 0039 §6): it never merges — its
`approve` line reads `#N nicht freigegeben: eine Probe` —, it supersedes
nothing, the dial leaves it, and only a `reject` ends it. A values proposal
superseded by a newer one for the same values is `stale` with
`refiled: <newer>` and a `reject` line by `laib`, `#N abgelöst durch #M`.

No line carries a secret (#1012): every line's `reason` and `detail` are
scrubbed as they are written, whatever the verb — the box's secret values
become `${secret:NAME}` (as in `laib logs`), PEM blocks (also one a tail
cut in half), token shapes (`laib_…`, `sb_…`, an age identity, a bearer, a
JWT) and the value after a key, password, secret or token name become
`[geschwärzt]` (`internal/journal/scrub.go`). A JSON member named like a
credential (`*password*`, `*secret*`, `*token*`, `api_key`, `private_key`,
`network_key`, Z-Wave's `s0_*`/`s2_*`/`lr_s2_*` keys, `psk`, `webhook_id`,
`*hash*`; any case, any depth) loses its string or number whatever its
length, as the string `"[geschwärzt]"`, so a JSON file stays JSON (#1305);
`true`, `false` and `null` stay. A secret value under 12 characters (a
word the owner typed) is replaced only where it stands alone, not inside
an id. `laib read`, `look` and `exec` answer through the same scrub.

### Routes that trust only the proxy

`proxySecret: <NAME>` on a route makes Caddy send `X-<Service>-Proxy:
<value>` (name overridable with `proxyHeader`) to the service's
*authenticated* handler only; the bypass paths get nothing. The service
trusts `Remote-User` only when the header matches (ADR 0012 §3). The
secret is one of the service's own declared secrets; the loader refuses a
route naming one the service does not declare.

### The app's own login

`loginProbe: <path>` on an `auth: none` route names a path the app
refuses without a session (401 or 403). Laib renders nothing from it;
`laib net` carries it, and `laib-app check` measures the app's own login
there instead of Authelia's (#774).

### Paths of a home-only name for everyone

`publicPaths: [/share/, …]` on an `internal` route (laib#1133, owner
decision J) serves those path prefixes to anyone, from the internet too,
without Authelia: Caddy handles them before the site's `@lan` handle, and
everything else stays at home („Nur zu Hause“ from outside). No built-in
template uses it. Caddy
matches the cleaned path, so a `..` out of a prefix does not get through
(`internal/render/public1133_test.go` runs it in Caddy). A public route
uses `bypass` instead; adding public paths is a human's in the review, and
`laib net` shows `nur LAN; aus dem Internet: <paths>`.

### A home-only name from anywhere, with a certificate

`certified: {when: <VALUE>, ask: 127.0.0.1:<port>/<path>}` on an `internal`
route with `auth: none` (homes ADR 0013): once the service's value is set, a
request from outside is answered too, if the device's client certificate is
one `ask` says 2xx to. Caddy asks before every request, with the
certificate's SHA-256 in `X-Homes-Zertifikat`; without one the request never
reaches the service, and the app's own login still follows. At home nothing
changes. Immich uses it (`VON_UEBERALL`). Switching it on is a human's in the
review; `laib net` shows `nur LAN; aus dem Internet: nur mit Zertifikat`.
`internal/render/certified_test.go` runs it in Caddy itself.

### A stronger login from outside

`outside: two_factor` on a public route with `auth: one_factor` (laib#1131,
owner decision I) makes Authelia ask the second factor from outside the
LAN and the one factor at home: two rules for the name, the first with
`networks:` set to Caddy's `private_ranges` (the LAN, and WireGuard through
the Fritz!Box, which hands out LAN addresses), the second for everyone
else. Authelia reads the client's address from `X-Forwarded-For`, which
Caddy sets itself and never takes from a client (no `trusted_proxies`). The
auth template offers the passkey first (`default_2fa_method: webauthn`); a
passkey alone stays one factor (the owner, 2026-11-02, against Authelia's
experimental option), so from outside it is a passkey and the password, or
the password and a code. `laib net` shows `one_factor, von außen
two_factor`; taking it away or adding it is a human's in the review. A home
device that reaches the box over a public IPv6 address counts as outside,
as it does for Caddy's `@lan`.

### Names that only redirect

`redirectFrom: ["@"]` on a route makes Caddy answer those names with a
redirect to the route's host, `{uri}` kept; `@` is the domain itself. No
service and no Authelia behind them (#360). A route may also live on the
domain itself, `host: "@"` (homes' teaser, owner 2026-11-08).

Caddy strips every client-sent `Remote-*` header on every site, ordered
before forward-auth (`order request_header first`), so the only
`Remote-User` an app ever sees is Authelia's. A route with `auth: none`
gets none at all, and its app must not trust one (#231,
`internal/render/auth231_test.go`).

Every route with `auth` other than `none` sits behind Authelia, the sso
service's own routes too: `ldap.` (LLDAP's admin UI, `two_factor`, admins)
asks Authelia's two factors after the LAN check, then LLDAP's own login
(owner, 2026-10-26). The one exception is the route that is Authelia's
portal (the sso service's first route, `auth.`): it never forward-auths, as
a portal behind itself is a loop. LLDAP's LDAP port 3890 is no route and
not behind Caddy (`internal/render/ldap2fa_test.go`).

### Pages under one name: `sites.host` (#1330, #1333)

The household's small pages share one name, box.yml `sites.host`
(default `apps`, owner 2026-12-04), so a new page needs no Strato record
of its own: one record for `apps` serves them all. A route says `path:
<name>` instead of `host:` and is `https://<sites.host>.<domain>/<name>/`;
the loader sets its `host` to `sites.host` (DNS, the certificate and
AdGuard see one name). A `host:` route may not use that name, and a path
is one word, taken once.

Caddy renders the name once, and only while a route has a path: `redir
/<name> /<name>/`, then a `handle /<name>/*` per path with the route's own
LAN check and Authelia, in a `route` block so Authelia judges the whole
path before `uri strip_prefix /<name>` hands the rest to the app or the
folder; anything else on the name is „Unbekannte Adresse“. Authelia gets
one rule per path, `resources: ["^/<name>([/?].*)?$"]`, and none for the
name itself, so `default_policy: deny` holds the rest: a family page, an
admins' page and a public page live side by side. The client's `Remote-*`
are stripped as on every site (`internal/render/sites1330_test.go` runs
it in Caddy with `LAIB_CADDY`). A public path does not make the name a
guest name: at home it stays the box's address, so the family's paths stay
in the home network.

A path has no `bypass`, `publicPaths`, `redirectFrom`, `caddy`,
`outside` or persons' instances: those need a name of their own. An app on
a path keeps its port and gets `${BASE_PATH}` (`/<name>`): Caddy strips the
prefix, so the app answers at `/` and writes every link below `BASE_PATH`
(the scaffold's `link`).

**A site** (`kind: site`, #1333) is files and its paths, nothing that runs:
no unit, hook, secret, data, port or status, and no port on its route; an
`index.html` at least. Its folder's `.html .css .js .mjs .json
.webmanifest .svg .png .jpg .jpeg .webp .gif .ico .txt .woff2` render to
`render/sites/<service>/`, which the caddy template mounts read-only at
`/srv/sites`; `laib.yml`, `values.yml` and `news` are never served. No
health is needed. In a registry a site is one folder, `sites/<name>/`
(the template and its files together), found next to `templates/`; a
changed page is an ordinary template update (its `news` on the card, a
file the page no longer ships removed). A page that stores something is an
app.

`laib net` lists each path as `<sites.host>.<domain>/<name>/` with its
rule, `site: true` for a site; `laib-app check <sites.host>.<domain>/<name>`
measures DNS and the certificate of the name and the path's login.

### Guest names resolve as outside (field failure 2026-11-28)

A **guest name** is a route with `exposure: public` and `auth: none`, the
sso service's portal aside (the family's logins need it at home):
`kontakt.<domain>`, the domain itself (homes' teaser), `fotos.<domain>`
(immich-public-proxy). A stranger opens it on their own phone, also on the
household's Wi-Fi, from a link in a messenger or a web page; with the LAN
address there, Chrome's Local Network Access refuses the navigation from a
public context (`ERR_LOCAL_NETWORK_PERMISSION_MISSING`). So
`render/adguard/rewrites.json` excepts each guest name from the wildcard:
two exact rewrites with the answers `A` and `AAAA`, which AdGuard Home
reads as "keep the upstream answer for this name" (an exact name wins over
`*.<domain>`), and the apex's LAN entry goes when the apex is one. The
house then gets the public address, as outside; the derivation is
`render.GuestNames`, no name is written in the code. A box on
`tls: internal` has no public answer and excepts none.

This needs the router's NAT loopback: a phone in the LAN reaching the
box's public address. The FRITZ!Box loops its own public address back to a
port forward (Freigabe); another router may not. `laib net --mermaid` shows
the guest names going from the LAN to the router; `laib diag` (probe
`gast-dns`) asks the box's AdGuard and a public resolver for each guest
name, says so when they differ, and dials the public address on 443 from
the box, which takes the same loop a guest's phone at home takes.

### Secrets that are a human's login (#441)

`login: {user, host, path?, note?}` on a contract secret marks it as a login
a person uses. `user` is a literal or `${KEY}` of the service's values.yml,
and `host` is a route host (the address becomes `https://<host>.<domain><path>`).
`laib recovery-sheet` lists these logins, and `--vaultwarden <file>` exports
them with their passwords for an import into Vaultwarden (docs/BACKUP.md).

`owner: {label, warum, hilfe, link?}` (#696) on an `external` secret that
no hook mints marks a key the owner brings from outside (Discogs' app key,
the DNS provider's token, a mailbox password). Only these appear on the box
page's „Schlüssel hinterlegen“, in the template's German words: what it is
(`label`), what it brings the household (`warum`), where to get it
(`hilfe`, `link`; `${DOMAIN}` in the link is the box's domain). The loader
refuses `owner:` on a generated or minted secret, or without those words.

### Secrets the data was made with (#353)

A contract secret with `dataBound: true` is read by its app only when the app
creates its data: a database's password (Postgres at initdb), LLDAP's admin,
Authelia's storage key, an app's first administrator. `laib secret rotate`
refuses it and changes nothing, because a new value would lock the app out of
its own data. To change one: change it inside the app first (its admin page,
`ALTER ROLE` for a database), then `laib secret set <NAME>` with that same
value and `laib apply`. A secret a hook sets inside the app on every apply
(the LDAP read-only accounts, MQTT, Samba, HA's bote) is not data-bound and
rotates.

With `rotate: true` beside `dataBound: true` (#665) the template's hook can
change it inside the app, and `laib secret rotate` does: the new value waits
in `secrets.age` as `<NAME>.next`, the services that declare it apply, and
their hook gets it as `LAIB_ROTATE_<NAME>` next to the current
`LAIB_SECRET_<NAME>`. The hook changes it in the app (an admin API with the
current one, `ALTER ROLE` through `laib-exec` from a 0600 file, never argv)
and prints `laib-secret: <NAME>=<new>` once the app took it; a hand-back
after a failed `laib-exec` of the same hook is not taken. Without the
hand-back the old value stays and `<NAME>.next` goes; with it, a red apply
rotates back once, the same way. A hook that finds the new value working
already only hands it back, so a run after a dropped session finishes it.

A hand proposes a rotation instead of a human typing it: `laib propose
--rotate <service>/<NAME>` (#1548), approved by a human, who runs it.
`devices: true` on a secret (MQTT's, Samba's) says devices on the LAN hold
it: after its rotation a Box-Aufgabe stays open until a person has carried
the new value to them and ticks it off (docs/INTERFACE.md).

### Secrets nobody reads (owner 2026-12-18)

A removed service's secrets leave `secrets.age` with it, except one another
service declares or the kernel reads (`inbox.Needed`); a rollback that brings
the service back takes their values from the newest `secrets.age` in the
history that has them. A value left behind by an earlier removal stays masked
in every log and `laib read` (a word as its value masks that word
everywhere): `laib secret weg <NAME>` drops it, or a hand's card, `laib
propose --weg <NAME>`. Only a name a service of the history declared goes.

### Secrets that may stay unset

A contract secret with `external: true` must be in `secrets.age` before
`laib add`/`approve` renders the service; with `optional: true` as well it
may be missing. A missing one is an empty value everywhere: the unit keeps
its line and gets `Environment=X=` (`${KEY}` inside a longer value becomes
nothing), and a hook gets `LAIB_SECRET_<NAME>=` and the empty `KEY`. It is
never the placeholder text. A consumer reads empty as absent. Caddy's
`DNS_API_TOKEN` is the case: needed only when `dns.provider` is set.

### Secrets reach containers as podman secrets (#224)

Quadlet turns every `Environment=` line into `podman run --env`, and `ps`
shows that argv to every user on the box. So an `Environment=` line of a
`.container` that names a secret-backed value (a `!secret`, or the builtin
`MODEL_KEY`) renders as `Secret=laib.<service>.<container>.<KEY>,type=env,target=<KEY>`;
the container's environment is the same. Plan compares each such podman
secret with the box (`podman secret inspect --showsecret`): a missing one
or another value is a change of its service, apply hands the value to
`podman secret create` (`--replace` for a new value) on stdin before the units start and
restarts the service; a `laib.*` secret nothing names any more is removed
after its unit stopped. An apply cut off in between is finished by the next
plan (the value still differs) or the pending marker. An empty value stays
`Environment=KEY=`: podman refuses an empty secret. Host units (`.service`)
keep `Environment=`: systemd sets it without an argv, in a 0600 file.
Laib's own containers (ADR 0027) get theirs the same way, named
`laib.laib-operator.laib-operator.LAIB_TOKEN` and so on; an empty one is
left out of the unit. `laib-haushalt`'s are `LAIB_HAUSHALT_TOKEN` (minted
on apply for the haushalt hand) and `LAIB_HAUSHALT_KEY` (generated: the
verb door's bearer) in `secrets.age`; no key of the Bote's or Homes' (laib#1360,
#1358, #1359); `laib-updater`'s one secret is
`LAIB_UPDATER_KEY` (generated, the door's bearer; ADR 0035); the lease's laib token is the llama
template's `LLAMA_LAIB_TOKEN`, minted for the lease hand.
A key built from a value (`ACCOUNT_${SHARE_USER}`) can hold what podman
refuses in a name, or a dot that would make two lines one name: such a line
gets `laib.<service>.<hash of container and key>` instead. A secret line
holds one assignment, read as systemd reads it (blanks around `=`, quotes
dropped); two assignments, or a key with a comma, quote or blank (podman
cannot target it), fail the render. With no secret values at all (lint, a
missing `secrets.age`) plan compares no podman secrets, so it never removes
their last copy. A podman secret no unit names any more is removed only
after apply restarted the units: a container that still runs keeps the names
of the secrets it started with, and `podman exec` into it (a measurement
before the restart) fails with „no such secret“ once one is gone (laib#1620).

A secret the app reads from a file (laib#1009: the archive's Radicale
password, `RADICALE_PASSWORD_FILE`) is a line
`Secret=${VALUE},type=mount,target=<file>` in the `.container`: it renders
as `Secret=laib.<service>.<hash>,type=mount,target=<file>`, mounted at
`/run/secrets/<file>`, and plan and apply treat that podman secret like an
`Environment=` line's. The line holds exactly one `${VALUE}` and
`key=value` options with `type=mount` and a plain file name as `target`;
any other shape, or a `Secret=` with a secret in a host unit, fails the
render. An empty value leaves the line out (commented): no file.

### A service's own account in the directory (laib#1009)

`account: <name>` on a generated contract secret makes it the password of
a service account in the box's directory, kept by the `identity` role
(LLDAP, the auth template): the archive's Radicale login is
`ARCHIV_RADICALE_PASSWORD` with `account: archiv-${PERSON}`. `${PERSON}`
and `${SERVICE}` expand, so each person's instance has its own. Laib
renders the accounts into `render/identity/accounts.json` (user, secret
name, service; never a password) and hands the identity service's hooks
`LAIB_SECRET_<NAME>` for each, no other service's. A change of that file
runs the identity service's hooks and restarts it, as `authelia/*.yml`
does the sso role's. The auth template's post-deploy creates each account
(group `laib_accounts`, no other group), sets its password on every run,
and deletes a member of `laib_accounts` that is no longer listed, so
removing the instance removes its account. It never takes over an
existing account outside that group, nor a name it keeps itself (`homes`,
`kalender`, the readers, the operator). The loader refuses an account on
an external secret, on a box without `roles.identity`, a name LDAP cannot
address, a person's own login and one account claimed twice. What the
account may do is the other app's business (templates/radicale's rights).

### Backup target by default

`laib init` writes `backup.repo` as a restic repo on the data disk
(`/mnt/data/backup/restic`, 03:00). It exists from day one, so the operator
snapshots before repairs and `laib restore` has something to restore, and it
protects against mistakes and bad updates — not against the disk. `laib
diag` says so until a NAS or second repo (or a mirror, `laib disk add`) is
there. The copy off the disk is `backup.offsite` (docs/BACKUP.md, "The
off-box copy").

### Secrets a template mints

`mint: <hand>` on an external secret makes `laib add` mint a Laib token for
that hand (not human) and store it, once. See INTERFACE.md.

### A renamed service takes its data and secrets along (laib#1021)

`was: <old>` on a contract secret or data path names its former place,
for a service that replaces another under a new name (Haus → Homes). The
change that renames removes `services/<old>` and adds the new service in
one proposal; apply then:

- **Data:** stops the old units (their files go, #41), and before
  anything mounts the new path, renames the former place to it when the
  new one is missing or empty. Both holding files is a red apply, never a
  merge. The loader refuses a former place outside `${DATA_DIR}/` or one a
  service in the state still keeps: the move would take that service's
  data.
- **Secrets:** a missing secret takes the former name's value before
  anything is generated or minted. The old one stays in `secrets.age`.

The review names both ("übernimmt die Daten aus …", "übernimmt das
Geheimnis … als …"), so a human decides it. A token minted for a hand is
not carried when the hand is renamed too: the new hand gets a new one. A
`was:` line is a legacy name (ADR 0021 rule 8): the template drops it once
every box moved. Restic snapshots from before the move hold the former
place; `laib restore` reads the declared path.

### `tls`

`tls: internal` makes Caddy sign every host with its own CA (`local_certs`)
instead of Let's Encrypt. For a trial box whose domain the house's port 80
does not reach (the NUC behind the Kraftwerk) or a domain whose DNS has no
API (Strato). Trust `data/caddy/pki/authorities/local/root.crt` on the
laptop and the phones. Empty = Let's Encrypt: HTTP-01 when `dns.provider`
is empty (port 80 must reach the box, as today), DNS-01 otherwise.

### `dns`: one wildcard certificate (#378)

With `dns.provider` (and no `tls: internal`) Caddy gets **one** certificate
for `*.<domain>` by DNS-01 and none per name: a new route has a valid
certificate at once, needs no public DNS record (the LAN finds it through
AdGuard's `*.<domain>` rewrite), and its name does not appear in the public
certificate-transparency logs. A name with no route proxies nowhere and answers
a German 404 page with the way to the start page (#480).
The bare domain gets its own certificate only when a route uses it
(`redirectFrom: ["@"]`); Caddy keeps one certificate per name, so apex and
wildcard are two. A two-level name (`a.b.<domain>`) is not under the
wildcard and gets its own certificate.

`challengeAlias` is for a domain whose DNS has no API (Strato): there,
`_acme-challenge.<domain>` is a CNAME to a name in a zone at the provider,
and Caddy writes the TXT record at that name
(`dns_challenge_override_domain`). Caddy asks public resolvers
(`9.9.9.9`, `1.1.1.1`), not the box's AdGuard. `laib diag` checks the CNAME
through the same resolvers: red when it points elsewhere, yellow when it
does not resolve. The owner's steps: docs/INSTALL.md, "One wildcard
certificate".

## aufgaben.yml

The Box-Aufgaben (#667): what the owner has to do on or for the box that no
code change closes (a second disk, a NAS share, a device to flash). Owner,
2026-10-25: "das ist ja ein Thema der Box, nicht des Codes". They were
GitHub issues and rotted there.

```yaml
aufgaben:
  - id: 2
    titel: Wächter von außen einrichten
    warum: fällt die Box aus, erfährt es niemand
    seit: "2026-10-25"
    von: claude
    fuer: admins                  # who it is for: admins, alle or person:<login> (#878)
    erinnern: "2026-12-01"        # from this day diag reminds again
    fertig_wenn: watchdog         # the diag finding it covers: probe [service|topic]
  - id: 3
    titel: Stimme aufnehmen
    seit: "2026-10-28"
    von: homes:mdopp
    fuer: person:anna
    weg: {seite: /stimme}         # or {gespraech: true}: with the Bote (#878); or {schluessel: NAME}: a key's form (homes#362); or {laib: true}: Laib's page (#1236)
  - id: 1
    titel: TOTP für mdopp prüfen
    seit: "2026-10-25"
    von: human:core
    fuer: admins
    erledigt: {am: "2026-10-26", von: homes:mdopp}
  - id: 32
    titel: Ein Zertifikat für alle Namen
    seit: "2026-11-29"
    von: claude
    fuer: admins
    abgelehnt: {am: "2026-12-11", von: homes:mdopp, grund: Strato reicht}  # closed for good, never done
```

- **For whom (#878).** `fuer` is `admins` (also when missing: every task
  from before #878), `alle`, or `person:<login>`, the Authelia/LLDAP login,
  which is also the person's name in box.yml `people`. A person's task is
  theirs: Homes and the Bote act for one person (`--von`) and see the
  admins', everyone's and that person's own; another person's task is to
  them as if it were not there (list, zeigen, erledigt, zurueckstellen).
  The kernel enforces this by the caller's hand, not Homes. A human, claude,
  ops and laib see the whole list; any other hand none of the personal ones.
- **The guided way (#878).** `weg` is a Homes page that leads through it
  (`seite`, a path) or a conversation with the Bote (`gespraech: true`):
  Homes offers „Gemeinsam mit Homes“, which opens a conversation with
  „Aufgabe #N mit dir erledigen“ (templates/bote/README.md). Or an
  owner's key (`schluessel`, `--weg schluessel:<NAME>`, homes#362): the
  name of a key a template marks `owner:`; the list adds its form's
  `link` on the box page, and the task's `fertig_wenn` is `schluessel
  <NAME>` unless given: the next full diag ticks it off once the key is in
  secrets.age (none while secrets.age cannot be read). Or Laib's own page
  (`laib: true`, `--weg laib`, #1236): the task is done on Laib's Status
  page and nowhere else.
- **Laib stands without Homes (#1236, ADR 0035).** Whatever its `weg`,
  every open task of the admins and everyone's is on Laib's Status page
  under „Aufgaben“ (`/#aufgabe-<id>`, the link a proposal waiting for it
  shows), with „Erledigt“ and „Zurückstellen“, journaled as the person
  Authelia names; a Homes page (only when Homes is installed), the Bote
  and a key's form are offered beside them. A person's own task is not
  there.
- **Rejected (owner 2026-12-11).** `laib aufgabe ablehnen <id> [--grund G]`
  closes a task as `abgelehnt: {am, von, grund}`: not done, never due,
  never closed by laib, never open again. It is the person's call: humans,
  claude in the owner's session and Homes for the person it names
  (`--von`), never ops or the Operator. One ticked off as done by mistake
  is set right the same way (the commit before keeps the tick). Its
  subject — `fuer` with its `fertig_wenn`, else with its title without
  case, spacing and end marks — is never added again: `add` refuses it
  for every caller (the Operator, a nightly duty, the Bote's escalation, a
  hook's precondition, claude), so nothing raises it under a new id; a
  proposal waiting for it says it never will be applied. The journal line
  says „ablehnen #N“, the reason stays in the file.
- An aufgaben.yml from before loads unchanged: a missing `fuer` is
  `admins`, the old key `befund` is `fertig_wenn`; the next change writes
  both under their new names.

- **Why the state repo, committed directly.** The list is the box's, so it
  is backed up and versioned with it. A change is bookkeeping, not desired
  state: it renders nothing and changes no service, so it needs no review
  and no Inbox. `laib aufgabe` writes the file and commits it alone on main
  (`proposal.CommitPath`, the way `secrets.age` is committed, #328), and a
  bare `laib rollback` skips such commits: it reverts the box's last change,
  not the ticking-off on top of it.
- **Why the kernel, not laib-haushalt.** ADR 0026 puts household verbs
  behind the verb door, but laib-haushalt's container mounts only the scan
  orders (ADR 0027), never the state repo, and diag, which is the kernel,
  reads the list on every run. A door program that only proposes could not
  tick a task off without an approval.
- **diag.** A finding that an open task's `fertig_wenn` covers is shown at
  severity info with „zurückgestellt → Box-Aufgabe #N“ and carries
  `aufgabe: N`; from its `erinnern` day it is gelb with „erinnert“. One a
  rejected task covers is info for good, „abgelehnt: Box-Aufgabe #N“, and
  a status finding asks for no new task on it. A red
  stays red: a deferral silences a nudge, never damage. A finding that could
  not be measured (`unmeasured`, e.g. laib-disk silent) is never covered.
  When a full diag measures the finding gone, laib checks the task off
  (`erledigt: {von: laib, wie: "Befund weg"}`, one journal line `aufgabe`
  „erledigt #N: Befund weg“ as laib), whoever the task is for, but only for
  the probes whose absence is a measurement: watchdog, backup, recovery,
  restore-test, raid, status (`aufgaben.Closable`). Every other task is
  ticked off by a person; `laib aufgabe add` says so when its fertig_wenn
  is on another probe. Every full diag is that pass (the Operator's look
  skills and laib-notify run one on their rounds); there is no separate
  nightly job.
- `fertig_wenn` matches a finding by its probe and its service or topic
  (`backup offsite`); one without either covers only findings without one.
- **A check that knows who is missing (#1168).** A status file's finding
  may carry `neue_aufgabe` — `{titel, warum, fuer, weg: {seite}}`, the
  shape of a task — with its `topic` (`netzlaufwerk.<login>`). diag passes
  it on while no task with `fertig_wenn: status <topic>` is open and none
  was ticked off by a person (laib's own tick lets it come back when the
  finding does); the Operator's look adds it as ops, in code, before
  anything else, and laib closes it when the finding is measured gone. A
  person's task covers its finding with „Aufgabe #N für die Person“ and
  the journal says „für eine Person“: the admins learn that it exists,
  not whose. The template's words in `detail` name nobody either.
- Readiness carries `aufgaben` and `aufgabenFaellig`, counting the tasks
  that are nobody's own (the admins' and everyone's); the morning report
  names the due ones. A person's own count is laib_aufgabe's `offen` for
  them.
