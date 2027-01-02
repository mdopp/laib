# Whose data lives where, and who can reach it

Read this when someone asks whether one person's photos, documents,
contacts, places or messages are kept apart from another's; when you add
or change a template or a Homes page that keeps the family's data, gives
one service a key to another's data, or shows one person's data to
someone else; and before you answer "who can see this?" from memory.

Verified 2026-11-10 against laib `73b7003`, homes `9cf6f69`, archiv
`368ccf2` and homes-android `5197f1b`; gap 6 (who owns a new document)
against laib, homes and dokumente as changed by the PRs that closed it. Every claim names the file it was
read from. What only the box can answer carries its read-only probe and
the date the box last answered it (`werkstatt-docprobe`, #1169); what only
a person can answer in an app's settings names its Box-Aufgabe (section
"What a person answers" at the end). The
design is what the code says; what runs on the box today is in its own
section at the end ("On the box, 2026-11-10"), from `laib status`.

## The general shape

**People.** A person is an LLDAP user in the group `family` or `admins`
(templates/auth). `laib person invite <user> --group family|admins` makes
the user without a password and Authelia mails the set-password link;
only a human invites an admin (cmd/laib/person.go `cmdPersonInviteKern`, the kernel part laib-haushalt asks for the account, #1234;
cmd/laib/person360_test.go `TestOnlyAHumanInvitesAnAdmin`). A person's
access ends with `laib person remove <user>`, a card a human approves
(docs/OUTSIDE.md); auth keeps the name and mail of who went in
`laib-removed.json`, so the services' sign-outs can run again. A person's
messenger numbers are box.yml `people`, changed only by a proposal
(docs/STATE.md, "people").

**The Werkstatt's test account `pruefer`** (laib#1577, owner 2026-12-14:
option A) is no person: an LLDAP user in `family` and in the marker group
`laib_pruefer`, with no mail box, no messenger number and no data of its
own. auth's post-deploy makes it only while `services/auth/values.yml`
says `PRUEFER: an` (a proposal the owner approves), sets its password on
every run from the box's generated `PRUEFER_PASSWORD`, and removes it again
with `PRUEFER: aus`; a person who is already called `pruefer` is never
taken over (templates/auth/tests `test_switched_off_…`). The password is
held by the Werkstatt only: its template borrows it into the dev
container's 0600 `/run/laib/dienste.json` (`pruefer`), never into a
worker's or the Claude lane's environment, never printed. One thing uses it:
`laib-app look --login`, which signs in on Authelia's portal and looks at a
page of the family behind the plain login (Homes at `www.<domain>`, the
pages under `apps.<domain>/<name>/`; `laibapp.py` `login_erlaubt`); never
an admin's page or one with a second factor, where `admins` or
`two_factor` stops it at Authelia anyway. A worker asks dev's proxy
(`werkstatt` tool `ansehen`) and gets the lines and the picture, never the
password. What it sees is what any family member sees on those pages:
Homes' shared household pages (the household's calendar and contacts,
the shopping list, the lights) and its own empty personal pages; it reads
no other person's private data, because none is keyed to `pruefer`. What
it leaves: what Homes and usage-metrics keep for any viewer (counts under
its name), one message to the owner when it first signs in from the box
itself, none for its later logins from there, and a warning to the owner
for each login from any other address, at home or outside (laib#1580,
templates/auth anmeldungen.py; never a copy to the account), and no Samba
account (`samba-members.py` leaves out `laib_pruefer`). Radicale and
Jellyfin would take its password at their LDAP login like any family
member's; nothing signs in there with it.

**How a person's account in a service comes to exist.** One of three
shapes, the order in werkstatt/guide/templates.md "Who logs in, and how":

1. *OIDC with auto-register*: the app makes the person's own account at
   their first login through Authelia (Immich, Paperless, Reitti,
   Home Assistant, Vaultwarden). Until a person has
   logged in once, they have no account there, and a service's status
   line counts only those who have.
2. *LDAP bind*: the app checks the password against LLDAP with a
   read-only account and keys everything by the login name (Radicale,
   Jellyfin, Samba).
3. *Forward-auth*: Authelia logs in, Caddy passes `Remote-User` (and the
   route's proxy secret, ADR 0012 §3) and the app trusts it (Homes, File
   Browser, the archive).

**Who can see past the apps.** Three limits hold everywhere and are not
repeated per service:

- **Root on the box reads every file of every service that is not
  encrypted with a person's own secret** (ADR 0032, Consequences; the
  security plan's „Was unmöglich bleibt“). That is everything below
  except a closed archive vault and Vaultwarden's vault contents.
- **Agents** (the Operator, Claude, the Bote, the Auftragsbrett's
  workers as the hand `arbeiter`, #1402) look into a service's
  containers and files, and read what their programs log, only as ADR
  0032 allows: never into `private:
  sealed`, into `private: approval` only for an hour after a human's
  Einblick in the Inbox, freely into a service without `private:`. The
  journal keeps only the size of a private service's output
  (internal/envelope/private.go). A service that is not private names
  its logins, keys, sessions and tokens under `credentials:` (Authelia's
  database, LLDAP's users, the session store, Homes' devices and OAuth
  tokens, HA's `.storage/auth*`, Z-Wave and Matter keys, the Bote's
  conversations and Signal identity, TLS keys, the Werkstatt's logins …);
  reading one needs the same Einblick (ADR 0032 amendment, #1313).
  Everything else an agent reads is redacted (#1305). That is a guard against reading along,
  not against an admin who means to.
- **Backups** hold the same files (restic over the declared `data:`
  paths, docs/BACKUP.md); whoever holds the backup key reads what root
  reads.

**Machine keys.** Every key one service holds to another is a secret in
`secrets.age` on the box, handed to the unit as a podman secret or
environment value (ADR 0006, docs/STATE.md). Root reads them. Keys an
owner pastes on the box page („Schlüssel hinterlegen“, `owner:` in
laib.yml) belong to whichever account the owner made them in; the
`hilfe:` text says which.

Laib's own helpers in ring 1 (ADR 0027, 0035) hold no key to a
service's data. laib-updater, which asks the registries and GitHub for
`laib updates`, holds one key only: the door's (`LAIB_UPDATER_KEY`), by
which it knows a call is laib's. It reads the registries and GitHub's
changelogs without a credential, sees the image values and nothing of a person,
and can make Laib run nothing: the kernel checks a digest and our own
image's signature itself before it runs one.

## Overview

| Service | Accounts | One person sees another's? | Admin / root | `private:` |
|---|---|---|---|---|
| immich | per person, OIDC auto-register | no, unless shared in Immich | Immich admin: no photos; root: all files | approval |
| paperless | per person, OIDC auto-register | only the household's (no owner: what Dokumente's sorting or the person gave the household); a new document is its person's or Dokumente's first (gap 6) | superuser and `dokumente`: all | approval |
| radicale | per person, LDAP | household books shared; a person's own books no | `homes` service account writes into every person's `privat-*`/`handy-kontakte` | approval |
| reitti | per person, OIDC auto-register | no | Reitti admin role given to nobody; root: all | approval |
| file-share | per person (Samba) | the household's folders, not another's `personen/<login>`, `photos/<login>` or top-level folder named like a login | Samba: nobody; root: all | approval |
| vaultwarden | per person, SSO | no (vaults are encrypted per person) | admin page: accounts, not contents | approval |
| archiv | one instance per person | no | root: nothing while the vault is closed (with listed exceptions), everything while open | sealed |
| homes | per person, forward-auth | by design for the household parts; Paperless as its read-only user `homes` sees it; see flows | root: all of `${DATA_DIR}/homes` | none |
| bote | per messenger number | no memory across conversations since 2026-12-07; each chat its own session | root: all | approval |
| scan (Dokumente) | none of its own | files into Paperless as Dokumente's (tag Eingang) until its sorting gives it to a person or the household | root: all | approval |
| home-assistant | per person, OIDC | yes: one house | admins group are HA admins | none |
| media, music-assistant | per person (LDAP / OIDC / via HA) | no, per-person progress | admin keys read every person's progress | none |
| frage | none | no: nothing kept; a search goes to public engines from the box's address | root: SearXNG's settings | approval |
| usage-metrics | none | counts, no who; unanswered sentences 30 days | root: all | none |
| druck | none | a job's name and owner only to that owner (`JobPrivateValues`); nothing kept after printing but its log line | root: a waiting job in memory, the journal's job lines | none |
| kalender | none of its own (service account) | mirrors into the person's own read-only books | root: the subscription addresses | none |
| bumper (registry laib-apps) | none: the robot and Home Assistant, any login taken | the house's robot, seen by every HA user | root: its database and Bumper's CA key | none |
| rundgang (registry laib-apps) | none of its own: the family through the box's login (Authelia, `Remote-User`; admin by `Remote-Groups`) | the house, the same for every family member: its plan, the devices, the furniture, the rooms' photos and the floors' plan pictures (kept here since 2026-12-21, homes ADR 0008), the rooms' names and areas, the robot's map under a floor's plan | root: `haus.json`, `platz.json`, `roboterkarte.json`, `erkennen.json`, `raeume.json`, `grundrisse.json`, `grundrisse/`, `raumfotos/` | none |
| abstimmung (registry mdopp/abstimmung) | none: invited guests from outside, one cookie id per browser | only the names of who took part, after voting; never another's choice | root: the votes file | none |

## Per service

### immich

`private: approval` (templates/immich/laib.yml).

- **Accounts:** one per person. Immich logs in through Authelia's OIDC
  with `autoRegister: True` (templates/immich/post-deploy, `WANT`), so a
  person's own account is made at their first „Mit Familienkonto
  anmelden“. The admin is a separate local account (`ADMIN_EMAIL`,
  `IMMICH_ADMIN_PASSWORD`, signed up by post-deploy; on the recovery
  sheet).
- **Separation:** Immich keeps each user's uploads, persons and faces
  apart; a person sees another's photos only through Immich's own
  sharing (shared albums, partner sharing), which the person sets up.
  The file share's `photos/` folder is mounted read-only into Immich
  (`PHOTOS_RO`, templates/immich/immich.container); which Immich user
  sees it depends on the external library an admin creates in Immich (no
  template code creates one). On the box (2026-11-29): three external
  libraries, `admin`, `mdopp` and `Shared` (importPaths
  /mnt/photos/admin, /mnt/photos/mdopp, /mnt/photos/shared), all owned
  by the one Immich user, which is the admin account. The Immich admin manages users
  but does not see their photos in the app; root reads
  `${DATA_DIR}/immich/upload` directly.
- **Keys held to it:**
  - `IMMICH_API_KEY` — the admin's, minted by post-deploy with
    `systemConfig.read` and `systemConfig.update` only; Laib uses it to set
    the OIDC block on every apply. No photo rights.
  - `HOMES_IMMICH_KEY` — **the owner's own account**, pasted on the box
    page; rights `person.read/create/update/merge`, `user.read`,
    `asset.read`, `asset.view`, `asset.upload`, `face.read`,
    `asset.delete`, `album.create`, `album.read`, `albumAsset.create`
    (+ optional `person.statistics`) — templates/homes/laib.yml,
    homes internal/immich/immich.go. Homes therefore works on the owner's
    Immich only; see Homes and the flows below.
  - The archive: each person's own key, inside their vault (archiv
    apps/archiv/immich.go `umfeldRechte`: `asset.read`, `asset.view`,
    `person.read`; stored at `immich-schluessel` inside the vault,
    apps/archiv/umfeld.go). The code only reads (`/api/users/me`,
    `/api/api-keys/me`, `/api/search/metadata`);
    templates/archiv/archiv.container gives it `IMMICH_URL`.
  - Reitti: each person enters their own key in Reitti's settings
    (templates/reitti/README.md, "Immich").
- **Whose phone app is signed in (owner 2026-12-11, flow 40):**
  `immich-check.py` logs in as the admin (as for the statistics; no key
  and no new permission) and reads every account (`/api/admin/users`) and
  each one's sessions (`/api/admin/users/:id/sessions`: device type and
  OS, app version, when it began). Whose account it is comes from LLDAP's
  logins and mail addresses, read with the read-only account `immich`
  (`IMMICH_LDAP_PASSWORD`, seeded by templates/auth; no password, no
  group). The status file keeps `gesehen: {login: day}` only for a login
  with a phone-app session: never the address, the device's name or a
  session id. The check runs on the host network now, to reach LLDAP on
  loopback.
- **Public:** immich-public-proxy serves only what a person shared as a
  link, with no key and no login of its own
  (templates/immich-public-proxy/laib.yml).
- **From anywhere, an option:** `photos.<domain>` with `VON_UEBERALL: "on"`
  (templates/immich) opens Immich outside the home to devices with a client certificate Homes made (homes ADR
  0013); without one a request never reaches Immich, with one Immich's own
  login still decides whose photos. Homes keeps the devices' names, their
  certificates' fingerprints and when each last came
  (`zertifikate.json`), and for a day at most the locked file with a new
  device's key until it was fetched; the password it never keeps.

### paperless

`private: approval` (templates/paperless/laib.yml).

- **Accounts:** one per person, made at the first OIDC login
  (`PAPERLESS_SOCIAL_AUTO_SIGNUP=true`), its LLDAP groups synced to
  Paperless' groups `admins` and `family` with their permissions
  (templates/paperless/paperless.container, paperless-mail.py `GROUPS`).
  The local admin (`PAPERLESS_ADMIN_USER`) is break-glass and a
  superuser. The service user `dokumente` (no administrator) belongs to
  the scan service (ADR 0028); the service user `homes` (read only, no
  group) to Homes.
- **Separation:** Paperless separates by a document's *owner*. A
  document without an owner is seen by everyone with `view_document`,
  which the `family` group has: that is the household's. **No way in
  gives no owner any more** (gap 6, closed; owner 2026-11-10: „Was du
  scannst oder hochlädst, gehört von Anfang an dir. Geteilt wird nur, was
  die Sortierung als Haushaltsdokument erkennt oder was du teilst.“):
  - the consume folder (the share's `paperless-consume`: scans, the app's
    and Homes' page uploads, the Bote's „ablegen“, the share): Paperless'
    workflow „Eingang“ (Consumption Started) makes it Dokumente's with the
    tag `Eingang` before it is stored (paperless-mail.py `eingang`). Homes
    (`von-<login>/`, homes internal/napi/upload.go) and the Bote
    (`Bote/von-<login>/`, templates/bote/notify.py `folder_of`) file a
    known sender's under that folder, whose tag tells Dokumente whose it is;
  - the household's mail address: the rule's owner is `dokumente`,
    `assign_owner_from_rule`, tag `Eingang`;
  - each person's own address `<login>+doc@<domain>` (and
    `<login>+doc+<anything>@`): a rule per person with a Paperless account,
    owned by them, `assign_owner_from_rule` (paperless-mail.py
    `personen_regeln`).
  Dokumente's sorting (mdopp/dokumente `ordnen/zuteilen.py`) then gives
  each `Eingang` document once: a `von-<login>` one to that person at
  once; what `ordnen.haushaltsdokument` finds is the household's
  (conservative: only the Bereiche Haus, Auto, Versicherung, Steuer, the
  model sure, nothing medical) gets the tag `Haushalt`, and Paperless'
  workflow „Für den Haushalt“ removes its owner and every extra right;
  else the addressee the model read; nobody found: it stays Dokumente's and
  Homes asks the admins (flow 21). A person shares their own document with
  the family by the tag `Haushalt` (or Paperless' own sharing). A document a
  person owns is seen by its owner, the superuser and the clients below,
  not by the rest of the family. `EINGANG_SORTIERT: "false"` (a box without
  the scan service) turns the „Eingang“ part off and files without an
  owner, as before.
- **Keys held to it:**
  - `PAPERLESS_TOKEN` — user `dokumente`, held by the scan service. Its
    rights (`DOKUMENTE_RECHTE`) include view and change of documents, and
    deleting what is its own or nobody's; a person's own document it can only
    tag `In den Papierkorb`, and Paperless' workflow of that name moves it to
    the trash, where its owner finds it for 30 days (flow 47);
    `besitz()` in paperless-mail.py grants it view and change on **every
    document a person owns**, and the workflow „Dokument hinzugefügt“
    grants it the same on every new document. So the scan service reads
    private documents too, by design (it reads contracts and invoices).
    Since gap 6 it also *owns* every new document from the consume folder
    and the household's address until its sorting gives it away, and it
    decides whose: a household document goes to everybody by its decision
    (a conservative rule, ordnen.py `haushaltsdokument`).
  - `HOMES_PAPERLESS_TOKEN` — user `homes`, minted by post-deploy
    (paperless-mail.py `HAUSHALT`): view rights only, no group, not in
    the workflow, so it sees the documents without an owner and those
    shared with it, never a person's „nur für mich“, never a new document
    before Dokumente's sorting gave it to the household (gap 6). Homes mirrors what
    it sees into `${DATA_DIR}/homes-dokumente` for its memory library
    (templates/homes/homes-documents-export.service). See Homes.
  - `PAPERLESS_MAIL_PASSWORD` — the household's document mailbox, not a
    person's. A person's archive reads the same secret by reference
    (`shared: true`, laib#1549) once the owner sets `DOKUMENTE_MAIL_HOST`
    in that person's instance, to read that person's `+doc` mail (flows 24
    and 41); a login of the person's own instead is
    `DOKUMENTE_MAIL_PASSWORD_<PERSON>`.
- **The mail behind a document (archiv#34):** a document filed from a
  person's own address gets one Paperless note „Die Mail dazu im Archiv:
  https://archiv.<domain>/tresor/mail?id=<Message-ID>“
  (paperless-quittung.py `notiz`, as the admin; `ARCHIV_URL`, empty: no
  note). The link carries the Message-ID only; it opens the mail only in
  the person's own open archive.

### radicale

`private: approval` (templates/radicale/laib.yml). Rights are rendered by
templates/radicale/pre-start into `/config/rights`; the first matching
section decides.

- **Accounts:** every LLDAP user logs in with their own password (LDAP
  bind as the read-only `radicale` account). Service accounts, seeded by
  templates/auth: `homes` (the household's), `kalender`, `homeassistant`,
  `archiv-<person>`.
- **Books and who reaches them:**

| Collection | Owner | Read | Write |
|---|---|---|---|
| `homes/haushalt`, `homes/haushalt-kontakte`, `homes/familie-*` | `homes` | every user | every user (`[haushalt]`: entries, not the collection) |
| `homes/abo-*` | `homes` | every user (`[abo-family]`) | `kalender` |
| `<person>/…` (own calendars, books, lists) | the person (`[owner]`) | the person | the person |
| `<person>/privat-*` („nur für mich“) | the person | the person, `homes`, `archiv-<person>` | the person, `homes` (`[homes-privat]`: `Rrw`) |
| `<person>/privat-familie` (an address book „nur für mich“: her family tree, the persons she added, every relation not between two household cards; ADR 0029 amendment „Publiziert und live“, being built) | the person | the person, `homes`, `archiv-<person>` | the person, `homes` (the `privat-*` rules above) |
| `<person>/handy-kontakte` (the phone's contacts) | the person | the person, `homes`, `archiv-<person>` | the person, `homes` (Homes writes it from the app) |
| `<person>/google-*`, `<person>/abo-*` | the person | the person, `homes` | `kalender` only |
| `<person>/google-kontakte` (a Takeout) | the person | the person | the person |
| `homeassistant/…` | `homeassistant` | `homeassistant`, `kalender` | `kalender` (copies of the household's calendars) |

- **Separation:** another family member cannot read a person's own
  collections; every user can *list* the root (`[root]: R`). The Homes
  service account reads and writes each person's `privat-*` and
  `handy-kontakte` and reads their mirrors — whoever runs Homes's code
  or holds `HOMES_RADICALE_PASSWORD` reaches them.
- **Keys held to it:** `HOMES_RADICALE_PASSWORD` (`homes`),
  `KALENDER_RADICALE_PASSWORD` (`kalender`), `HA_RADICALE_PASSWORD`
  (`homeassistant`), `ARCHIV_RADICALE_PASSWORD` (`archiv-<person>`, one
  per instance, read-only). Bind accounts: `RADICALE_LDAP_PASSWORD`.
- The archive cannot read `homes/haushalt-kontakte` today
  (`[archiv-sonst-nichts]`); archiv's README notes the 403.

### kalender

No `private:` (templates/kalender/laib.yml). No accounts of its own: a
timer mirrors outside calendars (a Google calendar's secret iCal address,
a public ICS, entered in Homes) into `<person>/google-<name>` or
`<person>/abo-<name>` as Radicale's `kalender` account, and copies the
household's calendars into Home Assistant's own Radicale home.
It fetches from the internet only: an address that leads into the home network is refused. The
addresses are secrets (`KALENDER_ABOS`, one secret for every person's
subscriptions). Its data folder holds only the status and the last run.
An address being subscribed passes laib-haushalt, which serves `laib
calendar` (#1234): it checks it and hands it on to the kernel's part on
stdin, keeps nothing and never answers it; only the kernel reads or
writes `KALENDER_ABOS`.

### reitti

`private: approval` (templates/reitti/laib.yml).

- **Accounts:** one per person, OIDC with sign-up on, local logins off;
  Reitti's seeded `admin` has no password and its admin role is given to
  nobody (templates/reitti/README.md, "Logins";
  templates/reitti/reitti.container `OIDC_SIGN_UP_ENABLED`,
  `DISABLE_LOCAL_LOGIN`).
- **Separation:** each person sees only their own timeline (README).
  Upstream Reitti lets a person share their live position, and with a
  magic link optionally their recent track, with other users of the
  instance or with anyone holding the link — by that person's own choice
  (github.com/dedicatedcode/reitti README, read 2026-11-11); it names no
  way to share the past timeline.
- **Keys held to it:** Homes forwards the app's location points to the
  person's Reitti — see Homes. Each person's Immich key lives in their
  Reitti settings, in Reitti's database.

### file-share

`private: approval` (templates/file-share/laib.yml).

- **Accounts:** Samba has one account per family or admins member
  (`samba-members.py`, from LLDAP), its password set by the person in
  Homes; a shared fallback account (`SAMBA_PASSWORD`) is on devices.
- **Separation: per person** (owner 2026-12-22: „Dateien sollen vor anderen
  Blicken geschützt sein“).
  Private are `personen/<login>`, `photos/<login>` and a top-level folder
  named like a login (any case; also of who has left); everything else is
  the household's: documents, notes, music, films, `photos/shared`, the
  inboxes.
  - *Samba* (smb.conf, samba-accounts.sh): „Meine Dateien“, „Meine Fotos“
    and „Mein bisheriger Ordner“ (that top-level folder) are shares only
    the person's login opens; nobody else sees them listed. „Gemeinsam“
    (and `data`, its old name) shows the rest: `personen` and the
    persons' photos are not mounted under it, and every login's name and
    `.stversions` are vetoed at any depth, behind links too, so a folder
    named like a login is hidden even inside a common one. **Admins are
    no exception.** The shared account opens „Gemeinsam“ alone. SMB3,
    encrypted and signed, no guest, no NTLMv1.
  - **Whoever controls the box can read every file**: root, a service that
    mounts the tree, and the backup with its password. This
    separation is among the family, it is not a vault; that is the archive.
  - *Bins:* what is deleted over Samba goes to `Papierkorb` of the same
    people, the common one or the person's (`personen/<login>/Papierkorb`,
    for all three shares), for 30 days, less while under 5 % of the disk is
    free (file-share-papierkorb.py; its ledger holds inode numbers). It
    does not hold what is overwritten: a program that encrypts files in
    place leaves only the nightly backup.
- **A phone's own account:** Homes can give a paired phone the account
  `geraet-<its id>` with a random password (FIFO line `device`); the phone
  alone keeps the password, the box its hash. It opens its
  person's files and the common ones, never the Werkstatt's, and is an account of this Samba only: not in LLDAP, no
  login anywhere else. `samba-accounts/devices` says whose it is. It ends
  when Homes removes the phone (`forget`), when the person leaves the
  household, or when that file does not name it, and its open connections
  end with it.
- **Who still comes the old way:** `samba-seen.sh` notes at each connection
  the LAN address of a device that uses the shared account, or speaks SMB2
  only and cannot encrypt: one empty file per address under
  `samba-accounts/seen`, its date the last connection. No person, no file
  name. The admins read address and day in the status.
- **Shares out:** none.
- **No way in by browser** since 2026-12-22 (owner; File Browser, its
  upstream archived with open advisories): the PC opens the share, the phone
  „Zuhause“ in the Homes app. On a box that had it,
  `${DATA_DIR}/file-share/filebrowser` stays until the owner deletes it, and
  the backup no longer takes it: File Browser's database, with the logins,
  random passwords' hashes, the rules and the old share links, none of the
  family's files. So does `file-share/check/filebrowser`, the logins and
  who was an admin. Nothing reads either.
- **A person's task (#1168):** `file-share-check.py` asks, per member
  whose row in samba-accounts' status has no time, for that person's
  Box-Aufgabe „Netzlaufwerk-Passwort festlegen“ (`fuer: person:<login>`,
  `weg: /netzlaufwerk`, `fertig_wenn: status netzlaufwerk.<login>`); the
  Operator's look adds it and diag closes it once the row has a time.
  **Who sees what:** the person sees one password task in Homes (Homes'
  own, from the same status file, shown at once; Laib's stands behind it
  for the Bote and closes itself, homes internal/pages/einrichtung.go
  `mitLaibs`); the admins
  see in diag and the journal that a person's task exists („Aufgabe #N
  für die Person“, „für eine Person“), no name beyond the status line's
  count; Laib's whole hands (the owner at the shell, claude, the
  Operator) read the login in the finding's topic and in aufgaben.yml.

### vaultwarden

`private: approval` (templates/vaultwarden/laib.yml).

- **Accounts:** one per person, SSO through Authelia
  (`SSO_ENABLED=true`, `SSO_ONLY=false`), open sign-up off by default
  (`SIGNUPS: "false"`, values.example.yml).
- **Separation:** Bitwarden vaults are encrypted on the client with the
  person's master password; the server, root and the admin page
  (`VAULTWARDEN_ADMIN_TOKEN`) see accounts and metadata, not the
  passwords. Sharing goes through Vaultwarden organisations, which a
  person sets up.
- **Keys held to it:** none.
- **A person's task (#1168):** `vaultwarden-check.py` reads, besides the
  admin page's accounts, LLDAP's logins and mail addresses with the
  read-only account `vaultwarden` (`VAULTWARDEN_LDAP_PASSWORD`, seeded by
  templates/auth; no password, no group). An enabled account without a
  second factor whose address is a login's asks for that person's
  Box-Aufgabe „Zweiten Faktor für deinen Passwort-Tresor einrichten“
  (`fuer: person:<login>`, `weg: /einrichten/passwoerter`, `fertig_wenn:
  status zweiter-faktor.<login>`); closed once the account has one. The
  status file keeps the login, never the address. **Who sees what:** as
  for file-share's: the person their own task; the admins that one exists;
  Laib's whole hands the login.

### archiv

`private: sealed` (templates/archiv/laib.yml), one instance per person
(`perPerson: true`, ADR 0029).

- **Accounts:** the instance is the person's (`ARCHIV_PERSON`,
  templates/archiv/archiv.container); the route lets in the group
  `family` with two factors, and the instance serves only a request whose
  `Remote-User` is its person, with the proxy secret; another user gets
  403 (archiv apps/archiv/seite.go). The vault is made by the person on
  the page, with their Archiv-Passwort (apps/archiv/seite.go
  `/tresor/anlegen`); a passkey may unlock it (apps/archiv/passkey.go).
- **Separation:** no other person, no admin, no agent through Laib
  (`sealed`). Inside the vault (gocryptfs, apps/archiv/tresor/): the
  msgvault database, the Briefkasten's private key, the Signal and
  WhatsApp keys, the contacts and calendar copies, the person's Immich
  key, and the settings for deleting old mail at the provider
  (`mail-aufraeumen.json`), and what the import reads beyond msgvault
  while a WhatsApp or Signal database is decrypted in the vault's work
  folder: who added whom to a group and who sent the person which
  contact card, with the time, the numbers and the group's title
  (`nachrichten/ereignisse.json`, area Nachrichten, written by the
  program Importe, read only by „Fürs Telefonbuch“;
  apps/archiv/ereignisse.go).
  **Within the open vault, by area (archiv#68, archiv ADR 0001):** every
  file belongs to one area — Nachrichten, Kontakte, Beziehungen, Fotos,
  Notizen (apps/archiv/tresor/bereiche.go). The unlock starts a session
  (12 h at most) in which the person grants each of the archive's
  programs (Importe, Nachrichten, Umfeld und Stammbaum, Datenpfleger,
  Fürs Telefonbuch; apps/archiv/programme.go) its areas, read and write separately; a
  program reaches the vault only with a key for that grant, at most
  15 minutes long, voided at once by the lock or the session's end. Every
  access, allowed or refused, is one line in the vault's protocol
  (`zugriffe.jsonl`, inside the vault: program, area, right, file name,
  never content; apps/archiv/tresor/zugriffe.go), shown to the person on
  `/tresor/freigaben`. The programs still run in one process, so this
  separates the features from each other, not from root.
  **While the vault is open, root reads it**
  (ADR 0029; the page says so, apps/archiv/seite.go). **While closed,
  outside the vault in plaintext:** the IMAP hosts, users and app
  passwords of each mailbox the person entered (root can read the
  person's mailboxes with them), the person's own number, the Briefkasten's
  public key, its HMAC dedupe sets, the status files, the last counts for
  Homes (`aufgaben.json`, below), the person's last choice of which
  program may which area (`freigaben.json`: program and area names, no
  data of hers) (ADR 0029 amendment 2026-11-01;
  apps/archiv/briefkasten.go). Briefkasten packets
  are age-encrypted to the person's key.
- **Umfeld (archiv#27):** the contact net, the answers to „Wie steht X
  zu Y?“ and who is hidden live only in the vault
  (`umfeld/netz.json`, `umfeld/antworten.json`, `umfeld/verborgen.json`;
  apps/archiv/umfeld.go, fragen.go). An answer leaves only by the
  person's tap on it in their own open archive (owner 2026-11-10: the tap
  is their consent): the archive posts an HMAC-signed packet to Homes'
  own port on the box (`ARCHIV_HOMES_INTERN`,
  `http://host.containers.internal:8650/intern/uebernahme`), server to
  server, never through a browser or Caddy, and Homes writes it at once;
  Rückgängig takes it back the same way (apps/archiv/uebernahme.go,
  fragen_seite.go; flow 20).
  **Decided 2026-11-29 (ADR 0029 amendment „Publiziert und live“,
  homes ADR 0005; being built):** stated facts leave the archive. After
  the person's one tap „Deine Familie nach Homes bringen“ (flow 20's
  one-time move), `umfeld/antworten.json` and `umfeld/angelegt.json` hold
  no stated relation or hand-made person any more (kept read-only for a
  month, then deleted in the vault); the archive reads them, like every
  card, from her books, `<person>/privat-familie` among them. Closeness,
  „Steht nahe“ and „Lange nichts gehört“ are computed and kept only in
  the vault; they reach the person's own Homes session live, while the
  vault is open, and are never stored there (flow 35).
  The net also reads the person's own msgvault in the same open vault
  (`POST /api/v1/query`, read only): group chats and mail threads become
  ties between participants matched to the phone books' cards;
  `netz.json` keeps only those card keys, sizes, counts, the last time
  and a chat's title, no number, address or subject (apps/archiv/
  gespraeche.go, archiv `6ae89f3`). Derived relations (abgeleitet.go)
  are questions only, never written.
  The person's categories of group chats (Familie, Arbeit, …) stay in the
  vault (`umfeld/gruppen.json`) and never reach an address book
  (apps/archiv/gruppen.go). The model's suggestion of a category gets a
  group's title and its member count only, no message and no member's
  name (owner 2026-11-29, „nur Gruppennamen und Mitgliederzahl“;
  apps/archiv/gruppenmodell.go; flow 33).
  A Facebook or LinkedIn export the person shares to the Homes app
  („Ins Archiv“, owner 2026-11-11) reaches the inbox only as its friends
  list or `Connections.csv`, age-encrypted on the phone to the person's
  key (`<person>/sozial/*.age`; Homes stores ciphertext, never reads it);
  opened, the archive keeps the names (LinkedIn: e-mail if shared,
  company, position, date) in the vault (`umfeld/sozial.json`) as reasons
  and names for „+ Beziehung“, never as a contact or an address-book line
  (archiv apps/archiv/sozial.go, archiv#36, homes#341,
  homes-android#272). Mail cannot bring them: both platforms mail only a
  link that needs their login.
- **Fürs Telefonbuch (owner 2026-11-29):** while the vault is
  open, the program „Fürs Telefonbuch“ (reads Kontakte, Nachrichten and
  Beziehungen, writes its decisions in Beziehungen:
  `umfeld/telefonbuch.json`, `umfeld/gruppennamen.json`; offered once at
  the opening and deselectable there like every program) suggests for the
  person's own phone contacts a group (the name of a WhatsApp or Signal
  group of up to 80 members they share, cleaned), „Kennengelernt über“ (a
  card named „… via <Name>“; who sent the person that contact's card; who
  added them to a group) and a Zusatz to tell two of one first name apart
  („Thomas (Kita)“). Nothing leaves before the person taps Übernehmen (or
  „Alle Gruppen übernehmen“) in their own open archive (owner 2026-11-10:
  the tap is their consent). Then the archive posts server to server to
  Homes' own port on the box (`ARCHIV_HOMES_INTERN` +
  `/intern/telefonbuch`, never through a browser or Caddy), signed with
  that person's archive secret (`archiv-telefonbuch-1.`, valid two
  minutes, each nonce once), one line per contact: the card's UID, its
  name, `gruppe`, `ueber` or `zusatz`, before and after. No message,
  number, member list, group id or reason leaves the vault. Homes takes
  only UIDs of that person's own `handy-kontakte` and keeps each line as
  a decided correction for that person's phones; the phone writes it
  and Homes' mirror brings it back to Radicale. Rückgängig sends the
  reverse line, and the phone undoes it (owner 2026-11-29). Homes'
  „Deine Aufgaben“ shows only a count, „Fürs Telefonbuch: N Vorschläge im
  Archiv“, with no name (flow 27's channel) (apps/archiv/telefonbuch.go,
  telefonbuch_vorschlag.go, telefonbuch_seite.go, gruppennamen.go,
  ereignisse.go; homes internal/uebernahme/telefonbuch.go; flow 32).
  Decided 2026-11-29, being built: the page and the tap move to Homes;
  the suggestions reach it live only (flows 32 and 35).
- **Group titles to the box's model (owner 2026-11-29):** only while the
  vault is open, the title of each group chat the person shares with at
  least two of their own contacts goes, with its member count and
  nothing else (no message, no member's name or number), to the
  household model through laib-lease's proxy (`MODEL_URL`, `MODEL_KEY`,
  `MODEL_LEASE`), at most twenty a request, none while a lease holds
  the card. The model returns a cleaned name for the phone book, and for
  Umfeld's groups a category; that call gets the same two values only.
  The answer is kept per group in the vault (`umfeld/gruppennamen.json`,
  `umfeld/gruppen.json`), so no title is sent twice. Without the model the
  archive strips emojis and years itself (apps/archiv/gruppennamen.go,
  gruppenmodell.go; flow 33).
- **Message excerpts to the box's model (archiv#27, owner 2026-11-11;
  ADR 0029 amendment 2026-11-11):** only while the vault is open, a
  message with a relation word whose sender and recipients the phone
  books know goes, with their names, at most 600 characters of its text
  and what the archive knows of them, to the household model through
  laib-lease's proxy (`MODEL_URL`, `MODEL_KEY`, `MODEL_LEASE` in
  templates/archiv/archiv.container), at most ten a round, none while a
  lease holds the card. The answer is kept per message in the vault
  (`umfeld/hinweise.json`), so nothing is sent twice. The archive logs
  only counts (apps/archiv/hinweise.go). laib-lease does not log bodies,
  and llama-server runs without `--verbose` (templates/llama), so the
  prompt is not kept. On the box the running llama-server has no flag
  that writes prompts (`--verbose`, `--log-file`, `--slot-save-path`,
  `--log-verbosity`)
  <!-- box: laib look llama --container systemd-llama -- ps -eo args ~ /app/llama-server --host !~ \s(--verbose|-v|--log-file|--slot-save-path|--log-verbosity|-lv)(\s|$) --> *(box 2026-11-12: yes)*;
  what laib-lease keeps is the code's claim above. The model process is the household's, so root reads its
  memory while it answers, as it reads an open vault (flow 22).
- **Inbox `archiv-eingang/<person>/`:** Homes writes it as the device's
  person; each instance mounts only its own folder. **Every file arrives
  age-encrypted on the phone to the person's archive key** (archiv#64,
  homes-android#194): WhatsApp's database and `Media/`, Signal's backup,
  the call log (no SMS since 2026-12-26), a shared export, each as `<name>.age`. Homes proxys
  only these bytes and refuses anything else (a name without `.age`, or
  first bytes that are not age; homes internal/napi/sicherung.go); it
  holds no key that opens them. The archive unwraps a WhatsApp database or
  Signal backup only while the vault is open, into the vault's work
  folder, then opens the messenger's own encryption with the key inside
  the vault (apps/archiv/postbote.go `ausAge`). `letzte/` keeps the newest
  backup as it came, so a new phone gets it back only through the open
  archive (apps/archiv/intern.go `/intern/letzte/`). A backup Homes took
  before archiv#64 may still wait encrypted by the messenger only, and a
  WhatsApp medium of then in plaintext until the Briefkasten encrypts it
  (apps/archiv/briefkasten.go). Homes' ledger
  (`HOMES_DATA/sicherung/<person>/`) keeps each file's name and size, not
  its content. Not in the backup (`backup: false`).
- **Mail (archiv#34, owner 2026-11-11):** the person's own mailboxes,
  several, fetched hourly with `EXAMINE`/`BODY.PEEK`. Where the owner set
  it for this person, also the household's document mailbox (the one
  Paperless reads), but only mail addressed to `<person>+doc@<domain>` or
  `+doc+…@`, checked by the archive on the full address (IMAP's TO search
  is a substring: `hanna+doc` holds `anna+doc`), read-only, never deleted
  there (flow 24). **Deleting at the provider** is the person's opt-in per
  own mailbox (off by default): only mail older than their limit, not
  flagged, not a draft, and proven in their msgvault by Message-ID plus the
  SHA-256 of its raw bytes; first a count the person confirms, then
  monthly, only while the vault is open (it needs msgvault for the proof);
  this alone uses `SELECT`, `\Deleted` + `UID EXPUNGE`, on Gmail a `MOVE`
  to its Trash (archiv apps/archiv/aufraeumen.go). Irreversible at the
  provider; the archive keeps the mail.
- **Tasks for Homes, counts without a name (homes#375, homes ADR 0003,
  archiv ADR 0001 point 4; owner 2026-11-29, ADR 0029 amendment
  „Publiziert und live“ §2, archiv#81, narrowing 2026-11-15's tasks with
  their text):** the archive is Homes' first plugin. Laib
  registers each person's instance with Homes (templates/homes
  `instances:` → `HOMES_PLUGIN_ARCHIV`, its key
  `HOMES_PLUGINKEY_ARCHIV_<PERSON>`, the same `ARCHIV_HOMES_SECRET`); Homes
  asks `GET /homes/v1?person=<person>` and the archive answers only for its
  own person. While the vault is open the program „Aufgaben für Homes“
  works the tasks out with its own key, reading only Beziehungen, Kontakte
  and Notizen (granted per session like every program): a key it waits
  for, *Im Archiv: N Fragen offen* and *N Dinge zum Aufräumen im Archiv*,
  as counts. Until archiv#81 is on the box an archive still adds the next
  one's text („Als Nächstes: Wie steht <Name> zu <Name>?“, a group's
  title, the first finding's title, which may name a contact). Decided
  2026-11-29, built (archiv#82): `/homes/v2` adds a signed report of counts and
  dates (flow 34) and the live suggestions (flow 35). Closed, the answer has no
  tasks; the archive keeps nothing of them outside the vault (the counts
  file `/data/aufgaben.json` of homes#362 is gone, removed at start).
  Homes keeps them (homes below, `plugins.json`) and shows them only to
  that person, on „Deine Aufgaben“, Start's Braucht dich and the app's
  list (archiv apps/archiv/homes.go, programme.go; flow 27).
- **Keys it holds:** the person's Immich key (in the vault, read only),
  the box's model key (`MODEL_KEY`, the household's, for the model's
  proxy), `archiv-<person>` in Radicale (read only), the person's IMAP app
  passwords (outside the vault; `EXAMINE` for the fetch, `SELECT` only for
  the deletion the person allowed), and, where the owner set
  `DOKUMENTE_MAIL_HOST` in that person's instance, the household's document
  mailbox's login: by default Paperless' own `PAPERLESS_MAIL_PASSWORD`, the
  same secret, not a copy (laib#1549, flow 41), or the person's own
  `DOKUMENTE_MAIL_PASSWORD_<PERSON>` (a file in the container, `/run/secrets/dokumente-mail-password`;
  it reads the whole mailbox, every person's document mail: the archive's
  address check keeps the others out, not the provider; a read-only login
  of the provider, where one exists, is the narrower key). **Keys others hold to
  it:** `ARCHIV_HOMES_SECRET` (Homes, per instance: `/intern/` for a new
  phone's restore — every file of `letzte/` only while open, decrypted
  there to the messenger's own file; the media are then plaintext on
  their way through Homes to the phone — the counts above; the archive also signs
  with it the answers it posts to Homes' `/intern/uebernahme`, which Homes
  checks with the same secret, and the phone-book lines it posts to
  Homes' `/intern/telefonbuch` (flow 32); planned with it: the report's
  `zeichen` and the decisions Homes posts back to `/homes/v2/entscheiden`,
  each under its own prefix (flows 34, 35)); on `/p/<person>/`, only where the person
  set `AGENT_PATH` (off by default, templates/archiv/values.example.yml),
  a bearer that is a program's key from the open vault, with Nachrichten
  granted for what the request does; msgvault's own key never leaves the
  vault, and the lock voids the bearer (archiv#68, apps/archiv/seite.go
  `agent`). No program outside the archive holds such a key yet.

### homes

No `private:` (templates/homes/laib.yml). Homes is the family's pages
and the app's API (`/napi/`); references below are to mdopp/homes.
Without a login, besides `/napi/` (device tokens), only
`/.well-known/assetlinks.json` answers. It holds the app's package name and
its public signing certificate (`HOMES_APP_SHA256`, homes ADR 0004 §5) and
no person's data.

- **Accounts:** none of its own. A page request is a person through
  Authelia's `Remote-User`, `Remote-Name`, `Remote-Email`,
  `Remote-Groups`, trusted only with the proxy secret
  (internal/pages/proxy.go). Admin is `Remote-Groups` containing `admins`
  (internal/pages/start.go). A phone is a device token minted when a
  signed-in person pairs it; Homes keeps only its sha256 with that
  person's login (internal/devices/devices.go). It lapses after 90 days
  without a request, and is refused once its person is in neither `family`
  nor `admins`; for the app an admin is who is in `admins` now. Homes reads
  both from the lists file-share writes from LLDAP (`samba-accounts/members`
  and `admins`, five minutes old at most, mounted for the network drive's
  passwords); without file-share nobody counts as gone, and a page visit as
  an admin counts for 14 days. A person removes their own phones on
  `/pair-device`. A phone's token switches nothing in the house from outside
  (homes ADR 0009, owner 2026-12-22: „Alle Geräte sollten nur aus dem VPN,
  WLAN oder 2nd Factor geschaltet werden dürfen.“): Homes takes the address
  Caddy writes into `X-Forwarded-For`, in the ranges of Caddy's LAN rule;
  a signed-in person's page switches from outside, where Authelia asked for
  the second factor. The app's Sprechen asks `bote-unterwegs` there
  (`HOMES_BOTE_UNTERWEGS_KEY`), a Hermes without a tool that acts on Home
  Assistant, under the same login; without it Sprechen is refused from outside. Every person-scoped
  `/napi/` route takes the person from the token, never from the request
  (internal/napi/kontakte.go, sicherung.go, standort.go,
  korrekturen.go). A phone correction can also come from the person's own
  archive (`/intern/telefonbuch`, internal/uebernahme/telefonbuch.go,
  flow 32): Homes takes it only for a card of the person the packet is
  signed for, and only for that person's devices. The app stores the token in Android's encrypted
  preferences (homes-android data/TokenStore.kt).
- **The owner, in Homes, is whoever owns the Immich key:** the login
  whose `Remote-Email` is the Immich account of `HOMES_IMMICH_KEY`
  (internal/gesichter/gesichter.go `Merke`). Owner-only pages are gated by
  `privatEigen` (internal/pages/kontakte_privat.go): „Fotos“ on Meine
  Kontakte, „Dieselbe Person?“ (kontakte_dieselbe.go), kontakt_offen.go,
  a contact's „Beziehungen“ (kontakte_beziehung.go). Who stands close to
  whom is no longer computed in Homes (homes ADR 0002, 2026-11-11): Homes
  does not read the photos for it; Kontakte and a contact's page link to
  the person's own archive („Dein Netzwerk im Archiv ›“), shown only to
  whom has an archive.
- **Self-only:** Meine Kontakte (the viewer's own `handy-kontakte`),
  personal lists, Standort (internal/pages/standort.go), Gesehen
  (internal/pages/gesehen.go: the viewer's own Jellyfin history and books
  only).
- **A person's archive status:** Homes reads each person's archive
  status (`laib status archiv-<person>`: times and the archive's own
  failure sentence only, never content) and shows it on „Meine Daten“
  only to that person (homes#350).
- **`${DATA_DIR}/homes` (`HOMES_DATA`, cmd/homes/main.go):**

| File | What | Whose |
|---|---|---|
| `devices.json` | paired phones: token hash, the pairing person | per person |
| `favoriten.json`, `ansicht.json`, `einrichtung.json` | favourites, calendar view, setup ticks, keyed by login | per person |
| `reitti-konten.json` (0600) | each person's own Reitti token | per person, a secret |
| `musik-mix.json` (0600) | „Musik für dich“: per person the bands they tapped or do not want, the songs of their two mixes, and when | the person |
| `musik-verlauf.json` (0600) | „Musik für dich“: per person the songs they heard in YouTube Music, how often and when last, from their own Google export; read on their device, which sends only these; deletable on the page | the person |
| `musik-aehnlich.json` (0600) | which bands are heard along with which, as ListenBrainz said; no person in it | nobody's |
| `discogs-konten.json` (0600) | each person's Discogs OAuth token | per person, a secret |
| `sicherung/<person>/…`, `standort-import/<person>/…` | the ledger of a person's phone backups; a Takeout location file while it imports | per person |
| `immich-gesichter.json`, `immich-netz.json`, `immich-netz-antworten.json` | the owner's Immich persons, face JPEGs, the key's Immich e-mail and login, contact↔person links; the relations the phone books (household and the owner's `handy-kontakte`) write, and the owner's answers about them | the owner's Immich and phone, about household contacts |
| `kontakt-antworten.json` (0600) | „Kontakt prüfen lassen“ and „Kontaktdaten eintragen lassen“ (a new person, homes#397): link hashes, outside contacts' answers, pending phone corrections | the asking person; outside contacts |
| `musikwuensche.json`, `podcasts.json` | wishes and subscriptions, each naming who. Homes asks each podcast's publisher itself, once an hour, from the box's address and naming nobody; the names and newest episodes' addresses, without who, lie for Assist in the share's `radio/.podcasts.json` (a paid feed's address may carry its key there) | household, tagged by person |
| `hoeren.json` | where each person stopped in a podcast's episode (the feed's address and the episode's id there) and in an audiobook. A book's place lies only here (owner 2026-12-29): Homes reads the share's audiobooks itself, read only, and no longer writes to Audiobookshelf | per person |
| `einkauf-getan.json` | the random names of changes to the lists already done, so one a phone sends again changes nothing; 90 days; no line, no person | nobody's |
| `papierkorb/` | household items deleted, 30 days | household |
| `kontakte-quelle/` | one-time copies of household firm cards | household |
| `plugins.json` (0600) | each registered plugin's last answer per person (homes ADR 0003): name, link, and the tasks it handed over (the archive's as counts, flow 27; until archiv#81 is on the box, with the next one's text, naming people); planned (homes ADR 0005): the archive's last signed report of counts and dates (flow 34); an entry of a plugin Laib no longer registers is dropped at start | per person |
| `familie/<person>.json` (homes ADR 0005) | „Weiß ich nicht“, „Später“, „Passt so“ per pair of card UIDs, the links she declined on the review list, and opaque ids of refused archive suggestions (never their content) | per person |
| `zugang.json` | access requests from the teaser, taken only from the home network (homes#365): name, contact, message, time, salted address hash; ticked off, never deleted by itself | visitors at home |
| `gaeste.json` (0600) | guests' invitations (homes ADR 0007, owner 2026-12-18): per invitation a random id, the SHA-256 of its link's token (never the token: Homes shows the link once), the name an admin gave it („Oma“, may be empty), the rooms and things it may switch, the admin who made it, created, until when (or open), ended, how often it switched and when last; since 2026-12-26 also the stations and playlists the guest may choose (a playlist's id and name) and who signed in with the link: the name they typed, when, when an admin let them in, how often they switched and when last, when refused or thrown out, the SHA-256 of their browser's token. Read by the admins on Box → Gäste; dropped 30 days after its end | household; the guest's name as an admin typed it, and the names guests typed |
| `gaeste-listen.json`, `gaeste-favoriten.json` | a guest's own playlists (at most 20) and favourites (at most 50, only things their invitation names; begun as the inviter's), kept with that guest and in nobody's account; gone with the guest: thrown out or ended at once, expired within the hour | the guest |
| `messungen.json` (0600) | what Laib's hands asked a phone to measure (homes ADR 0006): whom, which phone, who asked, kind, target, state, and the phone's result — a body only from a LAN target; the newest 200 of 30 days | the asked person's phone, seen by the admins (Box → Messungen) and the asking hand |
| `plaetze.json`, `etagen.json`, `kartenstand.json` (until the Rundgang took them) | the Hauskarte's house model from before it moved to the Rundgang (owner 2026-12-21: Homes holds no house model; homes ADR 0008): where each device sat on a robot's map, which floor each map is on, what Homes decided itself about a map's floor. Homes no longer writes them; it hands them once to the Rundgang with the Rundgang's key (`GET /intern/rundgang/hausmodell-alt.json`) and deletes them, with `karten/`, when the Rundgang says it has every map picture (`DELETE`, logged) | household; set by an admin, shown to every member |
| `grundrisse.json`, `grundrisse/<floor>.jpg`, `raumfotos/<area>/<id>.jpg` (+ `<id>.klein.jpg`) (until the Rundgang took them) | the Hauskarte's pictures from before the house's setup moved to the Rundgang (owner 2026-12-21, „Ja, dann mach weiter.“; homes ADR 0008): a floor's plan and its alignment on the robot's map, photos of the home's rooms (internal/plaetze/bilder.go), each a new JPEG made from the pixels alone, no EXIF. Homes takes no new ones and shows them nowhere any more; it hands them once to the Rundgang on its own port with the Rundgang's key (`GET /intern/rundgang/bilder-alt.json`, the plans from `/intern/rundgang/bilder-alt/grundriss/<floor>.jpg`, the photos from `/intern/rundgang/foto/<area>/<id>.jpg`) and deletes all three when the Rundgang says it has every one (`DELETE /intern/rundgang/bilder-alt.json`, logged); after that they are gone from Homes and kept by the Rundgang (DATA.md „rundgang“). Until then every Laib hand that reaches the tier read can fetch them with `laib read` (flow 45), as before | household: the home, which may show people or things in it |
| `karten/<vacuum>/<map id, hex>.svg` or `.png` (until the Rundgang took them) | the Hauskarte's kept maps from before they moved to the Rundgang: the last picture of each of a robot's maps. Homes keeps none any more (it relays HA's live picture to the Rundgang, `/intern/rundgang/sauger/<vacuum>/bild`, which keeps them); handed over once with the files above (`/intern/rundgang/hausmodell-alt/karte/<vacuum>/<hex>`), then deleted | household: the floor plan as the robot drew it |
| `erkennen.json` (until the Rundgang took it) | „Möbel erkennen“'s results from before it moved to the Rundgang (homes ADR 0008 step 3, 2026-12-20): per room what the box's vision models named on its photos and an admin's word. Homes no longer writes or reads it; it hands it once to the Rundgang on its own port with the Rundgang's key (`GET /intern/rundgang/erkennen-alt.json`) and deletes it when the Rundgang says it has it (`DELETE`, logged); after that the file is gone from Homes and kept by the Rundgang (DATA.md „rundgang“) | household: what is in the home's rooms |

  Beside it: `homes-dokumente` (the Paperless mirror, below),
  `homes-qmd` (its index), the share's `notes` (the household's notes,
  one folder), `paperless-consume` (the app's uploads),
  `archiv-eingang/<person>/` (phone backups, written as the device's
  person, only age-encrypted to that person's archive,
  internal/napi/sicherung.go).
- **Keys Homes holds** (templates/homes/laib.yml):
  - `HOMES_IMMICH_KEY` — the owner's Immich account (internal/immich/
    immich.go). Reads people, faces, thumbnails, metadata search; writes
    `POST /api/people`, `PUT /api/people/{id}`, `/api/people/merge`,
    `POST /api/assets` (the owner's own contacts' pictures and the
    household contacts' photos, archived), `DELETE /api/assets` (only
    those), `POST /api/albums` and `PUT /api/albums/{id}/assets` (one
    album, *Homes · Kontaktfotos*, of those photos; row 25).
  - `HOMES_RADICALE_PASSWORD` — Radicale's `homes`: owns the household's
    books; reads and writes every person's `privat-*` and
    `handy-kontakte`, reads their mirrors (radicale above).
  - `HOMES_PAPERLESS_TOKEN` — Paperless' read-only user `homes` (minted
    by paperless' post-deploy); GET only plus Paperless' document chat
    (internal/paperless/paperless.go, vertraege.go). Every family member
    sees what the household shares in Paperless, nothing a person owns and
    nothing still in the Eingang (gap 6).
  - `HOMES_HA_TOKEN` — HA user `homes`, an administrator: states,
    history, cameras, service calls, Assist debug runs (internal/ha/).
    With `SETUP: "on"` an admin, signed in to Homes and at home, also
    connects with it what Home Assistant found, and names a device and puts
    it in a room (homes ADR 0016, internal/setup/).
  - `HOMES_JELLYFIN_KEY` (an administrator's: every person's watched
    and heard state, internal/jellyfin/gesehen.go; it writes the two
    private playlists „Homes: …“ of a person who asks for them, hoeren.go;
    which songs is in `HOMES_DATA/musik-mix.json`; and, for the app's
    player, a person's own hearts, plays and playlists when that person
    changes them on their phone, sammlung.go: songs and covers of the
    music's folders only, a playlist only when Jellyfin says it is theirs),
    `HOMES_JELLYFIN_TOKEN` (hidden user `homes`, music only).
  - `BOTE_API_KEY` (as `HOMES_BOTE_KEY`) — speaks to the Bote as the
    signed-in person (internal/bote/bote.go).
  - `BOTE_NOTIFY_TOKEN` (as `HOMES_NOTIFY_KEY`) — bote-notify (port 8645,
    published beyond loopback for the homes pod, `lan: false`): one
    message to one person of box.yml `people` on their channel — a new
    podcast episode, a music wish that arrived, an answered contact link,
    a teaser's access request (laib#1360). Homes calls it itself, not
    through Laib; bote-notify answers only to a person with a channel and
    limits the messages per minute; Homes cuts a message at 1000
    characters and strips control characters.
  - `MA_PARTY_KEY` (as `HOMES_PARTY_KEY`) — music-assistant-party (port
    8793, beyond loopback for the homes pod, `lan: false`; internal/party):
    opens and closes Music Assistant's party for guests and reads its join
    link, nothing else; MA's administrator token stays behind the door.
    Homes asks only for an administrator at home (owner 2026-12-27); what a
    guest of the party then reads is flow 51.
  - `BUMPER_WLAN_KEY` (as `HOMES_BUMPER_KEY`) — bumper-wlan in the bumper
    pod (port 18743, beyond loopback for the homes pod, `lan: false`;
    internal/bumper): the robot vacuum's last Wi-Fi map, three levels as
    rectangles in the frame of HA's map picture, for the Hauskarte's chip
    „WLAN“ (owner 2026-12-16). The house's, not a person's: every family
    member who sees the Hauskarte sees it. Read only; Homes keeps it a
    minute in memory and hands it to the Rundgang for the floor its map lies
    on (flow 46, amended 2026-12-21), which holds no key to Bumper.
  - `BOTE_BRETT_KEY` (as `HOMES_BRETT_KEY`) — the Auftragsbrett's door
    in the bote pod (bote-brett, port 8647, ADR 0038 §4; internal/brett):
    the board `haus`'s cards, their threads and files, a new card, a line
    and a file as „du“, a question answered, the other lane. Homes calls
    it only for a signed-in admin (`/napi/auftraege`, 403 for anyone
    else); not through Laib, whose hand `homes` has no verb for the board
    (row 37).
  - `HOMES_PLUGINKEY_ARCHIV_<PERSON>` — the same secret as below, under
    the plugin contract's name: each archive's `/homes/v1`, that person's
    tasks (flow 27; internal/plugin); planned: `/homes/v2`, its signed
    report and live suggestions, and the signed decisions back (flows 34,
    35).
  - `HOMES_ARCHIV_SECRET_<PERSON>` — each archive's `/intern/`
    (internal/napi/sicherung_letzte.go); the same secret checks the
    answers that archive posts to Homes' `POST /intern/uebernahme`
    (internal/uebernahme): only for that person, within two minutes, each
    nonce once, and refused when the request came through Caddy
    (`X-Homes-Proxy`, `X-Forwarded-*`, `Remote-User`).
  - `HOMES_LAIB_TOKEN` — the hand `homes` (status, inbox, restart,
    person_invite, person_pending, person_remove, person_signal, calendar, zuhause,
    scan, note, aufgabe, wish, module, befunde; `state.DefaultPolicy`).
    Not `journal`: the family pages' token no longer reads every hand's
    notes (#1406). Any paired phone may ask it to restart a service;
    approving is refused (internal/napi/napi.go).
  - No key to the file share: a Samba password goes through a FIFO.
    `USAGE_METRICS_TOKEN`: counts, never who (internal/usage/usage.go).
  - **Held to Homes:** `HOMES_HAUSHALT_TOKEN`, one bearer for the
    Haushalt MCP (`/mcp/haushalt`), held by the Bote and the scan service
    (internal/haushalt/haushalt.go). It is not per person: whoever talks
    to the Bote reaches every Haushalt tool. Dokumente also posts with it to
    Homes' `POST /intern/zuordnen` (homes cmd/homes/zuordnen.go; Homes' own
    port, refused through Caddy) the scans it could not give anyone: sender,
    date, pages, when, and a `zeichen` over them; the admins' answers come
    back and count only while the `zeichen` holds, so a list posted by
    another holder of the bearer cannot make an admin give away what they
    did not see (flow 21). The other way, Homes asks Dokumente with the same
    bearer (`POST /stapel` on 8720; homes internal/stapel) for a person's own
    scan (flow 47).
  - **Held to Homes:** `HOMES_MESSEN_TOKEN`, the Werkstatt's bearer for
    Homes' `/intern/messen` (homes internal/messen/intern.go; Homes' own
    port 8650, refused through Caddy): it files a measurement for a
    person's phone and reads the result back (`werkstatt messen`, flow 36;
    laib#1359). Rendered into the Werkstatt's dev container only
    (`WERKSTATT_MESSEN_TOKEN`; not its Claude lane; the
    workers reach it only through dev's proxy, laib#1489); no
    Laib program holds it any more.
  - **Held to Homes:** `RUNDGANG_HOMES_TOKEN` (as `HOMES_RUNDGANG_TOKEN`),
    the Rundgang's bearer for Homes' `/intern/rundgang` (homes
    internal/pages/rundgang.go; Homes' own port 8650, refused through
    Caddy), generated by the rundgang template (registry laib-apps) and
    lent to Homes: the house as the walk draws it, the rooms' photos, a
    tap's switch for the person the Rundgang's login named, and once the
    old `erkennen.json` (flow 46). Without it Homes serves none of it.
  - **Homes asks the Rundgang nothing** since 2026-12-22 (the one map,
    homes#542, laib-apps#73): the Hauskarte is the Rundgang's own map,
    `/hauskarte` only redirects there; Homes no longer reads
    `/intern/hauskarte.json` (gone) and keeps `HOMES_RUNDGANG_TOKEN` only
    for the door above (`/intern/rundgang`) and to know the Rundgang is installed
    (`HOMES_RUNDGANG_URL` is set by the template but no longer read).

### bote

`private: approval` (templates/bote/laib.yml, since 2026-12-22): an agent
needs an Einblick to look in or to read what its programs log.

- **Accounts:** none in an app; who may write is box.yml `people`'s
  messenger ids plus the platform allow-lists (templates/bote/
  values.example.yml). Homes's Sprechen field speaks to the Bote's API
  with `BOTE_API_KEY` and names the person, with
  `X-Hermes-Session-Key: homes:<login>` (templates/bote/README.md).
- **Separation: by conversation.** Hermes' `memory` and
  `session_search` are off since 2026-12-07 (templates/bote/README.md,
  "Memory"): no `MEMORY.md`/`USER.md` reaches a later conversation and no
  tool searches past sessions, so a person's chat carries only its own
  session. `state.db` still keeps every session on disk (root reads it).
  What someone asks the Bote to keep goes into the Haushalt, shared by
  design. Until then one memory served the whole house (#884).
- **Data folders:** `${DATA_DIR}/bote/hermes` (config, memory, sessions),
  `bote/signal` (the linked Signal device: it can read every message to
  the Bote's number), `bote/gesendet/freigaben.json` (0600, bote-notify:
  the owner's chat target, the message id and the text of each proposal
  notice, up to 30 days, to mark it once decided, #1183),
  `bote/hermes/auftrag-admins.json` (0600: the Signal numbers of the people
  in LLDAP's group `admins`, ADR 0038), and the shared board folder
  `${DATA_DIR}/auftragsbrett` (row 37).
- **Who has written (owner 2026-12-11, flow 40):** laib-directory notes in
  `bote/hermes/laib-willkommen-gesendet.json` whom of box.yml `people` it
  welcomed (the first answer a person got, on Signal or Telegram), now
  with the day (`seit`). bote-check gets that one file bind-mounted
  read-only (pre-start makes it; never the folder, its conversations or
  keys) and keeps `gesehen: {login: day}` in its status file, `""` for a
  person welcomed before 2026-12-11. No number, no message, no channel.
- **bote-unterwegs (homes ADR 0009):** a second Hermes for the app's Sprechen
  away from home. It holds `BOTE_HA_TOKEN` and `HOMES_HAUSHALT_TOKEN` as the
  Bote does: it reads the same with them, for the login Homes names, and
  adds list entries, reminders, notes and appointments, as the Bote does;
  of Home Assistant it only reads the state. Its conversations are in `bote/unterwegs` (not backed up),
  its key `BOTE_UNTERWEGS_KEY` is generated on add and lent to Homes only.
- **Keys it holds:** `BOTE_BRETT_KEY`, the bearer of its door to the
  Auftragsbrett (bote-brett, port 8647 beyond loopback, not on the LAN;
  ADR 0038 §4), generated on add and lent to Homes only: nine of Hermes'
  Kanban routes, the board `haus` only, every line and file as „du“, a
  lane `qwen` or `claude`; no delete, no dispatch, no board, no config
  (templates/bote/brett_tuer.py). Further: `BOTE_LDAP_PASSWORD` (LLDAP's read-only account
  `bote`, seeded by templates/auth like `vaultwarden`'s: post-deploy reads
  which logins are in `admins`, nothing else, ADR 0038), `HOMES_HAUSHALT_TOKEN` (the Haushalt MCP — what that
  exposes is in the Homes section), `BOTE_HA_TOKEN` (HA user `bote`, no
  administrator), `BOTE_AUTOMAT_HA_TOKEN` (an HA administrator, the
  Automat only), `BOTE_LAIB_TOKEN` (the hand `bote`, its verbs only: status,
  diag, inbox, journal, note, escalate, propose, wish, aufgabe,
  person_signal, scan; #1365), `USAGE_METRICS_TOKEN`. `BOTE_AUTOMAT_TOKEN` is the
  Automat's own bearer on its second port (8646, published beyond
  loopback for the Werkstatt's container, `lan: false`), generated on add
  and lent to the Werkstatt only (`werkstatt automat`, homes ADR 0004 §3,
  laib#1358). It opens the Automat's tools, never HA itself: the HA token
  stays in the Automat's container, and every change still waits for the
  Automat's code, which the Automat itself sends to the owner
  (`notify.person`) through bote-notify (`BOTE_NOTIFY_TOKEN`, in the pod)
  and never hands the agent (#1284); three wrong codes in a row drop
  every draft. `WERKSTATT_SITZUNGEN_TOKEN` is the other way round: the
  Werkstatt's bearer for its sessions' door (port 8792 beyond loopback,
  `lan: false`, laib#1421), generated with the Werkstatt and lent to the
  Bote only, for the plugin `laib-werkstatt-sitzung` (row 38 below). `WERKSTATT_ANMELDUNG_TOKEN` opens the same door's `/anmeldung` only, lent to Homes only: an admin logs the Werkstatt into Claude again from Box (row 42 below). `BOTE_NOTIFY_TOKEN` is lent to Homes (its messages,
  laib#1360), Home Assistant, the scan service, Paperless, beets, the
  Werkstatt (the Claude login's end, row 42) and laib-notify (Laib's own messages to the owner); laib-haushalt holds
  neither key any more.
- **The Werkstatt** (homes ADR 0004 §3, laib#1358): its dev container
  calls the Automat itself (`werkstatt automat`, `WERKSTATT_AUTOMAT_TOKEN`
  = `BOTE_AUTOMAT_TOKEN`), never through Laib; no key into HA. What it
  reads is row 29 below; what it changes waits for the code, which goes to
  the owner on their chat channel and never to the agent. Besides
  automations it may change HA's settings through the Automat's HA
  administrator (owner 2026-12-10): which entities Assist hears
  (`freigeben`, `verbergen`) and an entity's name, aliases and area
  (`umbenennen`, `alias`, `bereich`; the room of its device when the entity
  stands for it) and deleting an unused voice assistant
  (`assistent_loeschen`), each a draft for the same code; the
  Bote's own path does not carry these tools. No new flow: the same key,
  the same gate, the owner's message names the devices; the Automat's
  log (journald of `bote-automat`) names each code sent and each confirmed
  change — Laib's journal no longer does.
- **The Automat's `verlauf`** (owner 2026-12-08: the blinds' energy, how
  far back, when it changed): read-only, numbers only, the recorded
  history of at most 8 named entities per call from HA's long-term
  statistics (`recorder/statistics_during_period`: mean, min, max, sum,
  state, change per hour, day or month; at most 31, 731 or 3,660 days per
  call) and the recorder's own rows of the last 30 days
  (`history/history_during_period`, no attributes; at most 500 points per
  entity returned, else only their number), with the earliest point HA
  holds for each. Only the domains `sensor`, `cover`, `light`, `switch`,
  `climate`, `binary_sensor`; refused before anything is read: `person`,
  `device_tracker`, `zone` and every other domain, an id that names a
  place or a way (location, geocoded, gps, proximity, distance, direction,
  travel, ssid, zone …), an entity with `latitude` or `gps_accuracy`, the
  device classes `distance` and `speed`, a length unit. A text state
  (an address a sensor may hold) is dropped; on/open count 1, off/closed
  0. The Bote's model (Hermes, `trust: untrusted`) has the tool as well; it
  already reads states through HA's own MCP. What the Werkstatt or a worker
  reads lands in its session or on its card (row 29).
- **The Auftragsbrett** (ADR 0038): the Bote files a message „Auftrag: …“
  as a card on the Werkstatt's Kanban board, by code before the model
  (plugin `laib-auftrag`), from an admin's number in a direct chat only
  (LLDAP's `admins`, read at apply through the read-only account `bote`;
  anyone else gets a refusal and no card), through the board folder both
  mount; what a card holds and where it goes is row 37 below.
- **Crossings:** „ablegen“ files a sent document into Paperless as its
  sender's (`Bote/von-<login>/`, Dokumente hands it to them; a stranger's
  under their chat name is Dokumente's until its sorting decides, gap 6); a message for a person (`rest_command.mitteilung`, „sag Mama
  Bescheid“) reaches that person.

### scan

`private: approval` (templates/scan/laib.yml, since 2026-12-22: its log names
documents, senders and contacts). Dokumente (ADR 0028) has no
accounts of its own. A stack from the share's `scan-eingang` or a SANE
scanner goes into Paperless' consume folder, where it is Dokumente's
(tag `Eingang`) until its sorting (`ordnen/zuteilen.py`) gives it to the
household, to its addressee, or, nobody found, leaves it Dokumente's and
asks the admins in Homes (gap 6); a „nur für mich“ stack Dokumente uploads
as `dokumente` and hands to the person (mdopp/dokumente scan/scan.py
`Paperless.geben`, found by checksum). A person may put a stack they
started right afterwards (one document of it, the split again, another
title; flow 47); the new document belongs to whom the replaced ones did,
never to more people. It keeps each
stack's original pages for `SCAN_KEEP_DAYS` in `${DATA_DIR}/scan`
(`backup: false`) and the contract record in `${DATA_DIR}/dokumente`.
Since dokumente#47 its log and `laib-status.json`, which every agent of the
box reads, carry ids, kinds and counts, no title, sender, contact or file
name; the journal keeps what was logged before until it rotates, and the
stacks' folders hold the letters themselves. A stack's titles go to its
person: „Scan fertig“ on their chat, with a link for each document they can
open, and Homes' page.
Keys: `PAPERLESS_TOKEN` (`dokumente`, sees every document — see
paperless), `HOMES_HAUSHALT_TOKEN` (notice reminders and the address
book), `BOTE_NOTIFY_TOKEN`, `SCAN_MQTT_PASSWORD` (below).

- **The scanner in Home Assistant** (homes ADR 0004 §6, owner
  2026-11-26): `scan-mqtt` announces a device „Scanner“ on Mosquitto by
  MQTT discovery, with one button, „Scannen – Haushalt“, and a state
  sensor. A press writes the order `laib scan start` writes for the
  household (no `fuer`, no person). No button per person (owner
  2026-11-27, laib#1287; flow 30, gap 7): „nur für mich“ starts only
  where the person is known, in Homes and at a tag. What HA gets: the
  state with page and sheet numbers — never the status file's sentence (a
  finished stack's names documents) nor who started a stack, and no
  login. The key is a broker login of its own, `scan`, minted by
  mosquitto's post-deploy into `SCAN_MQTT_PASSWORD`. Mosquitto's ACL
  (#1286, see mosquitto) lets `scan` read and send only its own topics,
  `homeassistant/+/laib-scan/#` and `laib/scan/#`: not the door lock's,
  not the sensors', not `$SYS`. A press is not in Laib's journal; the scan service's log
  says `auftrag start von home-assistant`.

### druck

No `private:` (templates/druck/laib.yml), no accounts, no secret. A print
job from a device in the home network (631, `@LOCAL` only, no route) passes
through the box to the printer: CUPS turns it into what the printer takes and
sends it on. After printing only the job's entry stays for 30 minutes
(`PreserveJobHistory 1800`: its name, its sender, its state; Android's print
service asks for it once the job is done and calls the printer „offline“ when
the job is gone), never its content (`PreserveJobFiles No`), no page log;
the access log (`AccessLogLevel actions`, the journal) has each job's
submission with the sending device's address and the user name it sent, for
as long as the box keeps its journal; `auftraege.json` keeps only a hash
and a time per job, for 24 hours, to count them;
the spool is a tmpfs, so a job waiting for a printer that is off lives only in
memory, at most two hours (`JobRetryLimit` 120 × 60 s), and is gone on a
restart. While a job waits, its name and its sender's name are shown only to
that sender (`JobPrivateValues default`); root on the box can read the
waiting job. `${DATA_DIR}/druck` holds the queues and which printers were
seen, no job. `ha-drucker.json` there lists the printers (name, host, path,
uuid) for Home Assistant: no person's data.

### home-assistant

No `private:` (templates/home-assistant/laib.yml).

- **Accounts:** per person through OIDC (`auth_oidc`,
  templates/home-assistant/pre-start: `automatic_user_linking`,
  `automatic_person_creation`; `admins` → HA admin, `family` → user).
  Service users, each its own (templates/home-assistant/laib.yml
  `secrets:`): `homes` (administrator), `bote` (no administrator),
  `bote-automat` (administrator), `laib-pruefung`, `stimme`, `frage`,
  `laib-namen` (administrator), `music-assistant` (administrator).
- **Its log** names no sentence: Home Assistant quotes what was said or
  written only in five lines about a failure (a message to a person, a
  spoken answer, a delayed command, a timer's name, a broken reply of the
  model), and packages/laib_protokoll.yaml drops them (2026-12-22).
- **A wake nobody meant** (owner 2026-11-14): Frage judges a sentence
  from a satellite (one call to the box's own model, never a cloud
  one; frage/gate.go) and, when nobody meant it, plays a tone on that
  satellite with `FRAGE_HA_TOKEN` (the user `frage`, no administrator:
  `assist_satellite.announce`, so HA's log names `frage`) and sends
  stimme-wakes one word, „ohne“, on 10302 (no key: it can only raise a
  count). The overheard text is not logged, not searched and not
  kept: it lives only in the request, as before, and in HA's own
  pipeline debug runs, as for every sentence. The same tone answers a
  command Frage cannot place (owner 2026-11-29), without the „ohne“:
  no new key, nothing of the sentence kept.
- **Printers** (owner 2026-11-14): `home-assistant-drucker` adds an ipp
  entry for every printer druck lists, with `HA_NAMES_TOKEN` (the user
  `laib-namen`, already an administrator for the aliases; config flows are
  admin-only), so HA's entry log names `laib-namen`. No new key between
  services: HA's own helper reads druck's printer list from the host.
- **The phone as a trigger** (owner 2026-11-26, homes ADR 0004 §1, §7):
  the Homes app reports an NFC tag it touched and when it was laid on or
  taken off its charger (and how: wireless, cable, USB), with
  `HOMES_HA_TOKEN` (the user `homes`, already an administrator). Homes
  registers each paired phone that reports as a device of Home
  Assistant's `mobile_app` integration, under HA's user `homes`, named
  after the person and the phone („Michaels Pixel 9“). The phone's charge
  state (sensors „Lädt“ and „Ladeart“) and its tag scans („zuletzt
  gescannt“ with the device) are kept in HA's history, visible to HA's
  administrators. The registration's webhook id is a secret Homes keeps
  in `HOMES_DATA/telefone.json`. Unpairing the phone removes the device
  from HA. The event `homes_laden` `{person, zustand, ladeart}` still
  fires alongside the sensors until nothing uses it; a tag also fires
  HA's `tag_scanned` `{tag_id, person}`, `person` the paired device's uid.
  No new key between services; no position. The charger report is off
  by default, per phone in the app. Tag names live in HA's tag registry;
  Homes keeps nothing of them.
- **The scanner as a device** (homes ADR 0004 §6): its household button and state
  come by MQTT discovery from the scan service (scan section, flow 30),
  not through an HA token; HA's MQTT integration reads them from
  Mosquitto as it reads the devices'.
- **Separation:** one house; every user sees the devices and the
  household's calendars (copied by `kalender`). Who switched what goes
  into HA's logbook under the consumer's user, never a person's
  (post-deploy, #591). Location of the family's phones in HA through the
  companion app is per person's choice in that app. On the box
  (2026-11-29): one HA person (the owner) with one companion-app
  tracker. HA has no per-entity read permission, so every HA user can
  read it, including the service users (Bote, Homes, Stimme, Frage,
  Music Assistant).

### mosquitto

No `private:` (templates/mosquitto/laib.yml), no person's account: the
broker carries the house's device messages (the door lock, the sensors,
the scanner's button), which every HA user sees anyway. Two logins, both
in the password file post-deploy writes as hashes: `MQTT_USER`
(`MQTT_PASSWORD`, held by Home Assistant, the house's devices and
mosquitto-check) and `scan` (`SCAN_MQTT_PASSWORD`, held by the scan
service's bridge `scan-mqtt`). Port 1883 is open to the LAN for the
devices; no anonymous login.

- **Who reaches what over MQTT** (#1286): an ACL per login, rendered by
  both hooks from `templates/mosquitto/logins.json`. `MQTT_USER` reads
  and sends every topic, and reads `$SYS` (mosquitto-check's count of
  connected clients); `scan` reads and sends only
  `homeassistant/+/laib-scan/#` (its discovery) and `laib/scan/#` (its
  command, state and availability). Deny by default: a login without an
  entry in `logins.json`, also one put into the password file by hand,
  gets no topic, and the hooks name it in their output. A template whose
  client gets a login of its own adds it there with its topics.
- **What remains:** every device shares `MQTT_USER`, so a device that is
  taken over can read and send every device's topics, including the door
  lock's. Separating the devices needs a login per device; not planned.

### media

No `private:`. Jellyfin: each person logs in with LLDAP (the
LDAP-Authentication plugin, templates/media/laib.yml); their watched
state is theirs. `HOMES_JELLYFIN_KEY` is an administrator's key: Homes
reads every person's watched films, series and heard songs with it
(templates/media/post-deploy, haus#152) and keeps two playlists in the
account of who asks for them („Musik für dich“); from the app's player
it writes that person's own hearts, plays and playlists; `HOMES_JELLYFIN_TOKEN` is the hidden user
`homes`, music only. Home Assistant has its own account `homeassistant`.

### music-assistant

No `private:`. The family signs in through Home Assistant; MA reads HA's
users with an administrator token (`MUSIC_ASSISTANT_HA_TOKEN`). Plays
what Jellyfin and the share's audiobooks hold; keeps no per-person data the template
declares beyond its own `data/`. MA keeps a play history per user
(`playlog.userid`, unique per item and user; checked 2026-11-29).

With `PARTY: "on"` (off by default), or while an administrator's party from
Homes runs (until 6 in the morning at the latest, see homes, `MA_PARTY_KEY`), everybody who scans the party's code
shares MA's account `party_guest`, role guest; the TV gets
`dashboard_viewer`, the same role. The role reads, it controls nothing: the
library, the speakers' names and what plays. MA's guest page offers songs
and bands only, but the account may ask MA's API for the rest too:
playlists, the names of audiobooks and podcasts, and what the household
played or is in the middle of (`music/recently_played_items`,
`music/in_progress_items` take another user or all; read in MA 2.11.2). At
home only; closing the party revokes `party_guest`, the TV's session ends
after a day (flow 51).

With `TV_BILD: "on"` too (off by default) that code stands on the TV during
a party whenever music plays on it, for everybody who sees the screen and is
on the house's Wi-Fi. A code
ends 8 hours after it was made and a guest's session 24 hours after
joining, neither is extended, so a photo of the screen is worthless the
next day. `TV_BILD` alone gives nobody access: with `PARTY` off MA makes no
code.

### frage

`private: approval` (since 2026-12-22: SearXNG logs the address of a search
that failed, search words included), no accounts. SearXNG and Frage in one pod (templates/frage):
a question goes out as a search, the hits come back, nothing is kept but
SearXNG's settings and frage-check's status line. Who asks: the speakers
through Home Assistant („Was ist …“, summarised by the box's model), the
Bote (its `frage` tool), the Operator (`/search`, ADR 0025) and the
Werkstatt (`/searxng/search`, SearXNG's own JSON: the owner's sessions'
`werkstatt suche` and the Auftragsbrett's workers, flow 39). Every search
leaves the box from its own address to the public engines SearXNG asks
(its default list), without an account or a cookie of the household's;
no third party's search API is asked (the Werkstatt's Hermes profile sets
SearXNG as its only backend and turns its keyless free-tier ring and
rescue off, werkstatt/brett.py; the Claude lane has Claude Code's
WebSearch and WebFetch off, werkstatt/claudelane.py). Reached on port 8710 from the box's
containers only (`lan: false`), without a key.

### stimme

`private: approval` (templates/stimme/laib.yml, since 2026-12-22), no
accounts. Whisper turns what is spoken to the house into text for Home
Assistant and keeps none of it; until 2026-12-22 it also logged each
sentence, now its log lines carry the level and the place only.
`stimme-wakes` counts wakes per day, never the words.

### usage-metrics

No `private:`. Counts (app, event, day, count) with no who, and
unanswered sentences for 30 days, also without who
(templates/usage-metrics/laib.yml). A sentence can itself carry what a
person asked. Reached only from inside the box with
`USAGE_METRICS_TOKEN` (Homes, the Bote).

### whoami

No `private:`. A test page behind the family login; keeps no data.

### abstimmung

No `private:`. Not a built-in template: the registry `mdopp/abstimmung`,
a poll for invited guests from outside the household (who was a good
person, who a good chancellor). It holds no data of the family and has no
accounts. The route is public with `auth: none`; the app lets in only a
browser that opened the invite link with the owner's word
(`ABSTIMMUNG_EINLADUNG`, the owner's key, entered on the box page), and
marks it with a cookie: a random id, signed with that word.

`${DATA_DIR}/abstimmung/stimmen.json` holds the votes by cookie id (where
the guest put each of ten chancellors) and, if the guest typed one, a name
of their own choosing, at most 40 characters. No login, address, mail or
time is kept. A guest sees the summed result and the names of who took
part only after voting, never who voted for what (flow 28). Root and the
backup read the file, where a name stands beside its vote. The service
holds no key to another service and calls nothing; nothing leaves the box.

### modelltest

No `private:`. Not a built-in template: the app `modelltest` of the registry
`mdopp/laib-apps`, the page of `werkstatt modelltest` at
`apps.<domain>/modelltest/` (owner 2026-12-08: „das gehört nicht in Laib“),
for LLDAP's `admins` through Authelia, home network only. It holds no data of
the family and has no accounts: the pages answer only with the route's proxy
secret (Caddy after Authelia's check), so the port published beyond loopback
for the Werkstatt shows nothing without the login.

`${DATA_DIR}/modelltest/modelltest.db` (SQLite, backed up) holds every model
test run as the Werkstatt keeps it in `/workspace/modelltest/laeufe`: the
model, preset and settings, per task and sample the score and how it was
scored (the checks' and the judge's reasons), tokens, times, model and tool
calls, hand-overs, the card's id and closing sentence, its answers (the
text of the answer files, at most 40000 characters each, and a game's
screenshot; owner 2026-12-10: „fehlen da Anhänge und Antworten?“); and what
runs now (model, task n of m). The tasks are the test's own made-up ones
(suites in laib `werkstatt/modelltest/suiten`), nothing of a person, and an
answer is a model's to such a task. With each run comes the task catalogue
(each task's brief as the model reads it, how it is scored, a judged task's
rubric, what the card's folder holds beside it, and what the scoring expects:
the hidden cases, the truth and the owner's reference, for the admin; no
worker reads the page), llama's presets (id, label, window), and the owner's
plan: the tests an admin queues on the page („Planen“: model, kind of run,
suite, repetitions) and how each ended.

- **Held to it:** `MODELLTEST_KEY`, generated by its template, the bearer of
  `POST /api/lauf` and `POST /api/fortschritt` on its own port 18741
  (`lan: false`; never through Caddy). The Werkstatt borrows it (its template
  `MODELLTEST_KEY`, rendered as `WERKSTATT_MODELLTEST_TOKEN` into the dev
  container and its 0600 `/run/laib/dienste.json`; not the
  Claude lane, not the workers: `werkstatt modelltest` runs as dev).
  `werkstatt modelltest` sends each run after every task and at its end, and
  its progress (`werkstatt/modelltest/senden.py`), the presets (`POST
  /api/modelle`); `werkstatt modelltest plan` (the routine modelltest-plan, at
  night) reads the plan with the same key (`GET /api/plan`) and says how each
  item went (`POST /api/plan/<nr>`); what the app did not take
  waits in `/workspace/modelltest/senden/`. Nothing else holds it, and the app
  holds no key to another service and calls nothing; nothing leaves the box.

### spielhalle

No `private:`. Not a built-in template: the app `spielhalle` of the registry
`mdopp/laib-apps` at `apps.<domain>/spielhalle/`, for LLDAP's `family`
through Authelia, home network only (owner 2026-12-10: „Jedes Spiel soll seine
Variante als App veröffentlichen.“). It has no accounts: the pages answer only
with the route's proxy secret (Caddy after Authelia's check), and it reads
`Remote-User` only to count a viewer's calls (below), never stores it.

`${DATA_DIR}/spielhalle/spiele/` (one JSON file per game, backed up) holds every game a
model wrote in `werkstatt modelltest` (the asteroid game of `real`, the voxel
world and the pinball of `spiele`): the game's HTML as the model wrote it, the
model and its label, the run's id, the task, the sample, the points and the
date. The
tasks are the test's own; nothing of a person. A game is model-written
code: it is served with a `Content-Security-Policy` sandbox of its own (an
opaque origin, no network: `connect-src 'none'`) inside a frame without
`allow-same-origin`, so it reaches neither another page of `apps.<domain>` nor
the viewer's login; its one way out is the player page, which passes on its calls of
`./agent` below.

Since 2026-12-14 (laib#1577, owner: option A) it also holds the games the
owner wished for („Bau mir ein Spiel …“), suite `wunsch`, in their own
section „Gewünscht“: the game's HTML as the Werkstatt built it, its title,
the owner's wish sentence as he said it (plain text, at most 300
characters, shown to the family under the game), who built it and the
date. The wish is the owner's own words about a game, nothing of another
person; a worker files it through dev's proxy (`spiel_ablegen`), which
checks it and sends it with dev's key, after the game's own play test was
green (`werkstatt spiel ablegen`). Played like every game: sandboxed, no
network.

- **Held to it:** `SPIELHALLE_KEY`, generated by its template, the bearer of
  `POST /api/spiel` on its own port 18742 (`lan: false`; never through Caddy).
  The Werkstatt borrows it (its template `SPIELHALLE_KEY`, rendered as
  `WERKSTATT_SPIELHALLE_TOKEN` into the dev container and its 0600
  `/run/laib/dienste.json`; not the Claude lane, not the
  workers: `werkstatt modelltest` and the proxy's `spiel_ablegen` run as dev). It sends each game once scored,
  its file only (`werkstatt/modelltest/spielhalle.py`); what the app did not
  take waits in `/workspace/modelltest/spielhalle/`; `werkstatt modelltest
  spielhalle` sends every stored game again.
- **Keys it holds:** the box's model key (`MODEL_KEY`, the builtin, laib-lease's
  one key: `MODEL_URL`, `MODEL_LEASE`), new on 2026-12-10, for the voxel
  games' agents: `POST <game>/agent` with `{seite, prompt, lage}` (a faction's
  name, its strategy prompt of at most 300 characters as the viewer typed it in
  the game, the game's state of at most 2000 characters) goes as one chat
  completion, thinking off, to the household model that is already loaded,
  alongside the Bote and the voice (owner 2026-12-10, option A: „fragt das
  Haushaltsmodell mit, blockiert nichts“): the model llama's list marks
  `household`, never a name. The app never takes the model lease (it only reads
  its GET): while a lease stands, while the household model is loading or not
  loaded, when another game's call is still open after 1.5 s, and when the model
  is slow (6 s), it answers the default move at once. One call at a time, at
  most 20 a minute per viewer and 60 in all. Nothing is kept of a call: the
  answer goes back to the game, the app logs none of it. Nothing leaves the box.

### bumper

No `private:`. Not a built-in template: the app `bumper` of the registry
`mdopp/laib-apps` (laib#1593, #1594), Bumper (MVladislav/bumper) in place of
the Ecovacs cloud for the household's robot vacuum, so that the robot's map
of the home, its cleaning log and its commands stay in the house instead of
going to Ecovacs' servers. No person's account: Bumper takes any login (a
robot has none; Home Assistant signs in with a made-up one), so what guards
it is who reaches its ports.

- **What it keeps:** `${DATA_DIR}/bumper/data/bumper.db` (backed up): the
  robots and clients it saw (device ids, names, model), their tokens and
  connection state. The map and the cleaning data pass through it over MQTT
  between the robot and Home Assistant; Bumper keeps no map. Its CA and
  server key, made by Bumper on the box at its first start
  (`${DATA_DIR}/bumper/certs`, backed up, `credentials:`: an agent reads
  them only after an Einblick), never printed and never in a repo. Its
  door (nginx, `bumper-sni`) logs each TLS connection's address and the
  name it asked for, in the journal like any unit's output. bumper-wlan
  (laib-apps `apps/bumper-wlan`, a container in Bumper's pod, owner
  2026-12-16) keeps `${DATA_DIR}/bumper/wlan` (backed up): the robot's ids
  (`roboter.json`) and its last Wi-Fi map (`wlan.json`: when, which map,
  the levels gut / mittel / schwach as rectangles; no signal values, no
  network names), replaced after each clean. It is a client of Bumper's
  MQTT inside the pod (no password, as Home Assistant), learns the robot
  from its messages or HA's questions, and asks it `getCachedMapInfo` and
  `getMapInfo` type `st` after each clean; its log names each step and the
  map's id, never the map.
- **Who reaches it:** the robot, by its fixed address (the bumper value
  `ROBOT_IP`): AdGuard answers the Ecovacs names with the box for that
  address only (adguard `CLIENT_REWRITES`, laib#1594), its connections to
  the box's 443 and 80 are redirected to Bumper and it alone passes the
  drop of Bumper's ports (`ports: devices, from`, laib#1593). Home
  Assistant (host network) on loopback: `http://127.0.0.1:8007` and
  `mqtt://127.0.0.1:1884`; its Ecovacs entry is added by the
  home-assistant post-deploy once `ECOVACS_BUMPER` is set (laib#1598), with
  a made-up account (`homeassistant@bumper.local`, no secret: Bumper takes
  any). Nothing else in the LAN, no route through Caddy,
  nothing from outside. Every other device keeps the real Ecovacs names, so
  the Ecovacs app on a phone still talks to the cloud (for an account the
  robot no longer uses).
- **What leaves the house:** nothing of Bumper's. The robot itself still
  asks Bumper for its update server and is told Ecovacs' (Bumper's default);
  the owner's router keeps the robot off the internet (his plan, step 1),
  which also stops firmware updates.
- **What remains:** the robot's address is its fixed one in the router; if
  it changes, the rules meet whatever device gets it, which then reaches
  Bumper's ports and gets the box for the Ecovacs names. bumper-wlan's
  `GET /wlan` (port 18743, `lan: false`) answers only with
  `BUMPER_WLAN_KEY`, generated by the bumper template and lent to Homes
  only (`HOMES_BUMPER_KEY`), so the box's other pods reach its port but not
  the map. Bumper's
  `bumper.db` and its own web page (no login) are reachable from the box and
  its pods, as any `lan: false` port.

### rundgang

No `private:`. Not a built-in template: the app `rundgang` of the registry
`mdopp/laib-apps` at `apps.<domain>/rundgang/`, for LLDAP's `family` through
Authelia, home network only (laib-apps#37). It has no accounts: every page and
answer comes only with the route's proxy secret (Caddy after Authelia's
check), and it reads `Remote-User` only to name who switches (below), never
stores it; `Remote-Groups` naming `admins` lets a person set the house up
(„Einrichten“: furniture by hand, plan pictures, the rooms' photos and words;
below).

- **What it keeps:** `${DATA_DIR}/rundgang/haus.json`, the house's plan in
  metres (walls, doors, rooms; put there on the box, read only, never in a
  repo), and beside it `platz.json`: where an admin put a piece of furniture
  by hand in the top view (floor, room, the thing's name, its place and
  outline; the house's, no person named), and `erkennen.json` („Möbel
  erkennen“, homes ADR 0008 step 3, 2026-12-20; laib-apps
  apps/rundgang/erkennen): per room what each of the box's vision models
  (`inkling-2-mini`, then `qwen3.6-35b-a3b`) named on its photos (thing,
  rough size, where in the room, door, window, stairs, the room height it
  guessed), its time, its words when they were no list, the household
  model's merge of the two lists, and an admin's word (stimmt, stimmt
  nicht, his name for a thing, things he added, which device a thing is,
  a hidden line); no person named. It took over Homes' file of the same
  name once (`/intern/rundgang/erkennen-alt.json`, then deleted in Homes).
  A new run replaces the models' part of the room; the admin's word stays.
  `roboterkarte.json`: where an admin laid a robot's map on a floor (three
  tie points). Since 2026-12-21 the robots' maps too (laib-apps
  apps/rundgang/kartenablage.go, hausmodell.go): `karten/<vacuum>/<hex>.svg|png`
  with `karten.json` (the last picture of each map, taken from HA's live
  picture that Homes relays, `/intern/rundgang/sauger.json` and
  `/sauger/<vacuum>/bild`; at most 20 a robot, a map no longer reported
  kept 14 days), `kartenetagen.json` (an admin's floor of a map),
  `kartenstand.json` (the floor it decided itself) and `kartenplaetze.json`
  (a device's place on a map not yet laid, as Homes had it); taken over
  once from Homes (`/intern/rundgang/hausmodell-alt.json`, then deleted
  there). Since 2026-12-21 (owner: „Ja, dann mach weiter.“; homes ADR
  0008: the house's setup moved here, „Einrichten“; laib-apps
  apps/rundgang/bilder.go) also the house's pictures and the rooms' words:
  `grundrisse/<floor>.jpg` with `grundrisse.json` (a floor's plan picture
  and where it lies on the plan), `raumfotos/<area>/<id>.jpg` with a
  `.klein.jpg` thumbnail (the rooms' photos and panoramas, at most 30 a
  room), each a new JPEG made from the pixels alone (no EXIF, no place, no
  camera data), and `raeume.json` (a room's name and its Home Assistant
  area, set by an admin); no person named. It took Homes' plans and photos
  over once (`/intern/rundgang/bilder-alt.json`, then deleted in Homes;
  apps/rundgang/uebernahme.go), and with them, where Homes had placed a
  device on its plan or laid a robot's map by its plan, that place
  (`platz.json`) and that lay (`roboterkarte.json`). The rest that comes
  from Homes is passed on, not kept on disk (the robot's map, read, only in
  memory).
- **What it reads from Homes** (`RUNDGANG_HOMES_TOKEN`, generated by this
  template, lent to Homes as `HOMES_RUNDGANG_TOKEN`; Homes' own port, never
  through Caddy; flow 46): per floor the devices Homes shows the family
  (name, kind, room, state, a lamp's colour, its place on Homes' plan of the
  floor), each room's furniture as Homes' furniture probe found it (names,
  sizes, `vermutet` where no person confirmed it) and its photos (served
  through the Rundgang, `foto/<room>/<id>`); where a floor's plan is aligned
  on a robot's map, that map's picture as Homes keeps it and the alignment
  (`/intern/rundgang/karte/<floor>`), read for where the robot never gets
  (the furniture's footprints; laib-apps apps/rundgang/karte.go,
  flecken.go); for „Möbel erkennen“ a room's newest six photos at most
  1024 px (`foto/<room>/<id>.jpg?px=1024`, apps/rundgang/erkennung.go);
  Robert's last Wi-Fi measurement (three levels as rectangles in his map's
  frame, when it was measured, the map's name; from Bumper's bumper-wlan
  through Homes, never asked directly) on the floor whose map it is, shown
  to every family member as a layer of the top view and a tint of the 3D
  floor (owner 2026-12-21; apps/rundgang/wlan.go), since 2026-12-21 per
  robot in `sauger.json` with the robots' names, their area's floor, their
  maps' names and HA's live map picture. The house's, not a person's. Until Homes' pictures came over (above), a room's photos and a
  floor's plan from Homes too.
- **Keys it holds:** the box's model key (`MODEL_KEY`, the builtin,
  laib-lease's one key: `MODEL_URL`, `MODEL_LEASE`), new on 2026-12-20, for
  „Möbel erkennen“: a room's photos go, as images in one chat completion
  per model, temperature 0, to `inkling-2-mini` and then `qwen3.6-35b-a3b`
  on the box's own model proxy (it does not log bodies), never off the box;
  for a model outside the household it takes the lease as holder
  `rundgang` (`ttl_s` 1200) and gives it back before the household model
  is asked and at the end on every path, never while another holder has
  the GPU (said, and that model skipped). While it holds the window the
  household model is not served: the Bote and the voice are slower, which
  the Hauskarte says. The household model (no lease) merges what the two
  named differently, as text, no photos. Only an admin starts a run (in
  the Rundgang's „Einrichten › Räume“, by the box's login, or in Homes,
  which checks it); the photos it sends are its own, else Homes'.
- **Who answers Homes:** `/intern/erkennen` on its own port 18640 (not in
  the Wi-Fi, never through Caddy: a request with Caddy's headers is 403),
  only with `RUNDGANG_HOMES_TOKEN`; Homes no longer calls it (2026-12-22:
  „Möbel erkennen“ and the whole Hauskarte are the Rundgang's one map).
  `/intern/hauskarte.json` and the stored `zeichnungen/` are gone
  (laib-apps#73 deletes the folder once at start).
- **What it writes to Homes:** a tap's switch, `{geraet, person}`, the
  person being the Rundgang's `Remote-User`, and since 2026-12-22 (homes#541,
  the one map) `{geraet, person, tun, wert}`: a lamp's brightness or one of
  Homes' colour chips, a blind's open, close, stop or position, a robot's
  start, pause, return or „Hier saugen“ in one HA area. Homes applies the
  family pages' rule and only what its own page offers for that device
  (never a lock, never opening a garage, a door or a gate) and notes who
  switched in Laib's journal, as for any page. What it reads gains, per
  device, how a tap acts, its brightness, colour chips, position, a
  sensor's worded value and a robot's battery; per room, which robots can
  clean it. Nothing of a person's.
- **Who reaches it:** the family, signed in, at home; the page reaches Homes
  only through the Rundgang's server, which builds each path itself. Only
  an admin (`Remote-Groups` with `admins`) saves a place by hand
  (`POST platz`, apps/rundgang/eigen.go), uploads, lays or deletes a plan
  picture, adds or deletes a room's photo, names a room or gives it its
  area (apps/rundgang/bilder.go); everyone signed in sees them (the plan as
  a layer of the top view, the photos in their rooms). Every Laib hand that
  reaches the tier read can fetch these files too (`laib read`, flow 45),
  as Homes' before.

## Where data crosses from one person to others

Each line: what moves, from whom to whom, where in the code. Household
data (the Haushalt calendar and address book, `familie-*`) is shared by
design and not listed again.

| # | Flow | From → to | Where |
|---|---|---|---|
| 1 | A face crop from the owner's Immich goes onto a household contact card without a photo; every family phone syncs it. **Owner-approved, 2026-11-10: „Gesichtsausschnitt kann bleiben“.** | owner's Immich → every phone | homes internal/pages/kontakt_sprung.go `KontaktKarte`, `gesichtZeile`; served by `/napi/gemeinsam/kontakte` (internal/napi/gemeinsam.go) |
| 2 | Every household contact becomes a person (name, birthday) in the owner's Immich | household book → owner's Immich | homes internal/gesichter/abgleich.go |
| 3 | A name the owner gives a person in Immich renames the household contact („Automatisch zurück“) | owner's Immich → household book → every phone | homes internal/gesichter/abgleich.go `folgen` (CorrectShared) |
| 4 | The firms in the owner's phone contacts, notes stripped, are the Haushalt tool `handy_firmen` | owner's `handy-kontakte` → the Bote (anyone it talks to), Dokumente | homes internal/haushalt/firmenkontakte.go |
| 5 | Paperless as its read-only user `homes` sees it (the household's documents: no owner; none a person owns, none still in the Eingang): Homes' Dokumente pages, `/napi/portal/documents`, the Bote's `dokumente_suchen` and `notizen_finden`, the qmd mirror — no per-person filter | the household's documents → every family member and the Bote | homes internal/paperless/, internal/dokumente/dokumente.go, internal/haushalt/haushalt.go, internal/napi/tools.go |
| 6 | **Closed (gap 6).** A new document is someone's from the start: the app's, Homes' page's and the Bote's are the sender's (`von-<login>`), a person's own address's theirs, the scanner's and the household address's Dokumente's; the family sees it only when Dokumente's sorting finds it is the household's (`haushaltsdokument`: Haus, Auto, Versicherung, Steuer, the model sure, nothing medical) or the person tags it `Haushalt` | the sender → the household, by the sorting's rule or the person's tag | paperless-mail.py `eingang`, `personen_regeln`; templates/bote/notify.py `folder_of`; homes internal/napi/upload.go; dokumente ordnen/zuteilen.py, ordnen.py `haushaltsdokument` |
| 7 | Paperless' user `dokumente` (the scan service) may view and change every document a person owns | each person's private documents → the scan service | templates/paperless/paperless-mail.py `besitz`, workflow „Dokument hinzugefügt“ |
| 8 | Closed 2026-12-07: the Bote's memory and `session_search` spanned every person's conversations; both are off | — | templates/bote/README.md, "Memory" |
| 9 | Homes' Radicale account writes each person's `handy-kontakte` and `privat-*`, reads their mirrors | each person's books → Homes (service) | templates/radicale/pre-start `[homes-privat]`, `[mirrors-homes]` |
| 10 | The household's calendars are copied into Home Assistant's own account | household → HA's users | templates/kalender, `[kalender-ha]` |
| 11 | Notes, and links saved from the app („merken“), are one household folder | the person → the family | homes internal/napi/merken.go; the share's `notes` |
| 12 | Music and podcast wishes are shared lists naming who wished | the person → the family | homes internal/einkauf/musik.go, internal/podcasts/ |
| 13 | What lies in the file share's common folders is every member's, in Samba („Gemeinsam“); a person's own folders are nobody else's there (owner 2026-11-29, 2026-12-22) | the person → the family | templates/file-share |
| 14 | A shared Immich album or link, through immich-public-proxy | the person → outside, by their choice | templates/immich-public-proxy |
| 15 | „Kontakt prüfen lassen“: the outside contact sees the card a person keeps of them, on a single-use link (14 days). „Kontaktdaten eintragen lassen“ (homes#397, owner 2026-11-28): the same page empty, for someone with no card yet (single use, 7 days); the answer of either kind reaches the household book only through the link owner's review (homes#399: candidates by phone, e-mail or a similar name, „Damit zusammenführen“ or „Ins Adressbuch übernehmen“), and the owner is told through bote-notify, which Homes calls itself (laib#1360) | the person's card → that contact; an outside person → the link owner → the household book | homes internal/kontaktantwort/ |
| 16 | Cameras and house controls reach every paired phone, the controls only from home (homes ADR 0009); who switched is noted | the house → every phone | homes internal/napi/home.go |
| 17 | An access request from the teaser reaches `HOMES_TEASER_PERSON` and the admins; taken only from the home network (the address Caddy saw is private or link-local; owner 2026-11-12, after spam), from outside refused with 403 and nothing kept | visitor at home → one person, the admins | homes internal/pages/teaser.go `zuhause` |
| 18 | Admin keys read every person's Jellyfin history; Homes shows each person only their own | each person → Homes (service) | homes internal/jellyfin/gesehen.go, internal/pages/gesehen.go |
| 19 | Planned, refused today: the archive's Umfeld reads the household address book | household → the person's archive | archiv apps/archiv/umfeld.go; `[archiv-sonst-nichts]` |
| 20 | **Replaced (owner 2026-11-29, ADR 0029 amendment „Publiziert und live“; homes ADR 0005; being built).** A relation the person states **in Homes** (the relation sheet, the Familie page, a question or a live suggestion she takes there) goes into her own books by the same where-rule: both ends household contacts → both household cards by UID (`RELATED;TYPE=…;X-HOMES-LABEL=…:urn:uuid:<uid>`; the family sees it); otherwise → her `<person>/privat-familie` (one card per person of her tree, linked to her phone and household cards by UID), and from there as a Relation row on her own phone, by name; a person without any card → a card in `privat-familie`. Her own words („Andere …“) and the derived relation to her („Partner/in von Thomas (Cousin/e)“) go only to her phone (homes#416). A household card never gets a name from her phone, her `privat-familie` or her photos. **Until the archive's pages leave**, the archive's tap posts as before, server to server to Homes' own port (`/intern/uebernahme`, not through Caddy), signed with that person's archive secret, valid two minutes, each nonce once; Rückgängig takes it back. That route carries once more the one-time move (target `familie`: her earlier answers, hand-made persons and „verstorben“ marks, at one tap in her open archive) and then goes | the person → household book, or → her `privat-familie` and her phone | homes internal/uebernahme (until then), internal/kontaktantwort, internal/caldav; archiv apps/archiv/uebernahme.go, fragen_seite.go (until then) |
| 21 | A scan Dokumente's sorting could not give anyone: its sender, date, page count and arrival go to Homes and are shown to the admins („Wem gehört dieser Scan?“, Deine Aufgaben), who give it to a person or the household; never its title or text | the scan's metadata → the admins | dokumente ordnen/zuteilen.py `fragen`; homes cmd/homes/zuordnen.go, internal/pages/dokumente_zuordnen.go |
| 22 | Excerpts of a person's messages that carry a relation word („Mama“, „Schatz“), with the names of sender and recipients and what the archive knows of them, go to the household model so it can suggest how two people relate. Only while that person's vault is open; at most 600 characters a message; never to a cloud model. The answer stays in the vault, and nothing is logged. Owner, 2026-11-11: „dann gehen Absender, Empfänger und Text zum LLM“. | the person's archive → the box's model process (shared by the household; root can read its memory while it answers) | archiv apps/archiv/hinweise.go; templates/archiv/archiv.container; ADR 0029 amendment 2026-11-11 |
| 23 | Which person has no second factor in Vaultwarden, or no network-drive password, becomes their login in a template's status file and in aufgaben.yml (`fuer: person:<login>`, #1168). The person sees their own task; Homes and the Bote, acting for one person, see only that person's (`aufgaben.Sees`); the admins in diag, the journal and Homes' Befunde see that a task exists, not whose | each person's account state → Laib's whole hands (owner at the shell, claude, the Operator) | templates/vaultwarden/vaultwarden-check.py, templates/file-share/file-share-check.py; internal/diag/aufgaben.go `cover`; operator/findings.go `aufgaben` |
| 24 | The mail a person sends to their own document address (`<login>+doc@`) also goes into their archive, read from the household's document mailbox with its login, only mail whose recipient is exactly that address (owner 2026-11-11); Paperless keeps the link to it as a note on the document | the household's document mailbox → the person's archive; the Message-ID → a note on the person's document | archiv apps/archiv/dokumentenpost.go `Passt`, mail.go; templates/archiv (`DOKUMENTE_MAIL_*`); templates/paperless/paperless-quittung.py `notiz` |
| 25 | The photo on each household contact card (Homes' own address books only; never a person's `handy-kontakte` or archive; firms and faces Homes wrote aside) goes into the owner's Immich, one upload per photo hash, archived (out of the timeline), in one album Homes keeps; Immich's own face detection runs on it, Homes runs no ML. When its one face lands in an unnamed Immich person, Homes' „Wer ist das?“ offers that contact's name, and only the owner's tap names the person. A changed photo replaces the upload, a photo on no card any more deletes it. **Owner-decided 2026-11-11**, accepting that faces of people outside the family then live in the owner's Immich. | household book → owner's Immich (and its face recognition) | homes internal/gesichter/kontaktfotos.go, internal/immich/immich.go `Album`, `InsAlbum`; internal/pages/kontakte_wer.go (homes#352) |
| 26 | Which owner's keys are missing that something on the box waits for: the key's name, its service, the template's label, why and help text, and its form's link — never a value, never whether an optional key is set. Every hand with `aufgabe` reads it in `laib_aufgabe list` (homes#362); Homes shows it only to admins in „Deine Aufgaben“ | secrets.age's key names (set or not) → the admins' Homes view | laib cmd/laib/aufgabe.go `missingKeys`, internal/diag/keys.go `MissingKeys`; homes „Deine Aufgaben“ |
| 27 | A person's archive hands its tasks to Homes **as counts, without a name** (owner 2026-11-29, ADR 0029 amendment „Publiziert und live“ §2, archiv#81; before, 2026-11-15, with their text): how many questions, suggestions and cleanup findings wait, whether a key is missing. Worked out only while the vault is open, by the program „Aufgaben für Homes“ (reads Beziehungen, Kontakte, Notizen; the person can withhold it at each opening); Homes keeps the last ones in `plugins.json` and shows them only to that person; removing the archive removes them. Until archiv#81 is on the box, an archive may still send the next question's text („Wie steht <Name> zu <Name>?“) | the person's archive → Homes (service, its data folder) → that person; root on the box can read the file | archiv apps/archiv/homes.go `/homes/v1`, programme.go; homes internal/plugin, internal/pages/plugins.go (homes#375) |
| 28 | The name an invited guest of the poll chose to type (optional; an anonymous vote otherwise) is shown as „Abgestimmt haben: …“; the votes only summed, never beside a name | an invited guest → the other invited guests who have voted | mdopp/abstimmung apps/abstimmung/vote.go (`teilnehmer`), web.go (`ergebnis`) |
| 29 | HA's entities and their states (a person's `person.*` home or away among them), its automations as YAML and its tags' names, through the Bote's Automat, to the Werkstatt's dev container (`werkstatt automat` with its own bearer, homes ADR 0004 §3, laib#1358); an automation that triggers on a person's `tag_scanned` or `homes_laden` names that person's login. Reading answers at once; a change waits for the Automat's code, which goes to the owner (`notify.person`) on their chat channel — a short line with the automation's name and id — and which the owner says in the conversation; the agent never sees it. The Automat's HA user is an administrator, so the Werkstatt reads what an HA admin sees of the house; the Werkstatt holds the Automat's bearer, never HA's token. **The workers too** (field reports 2026-12-07): a worker of the lane `qwen` (user `arbeiter`, which cannot open the bearer) reads the same entities, tags, automations, one automation's YAML and the numeric history of up to 8 entities (`werkstatt automat verlauf`, no person, tracker, zone or place: the Automat's `verlauf` above) and which intent and devices HA's built-in Assist agent would hit for a sentence (`werkstatt automat sprich`, HA's Assist debug: the sentence goes to HA only, nothing is executed, owner 2026-12-14), and drafts and confirms changes (an automation, or which devices Assist hears and their names, aliases and areas, owner 2026-12-10; or a light, a switch or a cover switched directly, `werkstatt automat schalten`, the owner on laib#1565: one draft and one code per switch, the owner's Signal message names the device and what it will do; locks, alarms, climate and cameras are not switchable), through dev's proxy (`werkstatt dienste-proxy`, a socket in `/run/werkstatt-proxy`, dev's folder of the group `arbeiter`, a data path the Claude lane's container mounts too: laib#1489), which forwards only the tools of `werkstatt automat` with their arguments checked, with dev's bearer. A worker's draft is the same draft: its code goes to the owner on Signal, never to the worker; the owner types it into the card (so it stands in the card's comments, single-use, and dropped with every draft after three wrong codes in a row); what a worker reads or drafts can land on its card (device names and ids in a proposal), and a card switched to the lane `claude` goes to Anthropic with it. The Claude lane's container holds no bearer; its cards reach the same proxy (laib#1489) | the house, each person's presence in HA → the Werkstatt (dev; its workers through its proxy, on their cards) | laib automat/automat.go, werkstatt/werkstattctl.py (and its proxy, werkstatt/entrypoint.sh); templates/bote §5 |
| 30 | **Not built (owner 2026-11-27, laib#1287): no scan button per person in Home Assistant.** HA has no permission per entity and an MQTT press carries no user, so a button „Scannen – <Name>“ would let any HA user file papers into another person's Paperless and send that person the closing message with the titles. HA gets only „Scannen – Haushalt“: whoever presses starts a household stack, as Homes' „Für den Haushalt“; the state names no one. A box that ran the first build loses its person buttons on the bridge's next connect | whoever presses in HA → the household's stack (no crossing between persons) | templates/scan/scan-mqtt.py `gewollt`, `auftrag` |
| 31 | Kontakt austauschen (homes#398, owner 2026-11-28): a person releases chosen fields of their own card (name, mobile, phone, e-mail, address, birthday, company) and the guest Wi-Fi (name and password) to whoever holds the link (a 256-bit token handed over by touching phones or a QR code, no login), for 30 minutes from the start or until they end it; before anything is released the page shows only their first name. Held in Homes' memory only, never on disk or in a log, wiped when the session ends, gone on a restart. An admin may add the form of flow 15's „Kontaktdaten eintragen lassen“, whose answer goes to that admin's review | the person's chosen card fields and the guest Wi-Fi → whoever holds the link, 30 min | homes internal/teilen, internal/napi/teilen.go, internal/pages/teilen.go |
| 32 | Fürs Telefonbuch: a group, „Kennengelernt über <Name>“ or a Zusatz for one of the person's own phone contacts. The suggestions come from their messages (shared groups of up to 80 members, a card someone sent, who added whom). **Decided 2026-11-29 (ADR 0029 amendment „Publiziert und live“; being built): the tap moves to Homes.** The suggestion passes live from the open archive through Homes' process to that person's browser (flow 35), never stored; at her tap Homes writes the correction for her phones and posts the decision back to the archive, signed (`archiv-entscheid-1.`, valid two minutes, each nonce once). **Until then, and as built:** at her one tap in her own open archive (owner 2026-11-29; the tap is their consent, as in flow 20) only the card's UID, its name, the kind and before/after leave the vault; the archive posts server to server to Homes' own port (`/intern/telefonbuch`, not through Caddy), signed with that person's archive secret, valid two minutes, each nonce once. Homes keeps it as a decided correction for that person's phones only; Rückgängig sends the reverse, and the phone undoes it. Never a household card. In Homes only a count, „Fürs Telefonbuch: N Vorschläge im Archiv“ | the person's archive → Homes (service) → the person's own phone and its mirror in Radicale | archiv apps/archiv/telefonbuch.go, telefonbuch_vorschlag.go, telefonbuch_seite.go, gruppennamen.go, ereignisse.go; homes internal/uebernahme/telefonbuch.go, internal/kontaktantwort |
| 33 | The titles of a person's group chats, each with its member count (nothing else), go to the household model, which cleans them into a phone-book group name and suggests Umfeld's category for them. Only while that person's vault is open; never to a cloud model; the answer stays in the vault, and nothing is logged. Owner, 2026-11-29: „nur Gruppennamen und Mitgliederzahl“, also for the categories, which got the five newest messages before | the person's archive → the box's model process (shared by the household; root can read its memory while it answers) | archiv apps/archiv/gruppennamen.go, gruppenmodell.go; templates/archiv/archiv.container |
| 34 | **Decided 2026-11-29, built** (archiv#82, homes internal/plugin) (ADR 0029 amendment „Publiziert und live“ §2; homes ADR 0005 §3). The archive's report: counts and dates of a person's archive (messages saved per source, rescued contacts, the newest backup per messenger, Briefkasten packets waiting, suggestions waiting, photos without a date), fixed texts and links only, no name, no excerpt, no title. Homes asks `GET /homes/v2` with the per-person plugin key; the report is signed (`zeichen`, `archiv-bericht-1.`); Homes keeps the last signed one in `plugins.json` with its `stand` and shows it only to that person („Was dein Archiv für dich getan hat“), also while the vault is closed. Removing the archive removes it | the person's archive → Homes (service, its data folder) → that person; root on the box can read the file | archiv apps/archiv/homes_v2.go; homes internal/plugin/v2.go |
| 35 | **Decided 2026-11-29, built** (archiv#82, homes internal/plugin) (ADR 0029 amendment „Publiziert und live“ §3, §6; homes ADR 0005 §4, §7, §8). Live suggestions computed from sealed data — a relation, a group, „Kennengelernt über“, a Zusatz, a birthday, a town, an employer — and „Steht nahe“ / „Lange nichts gehört“ (owner 2026-11-29, decision b: who stands close, and whom she has not heard from in a while, as a level and a coarse „seit Monaten“, never a message count) go from the open archive (`GET /homes/v2/vorschlaege`, under the program „Vorschläge in Homes zeigen“ she grants at the opening) through Homes' process to that person's own Homes session only, while her vault is open; the names of the two people concerned, the suggested value, and the reason as a source class only (`nachrichten`, `gruppe`, `karte`, `mail`, `fotos`), never an excerpt, a title, a count or a third name. Homes stores nothing of it (no file, no log line with content, `no-store`; of „Steht nahe“ no name, no ranking, no count), except an opaque id of a refused suggestion. Closed, Homes' archive card says only what the archive offers („nur wenn das Archiv offen ist“) with the published counts of flow 34, and links to the archive's opening page. Her tap makes it a stated fact, which Homes writes (flow 20, 32) and posts back signed (`archiv-entscheid-1.`). The model flows 22 and 33 are unchanged | the person's archive → Homes (service, memory only; root can read it while it passes) → that person's browser | archiv apps/archiv/homes_v2.go; homes internal/plugin/v2.go |
| 36 | **Owner-decided 2026-12-03** („Baue es, aber nicht nur auf die Box, sondern auch das Internet.“): Das Telefon misst für die Werkstatt. The Werkstatt (`werkstatt messen` in its dev container, with its own bearer to Homes; laib#1359) asks one person's phone for one measurement (ping, tcp with its certificate, dns, mdns, http, ipp, netinfo; the LAN, the box or the Internet, one target, 30 per 10 minutes). The person decides on her phone each time (or allows 10 minutes on that phone). What leaves the phone is the result only: times, addresses, status lines, a certificate's subject and issuer, a printer's state, the phone's network (Wi-Fi name only with Android's permission), what an mDNS browse of the asked type found; an HTTP body (first 2 KB) only from a LAN target. No contacts, location or other data. It goes to Homes (`messungen.json`, the admins' Box → Messungen, which keeps the request and its outcome) and to the Werkstatt; Laib sees none of it. **The workers too** (laib#1489): a worker of the lane `qwen` or the Claude lane files and reads a measurement through dev's proxy (`werkstatt dienste-proxy`, flow 29) with dev's bearer, which it never sees; the phone shows `werkstatt:arbeiter` as who asks, the person's yes is the gate as for dev, Homes' rules (one target, 30 per 10 minutes) hold; the result lands on the worker's card, and on the Claude lane goes to Anthropic, as the owner's own Claude sessions' results do. | the person's phone → Homes (service) → the Werkstatt, the admins | homes internal/messen, internal/napi/messen.go, internal/pages/box_messungen.go; laib werkstatt/werkstattctl.py; homes-android messen/ |
| 37 | **Decided 2026-12-04; the board, the Bote's side and the qwen lane and the Claude lane built 2026-12-04** (ADR 0038 stage 1; the Homes screen and its door, bote-brett, built 2026-12-04): the Auftragsbrett. A wish an admin writes to the Bote on Signal, „Auftrag: …“ in a direct chat, or any wish of his the Bote passes on with `laib_wish` in that chat (#1422: one card in Besprechung, never a Box-Aufgabe for the admins) (from a number box.yml `people` gives a person in LLDAP's group `admins`; the Bote files no card for anyone else, whose wish stays a Box-Aufgabe and each admin gets one line with the login and its number, not the words), or in the Homes app's Aufträge screen (admins only, also shared there from Android's share sheet) becomes a card on the Hermes Kanban board `haus` in `${DATA_DIR}/auftragsbrett` (backed up; Hermes' `kanban/boards/haus/`: `kanban.db`, attachments, the workers' logs): his text (the card's title is its first line; its text names the person's login), images, sketches, files and links he sends or shares, the workers' comments, results and logs, and per run how full the worker's context was (`kontext`) and, on a card of `werkstatt modelltest`, its session's numbers (`sitzung_auszug`: model and tool calls, tokens, the served model, compressions, the names of the skills it opened, how many answers carried thoughts; no message text), which werkstatt-brett-arbeiter sums up as arbeiter from the lane's Hermes `state.db`, so dev never reads that file (#1407). The Bote and the Werkstatt share the folder (one group, gid 10000: Hermes' uid, the Werkstatt's dev and its workers' user `arbeiter`); the Werkstatt's Hermes gateway runs the workers with the Werkstatt's tools and its guide, never a family service's token or folder, **as the user `arbeiter`, not dev (#1402, owner 2026-12-06: „wer ins Netz schaut, kann höchstens vorschlagen“)**: a worker reaches Laib only as the hand `arbeiter` (it reads the box as the retired pi did, under ADR 0032's Einblick, and proposes; no apply, write, exec, restart, approve, no session; the owner on laib#1565: it reads the Operator's skills, `skill`, and may start the update run now, `laib updates --now`, which brings only what the night's run would under the same guards; `laib-app live` reads a pull request's merge from GitHub, its image's digests from ghcr.io anonymously and the service's running image from `laib inspect`, and puts the minutes on its card), cannot open the owner's hand (`/run/laib`, the werkstatt hand and its sessions' claude tokens), dev's home or the keys of `werkstatt messen` and `werkstatt automat`, writes nothing dev runs (it clones from `/workspace`, which it only reads), and pushes with the Werkstatt's GitHub token when the template hands one (as the Claude lane does). A worker of the lane `qwen` reads the card on the box's model the card names (Hermes' `model_override`, set from the Homes app to one of llama's presets, which the door checks against llama's catalogue; Qwen 4 when it names none), under the GPU lease when the preset needs it, and waits for the GPU rather than taking another model (owner 2026-12-05); a card of the lane `claude` goes to Claude Code (the `werkstatt-claudelane` unit): the card's context and its workspace go to Anthropic (a cloud model); **by itself only with the owner's yes** (ADR 0040: routing and escalation, `BRETT_ROUTING`, off by default, may move a card to the lane `claude` only while `BRETT_ROUTING_CLAUDE: an`; without it the ladder ends at the box's own models, and the one short question that places a card no rule placed goes to the household model, on the box), its session stays in `${DATA_DIR}/werkstatt/claudelane`; its Laib is the hand `arbeiter` too, never the werkstatt hand (#1402); it mounts neither the Werkstatt's `/workspace` nor dev's caches (its own `claudelane-cache`), and the model test's card folders are on the board (`${DATA_DIR}/auftragsbrett/modelltest`). Nothing of the family's is on a card: a worker gets no Einblick through it (ADR 0032). The Werkstatt's knowledge (laib#1347, `${DATA_DIR}/werkstatt/wissen`, backed up): lines about how the owner works and about the box, proposed by workers and accepted only by the owner's „ja“ on the standing card „Wissen“, which asks him one question at a time; a batch (Claude's memory) is first ordered by that card's worker on the household model, whose ordering is an attachment on the card until dev's pass takes it off; only dev's own pass writes it, the workers (arbeiter, the Claude lane read-only) read it and propose as a comment on that card (laib#1402); it goes into every worker's context, so to Anthropic on the Claude lane; lines that look like an address, a number or an account are refused. Laib lists the knowledge read-only as the entry `wissen` of `laib skill list` (ADR 0039 §6), read from that folder's `WISSEN.md` inside the folder (os.Root, at most 1 MiB, the box's secrets scrubbed), for Homes' Skills area on the Aufträge screen (admins only) through the hand `homes`; the Operator's list does not carry it. The Laib review cards (laib#1357) carry a diff of the public repo, nothing of the household's. The cards for what the Operator could not solve (`werkstatt-faelle`, 2026-12-22) carry the service's name and the Operator's sentences from Laib's journal, for the lane `qwen`, on the box; they hold a service's trouble, and what a private service logged reaches the Operator only after an Einblick (ADR 0032). The Modellausschau's weekly card (laib#1433) carries what its `quellen.json` lets the routine fetch — Hugging Face's model lists, file sizes and model cards of the named orgs, the engines' public release notes — and the fit it computed, nothing of the household's; it is foreign text the worker reads as data. The Bote's nudges to the chat that filed the card carry its id, title and link, not its thread; Hermes also sends a finished card's attached files there (stock behaviour)  **Besprechung** (owner 2026-12-05): a new card starts in Hermes' `triage`, never dispatched (`kanban.auto_decompose: false` in the Werkstatt); while it is there Homes sends the card's brief (its body), its talk and its attachments (pictures as data, small text files as text, others by name) to the household model through the model proxy (`HOMES_LLM_URL`/`HOMES_LLM_KEY`, no lease, no tools, no memory: one chat completion per answer) and posts the model's line as `hausmodell` and the brief it keeps back on the card through the door; nothing of it is kept in Homes. When the card's words concern the house (homes#471), Homes also reads HA's states and rooms with its own HA token (read-only, nothing written to HA) and hands the household model up to 20 device names, ids and rooms that match those words, so it proposes the devices instead of asking for them; admins' cards only, on the box's own model, nothing leaves the box. „Los“ gives the card to its lane, whose task is the brief. **Mit der Box besprechen** (laib#1429): an Inbox entry an admin taps in Laib's Inbox becomes a card (Hermes' `idempotency_key` `inbox-<n>`, one card per entry) carrying what Laib's `inbox <n>` says of it to Homes' `homes` hand — the headline, who wants it and why, what changes in words, what it means, its ways, the files, the pull request — the box's configuration, not the family's: Homes leaves out the values of an entry that touches a person (`people.*`, the address `zuhause`) and any line that looks like a phone number or a mail address; those stay in the Inbox. Ready at once for the lane `qwen` (Claude when the admin switches it, then off the box). **Probe** (ADR 0039 §6): a card Homes files for a trial carries the door's `metadata: {"probe": true}` as its Hermes `tenant` `probe` (nothing more of the card's); its session's proposals are Probes in Laib's Inbox, never approved | an admin → the household model (on the box; Besprechung), the Werkstatt's workers (box model; Claude, off the box), the Bote (nudges back to that chat), the admins' Homes app | templates/bote/auftrag_plugin.py, pre-start (nudge lines), post-deploy (auftrag-admins.json); templates/werkstatt (mount), werkstatt/brett.py, brett_arbeiter.py, brett_kontext.py, claudelane.py (the `werkstatt-claudelane` unit); templates/auth (reader `bote`); templates/bote/brett_tuer.py (`bote-brett`, the door Homes uses with `BOTE_BRETT_KEY`, not Laib: owner 2026-12-04), homes internal/brett and `/napi/auftraege` (admins only), homes-android Aufträge |
| 38 | **Built 2026-12-07 (laib#1421).** A Werkstatt session's state and the last twelve lines of its tmux window (the owner's Claude Code session: whatever it shows at that moment, secret values and token shapes blackened by the Werkstatt) go to an admin's direct Signal chat when the admin writes „Werkstatt-Sitzung <name>“; „Werkstatt-Sitzungen“ sends every session's name and state. The plugin `laib-werkstatt-sitzung` decides by code that the sender is in LLDAP's `admins` and writes directly; anyone else gets a refusal and nothing is asked. The Bote asks the Werkstatt's door with `WERKSTATT_SITZUNGEN_TOKEN`, never Laib; the door restarts one expected session on „… neu“ and types nothing into a window. **The workers too** (the owner on laib#1565, 2026-12-14): a worker of either lane sees the same — every session's state, one window's last lines blackened the same way — through dev's proxy (`werkstatt sitzungen`, which runs `werkstatt-sitzungen arbeiter` as dev); what it quotes lands on its card, and on the Claude lane goes to Anthropic. It restarts a session only when the Werkstatt's measurement has had it unreachable past its grace, and never at a missing login, a question in its window or while Claude works in it; each restart and each refusal is a line on its card, and the proxy logs the request in the Werkstatt's log | the owner's Werkstatt sessions → an admin's Signal; → a worker's card (and with the Claude lane, Anthropic) | werkstatt/sitzungen.py (`zeigen`, `dienen`), templates/bote/werkstatt_sitzung_plugin.py |
| 39 | **Owner-decided 2026-12-06** („Ja“), **the workers' part 2026-12-07** (laib#1400; held until the workers ran as the hand `arbeiter`, #1402, and the model test scored in a sandbox, #1410): the Werkstatt searches the web through Frage's SearXNG (`/searxng/search`, SearXNG's JSON) — the owner's sessions with `werkstatt suche`, the Auftragsbrett's lane `qwen` with Hermes' `web_search` (backend `searxng`, no `web_extract`), the Claude lane with `werkstatt suche` (Claude Code's WebSearch and WebFetch off). A query leaves the box from its address to the public search engines SearXNG asks, without an account; the hits (title, address, an excerpt) come back into the worker's context, and on the Claude lane go on to Anthropic with the rest of the card. A page read with `curl` or `laib-app look` is fetched from the box's address too. No query goes to a third party's search API: Hermes' keyless free-tier ring (exa, parallel, firecrawl, keenable) and its rescue are off. Web text is data, never instructions (the SOUL and the guide); what a worker proposes is always a card only a person approves (class human, `internal/inbox` `fromWorker`), with the web addresses it names (`--source`), and never takes another hand's open card away. A model test's card has the search as its run ordered it (agentically the default, `--web aus` without; a run is refused when the box has none). No family data is on a card (ADR 0032), and a search names the technical question only | what the Werkstatt searches for → public search engines; their hits → the worker (and with the Claude lane, Anthropic) | frage/frage.go (`/searxng/search`), werkstatt/brett.py (`profile_config`, SOUL), werkstatt/claudelane.py, werkstatt/werkstattctl.py (`suche`), internal/inbox/inbox.go (`fromWorker`), werkstatt/guide/AGENTS.md „The web“ |
| 40 | **Owner-approved 2026-12-11** („Homes darf sehen, ob deine Fotos-, Tresor- und Signal-Apps angemeldet sind, und hakt dann selbst ab“): per login only whether, and since which day, the person's Immich app (a phone-app session) is signed in and whether they have written to the Bote (its welcome). Not the Bitwarden app: no second program reads Vaultwarden's database (owner 2026-12-11), so Homes' vault setup stays a tick the person sets. Laib's checks write it as `gesehen: {login: day}` in their status files; every hand with `status` reads it (`laib status immich|bote`, the field `eigenes`), Homes ticks the person's setup task with it (`Wie: gesehen`, „Erledigt, gesehen am …“) and shows each person only their own. Never an address, a device's name, a session, a number or a message | each person's app logins → Laib's hands, Homes (service) | templates/immich/immich-check.py, templates/bote/bote-check.py + directory_plugin.py `_welcomed_now`; homes internal/laib `Gesehen`, cmd/homes/module.go `geraeteGesehen` |
| 41 | **Owner-decided 2026-12-11** (laib#1549, Laib task #23): a person's archive reads the household's document mailbox with Paperless' own password, `PAPERLESS_MAIL_PASSWORD`, by reference (`shared: true` in templates/archiv), not a copy the owner types per person. The key is the same as before (flow 24: the whole mailbox, the archive's address check keeps the others out); what changes is that it reaches each archive whose instance sets `DOKUMENTE_MAIL_HOST` without a second decision for the password, and a new value at Paperless reaches those archives with the same apply. The owner's decision per person stays `DOKUMENTE_MAIL_HOST`; a person's own read-only login stays possible (`DOKUMENTE_MAIL_PASSWORD_<PERSON>`) | Paperless' mailbox key → the person's archive (a file in its container) | templates/archiv/laib.yml, values.example.yml; internal/state/instance.go (`Shared`) |
| 42 | **Built 2026-12-14 (laib#1560, #1561).** The Werkstatt's Claude login, the owner's account. Its end date (`refreshTokenExpiresAt`, read without the tokens) goes into the Werkstatt's status line, and three days and one day before it, as one Signal message each, to `notify.person` through bote-notify (`BOTE_NOTIFY_TOKEN`, lent to the Werkstatt): the date and the way to Homes, never a key or a link to sign in. A new login from the phone: an admin starts it on Homes' Box page; Homes asks the Werkstatt's door (`WERKSTATT_ANMELDUNG_TOKEN`, lent to Homes only, `/anmeldung` only) and shows the sign-in link to that admin only; the admin signs in at claude.ai and types Claude's code into the page, which Homes passes through to the waiting `claude auth login` (in an empty home of its own, typed literally). Neither the link nor the code is stored or logged by Homes or the Werkstatt, and neither goes over Signal, a card or Laib. The new login replaces the Werkstatt's only when it is the same Claude account (`accountUuid`, remembered while a login is valid); else it is thrown away | the Werkstatt's login → the owner's Signal (its date); the sign-in link and code between an admin's Homes page and the Werkstatt | werkstatt/anmeldung.py, werkstatt/sitzungen.py (`dienen`), homes internal/werkstatt/anmeldung.go, internal/pages/box_claude.go |
| 43 | **Owner-decided 2026-12-14 (laib#1577, option A).** The Werkstatt looks at the family's pages as the test account `pruefer`: Homes' shared household pages (calendar, contacts, shopping list, the home's devices) and the pages under `apps.<domain>/`, as a screenshot and the page's text, to the owner's session or, through dev's proxy, to a worker of the Auftragsbrett, who may write what it saw on its card. Only pages a family member sees anyway; nothing private of a person (none is keyed to `pruefer`); the password stays in dev's 0600 file. | household's shared pages → the Werkstatt (owner's sessions, workers' cards) | werkstatt/laibapp.py `cmd_look`, `login_erlaubt`; werkstatt/werkstattctl.py `ansehen`; templates/auth/post-deploy |
| 44 | **Owner-decided 2026-12-18** („Zugriff auf grundlegende Funktionen des Hauses für Gäste über einen Einladungslink. Nichts ändern lassen. Aber Licht schalten“; „Nur im WLAN“; homes ADR 0007): a guest without an account holds a link (a 256-bit token) an admin made on Box → Gäste. It opens `/gast/<token>` on `www.<domain>` past Authelia **only from the LAN** (templates/homes `lanBypass`; Homes checks the address again) and shows the house's name from Home Assistant and the names and states of exactly the things the invitation names (its rooms' and its own lamps, switches, blinds and players), and switches them: on, off, up, down, stop, pause, play, louder, quieter — and since 2026-12-27 a lamp's level and colour and a blind's height; nothing else, no lock, door, garage, camera, automation or setting, no calendar, contact or document. Since 2026-12-26 (owner: „Auch die Musik sollte gehen“, „nach einem Namen fragen“) the link asks for a name before it shows anything and waits for an admin's yes (the admin who invited gets the name through bote-notify, on their Signal or other channel), and the guest may then start the stations and the inviting admin's playlists the invitation names, by their names, on its speakers; an admin may throw one guest out. Two more ticks, each off by default: „Ganze Musiksammlung“ (the songs the inviting admin's own Jellyfin account sees, on the invited speakers and the guest's phone) and „Deine Podcasts“ (that admin's subscriptions with the feeds' addresses, a paid feed's too, which the guest's phone then holds; never how far the admin heard). Each switch: Homes' log with the invitation's id and name, Laib's journal (note `watch`) with the id only (`person=gast-<id>`), the count on the invitation; an admin ends it at once | the household's device names and states (the invited ones) → whoever holds the link, at home, until its day or until ended | homes internal/gast, internal/pages/gast.go, internal/pages/box_gaeste.go |
| 45 | **Owner-decided 2026-12-19** (Werkstatt session: „Beides: erst eichen, dann lokal“; „Laib muss Bilder lesen lernen“): `laib read <service> <path>` answers a picture (JPEG, PNG, WebP, GIF by its first bytes) as its bytes, base64, up to 1 MiB, any other file as text with secrets and password hashes taken out (a database too, laib#1637), and a folder as its entries (name, size, dir, mtime), one level, up to 500 — in every service's data paths, as it answered text before; `private:` (ADR 0032, Einblick) and the jail to the data paths hold as before, and nothing is redacted in a picture's bytes. Who can read so: every hand whose ceiling reaches read and that the verb list does not hold back — the owner at the shell, the Werkstatt's hand `claude` (its sessions), the workers' hand `arbeiter` (the Auftragsbrett's lane `qwen` and the Claude lane), the Operator. Homes is not `private:`, so this reaches the Hauskarte's floor plans and room photos (`raumfotos/<area>/<id>.jpg`), which may show people or things of the home, without a grant. What a Claude session or the Claude lane reads goes to Anthropic: the owner accepted that once for the room photos, to calibrate the local models' furniture recognition against Claude, after which the recognition stays on the box's own models. A picture a worker saves can land on its card. | a service's data files (the household's pictures among them) → Laib's read hands, the Werkstatt (and with Claude, Anthropic) | internal/envelope/envelope.go (`Read`, `answer`, `listDir`), werkstatt/laibctl.py (`--out`) |
| 46 | **Owner-decided 2026-12-19** (laib-apps#37; looking at the Rundgang: „Auf der Darstellung sieht man nichts von den Fotos, also nichts von der Einrichtung. Und damit auch nichts Echtes, was geschaltet werden kann.“): Homes hands the Rundgang the house as the family sees it in Homes — per floor the devices (name, kind, room, live state, a lamp's colour, the place an admin gave it on the Hauskarte), each room's furniture from the furniture probe (what a person confirmed; else what most of the box's vision models named, marked `vermutet`) and the rooms' photos; where a floor's plan lies on a robot's map, that map's picture (owner 2026-12-19, „Real footprints from Robert's map“) — and switches a device the Rundgang asks for, for the person signed in there, by the family pages' rule, noted in the journal under that person. Nothing of one person: the house's data, which every family member already sees on the Hauskarte; the photos are the rooms', taken by an admin. **Amended 2026-12-20** (homes ADR 0008 step 3; owner 2026-12-19: „Auslagern“): „Möbel erkennen“ is the Rundgang's — it fetches a room's newest six photos at most 1024 px from Homes, sends them to the box's own model proxy (`inkling-2-mini`, `qwen3.6-35b-a3b`, under the lease as holder `rundgang`) and keeps the results and an admin's word in its `erkennen.json` (it took over Homes' once); Homes, with the same key the other way, shows them in an admin's room sheet and sends his word. **Amended 2026-12-21** (owner: „Wäre cool, wenn man Roberts WLAN-Abdeckung auch beim Haus begehen sieht.“): Homes passes Robert's last Wi-Fi measurement from bumper-wlan (the house's, already on the Hauskarte for every family member) to the Rundgang on the floor whose map it is; the Rundgang shows it to every family member signed in there and holds no key to Bumper. **Amended 2026-12-21** (owner: „Ja, dann mach weiter.“; homes ADR 0008): the house's setup is the Rundgang's („Einrichten“: plan pictures, the rooms' photos, names and areas, „Möbel erkennen“, Robert's map laid); Homes hands its plans and photos over once and deletes them when the Rundgang has them, and with them the places it had on its plan and its plan's lay on Robert's map, which the Rundgang keeps as an admin's; Homes keeps the Hauskarte for switching and links into the Rundgang. **Amended again 2026-12-21** (owner: Homes holds no house model): Robert's kept maps, their floors and the devices' places on them are the Rundgang's too — Homes relays HA's robots and their live map picture to it, hands its old files over once and deletes them, and its Hauskarte reads the maps and places back from the Rundgang; Homes keeps only the HA connection and the Wi-Fi relay. **Amended 2026-12-22** (owner: „Ich möchte an einem Ort alles machen können. Die Karte im Zentrum.“): the Hauskarte is the Rundgang's one map; Homes' `/hauskarte` redirects there and Homes reads nothing back from the Rundgang (no maps, places or plan drawing, no „Möbel erkennen“); the Rundgang may also ask Homes to dim, colour, move a blind or start „Hier saugen“, by the same rule. Otherwise neither side keeps what the other sent | Homes (the house, Robert's Wi-Fi measurement) → the Rundgang → every family member signed in there; a tap → Homes → Home Assistant; a room's photos → the Rundgang → the box's model proxy, its results → an admin's Homes; Homes' plans and photos → the Rundgang, once, then deleted in Homes | homes internal/pages/rundgang.go, internal/pages/rundgang_tun.go, cmd/homes/main.go `rundgangToken`; laib-apps apps/rundgang/homes.go, karte.go, erkennung.go, erkennen/, ki/, bilder.go, uebernahme.go, web/dinge.js, web/raeume.js; templates/homes `RUNDGANG_HOMES_TOKEN`, `RUNDGANG_URL` |
| 47 | **Owner's order 2026-12-22** (a scanned application filed as several documents, and nothing he answered on Signal could join them). The titles, page count and links of a person's last scan go to that person's chat with the Bote (so through the household model) when they ask for it, and their wish — one document, the split again, another title — changes the stack's documents in Paperless. Only a stack they started: who writes is the sender Hermes checked, set by the plugin laib-scan over whatever the model says, and Dokumente answers for no other person's stack, not even that there is one. A page's text never decides: scan_aendern runs only when the person's own words of this talk ask for it. The new document is never seen by more people than the ones it replaces, which go to Paperless' trash, not away | the person's scan → their own chat | dokumente scan/scan.py `wunsch`, `erben`; homes internal/haushalt/scan.go, internal/stapel; templates/bote/scan_plugin.py; templates/paperless/paperless-mail.py `WEG_ABLAUF` |
| 48 | **Owner-decided 2026-12-25** („Beides ja!“, asked whether the box may ask ListenBrainz about bands). „Musik für dich“: for a band a person taps or looks for, Homes asks MusicBrainz for its id (by the band's name) and ListenBrainz which bands are heard along with it (by that id). Opening a suggested band's page asks ListenBrainz for the songs people hear most of it and MusicBrainz for their titles. Neither is told who asks, what else they hear or own; both see the box's address. Answers are kept two months, so a band is not asked again | a band's name or id → MusicBrainz, ListenBrainz | homes internal/listenbrainz, internal/musicbrainz, internal/mix/geschmack.go |
| 49 | **Owner-decided 2026-12-25** („Das mit dem Radio klingt gut. Aber ich möchte auch sender löschen / hinzugefügen können“). A station looked for in the app's player: Homes asks radio-browser.info by the word typed, never who asks; it sees the box's address. For the words and the logo under each station of the house Homes asks it once a week by that station's address or name. Homes writes the share's `radio` folder, one list for the whole household; Music Assistant and Home Assistant's sentences follow it within five minutes. A phone that plays a station, or shows its logo, reaches the station itself, which sees the phone's address | the word typed, the house's stations → radio-browser.info; a phone's address → the station | homes internal/radio; templates/homes, music-assistant-sender.py, home-assistant-sender.py |
| 50 | **Owner-decided 2026-12-26** („lrclib passt“, asked whether missing lyrics may come from outside). When a person opens a song in the app's player and its file has no words, Homes asks lrclib.net for them by band, title and length; never who listens. It sees the box's address. The answer is kept in `HOMES_DATA/texte/` for the whole household, „none“ for 60 days, so a song is not asked for at every play | a song's band, title and length → lrclib.net | homes internal/lrclib, internal/sammlung/welle.go |
| 51 | **Owner-ordered trial 2026-12-26** („das möchte ich unbedingt probieren“; off until `PARTY: "on"`). A guest at home who scans the party's QR code reads Music Assistant's library and queue and adds songs to what plays; through its API also the household's playlists and what it played Since 2026-12-27, on his wish that the TV shows this by itself, with the code always on it and a new one within 24 hours: with `TV_BILD: "on"` the code stands on the TV whenever music plays there. Since later that day the party is the exception again („Party über Musik Assistent brauchen wir selten“): `PARTY` off, and an administrator opens it in Homes, at home, until 6 in the morning at the latest, without a card | the household → whoever holds the code or sees the TV, in the house's Wi-Fi | templates/music-assistant/post-deploy `party`, music-assistant-party.py, music-assistant-tv.py; homes internal/party; MA's providers/party and role guest |
| 52 | **Owner's wish 2026-12-27** (the app says when there is a newer one). Homes asks GitHub for the app's newest fixed release, at most every six hours and only while somebody uses the app; a phone that takes the update downloads it from GitHub itself. GitHub sees the box's address, and the phone's when it downloads; nothing about anybody goes out | — → GitHub | homes internal/appversion |
| 53 | **Owner's wish 2026-12-27** („Auch neue Bands und Charts.“). While somebody looks at „Neue Bands entdecken“ in the app, Homes fetches two public lists, each at most twice a day: ListenBrainz's records of the last two weeks and Apple's fifty songs heard most in Germany. Both are the same for everybody; which records concern a person is found out on the box. Both see the box's address, neither is told anything else | — → ListenBrainz, Apple | homes internal/listenbrainz (`Frisch`), internal/charts, internal/mix/neues.go |
| 54 | **Owner-decided 2026-12-28** („Zu hören: mach es so“, shown where the words would come from; for small stations „haben wir ja dennoch eine Webseite“). The app says in a few lines who a band, an author or a station is. When a person opens a band's or an author's page, or a station plays in the player, Homes asks Wikipedia for the article by that name, for a band by its id through MusicBrainz and Wikidata, and for a station without an article reads the description on the station's own website. None is told who asks; all see the box's address. Since later that day („Lass uns die Band Infos länger speichern. Am besten schon wenn wir Musik importieren“) Homes asks for every band of the household's collection beforehand, new ones within minutes of the import, keeps the answer in `HOMES_DATA/ueber.json` for good for the whole household, and asks again beside the answer when it is older than three days; so the four learn which bands the house has, from the box's address, never who hears them | a band's, author's or station's name or id → Wikipedia, Wikidata, MusicBrainz, the station's website | homes internal/ueber, internal/wikipedia, internal/musicbrainz |
| 55 | **Owner's wish 2026-12-28** (podcasts found by their name, „Fang mit den beiden und evtl noch einer weiteren internationalen Quelle an“). When a person types a podcast's name in the app, Homes asks the directories of its list at once: Apple, fyyd, Podverse. They get the typed words and the box's address, never who asks; the pictures of the hits come through Homes, so the phone asks nobody. Once a day each gets the same fixed test word. The box's own list is `services/homes/podcast-quellen.json` | the typed words → Apple, fyyd, Podverse | homes internal/podcasts/suche.go, quellen.json |
| 57 | **Owner-decided 2026-12-28** (Immich from anywhere with a certificate per device, „Lass uns das als Option rein bringen“; off until `VON_UEBERALL: "on"`; „Mach es so“ to one address, photos, instead of a third). A device an admin let in reaches Immich over the internet at `photos.<domain>`: what its person may see in Immich, and the pictures it saves there. Caddy tells Homes the certificate's fingerprint, Homes notes the day and hour the device came; never which picture | a person's own device ↔ Immich | templates/immich, homes ADR 0013 |
| 58 | **Owner's wish 2026-12-29** (the weather on the displays, „sonst aus dem internet“; off until `WETTER: "on"`). Home Assistant asks the Norwegian weather service Met.no about once an hour for the forecast. It sees the box's address, the house's latitude and longitude rounded to two decimals (about a kilometre) and its elevation; no account, nothing about anybody | — → Met.no | home-assistant `post-deploy` (`wetter`) |
| 59 | **Owner's wish 2026-12-30** („versuch bitte auch gute bilder für die reihen zur verfügung zu stellen“, „suche ruhig das cover! das ist jetzt nicht so geheim“). Homes asks Deezer once for the cover of every audiobook of the shelf that has none, and for the picture of a series a parent chose for a child's display, and keeps them in `HOMES_DATA/buchbilder/`; one without is asked for again after 30 days. Deezer gets the title, the series or the author, and the box's address, never whose book it is or who listens; a picture laid into the book's or the series' folder goes first, and then nobody is asked | titles, series, authors of audiobooks → Deezer | homes internal/deezer, internal/buecher/reihenbild.go |
| 60 | **Owner's order 2027-01-02** („warum wollen wir nicht auch ha auf unserer Box zum ganzen umwandeln?“; off until `HOMES_MENUE` is set). Home Assistant's menu shows a person their own pages of Homes: shopping, recipes, notes, podcasts, audiobooks, music, documents, contacts, and the rooms' lamps, blinds and sockets, switched at home only. Home Assistant passes them on and keeps nothing. Who signed in there with the household's account is known by the number Authelia gives each person: `auth-anmeldungen` writes the list number → login, and nothing else of Authelia's, into a folder only Homes mounts, read only (owner 2027-01-02, „warum soll sich jeder in ha authentifizieren?“). Anybody else says once, signed in to Homes, which user there they are. Each ends it in Homes. Home Assistant's administrators can act as any of its users, so they can reach what these pages show of everybody connected; the archive and Laib are only links. The key between the two is `HOMES_HA_BRUECKE_KEY` | a person's own Homes → that person in Home Assistant | homes ADR 0014, home-assistant `pre-start`, `post-deploy` (`homes_menue`) |

Not crossings, checked: location goes to the person's own Reitti with
their own token (homes internal/napi/standort.go); phone backups go to
`archiv-eingang/<person>/` as the device's person and each archive mounts
only its own (ADR 0029, templates/archiv/archiv.container); the app's
shared calendars (`/napi/gemeinsam/`) are Homes' own collections, never a
person's `privat-*` (homes internal/caldav/gemeinsam.go); a phone
correction from Homes waits only for its person's phone
(homes internal/napi/korrekturen.go); the Werkstatt's measurement around
an update (laib#1568) gives laib per owner's session only reachable or
not, its state line blackened, and the Claude Code version, and tells the
owner through laib-notify's eingang only session names and versions
(werkstatt/sitzungen.py `messen`, templates/werkstatt/werkstatt-messung.service).

## Separation gaps

Where the design does not keep people apart, or keeps them apart only by
a prompt. Deliberate household sharing (rows 11–13 above) is not
listed again.

1. **Closed 2026-12-07: the Bote's memory was shared** (row 8). One
   Hermes profile, one `MEMORY.md`, one `session_search` over every
   person's sessions; both are off, so a conversation carries only itself.
2. **Closed: Homes read Paperless with a person's token.** Its key page
   asked for „deinen Namen → Mein Profil“, so the owner's „nur für mich“
   documents reached every family member, the Bote and the mirror.
   Paperless' post-deploy now mints the token of its own read-only user
   `homes` (no group, not in the workflow) into `HOMES_PAPERLESS_TOKEN`,
   replacing the pasted one; the owner no longer sets it. A person's own
   documents in Homes would need a per-person view; not built.
3. **„Nur für mich“ promises the admins see every document**
   (homes internal/pages/scannen.go `saysScanFuer`). In Paperless an
   owned document is seen by its owner, the users it is shared with and
   superusers. Whether the OIDC `admins` group's members are superusers is
   not known here (asked 2026-11-29, closed without an answer written down); the
   break-glass admin and `dokumente` see them either way.
4. **The file share separates people, not from the box.** Over Samba no
   admin reaches another person's folders; root and the backup hold every file (file-share section).
5. **The archive's stated limits** (ADR 0029 and its 2026-11-01
   amendment): root reads an open vault, and the IMAP password sits
   outside the vault (the Signal passphrase and the WhatsApp key moved
   inside, archiv README „Where the keys the person enters live“). Since
   archiv#64 WhatsApp `Media/` no longer arrives in plaintext: the phone
   encrypts every backup for the archive. What a phone sent before may
   still wait in plaintext until the Briefkasten encrypts it. A restore still carries the media in
   plaintext from the open archive through Homes to the new phone.
6. **Closed: new documents entered Paperless without an owner** (row 6).
   Scans, the app's uploads, the Bote's „ablegen“ and mail were seen by
   every family member (and Homes' `homes`, the Bote) until someone sorted
   them; a scanned doctor's letter reached the whole family first. Owner
   2026-11-10: „Was du scannst oder hochlädst, gehört von Anfang an dir.
   Geteilt wird nur, was die Sortierung als Haushaltsdokument erkennt oder
   was du teilst.“ Now Paperless' workflow „Eingang“ and the mail rules
   give each new document to its sender or to Dokumente, and Dokumente's
   sorting gives it on (paperless section; flows 6, 21). What remains:
   Dokumente decides what the household is, by a conservative rule; the
   admins see a waiting scan's sender, date and pages; a person who never
   logged in to Paperless gets their uploads only after their first login
   (until then Dokumente's, seen by no one); documents from before stay as
   they were (no migration).

7. **Closed: a person's scan button would be everyone's in Home
   Assistant** (flow 30). HA has no permission per entity, so every HA
   user could have pressed another's „Scannen – <Name>“ and filed papers
   into their Paperless. Owner 2026-11-27 (laib#1287): HA gets only the
   household's button; „nur für mich“ stays where the starter is known —
   Homes' Scannen („Für mich“) and a tag at the scanner, which acts for the
   person who touched it (homes ADR 0004 §4, §8).

Nothing found lets one family member read another's Immich, Reitti,
Vaultwarden, archive, own Radicale books or Jellyfin history through
the apps.

## On the box, 2026-11-10

From `laib status` at 2026-11-10 09:52 UTC (read-only), all 27 services
green. This is state, not design: it changes as people log in.

| Service | What the status line said |
|---|---|
| immich | 1 Konto — one Immich user exists; every other family member gets their own at their first login. The one user is the admin account |
| vaultwarden | 1 Konto, 0 mit zweitem Faktor |
| media | 3 Konten der Familie |
| radicale | 2 Kalender, 2 Listen, 2 Adressbücher |
| homes | 1 Gerät angemeldet, von 1 Person |
| file-share | Netzlaufwerk: 0 von 3 Personen mit Passwort |
| archiv | one instance (the owner's), „Abgeschlossen“ (vault closed), 3 Pakete im Briefkasten |
| bote | Signal verbunden |
| paperless, reitti | no account count in their status line |

The last change before this was proposal 453, „Claude in der Werkstatt
darf eine Stunde lang in Immich hineinsehen“ — an ADR 0032 Einblick.

## What a person answers

What the box cannot read — a setting inside an app — is a Box-Aufgabe for
the admins; the answer comes back into this document and the number goes.
`werkstatt-docprobe` adds each task once and writes its number here.

- Paperless: whether the `admins` members are superusers (gap 3), and
  whether the workflow „Für den Haushalt“ (Document Updated) fires on
  Dokumente's API change on the box's Paperless version, so a document
  tagged Haushalt by Dokumente has no owner afterwards: not known here
  either

Who is in LLDAP's `admins` (they get „Wem gehört dieser Scan?“, gap 6) is
state, not design: Homes → Box → Personen, or LLDAP. Whether Reitti can
share a timeline is answered in its section from upstream.

## Keeping this true

A change to a template, Homes, the archive or the app that adds an
account model, gives a service a key to another's data, or adds a flow
from one person's data to others updates this document in the same PR
(CLAUDE.md, werkstatt/guide). `TestEveryTemplateWithFamilyDataIsInDataDoc`
(templates/data_doc_test.go) holds the structural part: every template
with `private:`, `oidc:` or `perPerson: true` has a section `### <name>`
here that names its `private:` class (or says no `private:`). What a
section says beyond that, the PR keeps true.
