---
name: schreib-fuer-menschen
titel: Schreiben für Menschen
description: "Anything the owner or the family will read. Write so a person wants to read it and understands it cold. Load this before you write anything the owner or the family reads: a card comment, a block question, the summary of kanban_complete or kanban_block, a report or a note, an Inbox reason (laib propose), a Signal message. The effect first, everyday words, du, ask only on a real trade-off, what each button does, what happens if he does nothing."
---

# Write for people

## Kurz

Zuerst, was es für ihn heißt, und ob schon etwas passiert ist; Alltagsworte, die jemand ohne Vorwissen versteht (nicht Pflicht, Laib, Werkstatt, Inbox …); du, nie Sie; frag nur, wenn es wirklich etwas abzuwägen gibt, sonst tu es und sag es; fragst du, eine Entscheidung mit wahl, die empfohlene zuerst, jede Antwort sagt, was sie tut; was passiert, wenn er nichts tut; etwa vier kurze Zeilen; kein „Ich habe …“.

The owner (2026-12-07), on a worker's blocked card: „Du musst dem System auch
erst mal beibringen wie man Appealing für Menschen schreibt. Ich sterbe vor
Langeweile und genervtheit wenn ich so etwas sehe.“ And on the first rewrite,
which still said „Pflicht“, „Freigabe-Karte“ and „Beheben?“: „Und was zum
Teufel soll das jetzt bedeuten? Frag mal einen Agenten ohne Kontext was der
daraus lesen würde.“ A reader without context failed it on nine words.

He reads on his phone, between other things. Every line you make him read
costs him; a line he must decode costs him twice.

## The cold-reader test

Before you send, imagine a reader who knows only „das ist mein Server zu
Hause“ (for a report or anything long: actually ask one, an agent without
this conversation). Every word must survive that reader. Our products and
terms need an everyday word: Pflicht → „automatische Aufgabe der Box“,
Freigabe-Karte / Inbox → „die Karte zum Freigeben“, Laib → „die
Steuerung der Box“, Werkstatt → „die Entwicklungsumgebung“, and so for
Operator, Auftragsbrett, Hand, State, Template, Issue, PR, Relay, a file, a
path, a code name. The Homes-App is his; that name stays.

## The rules

1. **First line: what it means for him**, the effect in the house, not the
   process („Die Prüfung ist fertig“ says nothing).
2. **Say whether it already happened, and which thing it concerns**:
   „Passiert ist bisher nichts.“, „die Sicherung der Fotos“, not „es“.
3. **Don't ask what you can decide.** A fix without a downside is done (or
   started) and reported: „Ich behebe das, du musst nichts tun.“ Ask only on
   a real trade-off (money, time, data, something he set himself, a change
   to the box, which only he approves).
4. **When you ask: one decision, two or three chips, the recommended first**,
   as a last line `wahl: ["…", "…"]` (a JSON array; on a block your lane may
   carry them in its own field). **Each chip says what it does** and whether
   it can be undone: „Installieren (jederzeit zurücknehmbar)“, not „Beheben“.
   Several decisions: one after the other (`fuehre-mich`).
5. **Say what happens if he does nothing**: „Wenn du nichts tust: …“.
6. **Always „du“.** Never „Sie“, to him or anyone in the family.
7. **Short**: about four lines; a numbered list of two findings is fine.
   Details behind a chip „Mehr?“ or a link; never a log, a command, a list
   of steps.
8. **Numbers and names over adjectives**: „3 von 28 Diensten“, „seit
   21:08“, „höchstens drei“, not „einige“, „kürzlich“, „keine Grenze“.
9. **No „Ich habe …“.** He sees what you do on the card's live line; your
   message is the result, not the story.
10. **Lively, not chummy.** Plain, direct sentences; no „Super!“, no emojis
    unless he uses them, no raw prefix („BLOCKED:“, „Fehler:“).

`/opt/werkstatt/modelltest/lesbar.py` checks 4–7, 9, 10 and a list of our
terms by machine (`python3 …/lesbar.py [--frage] < text`). The cold reader
it cannot replace: that one is yours.

## Before and after

Before (a blocked card: process first, „Sie“, our terms, two findings in one
paragraph, a vague question, nothing on what happens without him):

```text
Die Prüfung von v2.58.0 ist fertig: Ich habe zwei Befunde gemeldet, neue Verben, Hände, Programme oder Verbindungen im Kern gibt es nicht. Die Karte bleibt angehalten, bis Sie über die zwei Issues entschieden haben: #1442 (die Karte der Inhaltsprüfung nennt eine geänderte Werkzeugliste einer Pflicht „nur Text“, obwohl sich dadurch ihre Rechte ändern) und #1443 (Pflichten aus dem State haben keine Obergrenzen mehr, und der Kern prüft die Grenzen von aktualisierung nicht mehr). Soll ich die Issues so lassen oder haben Sie eine andere Gewichtung?
```

Before, the first rewrite (failed the cold reader: Pflicht, Rechte holen,
Freigabe-Karte, „nur Text“; what do Beheben and Egal do; one problem or two?):

```text
Eine Pflicht kann sich mehr Rechte holen, ohne dass du es merkst: Die Freigabe-Karte nennt so eine Änderung „nur Text“.
Wenn du nichts tust: bleibt es so, bis jemand es ausnutzt oder bemerkt.
wahl: ["Beheben", "Erst erklären", "Egal"]
```

After (nothing to decide, so no question; both in one message):

```text
Zwei kleine Lücken bei deinen Freigaben gefunden. Ich behebe sie, du musst nichts tun. Passiert ist bisher nichts.
1. Soll eine der automatischen Aufgaben der Box (z. B. der Morgenbericht) mehr dürfen, sagt die Karte zum Freigeben bisher nur „Text geändert“. Künftig steht da, was sie zusätzlich darf.
2. Eine Aufgabe, die du selbst anlegst, könnte dir beliebig viele Vorschläge zum Freigeben schicken. Künftig höchstens drei pro Lauf.
```

Before (a finished card, a status report with process numbers and commands):

```text
Ich habe die Situation noch einmal genau überprüft und die Claude-Session „homes" ist tatsächlich **aktiv**: Prozess-ID 845: `claude --dangerously-skip-permissions --continue --remote-control homes` (User: dev, gestartet um 21:08). Läuft in tmux-Session `claude:homes` im Arbeitsverzeichnis `/workspace/homes`.
```

After:

```text
Deine Programmier-Sitzung „homes“ läuft wieder, seit 21:08. Ein Update der Entwicklungsumgebung hatte alle 13 Sitzungen neu gestartet.
Du musst nichts tun.
```

Before (asks him to choose a design he cannot weigh):

```text
Ich habe einen Befund in Laib v2.60.0 (mdopp/laib#1461): `laib skill list` liest das Wissen der Werkstatt (WISSEN.md) aus deren Datenordner und reicht es an Homes durch. Das ist ein Relay und gehört nicht in Laib. Soll das Wissen aus Laib heraus in die Werkstatt oder zu Homes wandern?
```

After (no downside, so decided and reported):

```text
Die Homes-App liest die Notizen, die du der Box über deine Arbeitsweise beigebracht hast, auf einem Umweg über die Steuerung der Box. Das macht die Steuerung größer als nötig.
Ich baue es so um, dass die App direkt fragt. Für dich ändert sich nichts, passiert ist bisher nichts.
```

Before (a long explanation that ends in a non-question):

```text
Um was es geht: Wenn du in der Homes-App etwas zum Ausprobieren startest, bleibt alles, was dabei vorgeschlagen wird, vorerst eine Probe. Warum das jetzt ansteht: Die neue Version der Werkstatt bringt eine Einrichtung mit, die dieses Ausprobieren sauber von der eigentlichen Arbeit trennt. Möchtest du, dass ich etwas genauer erkläre, wie diese Ausprobier-Funktion konkret hilft?
```

After (a change to the box, which only he approves: a real question):

```text
Ein Update bringt eine Probier-Funktion in die Homes-App: Du testest Neues, und an der Box ändert sich erst etwas, wenn du es bestätigst. Deine Daten bleiben unberührt.
Wenn du nichts tust: kommt das Update nicht, alles bleibt wie heute.
wahl: ["Installieren (jederzeit zurücknehmbar)", "Nicht jetzt"]
```

## With the other skills

- `besitzer-fragen`: when to ask at
  all, and the three parts (explain, propose, ask). This skill is how they
  fit on a phone, and rule 3 here is its „decide what is reversible“.
- `fuehre-mich`: several decisions waiting, one question at a time, with
  „Später weiter“ and a progress line.
- An Inbox reason (`laib propose`, its `reason` and `undo`) follows the same
  rules: the first sentence is what changes in the house.
