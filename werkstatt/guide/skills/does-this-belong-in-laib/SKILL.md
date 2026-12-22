---
name: does-this-belong-in-laib
titel: Gehört das in Laib?
description: "Does this belong in Laib? You are reviewing a Laib diff, a release or the whole kernel for functions that do not belong on the box's control plane — a new MCP tool or verb, a hand's verb list, a kernel part that runs a program or a container, opens a connection, reads another service's files — or a card on the Auftragsbrett asks for this audit. Also before you add any such thing to Laib yourself."
---

# Every function in Laib is a risk, every connection one more

## Kurz

- Je Funktion eine Frage: Ändert sie die Box oder beobachtet sie sie dafür? Oder reicht sie nur Daten eines Dienstes durch, den der Aufrufer selbst fragen könnte? Durchreichen gehört nicht in Laib.
- Was bleibt: Wer ruft es mit welchem Recht? Wo landen die Worte des Aufrufers (Befehl, Pfad, Adresse)? Was liest es, das es nicht selbst geschrieben hat?
- Ergebnis: eine Tabelle je Funktion und ein Issue je Befund, den es noch nicht gibt. Du verschiebst nichts selbst.
- Eine echte Lücke nur als Art beschreiben, nie als Anleitung, und nicht als öffentliches Issue.

The owner, 2026-12-04: „Ist nicht jede Funktion in Laib ein Risiko, jede
Verbindung? Das läuft doch direkt auf dem Server und sollte daher so einfach
wie möglich sein … Laib muss sicher und stabil sein.“ The trigger was laib#1350
(closed): a `laib_auftrag` tool, a kernel part running another service's CLI in
throwaway containers and 446 lines in laib-haushalt translating that service's
data — although that board is not the box's state. Homes talks to that service
itself, as it talks to Home Assistant, Radicale, Paperless and the Bote.

The mechanical half of this is CI's, on every PR, blocking:
`cmd/laib/minimal1368_test.go` pins every verb with the box change it serves, every
built-in hand's reach, every program the kernel starts and every connection it
opens; `haushalt/minimal1368_test.go` pins laib-haushalt's verbs, the services it
reaches and what it is handed. A pin only says *something changed*. Whether the
change belongs is the judgment below, and it is yours.

## The question, per function

> **Does it change the box — apply, propose, restart, backup or restore,
> update, secrets, routes, users, policy — or observe the box for that
> purpose? Or is it a relay: a service's data passed through, translated, for
> a client that could ask that service itself?**

A relay does not belong in Laib, however small. It moves to the service it
relays, and the client (Homes, the Werkstatt, the Bote) calls that service with
its own token. Laib then holds one key fewer and opens one connection fewer.

Then, for anything that stays, three more:

1. **Who calls it, with which right?** The hands are `policy.yml`'s
   (`state.DefaultPolicy`): a hand without a verb list reaches every verb its
   ceiling does — the Bote's, for one, is a model reading Signal. What could the
   least-trusted caller who reaches it do?
2. **Where do the caller's words land?** Follow each argument to an `exec`, a
   `podman run|exec`, a file path, a URL, a secret's name. Is it refused before
   it gets there (a pattern, a jail like `os.Root`, a list), and is that check in
   the kernel or only in a container, a template's script, the client?
3. **What does it parse that it did not write?** A service's output, a file in
   its data folder, a hook's `laib-…:` lines: trusted as far as the service is.

## Where to look

- The verb table: `cmd/laib/main.go` (`mcp.Verbs`: tier, `MCP`, `Door`,
  `Behind`); the MCP schema `internal/mcp/schema.go`; the door
  `cmd/laib/door.go` and what it hands over.
- The hands: `state.DefaultPolicy` in `internal/state/types.go`; a verb
  row's `Hands`, the only hands it is for (#1366); the gate
  `internal/mcp/mcp.go` (`Call`, `doorCaller`); a hand check *inside* a verb
  (`proposal.Hand(env.Actor)`, `strings.Cut(env.Actor, ":")`) belongs in
  `Hands` when it is for the whole verb.
- Programs: `sysd.Run`, `exec.Command*`, `apply.RunHook` / `RunTool` (the hooks
  image with a service's secrets and the host network), `envelope.Look`/`Exec`.
- Connections: `net/http` clients and requests, `net.Dial*`, listeners; in
  laib-haushalt every `*_URL`/`*_TOKEN` in `haushalt/cmd/laib-haushalt/main.go`.
- Another service's files: `render.ScanFolder`, a status file, a data path.
- The callers: Homes' `internal/laib` (every tool Homes calls and from which
  page), the Werkstatt's guide and skills, the Bote's template.

Against a diff: `git diff <base>... -- cmd internal haushalt updater` and the
two pins' changes; a new pin row is where to start, not where to stop. Against a
release: the same between two tags.

## The output

1. **A table**, one row per function: function · what it does · changes the
   box? · who calls it · privilege and risk (what an abusive caller could do) ·
   lines · recommendation (keep / move to service X / shrink / harden) · effort.
2. **One laib issue per move, shrink or harden**: the finding, the target, the
   risk, the files. A move names what changes for whom (Homes, the app, the
   Werkstatt) — it changes contracts.
3. **A real vulnerability** — a caller reaching exec, files or secrets beyond
   its right — is described **as a class, never as a working exploit**, and on
   a public repo as a private security advisory, not an issue. Say it first in
   the report, to the owner.
4. **A guard** where the audit found a shape the pins do not hold yet: a test
   that goes red on the broken version (`pruefung-bauen`).

## The rule

The audit never moves, removes or narrows a function itself. Each of those
changes a contract somebody relies on; it is an issue, and the owner decides.
A guard test that passes on today's code may go in a PR at once; one that
needs production lines in the kernel waits for the owner's yes on the cap.

## As a card

The Werkstatt runs this as a card on the Auftragsbrett (Claude or Qwen lane):
„Prüfe ob das in Laib gehört: <PR, Tag oder ‚alles‘>“. The card ends with the
table, the issue numbers and, for a vulnerability, the advisory — or with
„nichts gefunden“ and what was looked at, which is a result too.
