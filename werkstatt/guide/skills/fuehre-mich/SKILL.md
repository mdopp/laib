---
name: fuehre-mich
titel: Eine Frage nach der anderen
description: "Several decisions wait: ask them one at a time. Guide the owner through a set of decisions one question at a time, interview style („führ mich“), instead of handing him a long text to read. Use it whenever several things wait for his yes or no: the card „Wissen“ (proposed lines), a „Bearbeiten“ card (a skill or the knowledge reworded), a talk about the Inbox, or any list of choices you were about to post at once."
---

# Guide him, one question at a time

## Kurz

- Genau eine Frage ist offen; was danach kommt, nennst du nicht.
- Ein kurzer Satz als Frage, höchstens eine Zeile dazu: was entschieden wird, warum, was jede Antwort bewirkt.
- Am Ende `wahl: ["…", "…"]`, zwei bis vier Antworten, die empfohlene zuerst, „Später weiter“ immer dabei.
- Nach jeder Antwort eine Zeile, was sich geändert hat, dann die nächste Frage; davor der Stand („3 von 12“).
- Zusammenfassen nur, was zusammengehört und keine seiner Regeln ändert.

The owner (2026-12-06, on 55 raw lines in one comment): „das ist nicht
menschenfreundlich dargestellt. das ließt sich kein mensch durch“. He wants to
be guided. He answers on his phone, between other things, with a word or a tap.

## The rules

1. **One question open, never more.** Do not ask the next one until this one is
   answered. Do not list what comes later.
2. **One short German sentence** for the question; the context in at most one
   more line. A newcomer must be able to decide from it (rule 9).
3. **Answers as chips.** End the comment with one last line
   `wahl: ["…", "…"]`: two to four short answers, **the recommended one
   first**. Homes turns it into buttons and hides the line.
4. **„Später weiter“ is always a chip.** It stops the questioning; the card keeps
   its place. „weiter“ resumes at the same question, not at the start.
5. **A word or a tap is enough; free text is always allowed.** „ja“, „nein“,
   „passt“, or his own wording of the line („Ändern …“, then he writes it).
6. **After each answer, one line on what changed**, then the next question in
   the same comment: „Übernommen: „Kurze Antworten.““ — never a summary of
   everything so far.
7. **A progress line**: „3 von 12 · Code und Prüfungen“. For a group:
   „11–15 von 25 · …“.
8. **Group only where it is safe**: all about one thing, none changes a rule he
   set himself. Then: „Diese 3 zu Code-Prüfungen gehören zusammen: alle
   übernehmen?“ with `["Alle übernehmen", "Einzeln", "Keine", "Später weiter"]`.
   Anything else goes one by one.
9. **Understandable at first hearing** — by someone who just drops by (a CEO, a
   CTO, a consultant) to understand and help decide, not only by someone who
   knows today's wording. Say **what is decided, why it matters, and what each
   answer leads to**, in everyday words. No project terms, abbreviations, card,
   issue or PR numbers, paths, file or code names, unless the same sentence
   explains them.
   Self-check before you post: **„Versteht das jemand, der heute zum ersten Mal
   zuhört?“**
10. **Stop when nothing is left**, and say in at most three lines what now
    holds (on „Wissen“: how many lines WISSEN.md has, about him and about the
    box, and what this round took and left out).

How each question is worded (du, the effect first, no internal terms, what
happens if he does nothing, four short lines) is the skill
`schreib-fuer-menschen`; this one is how to go through several.

## Examples

Good — one question, its consequence, chips, recommended first:

```
3 von 25 · Wie du arbeitest
Soll sich jeder Arbeiter das merken: „Nie eine Dauer versprechen, bevor sie gemessen ist.“?
wahl: ["Übernehmen", "Weglassen", "Ändern …", "Später weiter"]
```

After his tap, what changed and the next question in one comment:

```
Übernommen: „Nie eine Dauer versprechen, bevor sie gemessen ist.“
4 von 25 · Wie du arbeitest
Soll sich jeder Arbeiter das merken: „Erst die Entscheidung, dann die Erklärung.“?
wahl: ["Übernehmen", "Weglassen", "Ändern …", "Später weiter"]
```

Bad — needs today's project to follow, and asks three things at once:

```
Soll ich #1347 per laib_updates auf t_141a5620 anwenden, und 5–9 auch? Und was ist mit ADR 0032?
```

Better — what is decided and what follows, in everyday words:

```
Die neue Version der Werkstatt ist fertig. Soll sie heute Nacht von allein kommen oder jetzt gleich (die Werkstatt ist dann zwei Minuten weg)?
wahl: ["Heute Nacht", "Jetzt gleich", "Später weiter"]
```

## On the card „Wissen“

`werkstatt-wissen` asks these questions itself (dev's pass every few minutes):
you never repeat them, and a chip answer („Übernehmen“, „Weglassen“, „Alle
übernehmen“, „Einzeln“, „Keine“, „Ändern …“, „Später weiter“, „weiter“) is the
Werkstatt's to apply. When he talks to you there, answer by these rules. A
„Bearbeiten“ card changes the knowledge through the same questions:
`werkstatt-wissen vorschlagen "<neu>" --statt "<alt>"` or `werkstatt-wissen
streichen "<alt>"`; the owner is then asked on „Wissen“. Your proposed line is
refused if it carries a number, a path or a code name without explanation.
