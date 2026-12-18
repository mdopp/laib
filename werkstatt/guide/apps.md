# A page or a small program, from the wish to its address

The path every Werkstatt page and app takes. Each step is a command; the
reasons are here so you know when a step does not fit. Laib's decisions
behind it: ADR 0004 (templates), ADR 0007 (routes, certificates, Strato;
its 2026-12-04 amendment: the pages under one name), ADR 0012 (who may log
in where), `docs/DESIGN.md` "When there is no template".

**Where it lives, by default:** under the one name of the household's
pages, `https://apps.<domain>/<name>/` (box.yml `sites.host`, `apps` by
default; laib#1330). No Strato record per page, no certificate name per
page. `https://apps.<domain>/` itself lists every page and app on a path
(name, `title`/`beschreibung` or the newest `news` line, link; at home and
signed in, Ablauf L-164): give yours a `beschreibung:`. Three kinds, pick
the smallest that does the job:

| What | Command | Address | Runs |
|---|---|---|---|
| a page: HTML and script, nothing stored (a game, an invitation, recipes) | `laib-app new <name> --site` | `apps.<domain>/<name>/` | nothing: Caddy serves the files |
| a small app with a server (it stores something, talks to a service) | `laib-app new <name> --path` | `apps.<domain>/<name>/` | a container, `BASE_PATH=/<name>` |
| an app that needs a name of its own (a phone app's server, its own session cookies, a `bypass:` API) | `laib-app new <name>` | `<name>.<domain>` | a container; one Strato record more |

## 0. The wish

A wish arrives as a GitHub issue labelled `wunsch` (`laib wish`, from the
Bote or a person). Before you build:

- **Is there a template already?** `laib template list` (JSON: `available`
  and `installed`). An existing app
  that does the job beats a new one; say so and stop.
- **Is it a program at all?** A calendar, a file share, a photo library
  are upstream apps: write a template for them (`templates.md`), do not
  write the app.
- **Is it a page?** No server, nothing to store: a site (`--site`). It
  needs no image, no CI build, no ghcr package and no update run.
- Cut the issue into a ticket with acceptance criteria. One question to
  the owner if the wish leaves a real choice open (who may use it: the
  family, only the admins, or anyone with the link; home network only or
  from outside).

## 1. Where it lives: the app registry repo

All of the household's own programs live in **one repo**, by default
`github.com/mdopp/laib-apps` (checked out at `/workspace/laib-apps`):

```
sites/<name>/        a page: index.html (and .css, .js, pictures), laib.yml (kind: site), news
apps/<name>/         the program, its tests, its Containerfile
templates/<name>/    its Laib template: laib.yml, <name>.container, values.example.yml
.github/workflows/apps.yml   tests every app, publishes ghcr.io/<owner>/<name> from main, lints every template and site
```

The box knows the repo as the template registry `apps` (box.yml
`registries`); `laib template sync` pulls it. One repo means one CI file,
one registry entry and one place to look. A program big enough for its
own repo still uses this layout there (`apps/` with one app, `templates/`)
and gets its own registry entry.

If the repo does not exist on GitHub yet, that is the owner's step:
„Lege auf GitHub das Repo mdopp/laib-apps an (öffentlich, leer).“ Then
`git clone` it into `/workspace/laib-apps`.

## 2. Scaffold

```
laib-app new <name> --site          # a page; --group admins, --exposure public, --auth none (anyone with the link)
laib-app new <name> --path          # an app under apps.<domain>/<name>/; --group, --exposure, --port N
laib-app new <name>                 # an app on <name>.<domain>, today's way
```

`<name>` is one lowercase noun (ADR 0021): it is the service, the path
(or the name), the image and the data folder at once.

**A site** is `sites/<name>/`: `index.html` with its script inline, no CDN
and nothing loaded from elsewhere, phone layout first, only `var(--…)`
tokens of mdopp/gestaltung, never a colour of its own (the scaffold does
not bring `gestaltung.css` yet, laib#1340: copy it next to the page with
gestaltung's `scripts/sync.sh`), links relative (`./x`, never `/x`: the
page lives under `/<name>/`). Its `laib.yml` says `kind: site` and the
route `path: <name>`, no port; `news` carries the sentence for the
household. Look at it here in a browser before the PR. A page that must
store something (a highscore, a list) is an app (`--path`), not a site.

**An app on a path** (`--path`) is the app below with `path: <name>`
instead of `host: <name>`: Caddy strips `/<name>` before the request
arrives and the unit gets `BASE_PATH=/<name>`; the scaffold's `link()`
builds every link from it, and its test proves it.

The app scaffold is
a Go program (standard library only) with tests, a two-stage Containerfile
(distroless, non-root) and a template that is already right for a small
app:

- route `<name>.<domain>` (or `apps.<domain>/<name>/` with `--path`), `exposure: internal`, `auth: one_factor`,
  `group: family`, `proxySecret` — Authelia does the login, Caddy then
  sends `Remote-User` with a header only it knows, and the app trusts
  `Remote-User` only with that header (ADR 0012 §3);
- the port published on `127.0.0.1` only and declared `lan: false`;
- `health: http: …/healthz`;
- the secret declared in `laib.yml` and referenced as `!secret` — generated
  on the box on first apply, never in the repo.

A new repo also gets the gates (laib#1170), the same files as in every repo
of the household: `scripts/loc.sh` (one cap on the production lines, in
`scripts/loc.txt`), `scripts/ratchet.py` (dead code, lint, duplicates and
complexity only go down), `scripts/pins.sh` and `scripts/copies.sh`, which
fails CI when a copy differs from laib's scaffold. A fix to a gate goes
to laib first.

**Stack.** Go unless there is a reason: one static binary, a 10 MB image,
no runtime to update. Python (FastAPI/uvicorn, `python3 -m venv`) or Node
(Fastify) are fine when a library only exists there; keep the same
layout, a `Containerfile`, tests that `apps.yml` runs (`go test`, `npm
test`, `pytest`), and `/healthz`.

**Data.** An app that keeps state writes to one folder: declare
`data: [{path: ${DATA_DIR}/<name>}]` in `laib.yml` and mount exactly that
(`Volume=${DATA_DIR}/<name>:/data:z`). SQLite in WAL mode is enough. It is
backed up; with a database add `quiesce: true` and drop
`AutoUpdate=registry` from the unit (an image rollback does not roll back
migrated data). Mind the user: a distroless `nonroot` image runs as uid
65532, so add `UserNS=keep-id:uid=65532,gid=65532` or have the app tolerate
a folder it cannot write (lint and `laib logs` will tell).

**Login.** Your own small app has no login: keep forward-auth. If it must
serve a phone app or a client that cannot follow a browser redirect, use
Authelia's OIDC (`oidc:` in `laib.yml`, the client secret as `!secret
OIDC_<CLIENT>_SECRET`) — see `templates.md`. Never `auth: none` for an app
without its own login.

**Every touch answers at once** (`docs/DESIGN.md`, #588). Each button or
form answers at once, shows its progress, and ends visibly where it was
touched: done, an error with its reason and the next step (in German, never
the raw error), or waiting with a choice. No silent button, no spinner
without a limit; check it on a phone first. Homes „Scanner einrichten“
showed nothing while Laib had answered in 4 s: that is the failure to avoid.

## 3. Build and test, here

```
cd /workspace/laib-apps/apps/<name> && go vet ./... && go test ./...
cd /workspace/laib-apps && laib template lint templates/<name>      # a site: laib template lint sites/<name>
```

`laib template lint` runs in the Werkstatt with the release's kernel: the
same contract check the box runs before it proposes the service (ports
used by another template, a volume that is not a data path, a secret that
is not declared, a health check missing).

You cannot build or run the image here (no podman). That is on purpose:
the image the box runs is the one CI built from the merged commit. A site
has no image: open its `index.html` here, on a phone-sized window.

### The play test: „it loads“ is not „it plays“ (laib#1577)

A page that is played or used (a game, a quiz, a form that counts) carries
its own play test, `spieltest.json` beside its `index.html`: the steps a
person takes and what must then be true. `laib-app spieltest <folder>`
plays it on a phone in the Werkstatt's browser; `laib-app ship` plays it in
the preview, and a red one lays no pull request and no card.

```json
{"schritte": [
  {"tippe": "#start"},
  {"pruefe": "document.querySelector('#punkte').textContent === '0'", "satz": "Das Spiel beginnt bei 0 Punkten"},
  {"druecke": "ArrowLeft", "mal": 3},
  {"halte": "ArrowUp", "ms": 400},
  {"warte": 500},
  {"pruefe": "window.spiel.x < 100", "satz": "Die Figur ist nach links gegangen", "bis": 3000},
  {"ereignis": "treffer", "satz": "Ein Treffer zählt"}
]}
```

- Actions: `tippe` (a CSS selector, or `[x, y]` on the screen), `druecke`
  (a key, `mal` times, at most 200), `halte` (a key held `ms`), `warte` (ms,
  at most 20 s). A target that is not there is the test's red, not a crash.
- Checks (at least one): `pruefe`, a JavaScript expression that must become
  truthy in the page within `bis` ms (default 3000, at most 30000);
  `ereignis`, an event the game logged since the actions before it, in the
  model test's convention: `console.debug('[spiel]', JSON.stringify({t:
  Date.now(), ereignis: 'treffer'}))`. A game that logs its events is
  easier to test and to debug (skill `these-log-auswertung`).
- Each check is one line (`ok   Spieltest: <satz>` or `FAIL …` with the
  reason); exit 0 every check held and no script error, 8 one did not, 9
  could not play. Write `satz` so the owner understands it.
- Test what makes it a game: a start, a move, a point, an end. A test that
  only checks the title is no play test.

## 4. Ship: one command, one card, one tap (laib#1332, #1336)

```
git switch -c feat/<name> && git add -A && git commit -m "feat(<name>): <what it does>"
laib-app ship <name> "<why, one German sentence for the owner>"          # --public: meant for the internet
```

`laib-app ship` does the mechanics in order and stops at the first red:

1. **The preview** (a site): its folder served here on loopback, looked at
   on a phone viewport, its `spieltest.json` played when it has one; a
   script error, a non-200, no title or a red play test stops it — no pull
   request, no card. An app has its preview after the install.
2. **The pull request**: the branch pushed, the PR opened (or the open one
   reused). An app waits for the PR's checks: `apps.yml` builds its image
   at the PR's head, `ghcr.io/<owner>/<name>:<head>`, which the card names.
3. **ONE Inbox card**: `laib propose --add <name> --pr <registry>#<n>` with
   what the preview showed. Only a human approves it. Laib takes the
   template from the PR's head; the owner's tap merges exactly that head
   (laib-haushalt, the owner's key `PR_BOT_TOKEN`), then installs it; a PR
   changed since the card is not merged. A no closes the PR with the reason.
   Without the key the card says so and keeps an early approve until the key
   is there.
4. **At home first** (#1336): a new page is `exposure: internal` (family);
   ship refuses a first card that would be public. Run `laib-app ship
   <name>` again (or `--wait 120`): after the tap it checks the page
   (`laib-app check`), and with `--public` files the second card, „aus dem
   Internet erreichbar machen“, which changes only the exposure.

On a card of the Auftragsbrett you do not wait yourself (laib#1577): the
card's `laib propose` (ship's too) is noted in its folder, „fertig“ while it
waits keeps the card open as „Wartet auf deine Freigabe“, and
`werkstatt-wecken` gives the card back to you once the owner decided, with
one sentence on the card saying what he decided. Then run `laib-app ship
<name>` again: the check, the look, your `pruefe.py`; the card closes with
that check run once more and quoted in its note.

Ship is idempotent: run again, it finds its PR and its card. A red check
after the install leaves the page at home; say the reason on the wish's
card, nothing is made public.

**Private images** (apps only): a new ghcr package is private, and stays
so. The box pulls it with the owner's read-only key `GHCR_READ_TOKEN`
(laib#1331), entered once on the box page („Schlüssel hinterlegen“, *GitHub:
Programme der Werkstatt laden*). Without it, `laib diag` names the missing
key while an app of the registry runs, and an apply whose pull GitHub refuses
is red with that sentence. Never make a package public to get round it.

## 5. The registry, once per repo

```
laib-app register https://github.com/mdopp/laib-apps
```

This proposes the `registries` entry in box.yml as an ordinary patch,
named after the repo (`laib-apps` here), under the one `registries:` key
box.yml has or a new one. It checks the result first: a name already
taken refuses, a repo already registered does nothing. It is the owner's
decision (a box.yml change); the Inbox card shows it.

## 6. The install

`laib-app ship` filed the card (step 4); you do not run `laib propose
--add` for a new page by hand. After the approve Laib merges, applies:
pulls the image (with `GHCR_READ_TOKEN`, #1331), starts the unit, verifies
the health check, renders the Caddy route and Authelia's rule. For a site
it only writes the files where Caddy serves them and renders the path.
The card says what changes („<name> wird installiert — unter
apps.<domain>/<name>/ nur im Heimnetz erreichbar“), who proposed it and why.

A change to an app that already runs (or to Homes, or the Werkstatt)
reaches the box with the nightly update; `laib updates --now` starts that
run at once, under its own guards, and an image that waits for a card in
the Inbox still waits for it. `laib-app live <owner/repo>#<pr> --dienst
<service> --warten 30` then says when it runs (the minutes from the merge,
on your card) or what it still waits for (laib#1565).

## 7. The name: the owner's Strato record, then the check

Laib's certificates come from Let's Encrypt by HTTP-01 (ADR 0007), so
every routed name must exist in public DNS — also an internal one (it
is only reachable from the home network; AdGuard answers it at home). The
domain is at Strato, which has no API and no wildcard records.

**On a path (a site, `--path`): once for all pages.** The pages share the
name `apps` (box.yml `sites.host`). The first page on a box needs its
record; every later page needs none. Once, in one sentence:

> „Lege bei Strato unter dopp.cloud die Subdomain „apps“ an und trage in
> ihren DNS-Einstellungen als CNAME-Ziel „dopp.cloud“ ein.“

**An app on a name of its own:** one record per app, the same sentence
with „<name>“ instead of „apps“.

(On a trial box under `nuc.dopp.cloud` the subdomain is `<name>.nuc`, and
the Kraftwerk's NPM needs an HTTP-only proxy host for it pointing at the
trial box's port 80; `laib-app check` prints that line too.)

Then check, and repeat until it exits 0:

```
laib-app check apps.<domain>/<name>       # a page or an app on a path
laib-app check <name>.<domain>            # an app on a name of its own
```

- **dns:** public DNS (DNS over HTTPS) resolves the name to the house's
  address. Exit 8 with the Strato sentence until the record exists; Strato
  can take up to an hour.
- **cert:** Caddy on the box serves a valid certificate for the name.
  Caddy asks Let's Encrypt on its own once DNS answers and port 80 reaches
  the box; give it a few minutes, `laib logs caddy --since 15m` otherwise.
- **login:** without a login (and with a forged `Remote-User`) the route
  (or the path) sends to `auth.<domain>`. For a route the box renders
  `auth: none` (`laib net`) the check measures the app's own login instead:
  the route's `loginProbe`, a path the app refuses without a session, must
  answer 401 or 403. Without a `loginProbe` that is exit 9, not measured. A
  public site (`auth: none`, `site` in `laib net`) has no login by design:
  it must answer 200 without one.

Then look at it as a person will: `laib-app look https://apps.<domain>/<name>/
--phone --login` (and `--fold`). `--login` signs in as the Werkstatt's test
account `pruefer` (laib#1577): a member of the family without data of its
own, only for this. It works only on the family's pages behind the plain
login (Homes, `apps.<domain>/<name>/`), never on an admin's page or one
with a second factor; there, and without the account, look shows Authelia's
page and says so: the app itself you looked at locally before the PR (skill
`a-page-is-not-done-until-you-looked`). A worker has no password: the same
command asks dev's proxy, which looks and hands back the lines and the
picture (no `--spieltest` there: what a worker wrote never runs as dev).
Without the account, look says so; the owner creates it with one card
(`laib propose --set services/auth/values.yml:PRUEFER=an`), never you.

Only now tell the owner it is done: „<Name> läuft unter
https://apps.<domain>/<name>/, anmelden mit dem Familien-Login.“ (or
„… ohne Anmeldung, für alle mit dem Link“ for a public page).

## 8. Changes later

- **Code:** a PR as in step 4. With `:latest` and `AutoUpdate=registry`
  the box picks the new image up the next night (laib-images.timer, #528),
  verified, the previous image back on red; an app with a
  database pins `IMAGE: ghcr.io/<owner>/<name>:<sha>@sha256:…` and moves by
  `laib propose --set services/<name>/values.yml:IMAGE=… "<grund>"`. Laib
  takes the new digest only with the signature of this repo's `apps.yml`
  on main (laib ADR 0034, #1520): the scaffold's workflow signs each image
  it publishes from main (`cosign sign`, `id-token: write`). A repo made
  before that copies the steps from the scaffold's `apps.yml`; until a
  signed build of the commit exists, Laib refuses the proposal with „nicht
  von der CI von <owner>/<repo> signiert“ (re-run that commit's `apps`
  workflow on main). The digest is in the log of that run's sign step.
- **Template** (route, secret, data): a PR, then `laib template sync`
  and `laib template update <name>` — a proposal like any other.
- **A site's page:** a PR with a new line on top of its `news`; after the
  merge `laib template sync` and `laib template update <name>`: the card
  shows that line, the diff the page. Nothing to build.
- **Public from outside:** `exposure: public` is a template change the
  owner decides; it also needs the house's port 443 to reach the box.

## The journey „Spiel bauen“ (laib#1577)

The owner says „Bau mir ein Spiel …“: the game goes into the Spielhalle
(laib-apps' `spielhalle`, `apps.<domain>/spielhalle/`, the family at home),
in its own section „Gewünscht“ beside the model test's games. No PR, no
card: the Spielhalle plays every game in a sandbox without network.

1. **The wish.** His sentence, as he said it, is the game's `--wunsch`. One
   question only on a real choice (who plays: a child, everyone; touch or
   keys).
2. **Build** one HTML file in the card's folder (`<folder>/index.html`,
   at most 2 MiB), on a phone first: touch, the screen's width. It logs its
   events (`console.debug('[spiel]', …)`).
   **One file, everything inside.** The Spielhalle stores only this one
   HTML; there is no second file beside it and no network. A library
   (three.js, a physics engine) goes into an inline `<script>` or `<script
   type=module>`, its code pasted in, never `src=` or `import … from` a
   file or a CDN; data (a level, voxels, words) goes into the page as a JS
   object or a `<script type=application/json>`; a picture or a sound as a
   `data:` URL or drawn by the script. No `fetch`, no `XMLHttpRequest`, no
   `<img src=bild.png>`, no `<link>` to a stylesheet, no second page. The
   Spielhalle serves the game under this CSP:
   `sandbox allow-scripts allow-pointer-lock; default-src 'none';
   script-src 'unsafe-inline' 'unsafe-eval' blob:; style-src
   'unsafe-inline'; img-src data: blob:; font-src data:; media-src data:
   blob:; worker-src blob:; connect-src 'none'; frame-ancestors 'self';
   base-uri 'none'; form-action 'none'` — a sandbox without its own origin,
   so `localStorage` is the Spielhalle's copy (it works) and IndexedDB,
   `sessionStorage` and cookies do not.
3. **Its own play test**, `spieltest.json` beside it (above): the start, a
   move, a point, the end. `laib-app spieltest <folder>` until it is green.
   It serves exactly what the Spielhalle serves: only this one file, under
   that CSP, with the Spielhalle's script in front (laibapp.py's
   `SPIELHALLE_CSP` and `SPIELHALLE_SHIM`, copied from laib-apps'
   `apps/spielhalle/seiten.go`); every other path is 404. A page that loads
   anything is red with „Die Seite lädt <pfad> nach; in der Spielhalle gibt
   es nur diese eine Datei und kein Nachladen. Bette es in die Seite ein.“
4. **Look** at the picture `laib-app spieltest` wrote, the first screen as
   a child sees it.
5. **Into the Spielhalle:** `werkstatt spiel ablegen <folder> --titel
   "<Name>" --wunsch "<his sentence>" --modell "<who built it>"`. It plays
   the same `laib-app spieltest` once more and sends nothing on red; it prints the game's
   address. The same title again replaces the game.
6. **Measured where it lives:** `laib-app look
   https://apps.<domain>/spielhalle/spiel/<key>/ --phone --login --rahmen
   '#spiel'` (with `--spieltest <folder>/spieltest.json` in the owner's
   session: the test played in the Spielhalle's frame). Then tell him in
   one German sentence where it is: „Dein Spiel <Name> steht in der
   Spielhalle unter „Gewünscht“: https://apps.<domain>/spielhalle/“.

## When it goes wrong

`laib status`, `laib diag <name>`, `laib logs <name> --since 30m`,
`laib inspect <name>`. A red apply rolls back by itself; the journal
(`laib journal --since 2h`) says what happened.
