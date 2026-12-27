# ADR 0026 — Household verbs live outside the kernel; the kernel offers scoped proposals and a verb door

Applies when you are about to add a verb for a household feature (a
service's order, a person's detail, a box.yml setting the family edits, a
look at the LAN), when the kernel's line cap is in the way of one, or when
you wonder whether new code belongs in `cmd/`/`internal/` or in a program
of its own.

- **Status:** Accepted, 2026-10-23
- **Deciders:** the owner (mdopp), on "warum sind solche Themen Teil des
  Kernes und nicht separat?" and the answer below: "mach das".

## Context

The kernel (`cmd/`, `internal/`) is what the household has to trust: state,
render, apply, proposals and their review, policy, the journal. Its cap
(`scripts/loc.sh`) keeps it small enough to read.

Since v0.18 the kernel's growth has mostly been household verbs:
`calendar` (#495), `zuhause` (#561), `scan` (#568, #571),
`person_invite`/`person_pending` (#360), `person_signal` (#596), and
`net geraete` (#577). Each one is a thin shell: it checks an input and
turns it into a box.yml proposal, an order file or a read. They are in the
kernel only because the verb table, the MCP schema and the policy check
are there, and adding a verb was the cheapest path. On 2026-10-23 that put
the kernel at 16,860 of 16,900 lines, and each next feature would mean
asking for another raise.

There are already programs outside the kernel with their own caps that
meet it over MCP, files or HTTP and never by import: the Operator
(ADR 0023), `laib-disk` and `laib-notify` (#443), persona, mcpserver.

## Decision

1. **The kernel keeps only what decides trust.** That is state, render,
   apply, proposals and review, policy, the journal, the lock, backups,
   and the self-update. A household feature is not trust.
2. **Scoped structured proposals.** The kernel offers one primitive: a
   proposal that sets or removes values at named paths of box.yml or a
   service's values.yml. The edit is a line edit that keeps comments, the
   way `state.WithBlock` does since #596. Policy can grant a hand *paths*,
   not only verbs. Example: `haus` may propose `people.*.signal` and
   `zuhause`. The content review, its class and the Inbox apply unchanged:
   a box.yml change waits for a human.
3. **A verb door.** A verb can be served by a program beside `laib`
   (`/var/opt/laib/laib-<name>`), declared in the verb table with its tier
   and MCP schema as data. The kernel checks the hand, the tier and the
   verb, then runs the program with the caller's actor and a token that
   may only read and propose. Such a program never changes the box itself.
   Each program has its own cap in `scripts/loc.sh`, as ADR 0023 set for
   the Operator.
4. **The household verbs move out.** `scan`, `zuhause`, `person_*`,
   `calendar` and `net geraete` move behind the door or onto the scoped
   proposal, and keep their names and shapes. Haus, the Bote and the
   Werkstatt call the same verbs as before.

## Consequences

- A new household feature costs lines in its own program, not in the
  kernel. The kernel cap stops being the gate on household work.
- The kernel shrinks by the moved verbs, minus the door and the scoped
  proposal.
- Policy gains path grants. They are new review surface: a path grant is
  a policy.yml change and so the owner's decision, like a verb grant
  (#575).
- One more process hop per household call. The verbs are interactive
  but not hot, so this does not matter.
- Until the move is done, a household verb that must land goes into the
  kernel under the current cap, with this ADR named in its PR.

## Note (#677): where §4 stands

Behind the door: `scan`, `net geraete`, `tell`, and since #677 `zuhause`
and `person_signal`. laib-haushalt proposes their box.yml paths with
`laib propose --path` as the `haushalt` hand, whose built-in grant names
`zuhause` and `people.*.signal`; a caller needs the verb grant, as for
every door verb. Still in the kernel, on purpose: `person_invite`,
`person_pending` and `calendar`. They run the identity or kalender
template's tool with that service's secrets (LLDAP's admin password,
Authelia's data, an ICS address in secrets.age), and a program behind the
door gets no secret of the box (ADR 0027).

## Note (#797): wish

**Amended 2026-12-27 (#1361, owner):** no wish and no escalation goes to
GitHub any more, and `GITHUB_INTAKE_TOKEN`, box.yml `intake` and
`inbox.Issue` are gone. The box never had an intake set up. laib-haushalt
lays every wish as a Box-Aufgabe for the admins. What follows is history.

`wish` moved behind the door on the owner's decision of 2026-10-27. Its
secret is not the box's but an outside service's, like the Bote's bearer
for `tell`: `GITHUB_INTAKE_TOKEN` is declared with box.yml intake and
rendered into laib-haushalt's unit only, which files every intake ticket,
the escalations and the wishes the admin approved too (the kernel hands
those over the same door, `inbox.Issue`). The kernel holds no GitHub
client. The Operator's wish stays a kernel proposal (ADR 0023 §6): the
haushalt hand proposes paths only, and a wish is a file. Without an
intake the wish is kept in the journal, since the program has no folder
of the box.

`person_invite`, `person_pending` and `calendar` are still in the kernel,
waiting for the owner (#797): an account in LLDAP and an ICS address in
secrets.age are not a path proposal. Moving them needs a new mechanism (a
template hook that carries out an approved invitation, a status file for
the pending ones) or a secret in the state repo, which the door may not
get.

## Note (#1234, ADR 0035): calendar, person and aufgabe

`calendar`, `person_invite`, `person_pending` and `aufgabe` moved behind
the door, without a secret for the door and without a mount of the state
repo. laib-haushalt parses, checks and words them; the one write each
needs — `KALENDER_ABOS` in secrets.age and the kalender apply, the LLDAP
account by the identity template's tool, `aufgaben.yml` with who sees
and changes which task — is the verb's **kernel part** (`calendar_kern`,
`person_invite_kern`, `person_pending_kern`, `aufgabe_kern`; `Verb.Behind`
in the table). A kernel part is no MCP tool and no shell verb. It runs
only on the door's **Auftrag**: the door signs the caller and the verb for
two minutes with a key derived from the age key and hands it over with
the call (`mcp.Auftrag`); laib-haushalt sends it back in
`X-Laib-Auftrag`, and laib runs that verb's kernel part as the caller —
the caller's checks were the door verb's — and nothing else. So the
container still holds no secret and cannot act on its own: without a
call there is no Auftrag, and with one it reaches only what that caller
could in that call. A human still invites an admin; the account's rule
is checked in the kernel part, by the Auftrag's caller. The invite's
Signal number is proposed by laib-haushalt as the haushalt hand, as
`laib person signal` is since #677.

## Note (homes ADR 0006): messen

`messen` (2026-12-03) is a door verb of tier `read` from the start:
laib-haushalt files the measurement with Homes' `/intern/messen` with a
bearer of Homes' (`HOMES_MESSEN_TOKEN`, rendered into laib-haushalt's
unit only, like the Bote's for `tell`), waits for the phone, and answers.
It needs no kernel part and no Auftrag; the kernel only waits longer for
it at the door (up to 10 minutes for the person's yes, one for the
result). laib-haushalt refuses every hand but `claude` and `human` itself
(ADR 0022 amendment 2026-12-03).

## Amendment 2026-12-05 — tell, automat and messen left laib-haushalt

The owner, 2026-12-04: „Laib muss sicher und stabil sein.“ The audit of
that day (laib#1368, `cmd/laib/minimal1368_test.go`) found three of
laib-haushalt's verbs to be relays: they changed nothing on the box and
passed a service's data through for a client that could ask that service
itself. With the owner's yes they moved out, the old verbs gone in the
same release the new paths arrived (no compatibility path):

- **`tell`** (laib#1360): Homes posts to bote-notify itself
  (`HOMES_NOTIFY_URL`, `HOMES_NOTIFY_KEY` = `BOTE_NOTIFY_TOKEN`); the
  homes hand has no `tell` any more.
- **`automat`** (laib#1358, homes ADR 0004 §3): the Werkstatt calls the
  Bote's Automat on its bearer port (8646) with `BOTE_AUTOMAT_TOKEN`
  (`werkstatt automat`); the Automat sends a change's code to
  `notify.person` through bote-notify itself, never into the answer.
- **`messen`** (laib#1359, homes ADR 0006): the Werkstatt files the
  measurement at Homes' `/intern/messen` with `HOMES_MESSEN_TOKEN`
  (`werkstatt messen`); Homes keeps the person's yes and the 30 per 10
  minutes, and the door's 12-minute wait is gone.

laib-haushalt holds no key of the Bote's or Homes' any more; the note on
`messen` above is history. Neither the request nor the outcome of a
measurement or an automation is in Laib's journal now: Homes'
`messungen.json` and the Automat's own log keep them.
