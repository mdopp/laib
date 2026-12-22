# paperless — the household's documents

Paperless-ngx with OCR, Postgres and Redis in one pod. The family logs in
through Authelia's OIDC; the local admin stays as break-glass. Ways a
document gets in, each ending in Paperless with its text recognised and,
through Homes' library, findable in Homes and by the Bote (haus#13):

| Way | Where it lands | Title, tags | Whose, from the start |
|---|---|---|---|
| E-mail to the inbox address (`PAPERLESS_MAIL_FILTER_TO`) | Paperless fetches it itself | the subject; the attachments only; Eingang | Dokumente's, until its sorting decides |
| E-mail to a person's own address `<login>+doc@<domain>` | Paperless fetches it itself | as above | the person's |
| The Bote, a photo or PDF with "ablegen" or "archivieren" | `paperless-consume/Bote/von-<login>/` (a stranger: `Bote/<chat name>/`) | the words besides "ablegen", else sender and time; tags Bote, von-<login>, Eingang | the person's (Dokumente hands it over) |
| Homes, "Dokument ablegen" (page and app) | `paperless-consume/von-<login>/` | the file's name; von-<login>, Eingang | the person's (Dokumente hands it over) |
| The scanner, the PC: File Browser or the network drive | `paperless-consume/`, any subfolder | the file's name; each folder on the way is a tag; Eingang | Dokumente's, until its sorting decides |

## Logins and groups (#231)

The family logs in with "Authelia" on Paperless' login page. Paperless
makes the account on the first login and, on every login, sets its groups
to those of Authelia's `groups` claim that Paperless has. post-deploy
(`paperless-mail.py setup`, through Paperless' API as `ADMIN_USER`) makes
the household's two groups from `templates/auth` on every apply, so a
login has permissions without anyone clicking them together:

| Group | Permissions |
|---|---|
| `admins` | everything of Paperless' own: documents and their metadata, users, groups, mail, workflows, custom fields, settings, history, statistics |
| `family` | view, add, change, delete documents, tags, correspondents, document types, storage paths, saved views, notes, share links and their own UI settings; see and dismiss tasks; see custom fields |

The family gets no mail permissions: the inbox comes from the values, and
a rule changed by hand is overwritten on the next apply. Nor workflows,
custom field definitions, users or groups: those change how Paperless files
for everyone, which is the admins' call. A group is made when missing and
given what it lacks; a permission added by hand stays. Only permissions
this Paperless has are given, so an older or newer one still applies.

Paperless sets a login's groups when it logs in: an account that logged in
before the groups existed gets them on its next login (log out, log in
again). A document belongs to who uploaded it through the web page and is
then only theirs (share it, give it the tag Haushalt, or give it no owner);
mail and the consume folder file as the next section says.

## Whose a new document is (DATA.md, gap 6)

The owner, 2026-11-10: „Was du scannst oder hochlädst, gehört von Anfang
an dir. Geteilt wird nur, was die Sortierung als Haushaltsdokument erkennt
oder was du teilst.“ post-deploy makes three workflows and their tags (owner
`null`, everybody's):

- **„Eingang“** (Consumption Started, the consume folder): the document is
  owned by `dokumente` and gets the tag `Eingang`; no one in the family sees
  it. The household's mail rule does the same (its owner `dokumente`,
  `assign_owner_from_rule`, the tag). Dokumente's sorting (mdopp/dokumente,
  `ordnen/zuteilen.py`) then gives it to its person: the folder `von-<login>`
  Homes and the Bote write (the tag of that name), else the addressee its
  model reads; or to the household; and when it cannot tell, it stays
  Dokumente's and Homes asks the admins „Wem gehört dieser Scan?“.
- **„Für den Haushalt“** (Document Updated, and Document Added): a document
  with the tag `Haushalt` loses its owner, every extra right and `Eingang`:
  the family's, as every document without an owner. Dokumente sets the tag
  on what its sorting finds is the household's; anyone may set it on their
  own document to share it with the family (a folder `Haushalt/` in the
  consume folder does the same). The workflow runs as Paperless, which may
  take a document out of its owner's hands; through the API only the owner
  may (or a superuser).
- **„In den Papierkorb“** (Document Updated): a document with that tag goes
  to Paperless' trash and keeps its owner, who can fetch it back there for 30
  days. When a person makes one document of their own scan, or splits it
  again (mdopp/dokumente, `POST /stapel`), Dokumente sets it on a person's
  documents that the new one replaces, once Paperless has the new one:
  through the API only the owner may delete. Paperless 3 has the action.

`EINGANG_SORTIERT: "false"` (a box without the scan service) makes none of
them and files what comes in without an owner, as before. A document
still in the Eingang a day after it came is a yellow finding in diag.

## The consume folder from a PC

`paperless-consume` is a folder of the file share's data tree
(`${DATA_DIR}/file-share/data/paperless-consume`, the value `CONSUME`), and
both of the share's doors show that whole tree:

- **File Browser**, `https://files.<domain>` with the family login: the
  folder `paperless-consume` at the top. Drag files in.
- **Network drive** (Samba, LAN only; each person's password on Homes'
  Netzlaufwerk page): `\\<box>\data\paperless-consume` on Windows,
  `smb://<box>/data/paperless-consume` on a Mac or phone.

A file dropped there is filed within a minute and then removed from the
folder; a file that stays was refused (Paperless' log says why, often a
duplicate). Folders are consumed too (`PAPERLESS_CONSUMER_RECURSIVE`) and
their names become tags (`PAPERLESS_CONSUMER_SUBDIRS_AS_TAGS`, #521): drop
`Steuer/2026/` and its files get the tags Steuer and 2026. The empty folders
stay behind.

## The mail inbox (#521)

Paperless fetches one IMAP mailbox every ten minutes and files the
attachments of mail addressed to `PAPERLESS_MAIL_FILTER_TO`, with the
subject as the title, Dokumente's until its sorting decides (above); then it
flags the mail, and a flagged mail is never fetched again. A mailbox whose
address is an alias of another (Strato: `dokumente@` an alias of
`webmaster@`) is the usual case: the login is the real mailbox, the filter
the alias, and nothing else in that mailbox is touched.

**Each person's own address** (owner 2026-11-10): every person with a
Paperless account (a user in `admins` or `family`, made at their first
login) gets a rule „Dokumente von <login>“ for
`<login>+doc@<the domain of PAPERLESS_MAIL_FILTER_TO>`, for example
`mdopp+doc@example.org`: what arrives there is that person's (the rule's
owner, `assign_owner_from_rule`), no one else's, with the tag Eingang so
Dokumente may still give a household document to the family. The rule's
filter is `<login>+doc`, because IMAP's TO search is a substring: it takes
`mdopp+doc+mueller-sanitaer@` too, and never mdopp's plain `mdopp@` mail.
`anna+doc` is in `hanna+doc`, so the persons' rules run first (the longer
login first), before the household's, and Paperless skips a mail an
earlier rule of the same fetch took.

**The one delivery condition:** these addresses reach Paperless only
through the mailbox's catch-all for the domain. If a real mailbox
`<login>@<domain>` exists at a provider that does plus-addressing, the
provider delivers `<login>+…@` there instead, and Paperless never sees it:
then add a forwarding or alias rule at the provider that sends
`<login>+doc…@` to the Paperless mailbox. A person without a Paperless account yet has no rule
(their mail is not fetched); the apply after their first login makes it, and
a person gone loses theirs. Without `PAPERLESS_MAIL_FILTER_TO` no person gets
an address. Homes shows each person theirs on its Dokumente page.

post-deploy makes the account and the rule through Paperless' API on every
apply, from the values (`paperless-mail.py setup`), and takes over an
account and rule made by hand for the same mailbox and address. With
`PAPERLESS_MAIL_HOST` empty it changes nothing in Paperless and does not
ask its API at all. It logs in as `ADMIN_USER`; after a move from
ServiceBay the database keeps ServiceBay's administrator (Paperless makes
`ADMIN_USER` only in an empty one), so a refused login is a red finding in
diag with the fix, not a red apply: Paperless runs, only the inbox waits.

Once, as the owner, on the box:

```sh
laib secret set PAPERLESS_MAIL_PASSWORD        # the mailbox's password, typed on stdin
# services/paperless/values.yml:
#   PAPERLESS_MAIL_HOST: imap.strato.de
#   PAPERLESS_MAIL_USER: webmaster@example.org
#   PAPERLESS_MAIL_FILTER_TO: dokumente@example.org
laib plan && laib apply paperless
```

`laib plan` refuses a host without user or password (`requires:`).
Each apply ends by asking Paperless to fetch now, in its own worker.
`laib diag` shows the inbox's state from `paperless-check.service`
(Paperless' own connection test with the stored password, hourly and when
someone looks): red when Paperless cannot log in to the mailbox, or the
account or rule is missing; yellow, with the file and Paperless' reason,
for every document Paperless could not file and still lists as a failed
task (from a mail, the consume folder or an upload alike). What it does
not see: a failure someone dismissed, and a filter address that no mail is
sent to.

**Never fetch by hand as root.** `podman exec systemd-paperless python3
manage.py mail_fetcher` runs the fetch as root: the attachment lands in a
`0700` folder of root's under `/tmp/paperless`, the worker (uid 1000)
cannot read it, and the document fails with `Permission denied` (seen
2026-10-22). To fetch now: Paperless → Einstellungen → E-Mail → the
account's "Verarbeiten", or `laib apply paperless`; on the box, the image's
own wrapper `podman exec systemd-paperless mail_fetcher`, which drops to the
paperless user. `paperless-check.service` itself execs `--user paperless`.

**A mail whose attachment failed** is not fetched again by itself:
Paperless records it as processed (failed) and does not flag it. To file
it: Einstellungen → E-Mail, at the rule open the processed mails, delete
the failed entry; the next fetch takes the mail again. Then dismiss the
failed task under Dateiaufgaben, which turns diag's yellow off.

### The receipt: who sent it hears whether it arrived

Whoever files a document by mail gets one Signal message per mail through
the Bote (owner 2026-11-09): „Per Mail abgelegt: <Titel> (von <Absender>),
<n> Seiten – <Link>“. Several attachments are one message that lists each;
an attachment Paperless refused is in it too, „nicht abgelegt: <Datei>:
schon vorhanden“ (a duplicate) or „nicht lesbar“ (any other failure). A
mail from a household person that had no attachment Paperless takes says
so. Scans, the consume folder, Homes and uploads are never told. Nothing
of a document's content goes out, only its title, file name and pages.

`paperless-quittung.timer` runs `paperless-quittung.sh` every five minutes:
`sammeln` runs `paperless-quittung.py` inside the Paperless container,
`melden` sends its lines to bote-notify from the host (as the Musik-Eingang
does). How a document is known to have come by mail:

- **The mail:** Paperless' own record of each mail its rule took
  (`/api/processed_mail/`), of a rule on the account the values name. A scan
  or a file from the consume folder never has one.
- **Its documents:** the consume tasks (`/api/tasks/`, API version 9) whose
  file name is one of the mail's attachments, made in the six hours before
  Paperless recorded the mail; each task counts for one mail only. A task
  still running holds the mail back, at most two hours.
- **The sender and the attachments' names:** Paperless keeps neither, so
  they come from the mailbox, by the record's folder and IMAP uid, read with
  `BODY.PEEK` on a read-only select: the mail's flags never change.

The recipient is the household person whose Paperless account has the
sender's address (the e-mail of their Authelia login, LLDAP's), as their
user name, which is their name in `box.yml` people; anyone else's mail goes
to `notify.person`. A name bote-notify does not know goes to
`notify.person` too. Without the Bote (`NOTIFY_TOKEN` empty) nothing is
sent and nothing piles up; without a mail inbox nothing runs. The first run
only notes where Paperless' record stands, so no old mail is told. What it
does not see: a mail Paperless never fetched (a wrong filter address), and a
mail deleted from the mailbox before the receipt read it (then, after two
hours, only a failed one is told, by its subject, to `notify.person`).
Failures are lines in `journalctl --user -u paperless-quittung`, never the
text.

**The mail in the archive (archiv#34).** A person's archive can read the
mail they send to their own address too (templates/archiv,
`DOKUMENTE_MAIL_*`). So the same run gives each document filed from a
person's own address (a rule „Dokumente von <login>“) one note: „Die Mail
dazu im Archiv: https://archiv.<domain>/tresor/mail?id=<Message-ID>“, which
opens the mail in that person's open archive. Written once (a note with
that text is not written again), as the admin; never for the household's
address, a mail without a Message-ID, or with `ARCHIV_URL` empty (a box
without archives). The Message-ID comes from the same read-only look at
the mailbox as the sender.

## The AI and the text recognition (#567)

Paperless' AI (3.0: suggestions for title, correspondent, type, tags and
dates; the document chat) runs on the household model through the model
role, as every other consumer's model does: `PAPERLESS_AI_LLM_ENDPOINT` is
`${MODEL_URL}` (the proxy at `host.containers.internal:11435/v1`), the key
`${MODEL_KEY}`. The embeddings for the chat's index go to the same proxy,
which hands `/v1/embeddings` to llama-embed (owner, 2026-10-24: through the
lease, no port opened to pods). While a window that stops llama-embed
stands (`full`), the proxy refuses them with 409 and Paperless' nightly
index (`10 2 * * *`) waits for the next night.

| Value | Default | What it does |
|---|---|---|
| `AI_ENABLED` | `"true"` | the AI on; `"false"` on a box without a model, else post-deploy stops: Paperless' client without an endpoint asks OpenAI's |
| `AI_MODEL` | `qwen3.6-35b-a3b` | the household model; another needs a lease Paperless does not take |
| `AI_LANGUAGE`, `AI_CONTEXT`, `AI_TIMEOUT` | `de`, `16384`, `300` | the suggestions' language, the tokens of a document read, the seconds Qwen gets |
| `AI_EMBED_BACKEND`, `AI_EMBED_MODEL` | `openai-like`, `embeddinggemma` | llama-embed through the proxy; `huggingface` and a sentence-transformers model run on Paperless' CPU instead |
| `AI_EMBED_CHUNK` | `"300"` | tokens per piece: llama-embed refuses a piece beyond its 512-token batch |
| `OCR_MODE` | `redo` | every page recognised again, a born-digital PDF's own text kept; `auto` kept a scanner's letter salad on 11 of 19 documents; `force` rasterises every PDF |
| `OCR_ROTATE_PAGES`, `OCR_DESKEW` | `"true"` | upside-down and crooked scans (Paperless skips deskew under `redo`) |

Paperless takes a field of its own settings (Einstellungen → Konfiguration)
over the environment, so post-deploy clears the AI and OCR fields these
values set: a field changed there by hand is reset on the next apply, the
others stay. It also makes the contract fields once (custom fields, found
by name, never changed): Anbieter, Vertragsnummer, Vertragsbeginn,
Vertragsende, Kündigungsfrist, Nächster Kündigungstermin, Betrag,
Zahlungsintervall, and for invoices (#818) Rechnungsnummer and Fällig am
(Betrag is the contracts' field). The family fills them, and so does
Dokumente (below).

## Dokumente (ADR 0028): contracts and invoices

Reading contracts and invoices, the notice reminders and the rest of what
was `paperless-vertraege.timer` (#709, #721, #737, #818, #820) is
Dokumente's now (`mdopp/dokumente`, run by the scan template, see its
README). Paperless' side, made by post-deploy (`paperless-mail.py setup`)
on every apply, each step changing only what differs:

- **The user `dokumente`**, no administrator, no staff, in no group, with
  exactly these rights: view, add and change documents (add: a „nur für
  mich“ stack is uploaded through the API and handed to its person), view and add notes and
  tags, view and add correspondents (add: intake makes a new sender), view
  document types, custom fields and users (so a
  household person is never taken for a sender), delete documents (a
  document scanned twice goes to Paperless' trash once the whole scan took
  its metadata, owner 2026-11-08; only the household's and its own, and the
  trash keeps it, restorable), and its own UI settings
  (`view_uisettings`: Paperless guards `/api/ui_settings/` with it, where a
  client reads which permissions it has; without it Paperless answers 403
  and a „nur für mich“ stack never starts). Its password is the box's
  `PAPERLESS_DOKUMENTE_PASSWORD`; a different one is set back.
- **Its token**, Paperless' own (`/api/token/`), handed back as
  `PAPERLESS_TOKEN`, the scan service's secret, only when it differs.
- **The workflow „Dokument hinzugefügt“**: on every document added (consume
  folder, API, mail, web page) it gives `dokumente` view and change on it,
  then posts to `http://host.containers.internal:8720/hook` with the header
  `X-Dokumente-Token` (`DOKUMENTE_WEBHOOK_TOKEN`, generated here). Found by
  name; one that differs is made again.
- **Documents a person owns** (an upload through the web page is only
  theirs): `dokumente` gets view and change on them, merged, so the owner's
  and everyone else's stay.
- **Homes' user `homes`** (docs/DATA.md, gap 2): view documents, notes,
  tags, correspondents, document types and custom fields, nothing else; no
  group, not in the workflow, so it sees what the household shares (no
  owner, or shared with it) and never a person's „nur für mich“. Its
  password is the box's `PAPERLESS_HOMES_PASSWORD`; its token is handed
  back as `HOMES_PAPERLESS_TOKEN`, Homes' secret, replacing a person's token
  pasted there before. Homes and the Bote read Paperless only with it.
- **The record moves once**: `laib-vertraege.json` from Paperless' data
  folder to `${DATA_DIR}/dokumente` (backed up), while Dokumente has none; the old file stays
  for a rollback.

The contract and invoice fields (custom fields) are still made here, above,
and so is **`Stapel`** (text, #909): Dokumente writes into it, on every
document it files, the id of the scanned stack the document came from (the
stack's start time, for example `2026-10-29T17-07-46`). Homes lists a stack's
documents by it straight from Paperless, so a document renamed, split or
merged there stays under its stack and a deleted one is gone.

Not here (follow-up issues): questions to the documents through the Bote
or Homes; upstream, a Paperless setting for names its AI must not suggest.

A document recognised before keeps its text: to recognise it again, select
it in Paperless and reprocess it from the document actions (the values'
mode applies); Dokumente does that by itself for letter salad.

## Medical records (laib#893)

- **The document types** of `PAPERLESS_BEFUND_ARTEN` (Befund, Arztbrief,
  Labor, Röntgen, Atemtest, Lungenfunktion) are made when missing, found by
  name, never renamed; they belong to nobody (`owner: null`), because a type
  the admin owns is invisible to `dokumente` (one owned from before is
  handed to everybody once). Paperless' AI suggests them; Dokumente's
  `ordnen` files them under the Bereich `gesundheit` and fills Fachrichtung,
  Anlass/Diagnose and Medikamente.
- **History:** until 2026-11-07 the Gesundheit program (`mdopp/gesundheit`)
  was Paperless' second client, with its own user `gesundheit`, a second
  webhook and the switch `GESUNDHEIT_HOOK`. The owner removed it; its
  medical records are Paperless documents under Dokumente. The user
  `gesundheit` stays in Paperless as it was left (switched off); nothing
  here touches it any more.
