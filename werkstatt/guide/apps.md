# A page or a small program, from the wish to its address

The path every Werkstatt page and app takes. Each step is a command; the
reasons are here so you know when a step does not fit. Laib's decisions
behind it: ADR 0004 (templates), ADR 0007 (routes, certificates, Strato;
its 2026-12-04 amendment: the pages under one name), ADR 0012 (who may log
in where), `docs/DESIGN.md` "When there is no template".

**Where it lives, by default:** under the one name of the household's
pages, `https://apps.<domain>/<name>/` (box.yml `sites.host`, `apps` by
default; laib#1330). No Strato record per page, no certificate name per
page. Three kinds, pick the smallest that does the job:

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

## 4. Ship: a PR, the owner merges, CI publishes

```
git switch -c feat/<name> && git add -A && git commit -m "feat(<name>): <what it does>"
git push -u origin feat/<name> && gh pr create --fill
```

The owner merges (from the phone is fine). On main, `apps.yml` runs the
tests, then publishes `ghcr.io/<owner>/<name>:latest` and `:<sha>`. A site
publishes nothing: the box reads it from the repo (step 6). A repo from
before sites lints only `templates/*/` in `apps.yml`: add `sites/*/` to
that loop (the scaffold's `apps.yml` has it).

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

## 6. Propose the service

```
laib template sync                     # the box pulls the registry
laib template list | jq -e '.available["<name>"]'   # ["apps"]: the box sees it (over MCP the answer is JSON)
laib propose --add <name> "<why, in one German sentence for the owner>"
```

A new service is always the owner's decision: the Inbox card says what
changes („<name> wird installiert — unter apps.<domain>/<name>/ nur im
Heimnetz erreichbar“), who proposed it and why. Wait for it. After the
approve, Laib applies: pulls the image, starts the unit, verifies the
health check, renders the Caddy route and Authelia's rule. For a site it
only writes the files where Caddy serves them and renders the path.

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
--phone` (and `--fold`); behind the login that is Authelia's page, the app
itself you looked at locally before the PR (skill
`a-page-is-not-done-until-you-looked`).

Only now tell the owner it is done: „<Name> läuft unter
https://apps.<domain>/<name>/, anmelden mit dem Familien-Login.“ (or
„… ohne Anmeldung, für alle mit dem Link“ for a public page).

## 8. Changes later

- **Code:** a PR as in step 4. With `:latest` and `AutoUpdate=registry`
  the box picks the new image up the next night (laib-images.timer, #528),
  verified, the previous image back on red; an app with a
  database pins `IMAGE: ghcr.io/<owner>/<name>:<sha>` and moves by
  `laib propose --set services/<name>/values.yml:IMAGE=… "<grund>"`.
- **Template** (route, secret, data): a PR, then `laib template sync`
  and `laib template update <name>` — a proposal like any other.
- **A site's page:** a PR with a new line on top of its `news`; after the
  merge `laib template sync` and `laib template update <name>`: the card
  shows that line, the diff the page. Nothing to build.
- **Public from outside:** `exposure: public` is a template change the
  owner decides; it also needs the house's port 443 to reach the box.

## When it goes wrong

`laib status`, `laib diag <name>`, `laib logs <name> --since 30m`,
`laib inspect <name>`. A red apply rolls back by itself; the journal
(`laib journal --since 2h`) says what happened.
