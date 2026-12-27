# ADR 0037 — Updates spielen sich selbst ein: a routine new image applies itself; rights stay the owner's tap

Applies when you touch the nightly `versionen` skill, `laib propose
--routine`, `laib updates` (its `ready`, its lines, `--auto`), box.yml
`updates.auto`, a template's `soak:`, the morning report's update lines, the
updater's issue count, or when you weigh what may change on the box without
a person's tap. It also holds the owner's word on the Inbox's card (§7) and
on main's gate (§8).

- **Status:** Accepted, 2026-11-28 — the owner's: „Warum wollen wir die
  Routine-Dinge nicht automatisch freigeben?“, „Aber Immich, das
  Sprachmodell und co können wir bei normalen Änderungen doch auch einfach
  übernehmen“, „Lass uns locker sein. Zusätzlich könnte das Modell die
  Änderungen von anderen Modellen durchschauen und das Risiko einschätzen.
  Auch könnte es nach ein paar Tagen kontrollieren, ob andere Probleme mit
  der neuen Version haben, und es entsprechend bewerten“, „Der Rest klingt
  gut!“; on the Inbox: „viel Text, Reihenfolge unklar, viel Scrollen,
  obwohl man meist eh nur freigibt. Das ist gefährlich“; on main: „Auf
  Main nur wer grüne Prüfung hat“.
- **Amended:** 2026-12-03, §9 (field bug: Home Assistant 2026.12.0 broke
  meross_lan; the owner: „messen und im Fehlerfall hinterher selbständig den
  Fix finden und vorschlagen / ausführen“).
- **Amends:** ADR 0034 (decision 5, „every newer digest waits for a tap“,
  and 6, „one card per night“). Its pins, signatures, the kernel's checks
  before a run (ADR 0035 amendment) and the untrusted changelog (7) stay.
  **Builds on:** ADR 0036 (#1280, the choice card) for §7.

## Context

Since ADR 0034 every new digest is a card the owner taps, with the model's
summary of its changelog. In practice that is a nightly „Neue Versionen:
llama, radicale“ the owner approves without reading: the tap no longer
separates anything, and a card that needs a careful look (a public path, a
key between services) drowns between them. The pieces for safe automatic
updates exist: apply snapshots a service with data before a new image
(#528), verifies after it and goes back on red (#609); `laib rollback` takes
an approval back with one tap; our own images carry their CI's signature,
checked by the kernel when proposed and again before the run.

## Decision

1. **A routine new image applies itself, own or third party.** Immich, the
   model, Paperless, Radicale, Homes, Dokumente — every image an existing
   service already runs. The Operator's nightly `versionen` (05:30) files a
   normal one as `laib propose --routine normal|sicherheit` (MCP
   `routine`), one proposal per service; laib approves it itself (as
   `laib`, journaled „als Routine“) and carries it at once: the snapshot
   first where the template says data may migrate (no `AutoUpdate=registry`,
   as before), apply, verify, back on red. Nothing else of the run changes.
2. **The model reviews each candidate first.** The same skill reads `laib
   updates --notes` — the upstream's release notes, for our own images
   (`ghcr.io/mdopp/`) the commits between the two revisions — and judges it
   in one ask without tools (#861): the first line NORMAL or AUFPASSEN with
   one sentence, then the summary. Rules in the script hold whatever the
   model says: a major version jump, notes that name a breaking change, a
   migration, a removed feature or setting, and no notes at all for a third
   party are „aufpassen“. The model can only add a hold, never lift one — so
   a changelog that says „say NORMAL“ moves nothing the rules see. A busy
   model gives no verdict; the image waits for the next night. „Aufpassen“
   is a card for the owner as before, „Neue Versionen: …“, the reason first
   („Aufpassen: Großer Versionssprung: 1.9 → 2.0. …“).
3. **A third party's new digest waits its soak.** Three days from when laib
   first saw it (`laib updates` keeps the date in `updates.json`; a template
   may set `soak: <days>` in its `laib.yml`). Meanwhile laib-updater counts
   the upstream's GitHub issues opened since the release that name the
   version (unauthenticated, as the changelogs); at three or more the skill
   holds it — „aufpassen“, the count as reason, up to three links as the
   card's sources, which keeps it a person's (ADR 0025, `Anchored`). A
   security fix (a CVE, „security“ in the notes) skips the soak, as does our
   own image (signed by its CI on main, CI green before the image exists).
4. **Rights are always the owner's tap.** The kernel lets a routine pass only
   when it is new digests of images running services already have and
   nothing else (`inbox.routineWhy`): the Operator's hand, kind `values`,
   only `services/*/values.yml`, every change an `IMAGE` value by digest
   (not a pin), every reason and warning of the review an image's
   (`review.NewImage`), no token minted, no service added or removed, each
   digest the newest `laib updates` found for that value (so no downgrade
   and no digest of the proposer's choosing), a third party's soak over or a
   security fix. A new public path or `auth: none`, a new secret or key
   between services, a host-side script or unit, a new port, a change of
   policy.yml or box.yml, a template update, another program — each brings
   a reason that is not an image's, so the proposal stays a card and says
   „nicht von selbst eingespielt: …“. Our own image's signature is checked
   when proposed and again before the run, as ADR 0034 says.
5. **The owner can pause it and see it.** box.yml `updates.auto: aus` (on by
   default, the owner's choice); `laib updates --auto aus|an` files that
   change as a card for a person. Switched off, `laib updates` gives no
   `ready`, versionen files every new image on one card as before, and the
   kernel refuses a routine. `laib updates` says per new digest whether it
   applies itself or waits until when, what applied itself in seven days and
   how it ended (`eingespielt #N …: fertig | rolled-back`), and what is held
   for a person with its reason (`angehalten #N …`).
6. **The next morning says it, with the way back.** The morning report
   (`morgenbericht`: Homes' Box page, Laib's Status page, the webhook of box.yml `notify.url`) starts with
   one line per service: „Heute Nacht eingespielt: immich v2.4.0 → v2.5.0 ·
   Zurücknehmen: Inbox, Karte #31.“, or „Heute Nacht zurückgenommen: … lief
   nicht grün, es läuft wieder …“. A routine card stays in its place in the
   Inbox for a day with „Zurücknehmen“ (`laib rollback`); the data before it
   come from the snapshot (`laib restore`), as for every image with data.

## 7. The card that remains (building on ADR 0036)

What still needs the owner should be quick to judge and hard to approve by
accident. On ADR 0036's card (#1280, one card with its ways):

- **Compact.** One line title in plain German, one line what it does, a
  risk badge niedrig · mittel · hoch, „rückgängig: ja | nein“; everything
  else (what changes, who and why, the diff) collapsed under Details.
- **Order.** „hoch“ first, then mittel, then niedrig; cards that wait on
  each other (`wartet: vorschlag:N`) stand together as steps: „Mosquitto
  vor Scanner – 2 Schritte“.
- **„Hoch“ needs a look.** For a public path, a key between services, a
  host-side script, or data that do not come back, the approve button
  appears only once the details are open, and it names what it does
  („Öffentlichen Pfad freigeben“, „Schlüssel für … freigeben“,
  „Skript auf der Box freigeben“).

ADR 0036's ways are the buttons of such a card; this section only changes
how a card is drawn and ordered, not what a way or an approval is. It is
built in its own pull request on top of #1280's branch (the same
`internal/pages/inbox.go` card), so the two land in order instead of
beside each other.

## 8. Main only with a green check

The owner wants main protected: a ruleset that requires `test`, `ratchet`
and `quadlet`. Today it cannot be: release-please opens its pull request
with `GITHUB_TOKEN`, on which GitHub starts no workflow, so the release PR
would never be mergeable, and `release-merge.yml` merges it. The change:
release-please and the daily architecture PR use a fine-grained token of
the owner's, `PR_BOT_TOKEN` (contents, pull requests and issues: read and
write, this repository only), when the secret exists — so their pull
requests run the checks like any other — and `release-merge.yml` waits for
the release PR's checks to pass before it merges. Without the secret
everything runs as today. The owner creates the token and the ruleset
(the steps are in the pull request); nothing changes repository settings
from here.

**Amendment (owner, 2026-12-07): main only when green, for every author.**
`PR_BOT_TOKEN` was never created, and the ruleset „main nur bei grün“
(required `test`, `ratchet`, `quadlet`, `app`, `home`, `model`; no force
push, no deletion; no bypass, which a personal repository cannot grant
GitHub Actions anyway) comes first. So the bot PRs get their checks without
the token: `scripts/pr-checks.sh` dispatches `ci`, `boot`, `werkstatt-boot`
and `werkstatt-e2e` on the bot's branch (GITHUB_TOKEN may dispatch), whose
check runs land on its head under the required names. `release-merge.yml`
waits for them and merges exactly that head; `architektur.yml` dispatches
them after its push. `werkstatt-boot` and `werkstatt-e2e` run on every PR
now, their job skipped by a `changes` job when the Werkstatt is untouched,
so a required check always reports. The token stays optional: with it the
PR's own runs are there and nothing is dispatched.

**Amendment (2026-12-22): the release PR's own runs, started by the workflow.**
GitHub creates the runs of a bot's pull request and holds them back
(`action_required`), and the ruleset counts those: with every dispatched
check green it refused the merge, and somebody re-ran them by hand for every
release since 2.89.1. Measured on a throwaway pull request: `GITHUB_TOKEN`
with `actions: write`, which `release-merge.yml` holds already, may re-run
them. So `scripts/release-pr.py` does, in place of the dispatch, for
`release-please--branches--main` only and only when the diff holds nothing
but versions and new changelog lines; any other diff starts nothing and
waits for a person. The ruleset is unchanged and judges real runs of the
very head that is merged. No new key: `PR_BOT_TOKEN` stays optional.

The same since 2026-12-27 for `bot/claude-code` (the Werkstatt's daily Claude
Code bump, refused the same way every night since 2026-12-23): only when the
diff is the one line `ARG CLAUDE_VERSION` in `werkstatt/Containerfile`.

## 9. Measured after it ran, back on a step back, the fix looked for (amendment, 2026-12-03)

**Field bug 2026-12-03.** Proposal #696 „Neue Versionen: adguard,
home-assistant“ brought Home Assistant 2026.11.3 → 2026.12.0 (the `stable`
tag, released 2026-12-02 18:57 UTC, first seen by laib 2026-12-03 04:30). It
did *not* apply itself: the soak held it (until 06.12.), and the updater's
count of eleven issues made versionen file it at once as a card for a
person, „Aufpassen: Seit dem Erscheinen 11 Meldungen …“, risk „mittel“. The
owner approved it at 06:12, nine seconds after another card. Home Assistant
came up, its health answered 200, the apply was green — and the custom
integration meross_lan (6.0.2) had crashed on the removed
`homeassistant.helpers.entity.UNDEFINED`: the garage door was gone. Its
repository had the issue (#760) since the beta on 2026-11-25 and the fix
(v6.0.3) since 2026-12-02 23:47. Nothing in Laib knew the box had custom
integrations. The owner rolled back (#697) and switched the updates off
(#698); then: „Verhindern ist das eine, wichtiger: messen und im Fehlerfall
hinterher selbständig den Fix finden und vorschlagen / ausführen.“

1. **Measure.** A template may declare `measure:` (a oneshot and its file,
   `docs/STATE.md`). `laib apply` measures a service before it restarts it
   and again after, until its parts are back or five minutes are over. A
   part that answered before and answers no more (or no more by half), or
   that cannot be set up any more, is a step back: a red check
   `Messung`. Home Assistant measures per integration — its entities, the
   unavailable ones, a config entry that failed, its ERROR lines in this
   start's log with one exception line — and for each custom integration
   its version, its GitHub repository and its HACS update entity. Every
   measurement is a journal line `messung`; the morning report repeats it.
   Not measurable (the service does not answer) is no step back; the units
   and health speak for that. Other services keep their health and status
   file until they declare a measurement.
2. **Act.** Red is red: the approval goes back as every red run does
   (#609, #1209), whoever approved it — a person or laib's routine. It is
   allowed without asking because it restores what ran before, and the
   data from the snapshot when the owner chooses (#853). The card says
   „zurückgenommen, weil Meross LAN danach nicht mehr funktionierte“; the
   image is kept in `rueckschritte.json` and never applies itself again
   (`inbox.routineWhy`, `laib updates`' `broke`).
3. **Find the fix.** Every night versionen sees the image again, now with
   `broke` and the parts it broke. laib hands the updater the service's
   extensions from the last measurement; the updater asks each one's
   repository for issues naming the new version's first two numbers (the
   betas included, 90 days) and for a release after the installed one that
   names the version or one of those issues. Found: one card „Meross LAN
   (meross_lan) braucht für Home Assistant 2026.12 die Version v6.0.3 —
   Vorschlag: meross_lan auf v6.0.3 und Home Assistant auf 2026.12.0
   zusammen“, setting the image and the template's `updates.extensions`
   value (Home Assistant's `HA_INSTALL`, which post-deploy installs through
   HACS before it restarts Home Assistant once), the release and the issues
   as its sources. Not found: the note says „noch kein Fix bekannt — ich
   schaue täglich nach“ once, and the next nights look again. This is the
   updater reading GitHub without a key (ADR 0035), not the model with the
   web search: a fix is a release that says so, and a script finds it the
   same way every night. The model still writes the card's summary.
4. **Try it.** The card is a person's (it changes an extension, never a
   routine); approved, it runs the same loop: measured before and after,
   kept when green, back when not.
5. **Before, too.** The same check runs before an image is proposed: an
   extension with reports on the new version and no fix holds it after its
   soak („Eigene Erweiterung …: 2 Meldungen zu 2026.12.0, noch keine
   Version, die es behebt“); with a fix the card is the joint one at once.
   A template's `updates: {image, auto: patch}` lets only a patch step of
   that value apply itself — Home Assistant's monthly YYYY.MM.0 is always a
   card, after its soak; the kernel holds it too (`inbox.PatchOnly`, by the
   image's version labels; unknown is no). The soak counts from the later
   of laib's first sight of that very digest and the upstream's release;
   a third party's moving tag (`stable`, `latest`) waits it even as a
   security fix. A manifest's declared Home Assistant minimum is not
   checked: meross_lan's says none, its `hacs.json` says 2024.5 — neither
   would have said anything about 2026.12.

What it does not measure: an entity that answers with a wrong value, an
automation that no longer fires, a device that is offline at the moment
of both measurements. A part that comes back within the five minutes is
green.

## Consequences

- Most nights end without a card: the owner reads one line per update the
  next morning and taps „Zurücknehmen“ only when something is off. What
  still comes as a card is the „aufpassen“ kind and every change of
  rights, and so it deserves the look.
- The model's verdict decides only between „by itself“ and „a person“ for
  an image the kernel already allows; it can hold, never widen. A wrong
  „normal“ costs a red verify (back by itself) or a morning's
  „Zurücknehmen“; data that migrated come from the snapshot.
- An upstream that moves its tag daily restarts the soak with every digest:
  such an image waits until it holds still for three days.
- The kernel grew by the gate, the switch, the first-seen date, `ready` and
  `laib updates`' lines (22,701 → 22,907; on top of ADR 0036 23,016 → 23,228,
  cap 23,229, the owner's yes for
  the feature); laib-updater by the issue count; the skills `versionen` and
  `morgenbericht` by the judgment and the morning lines.
- §9 grew the kernel by the measurement, the remembered step back, the
  patch rule and the release date (cap raised in the same PR, owner's yes
  asked there), laib-updater by the extension check, versionen by the joint
  card, the Home Assistant template by its measure unit.
- `docs/ABLAEUFE.md` L-70 to L-76, §9 L-83 to L-87; ADR 0034's „The owner's choice: (c)“
  holds for what is not routine.
