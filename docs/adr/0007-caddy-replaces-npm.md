# ADR 0007 — Caddy replaces Nginx Proxy Manager; the Caddyfile is rendered from state

Applies when you touch routes, certificates, forward-auth, LAN-only access or
WebSocket timeouts.

- **Status:** Accepted, 2026-10-08

## Context

NPM kept its own SQLite state behind an admin API; ServiceBay grew ten copies
of the client for it, a rekey path, and several diagnose probes for drift
between its config and NPM's. The operator's rule is "public certificates, no
public reachability", which needs DNS-01.

## Decision

1. Caddy, as a Quadlet service with role `proxy` in `box.yml`. One Caddyfile
   rendered from every `services/*/laib.yml` route.
2. TLS via Let's Encrypt with DNS-01 through a pinned Caddy image that
   carries the DNS provider plugin.
3. Authelia via Caddy's `forward_auth`. LAN-only is a `remote_ip` matcher.
   NPM's "block exploits" is dropped. Per-route extras go into the `caddy:`
   block of the route.
4. Authelia's own rules (apex deny, wildcard one_factor; ServiceBay ADR 0005
   and 0006) are unchanged; only the wiring moves.

## Consequences

- No admin API, no SQLite, no proxy drift probes.
- The DNS provider becomes a declared dependency of the box (`box.yml`).

## Amendment 2026-10-11 (#45): the trial gets real certificates, `tls: internal` is for laptops only

Android apps trust only system CAs unless they opt in; `mdopp/solaris-android`
has no network security config and no custom trust manager. A trial on
`tls: internal` therefore cannot pass the Phase 3 gate ("the widgets work")
without asking the family to install a root CA, which is the opposite of
fear-free. Decision: **(a) from the issue** — the trial box gets a domain
whose zone lives at a provider with a DNS API. `dopp.cloud` stays at Strato;
Strato can delegate a sub-zone by NS record, so the trial domain is
`nuc.dopp.cloud` delegated to deSEC (free, API, in the Caddy image). Caddy
then does DNS-01 natively (`acme_dns desec`), one certificate per host, no
override domain, no CNAME per host. The stick asks for the provider and its
token (`--dns-provider`, `--dns-token`), first boot sets the secret
`DNS_API_TOKEN` and `box.yml dns.provider`; `laib init --tls internal` is
the explicit opt-in for a laptop-only trial and prints why. (b) — trusting
user CAs in the app — is not done: it would ship a weaker trust model to
every phone for the sake of a trial. (c) is (a) with a foreign domain.

Owner actions before the NUC: delegate `nuc.dopp.cloud` at Strato (NS
records to deSEC's name servers), create the zone and an API token at
deSEC, pass both to `laib-stick`. The one-box end state on the Kraftwerk
keeps HTTP-01 over port 80 as today, or the same delegation.

## Amendment 2026-10-13 (#45): HTTP-01 through the Kraftwerk instead of the deSEC delegation

The owner chose no new DNS account for the trial. Strato accepts no wildcard
records, but it does accept two-level subdomains (`laib.nuc.dopp.cloud`
resolves publicly as a CNAME to `dopp.cloud`, checked 2026-10-13). So the
NUC gets its certificates by **HTTP-01**: `box.yml` has no `dns.provider` and
no `tls: internal`, and Caddy uses Let's Encrypt's default challenge.

- **Public names:** one Strato subdomain per routed host, each a CNAME to
  `dopp.cloud`. Phase 1: `laib.nuc`, `auth.nuc`, `ldap.nuc`, `haus.nuc`,
  `dns.nuc`, `whoami.nuc`. A new service on the NUC needs one more.
- **Port 80:** the house's port 80 reaches the Kraftwerk's NPM. For each
  name there, NPM gets one proxy host that is **HTTP only (no SSL)** and
  forwards to the NUC's port 80. A proxy host without SSL does not include
  NPM's own `letsencrypt-acme-challenge.conf`, so the challenge reaches the
  NUC's Caddy (the same shape `flut.dopp.cloud` has today). From outside the
  NUC only shows its port 80 (the challenge or a redirect); HTTPS from
  outside still ends at the Kraftwerk, which has no route for these names.
- **Cost:** renewals (every ~60 days) need the Kraftwerk up and those proxy
  hosts in place, so the trial depends on the Kraftwerk at this one point.
  The proxy hosts and CNAMEs go when the trial ends.

The deSEC delegation (2026-10-11) stays the fallback, as does a DNS provider
with an API (INWX), which would also allow a wildcard certificate. When the
Kraftwerk itself runs Laib, it does HTTP-01 on its own port 80 and this
forwarding disappears.

## Amendment 2026-10-16 (#249): Authelia's rules are one rendered list

Point 4 kept ServiceBay's two own rules (apex deny, wildcard `one_factor` for
`family` and `admins`) in the auth hook's `configuration.yml`, next to laib's
rendered `laib-access.yml`. Authelia's own `check-policy` shows the two lists
are not joined: the later file's `rules` replace the earlier one's. The
wildcard was already gone on the box, and with the files in the other order
it alone would have decided, opening every admin host to the family at one
factor (ServiceBay's #878 shape).

So `laib-access.yml` is the whole of `access_control`: `default_policy: deny`
(the apex deny), and one rule per route whose subject is the route's group
plus `admins`, or `family` and `admins` where the route names none (the
wildcard's audience, now per host). The hook's config has no access rules.
A CI job judges the rendered rules with Authelia's binary from the pinned
image, in both file orders.

## Amendment 2026-10-19 (#378): one wildcard certificate, the challenge delegated to deSEC

Migration day turned phase 4 red for two new names (#377): Strato has no
API and no wildcard records, so every route name needed a hand-made CNAME
for HTTP-01, and every name landed in the CT logs. ServiceBay had the same
shape (NPM, one HTTP-01 certificate and one Strato record per host, and the
acme-challenge collision footgun on forward-auth hosts).

Decision (owner, variant 1): **ACME challenge delegation.** `dopp.cloud`
and its records stay at Strato; `_acme-challenge.dopp.cloud` is a CNAME to a
name in a deSEC zone, and Caddy writes the TXT there with a token limited to
that zone (`box.yml dns.challengeAlias`, `dns_challenge_override_domain`).
With any `dns.provider` the Caddyfile has one `cert_issuer acme` and a
`*.<domain>` site, so Caddy (2.10+) manages one wildcard certificate and
none per name. `acme_dns` is not used: it replaces the issuer's challenge
config, the alias with it, and the desec module takes no positional token.
The image pins Caddy (2.10.2) and the desec module. Alternatives not taken:
moving the zone to an API provider (INWX, deSEC) — more to move for the
same result; an NS delegation of a subzone (the 2026-10-11 amendment) —
it changes the names.

## Amendment 2026-11-04 (#1043): the bare LAN address shows a status page, on port 80 only

The owner looks at `http://<lanIp>/` first when the box has trouble; it
answered nothing, since every site was a name. Now the Caddyfile has one
`http://<box.yml lanIp>` site: `remote_ip private_ranges` (as every LAN-only
name), otherwise the lanonly denial. It serves a file, never laib: laib
serve writes `render/status/index.html` every minute from the status the
other surfaces share, Render leaves `fallback.html` for before the first,
and the caddy template mounts the folder read-only at `/srv/status`. So the
page answers while AdGuard, Authelia or laib itself are down; no login, no
request beyond the page, no button, no secret, no log, no person. The
reader's browser compares the page's Stand with its own clock: live while
under 150 seconds old, else a banner names the old Stand and the services
are marked last known. ADR 0012 is untouched: no laib page or listener is
open; the page is a file.

Port 443 on the address has nothing, on purpose: no certificate a browser
trusts can name a private address, and a `tls internal` page that only says
„use http://“ would teach the family to click through a certificate
warning. Browsers open a typed address over http, or fall back to it.

Each service names its address without a name too (owner, 2026-11-04:
„immer die lokale Adresse (also IP:Port)“), from `laib net`'s ports with
reach LAN: a route's port as a link to `http://<lanIp>:<port>/` (Caddy
speaks plain http to it), another port as text (`smb://<lanIp>`,
`mqtt://<lanIp>:1883`, `<lanIp>:<port>`), and a service only Caddy reaches
by its name says „nur über den Namen erreichbar“. The page opens no port
and passes no login: a LAN way to such a service is the owner's decision.
A host-network service's route port that `ports:` does not declare is on
the map as LAN, as nftables lets it through (Home Assistant's 8123).

Before (ServiceBay): its own dashboard on the LAN at `<lanIp>:5888`,
behind its login, down with the app. Now: no port to remember, no login,
and up while laib is down.

## Amendment 2026-11-07: five names face the internet; the Fritz!Box's WireGuard is the way home

Owner, 2026-11-07: the box shows the internet only what a person without
a home connection must reach. Public: `www` (Homes, its `/napi/` bypass
for the app), `auth`, `files` (with its share-link bypass), `kontakt` and
`fotos`. LAN-only (`exposure: internal`): `pi`, `llama`, `home`, `caldav`,
`media`, `hoerbuecher`, `photos`, `vault`, next to the names that were
LAN-only before.

- **Why it holds.** No box component reaches these names from outside:
  the Homes app talks to `/napi/` on `www` only (its calendars and
  contacts through the Homes-Konto, not CalDAV); OIDC redirects and
  back-channels stay on the box or in the person's browser; nothing
  calls in (no webhook, no push from a cloud).
- **The road is a VPN, not a route.** The family reaches the LAN-only
  names through the Fritz!Box's WireGuard, set to stay on. LAN is still
  Caddy's `remote_ip private_ranges` (Authelia has no network rules): a
  WireGuard client of the Fritz!Box has an address in the home network
  (`192.168.178.x`) and asks the Fritz!Box for names, which answers the
  box's LAN address (checked 2026-11-07, as AdGuard does), so Caddy sees
  a private address. A phone that resolves the public address instead
  (Android's Private DNS set to a provider, a browser's secure DNS) comes
  back through the router's hairpin with the public address and gets the
  lanonly page, which names that cause (`docs/OUTSIDE.md`).
- **`fotos` is Immich Public Proxy** (`templates/immich-public-proxy`):
  shares only, `auth: none` because the share key is the capability, and
  Caddy lets only its paths through and limits a share's page and the
  password form per address (caddy-ratelimit, #1101). Immich's share links
  move there by immich's `SHARE_URL`, set by its post-deploy once the
  proxy answers.
- **Certificates and names.** HTTP-01 still reaches every name on port 80
  from Let's Encrypt, LAN-only or not: the Strato records of the LAN-only
  names stay.

Before: every family app public behind its own login (ServiceBay's shape,
each app's login the only wall). Now: fewer doors, each app's login a
second wall behind the LAN. The cost: the WireGuard app on each phone,
kept on; without it the family's apps answer only at home, while Homes,
its app, the file share's links and shared albums work anywhere.

## Amendment 2026-12-04 (#1330, #1333): the small pages share one name, each under its path

One prompt, one page (owner 2026-12-04): a game, an invitation, a recipe
page should not cost a Strato record, a certificate name and a Go program
each. Owner decision: **one name, paths under it**, not a DNS move. The
name is box.yml `sites.host` (default `apps`: `apps.<domain>/<name>/`);
the owner creates its Strato record once, like any routed name (HTTP-01,
or the wildcard of the 2026-10-19 amendment).

- A route says `path: <name>` instead of `host:`. Caddy renders the name
  only while a route has a path; each path is a `handle` with its own LAN
  check and `forward_auth`, inside a `route` block so Authelia judges the
  whole path before the prefix is stripped. Authelia's list gets one rule
  per path (`resources`), none for the name, so the 2026-10-16 amendment's
  `default_policy: deny` covers the rest: family, admins and everyone on
  one name. What needs a name of its own (bypass, publicPaths, a person's
  instances, a route's `caddy:`, `outside:`) is refused on a path.
- An app on a path gets `${BASE_PATH}` and builds its links from it; an app
  that wants its own name keeps today's way.
- **A site** (`kind: site`) is plain files from the registry repo's
  `sites/<name>/`, rendered to `render/sites/` and served read-only by
  Caddy's `file_server`: no unit, no image, no update run. A changed page
  is an ordinary template update card.
- A public path does not make the shared name a guest name (2026-11-28):
  at home it stays the box's address, so the family's paths stay in the
  LAN; a guest's phone at home reaches the public page on the LAN address.

Before: every page its own name (`<name>.<domain>`), its own Strato record
and CT log entry, and for a page without a server still a container and an
image. Now: one record once; a page is a folder. The cost: the pages share
an origin, so one page's script could read another's storage in the
browser (`localStorage`, cookies without a path); a page that stores
something is an app, and an app that holds a session of its own keeps a
name of its own.

## Amendment 2026-12-28: a home-only name from anywhere, with a certificate

The owner wants Immich reachable for a relative's phone and PC without a VPN,
and without its login facing the internet („Ja. Lass uns das als Option rein
bringen“). A route field `certified` (docs/STATE.md) lets a device with a
client certificate through from outside; Homes makes the certificates and
answers for them (homes ADR 0013). It was first built as a name of its own
(`immich.<domain>`, #1749, never on a box); the owner asked why a third
address, and one address is the simpler answer for the family: the same in
the app at home and away, and no new DNS record („Mach es so“, with some 20
kernel lines). Off by default; TLS asks every client of the name for a
certificate then, at home too, and takes none for an answer there.

## Amendment 2026-12-29: no address for what Homes shows

Owner: „Nein und nein“ (nobody uses Audiobookshelf's app or page, nobody
chats with the model in a browser). `hoerbuecher`, `llama` and `beets` have
no route any more: a page nobody opens is a name in public, a certificate
and a login to keep. The services run on; programs reach them by port.

Later the same day he asked for fewer names still („Wenn es etwas Arbeit ist
aber dafür weniger Subdomains“, „1 ja, 2 ja / Baue es um“): `kontakt` and
`fotos` moved onto the domain itself, by path, behind the homes route `@`
(old album links stop working, he agreed); `ldap` lost its page (LLDAP's UI
over SSH, docs/OUTSIDE.md); `sync` went with Syncthing itself, which one
device had ever been paired with. `zwave` and `dns` stay, he sets things up
there. Public are now the domain, `www` and `auth` (and `photos` while its
certificate door is on). The admin pages were not put under one name: they
would share an origin with the household's own small apps.
