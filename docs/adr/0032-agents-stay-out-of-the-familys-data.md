# ADR 0032 — Agents stay out of the family's data: sealed and approval services

Applies when an agent (the Operator, Claude, pi, the Bote) wants to look
into a service's files or containers, when you write a template that keeps
the family's own data, or when a repair needs to see inside Paperless,
Immich and the like.

- **Status:** Accepted, 2026-11-09
- **Deciders:** the owner (mdopp), decision D of the security plan
  („Daten sicher, ohne Sperren“, 2026-11-09): option 2, „Nur mit einer
  Freigabe pro Anlass, ohne Inhalte im Journal. Das Archiv bleibt immer
  zu.“

## Context

`laib look` ran `cat`, `grep` and `find` at the read tier in every
service's containers, the archive and Paperless included, without budget
(ADR 0013: looking is unbounded). Its output went into the journal, cut to
1,500 characters, with only the box's own secrets blacked out; on
2026-11-08 an exec in Paperless wrote lines of an insurance document into
the journal, and the journal goes into every backup. Agents repair the box;
they need not read the family's letters, photos, calendars or messages to
do so, and the input that reaches them from outside (a scanned letter, a
contact form) can carry instructions.

## Decision

A template marks the family's data with `private:` in its `laib.yml`:

- **`sealed`** — the person's message archive (`archiv`). No `look`,
  `read`, `exec` or `write` reaches its containers or files, for no hand,
  the human at the shell included: the archive has one door, its person's
  passkey. Its state is in its status file and its logs.
- **`approval`** — Paperless, Immich, Radicale, Reitti, the file share and
  Vaultwarden. A human looks as before. Any other hand's `look`, `read` and
  `exec` are refused until a human approved an **Einblick** for that hand
  and service: the refusal files one (class human, `einblicke/<time>-<hand>-
  <service>.md`, a card in the Inbox with the command it was for; a second
  refusal while it waits points at the same card). After the approval
  that hand may look into that service for one hour (`envelope.GrantFor`);
  then the next look files a new card. Approving runs nothing. `write`
  stays in the envelope as before.
- For every private service the journal keeps of a `look` or `exec` only
  the size of its output („1,2 KB Ausgabe“), never the text; the hand still
  gets the output it asked for.

`inspect`, `logs`, `status` and the status file are unchanged: they are how
agents learn a service's state. A service without `private:` is unchanged.

## Consequences

- Repairs inside Paperless and the like take a tap from the owner first
  (the split of 2026-11-08 would have waited for one). That gap is chosen.
- The hour is per hand and service, not per command: a card is one
  occasion, as the owner asked, not one line.
- A typo (`private: offen`) does not load: a template cannot leave the
  family's data open by misspelling the guard.
- Root on the box still reads everything that is open; this keeps agents
  from reading along by the way, it does not stop an admin who means to
  (the plan's „Was unmöglich bleibt“).

## Amendment 2026-12-02: credentials in services that are not private (#1313)

On 2026-11-30 the claude hand read Authelia's `db.sqlite3`, LLDAP's
`users.db` and Homes' `devices.json` without an Einblick, while Immich's
photos needed one. A template now names the files among its data that
hold logins, keys, sessions or tokens under `credentials:` (host paths or
globs). An agent's `read`, `look` or `exec` that names one — by its name,
as a container sees it under another folder; a recursive grep, find's
`-exec` and a glob in exec's shell count too — is treated as reaching
`private: approval` data: refused, one Einblick card for that hand and
service, an hour after a human's approval, the journal keeps only the
size. The rest of the service reads as before, through the redactor. A
command that reaches the file without naming it (a `cd` first) is not
seen; `exec` is budgeted and journaled. `templates/credentials1313_test.go`
fails on a data path named like an auth store that names no credential.
The owner approved this fix on 2026-12-02.

## Amendment 2026-12-22: a private service's log is the family's too

„`inspect`, `logs` … are unchanged“ rested on logs holding a state. They held
more: signal-cli's daemon prints every message it receives, Whisper every
sentence it heard, Dokumente a letter's title and sender, SearXNG the search
that failed; every hand with `logs` read them without an Einblick. Now:

1. **At the source.** A program that can be told not to log content is told so
   (signal-cli `--no-receive-stdout --scrub-log`, Whisper a log format without
   the message). `templates/protokoll_test.go` holds the two.
2. **At the door.** Of a private service's containers `logs` and `inspect`
   (`envelope.Journal`) give an agent what systemd and podman say: start, end,
   exit, podman's error. What the program writes itself takes the same Einblick
   as a `look`; reading logs files no card, the answer says that lines are
   missing. A human reads everything, a sealed service's container lines
   included; an agent never those. The one-shots beside a container (checks, a
   backup) are Laib's own, name no content and stay readable.
3. **bote, scan, frage and stimme are `private: approval`.** The price: an
   agent that repairs one of them sees that and how it failed, and asks for an
   Einblick to see more; the Operator's morning look at error lines finds none
   of theirs.
