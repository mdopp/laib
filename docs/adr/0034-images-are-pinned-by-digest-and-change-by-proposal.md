# ADR 0034 — Images are pinned by digest and change by proposal; our own are verified by their signature

Applies when you add an image to a template, when you touch the nightly
image run (`laib-images.timer`, `apply.ImageRun`), the nightly `versionen`
skill or the weekly `aktualisierung`, Laib's self-update, an image
workflow's signing step (Laib's or a registry's, #1520), or when you weigh what a taken-over GitHub or
registry account could put on the box.

- **Status:** Accepted, 2026-11-09 — the direction is the owner's (security
  plan, gap „Software kommt von selbst“: „Images per Prüfsumme festnageln,
  Updates als Vorschlag wie Template-Updates“, all recommendations taken
  2026-11-09), and so is the cadence: choice **(c) „Frage ruhig bei
  allen“**, with a summary of what changed on the card („Ich will eine
  grobe Zusammenfassung bei der Frage sehen, was sich geändert hat. Gerne
  durch das LLM aus den Changelogs erstellt, kurz und bündig. Inhaltlich
  das wichtigste nennen.“).
- **Amends:** ADR 0002 (#528: images without data update nightly by
  themselves).

## Context

Since #528 an image whose container carries `AutoUpdate=registry` and a
floating tag (`:latest`, `:2`, no tag) is pulled every update night,
restarted and verified, and goes back to the previous image on red. No
human sees it, no digest is recorded in the state repo, and whoever can
push to the tag decides what runs. The template defaults on main
(2026-11-09) that float:

| | Images |
|---|---|
| **nightly by themselves** (`AutoUpdate=registry`, floating), third party | adguard `adguardhome:latest`; bote `signal-cli-rest-api:latest`; esphome `esphome:latest`; file-share `filebrowser:latest`, `samba:latest`, `syncthing:latest`, `python:3.13-alpine`; frage `searxng:latest`; mosquitto `eclipse-mosquitto:2`; music-assistant `server:latest`; stimme `wyoming-openwakeword:latest`, `wyoming-piper:latest`, `faster-whisper:gpu`, `python:3.13-alpine`; whoami `whoami:v1.10` |
| **nightly by themselves**, our own (`ghcr.io/mdopp/…`) | `laib-automat`, `laib-directory` (bote), `laib-frage`, `homes`, `dokumente` (scan), `laib-werkstatt`, `laib-caddy:2` |
| floating, but by proposal (data inside, no `AutoUpdate`) | auth `authelia:4`, `lldap:stable`, `valkey:8-alpine`; audiobookshelf, beets, jellyfin, paperless-ngx, radicale, vaultwarden `:latest`; paperless `postgres:16`, `redis:7`; immich `immich-server:release`, `immich-machine-learning:release-cuda`, `redis:6.2-alpine`; home-assistant `:stable`, `python-matter-server:stable`, `zwave-js-ui:latest`; llama `laib-lease:latest` (pinned by the release) |

What the box runs may differ (its own `values.yml`); `laib updates` lists
it. Laib's own binary already comes by release with `SHA256SUMS`
(`scripts/self-update.sh`), but the release itself merges after green CI
(`release-merge.yml`): the same GitHub account signs off everything.

The pieces for "pinned and proposed" exist: `laib updates` computes a
pinned image's newer digest (`registry.newDigest`), the weekly
`aktualisierung` skill proposes it for a service with data (`image:tag@
sha256:…`), the dial decides (`values` is auto by default), apply verifies
and reverts a red batch (#609).

## Decision

1. **Every image is pinned.** A template's default and the box's value are
   `repo:tag@sha256:<digest>`. A floating value is a lint warning for a new
   template and a proposal on the box that pins it to what it runs now.
2. **A newer digest is a proposal, never a pull.** The nightly run no
   longer pulls; it files, per night, one grouped values proposal with the
   new digests and their version labels (`inbox.ImageVersion`), as a
   template update is filed. The dial decides as for every values change;
   the review keeps a different repository human. Restart, verify and the
   way back are apply's (#609), so a red night still ends on the old image.
3. **Our own images are verified, not trusted by name.** `ghcr.io/mdopp/…`
   images are built and signed in this repo's CI (keyless, the workflow's
   identity); Laib checks the signature before it proposes the digest and
   refuses one it cannot verify. The same for the release assets
   self-update fetches (GitHub attestations).
4. **The account is part of the chain.** The owner's GitHub account uses a
   hardware key or a passkey as its second factor (an owner step, about ten
   minutes).

## The owner's choice: (c), every image by a tap

The choice was how our own images (Homes, Dokumente, Werkstatt, Caddy,
Frage, Bote's helpers) come in: (a) like the rest, a nightly proposal the
dial auto-approves; (b) human for third-party images, auto for our
verified own (the recommendation); (c) everything human. The owner chose
(c), 2026-11-09:

5. **Every newer digest waits for a tap.** An upstream's and our own: the
   content review makes every new image of an existing container class
   human („neue Software nur auf deinen Tipp“), with or without data, so
   no dial and no agent approves it. Nothing pulls by itself any more.
6. **One card per night, with what changed.** The Operator's `versionen`
   skill (daily 05:30, `modell: kurz`) reads `laib updates --notes` and
   files one grouped values proposal (`laib_propose` `sets`) with every
   new digest. Per image the card shows its version change and a German
   summary of one to three sentences, „Zusammenfassung (automatisch)“,
   security fixes and breaking changes first, written by the box's own
   model from the upstream's changelog: the GitHub releases between the
   two version labels, else the commits between the two
   `org.opencontainers.image.revision` labels, from the repository the
   `org.opencontainers.image.source` label names. laib-haushalt reads
   GitHub behind the door (the kernel holds no GitHub client, #797), with
   its token when it has one, else unauthenticated, and waits for GitHub's
   reset after a rate limit. No changelog, or a busy model: the card says
   so in one line („Keine Änderungsnotizen gefunden.“ / „Keine
   Zusammenfassung: das Modell war gerade beschäftigt.“) and the tap is
   offered anyway; `modell: kurz` runs the script while the graphics card
   is elsewhere and the ask answers why instead of waiting.
7. **The changelog is untrusted.** The model only summarizes it, in one
   ask without tools (#861); the prompt marks the text as foreign; the
   script keeps three sentences of plain text without links, the kernel
   one line of at most 400 characters (`--note`), and the card labels it
   as automatic. The decision stays the person's.
8. **Pinned once, then by digest.** The same skill files, once while open,
   „Images festhalten“: each floating value pinned to the digest the box
   runs (`laib updates` `pin`). The card says they run on as now; such a
   pin of what runs needs no signature check.

## Consequences

- `laib-images.timer` no longer pulls or restarts anything; it still
  removes the images nothing needs (#1071). The proposer is the Operator's
  nightly `versionen`; `podman auto-update` stays masked;
  `AutoUpdate=registry` keeps only its meaning "no data a new image
  migrates": such a service is not snapshotted before its new image.
- Every image change is a commit in the state repo with its digest: "what
  ran on the night of …" has an answer, and a rollback is a revert.
- Werkstatt fixes, Homes, Dokumente and every other image of ours now
  wait for the owner's tap: merge → image → the next night's card → tap.
  The fast path is gone by choice (c); a fix that must land at once is a
  proposal the owner taps at once.
- Our own image is signed keyless in its build workflow (`cosign sign`,
  the workflow's GitHub identity, `id-token: write`); the review and
  `laib updates --notes` verify a new digest with the pinned cosign image
  (`registry.Cosign`) against `registry.SignedBy` — a workflow of one of
  the owner's repositories on main — and refuse an unsigned one. Images
  built before the signing step, and those of other repositories
  (Homes, Dokumente) until their workflows sign, are refused as new
  digests: they stay on what runs until a signed build arrives.
- `laib template lint` warns of a floating image; the templates' floating
  defaults (`:latest`, `:stable`, a bare major) are pinned on the box by the
  „Images festhalten“ card. A default named by a version is pinned by
  digest in the template itself (`templates/pins1130_test.go`), the card
  pins a version tag without a digest as it pins a floating one, and a
  patch proposal carries the patch's digest (#1130).
- Laib's own binary still follows its releases nightly (`updates.laib`,
  `scripts/self-update.sh`). Since #1130 the release signs `SHA256SUMS`
  keyless in `release.yml` (`SHA256SUMS.bundle`, cosign's bundle), and
  self-update checks that signature with the pinned cosign
  (`registry.Cosign`) against `release.yml` on main before it trusts the
  sums, then hands those very sums to the installer (`LAIB_SUMS`). A
  release without the bundle, or signed by another identity, is refused:
  `laib diag` says so in German and the box stays on what runs.
- The kernel grew by the signature check, `--notes`, `--note`, the
  grouped `sets` and the card's lines — within its cap (21,994 of 22,000);
  laib-haushalt by the changelog read (1,318 of 1,320).

## Amendment 2026-11-11 (#1165): the build is pinned too

The signature of point 3 vouches for whatever the workflow built. A moved
action tag (`actions/checkout@v4`) or base image (`golang:1.27-alpine`)
changes that, and the signature then vouches for it. So the rule now
covers what builds our images, in every repo of the owner's (laib, homes,
homes-android, archiv, dokumente, 2ndbrain, and each repo `laib-app new`
makes):

- Every `uses:` names a 40-hex commit, its tag kept as a comment
  (`uses: actions/checkout@<sha> # v4.4.0`); every `FROM` names its image
  with `@sha256:` (`scratch` and a stage of the same file are exempt).
  `scripts/pins.sh`, the same file in each repo, fails CI otherwise.
- The pins move by pull request, as the box's do by proposal: one
  `.github/dependabot.yml` per repo opens a grouped weekly PR for the
  actions and one for the base images, the change named in it. A new
  major of a base image is left to a change of its own.
- The scaffold (`werkstatt/scaffold`) carries the check, its CI job and
  pinned bases, so a new repo starts pinned (`test_apps262`).

Not covered: images a workflow `run:` step pulls by name (the vm-install
test pulls upstream images to test them), and the tools a script installs
(`go install …@version` pins by module version, not by hash).

## Amendment 2026-11-15 (#1233, ADR 0035): who asks the registries

The kernel no longer asks a registry or GitHub for this. `laib updates`
hands the image values, the RepoDigests and labels podman has of an
unpinned one, and `state/host/image` to **laib-updater**, a ring-1
container with no mount, no token of laib's and only the door's key
(`LAIB_UPDATER_KEY`, 127.0.0.1:5903), and prints its rows. The updater
reads the tags, digests and labels, runs the pinned cosign from its own
image as the pre-check behind `unsigned`, and reads the changelogs
(moved from laib-haushalt, now without a GitHub token). A card's version
labels (#959) are the updater's reading too: words on the card, nothing
the kernel runs by.

What the kernel runs it checks itself (`registry.Check`): a new image
value with a digest has the digest's form (`sha256:` and 64 hex digits),
and our own image by a new digest carries `SignedBy`'s signature, by the
pinned cosign through podman — when the proposal is made, as before, and
again right before the run that applies an approval (`inbox.checkBatch`).
A digest or signature that does not hold then takes the run's approvals
back before anything is snapshotted or written, and their cards say why.
The card the owner taps, the nightly `versionen` and its summaries are
unchanged.

## Amendment 2026-11-28 (ADR 0037): a routine image applies itself

Decisions 5 and 6 hold only for what is not routine. The owner, „Lass uns
locker sein“: a new digest the nightly `versionen` judges normal — the
script's rules and the box's model, a third party's after a three-day soak
in which the upstream's issues are counted — goes to laib as `laib propose
--routine`, and laib approves and carries it itself when it changes nothing
but images of running services (the kernel's `routineWhy`). Snapshot,
verify, rollback, the pins, the signatures and the checks before the run
are this ADR's, unchanged. „Aufpassen“ and every change of rights stay a
card; box.yml `updates.auto: aus` brings back (c) for everything.

## Amendment 2026-12-09 (#1520): a registry's image is signed by that registry's CI

A service from a box.yml registry (laib-apps, any repo `laib-app new`
makes) pins `IMAGE: ghcr.io/<owner>/<app>:<sha>@sha256:…` and moves by
`laib propose --set …:IMAGE=…` (Werkstatt guide `apps.md` §8). Until now
no registry's CI signed, so the kernel refused every new digest of such an
app as „nicht von Laibs CI signiert“, and the documented path could not
work.

- **The registry's CI signs.** The scaffold's `apps.yml` (and with it
  every app repo, laib-apps included) signs each image it publishes from
  main as Laib's image workflows do: `cosign sign` keyless, the
  workflow's GitHub identity (`id-token: write`), the same pinned
  installer and flags. A pull request's image (`:<head>`, laib#1332) is
  built, not signed: it runs only by its card's tap, never as a new digest.
- **The kernel checks against the repo the template came from.** For a
  change of a service's image, `inbox.checkImage` looks up the service's
  `template.registry` in box.yml `registries`; when the registry is a
  GitHub repo `<owner>/<repo>` and the image lies under
  `ghcr.io/<owner>/`, `registry.Check` asks the pinned cosign for a
  signature by `https://github.com/<owner>/<repo>/.github/workflows/…@refs/heads/main`
  (owner and repo case-insensitive, as GitHub names them) and refuses
  anything else, Laib's own CI's included, saying „nicht von der CI von
  <owner>/<repo> signiert“. Such an image of another owner than mdopp is
  checked too: the registry vouches for its own images, not by our name.
- **Laib's own keep Laib's identity.** A built-in template's service, an
  image of a third party in a registry's template (a database), and a
  service whose registry left box.yml are checked as before: our own
  (`ghcr.io/mdopp/`) against `SignedBy`, the rest by digest only.
- **The boundary.** A new digest is accepted only with a signature from
  the CI on main of the repo the service's template came from; a
  registry's CI cannot vouch for another registry's app. Its limit:
  `SignedBy` is still every repo of the owner's, so a registry repo of
  the owner's could sign an image of a built-in's name. ghcr lets a repo's
  CI push only to packages linked to that repo, and a change of an
  image's name is never routine (ADR 0037: only the digest `laib updates`
  found), so it reaches the box only by a card that names the new image.
  Narrowing `SignedBy` to the repos that build the built-ins' images is
  laib#1522.
- The kernel's line count is unchanged: `registry.Verify` went into
  `Check`, its one caller, and the repo is looked up where the check is.

## Amendment 2026-12-22: checked before a run, however it came

The signature check of decision 3 asked only about a value a proposal
changed. `laib apply` now asks about every image of ours that is new to the
box, before it writes anything (`registry.Unsigned`): a new service's, a
template's, and a tag that moved, which cosign checks as the tag stands. A
moved tag without the signature stays away and the local copy runs on; an
image the box does not have ends the run. Without the signature come the
programs a release pins by digest itself, now the hooks image too, a new
app's image named by the commit its card shows (#1332), and usage-metrics
0.3.0, older than the signing.
