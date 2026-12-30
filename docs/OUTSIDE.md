# What Laib deliberately does not do

Three things ServiceBay did that Laib leaves outside, written down so nobody
reads the gap as an oversight (issue #19).

## Router port-forwarding

`exposure: public` makes Caddy serve a host without the LAN matcher. It does
not open the router. ServiceBay talked to the Fritz!Box (gateway poller,
port-forward edges in the network map); Laib does not know the router exists.

Without the forward nothing changes for a LAN-only (`exposure: internal`)
name: Caddy answers any source outside the private ranges with 403 before
Authelia. What the person sees is a German page saying the name works only
in the home WLAN, and a link to Homes, which works on the road (#480). A
device at home that resolves the public address (Android's Private DNS, a
browser's secure DNS, iCloud Private Relay) comes back through the router,
which hands Caddy its public address: the page names the address Caddy saw
and that cause. Laib has no VPN of its own: the household's way home is
the Fritz!Box's WireGuard (owner, 2026-11-07, ADR 0007 amendment), whose
clients have home-network addresses and the Fritz!Box's DNS, so a LAN-only
name works on the road with the VPN on.

A service that does not answer (restarting, paused, Authelia down) gets a
German "antwortet gerade nicht" page with the status Caddy had (502, 503,
504) instead of an empty 502.

- Once per box: forward TCP 80 and 443 on the router to the box's LAN IP
  (`box.yml lanIp`). Certificates use HTTP-01 (ADR 0007, amendment
  2026-10-13), so port 80 must reach the box; a DNS provider with an API
  (DNS-01) is the fallback.
- Anything else (a game server port, a VPN) is a manual rule or a script
  beside Laib that reads `laib status --json` and talks TR-064. It is not a
  kernel concern and never a probe.

## Residents, groups, passwords

Users live in LLDAP at runtime, not in the state repo. Laib renders
Authelia's access rules (which *group* may reach which route) and nothing
about *who* is in a group.

A resident is invited, never signs up (owner, 2026-10-18; no public form, as
ServiceBay's `dopp.cloud` request page was). `laib person invite <user>
--first F --last L --email E [--group family|admins]`, or Homes's Box card
through the homes hand's `person_invite` (haus#56), creates the LLDAP user
without a password, in the group, and starts Authelia's "Passwort vergessen"
for it (#360). Authelia mails the link, in German, with the way to
`www.<domain>/willkommen` (Homes' first route, `render.HomesURL`); the person sets the first password there, so no
password passes through Laib or Homes. Without a mail server (#359) the verb
returns the link to pass on (Signal); it lives 24 hours, and `--resend`
sends a new one and keeps the group. `laib person pending` lists who has not
used the link yet. `--signal +49…` also proposes the person's Signal number
for box.yml `people` (#596), approved by a human like any box.yml change;
`laib person signal <user> +49…` sets or changes it later. The homes hand may invite into `family` only: an admin is
a human's call at the console. A resident's access ends from Homes too
(owner 2026-12-29): `laib person remove <user>`, or Homes' contacts through
the homes hand's `person_remove`, files one card (`laib propose --weg
person:<user>`); approved by a human, it deletes the LLDAP account, then takes the
Signal number out of box.yml `people` (a refused deletion keeps both), and runs the `zugang.py` of every
service that keeps sign-ins of its own (Immich, Paperless, Jellyfin, Home
Assistant), which ends that person's and nothing else. Authelia drops the
browser sessions within five minutes, Homes the phones and Samba the drive
with file-share's next look at LLDAP (five minutes). Files, photos and
calendars stay; an invitation under the same name finds them again. What
stays open until it runs out is Reitti's and Music Assistant's own session,
both reachable at home or through the VPN only; Vaultwarden's vault has its
own password. The last admin, the box's accounts and oneself (Homes) are
refused. LLDAP's own page has no address: `ssh -L 17170:127.0.0.1:17170
<box>`, then `http://127.0.0.1:17170`. The tool doing the LLDAP and Authelia work is the auth template's
`person.py`, run in the hooks image like a hook. Homes lives on `www.`
(ADR 0031 amendment 2026-11-07); `dopp.cloud` itself is Homes' public
teaser (the homes route `host: "@"`, owner 2026-11-08): what the box is,
„Anmelden“ to `www.`, and „Zugang anfragen“.

## No canary channel

ServiceBay had a `:dev` image channel with a box-verify before `:latest`.
Laib has one box and no fleet: the gate is CI (`scripts/e2e.sh`, later the
real-boot job #7), the safety net is per-service apply with a snapshot and
`laib rollback`. A second channel would be a second thing to keep in sync for
one consumer. If a second box ever exists, that box is the canary.

## The outside watchdog (#57)

Everything that can say "something is wrong" runs on the box. So the one
thing outside is a watchdog: `box.yml watchdog.url` names a
healthchecks-style ping URL; `laib-notify` (its timer, #443; its container, ADR 0027) pings it every five minutes
while laib answers, and the outside turns fifteen minutes of
silence into a push to the admin's phone. The ping means „Laib lebt“ and
nothing else (#857): a red service is told by laib-notify's red message
(what is red by its name, since when, who is on it, a link to Status, and
„wieder grün nach N Minuten“ when it clears), not by a second alarm. Readiness shows „Wächter:
zuletzt gemeldet 12:05“, diag is yellow without a URL. The paper card for
the family (`laib family-card`) left the kernel with #798.
