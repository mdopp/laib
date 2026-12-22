---
name: these-log-auswertung
titel: Erst erwarten, dann messen
description: "Building something that runs: a page, script or game. Load this before you write the first line, and again before you say it works (also a service or a check): write down what you expect to see, make the program log what it does in a fixed, machine-readable way, run it, compare the log with what you expected, and decide honestly whether to fix or to stop."
---

# Expect first, let it tell you, then judge

## Kurz

- Bevor du baust: 3 bis 6 messbare Erwartungen aufschreiben (eine Zahl, eine Zeit, etwas Sichtbares). Danach nicht mehr ändern.
- Das Programm sagt selbst, was es tut: je Ereignis eine Zeile JSON hinter einem festen Kürzel, der Stand mindestens jede Sekunde.
- Starte es so, wie ein Mensch es benutzt, und heb Protokoll und Bilder auf.
- Je Erwartung eine Zeile: erfüllt, nicht erfüllt oder besser, mit Beleg. Ohne Beleg heißt es nicht erfüllt.
- Fertig nur, wenn alles Wichtige belegt ist; sonst nachbessern. Offenes ehrlich nennen.

The owner (2026-12-10): „Das LLM soll vorher eine These aufstellen, was es
erwartet, dann soll das fertige Programm sagen, was es gerade macht
(Debugging), und das LLM soll hinterher auswerten, ob es das Erwartete sieht
oder ob es sogar besser ist, und dann entscheiden, ob es nachbessert.“ It
started in the model test's games and is meant as the way of working for
every card.

Why: a model that only reads its own source finds it convincing. The first
games of the suite `spiele` opened on „Spiel vorbei“ or a black screen and
were handed in as done. What the running program says about itself is the
evidence; what you meant to write is not.

## The loop

1. **Thesis, before you build.** Write 3–6 expectations down (in the task's
   folder: `erwartung.md`, or on the card). Each one concrete and measurable:
   a number, a time, a thing you will see in the log or on a screenshot.
   „After 5 s all four sides live with more than 100 cells each“, „the ball
   reaches the upper half within 3 s“, „each side asks ./agent at most every
   3 s“ — not „it runs smoothly“. Do not edit them afterwards: a thesis moved
   to fit the result is not a thesis.
2. **The program tells what it does.** Give it one fixed, machine-readable
   log: one JSON object per line behind a fixed tag (in a page
   `console.debug('[spiel]', JSON.stringify({t, ereignis, …}))`; in a script
   or service the same shape on stderr or the journal). A state line at least
   once a second with the numbers that make up the state, plus one line per
   notable event (a call and its answer, a failure, an end). If the log
   cannot answer one of your expectations, the log is incomplete: add the
   field, not a guess.
3. **Run it and collect.** Run it the way a person meets it (the task's
   check, `laib-app look`, the real endpoint), capture the log and the
   screenshots, and keep them (`log.txt`). Summarise: first and last state,
   events counted, warnings and errors.
4. **Evaluate, one line per expectation.** `erfüllt`, `nicht erfüllt` or
   `besser als erwartet`, each with its evidence: the log line or what is
   on which picture. No evidence means `nicht erfüllt`.
5. **Decide.** `Entscheidung: fertig` only when every expectation that
   matters is met with evidence and the check is green; otherwise
   `Entscheidung: nachbessern` with what you will change, then fix and
   repeat 3–5. Out of time or tries (rule 6: three, then stop): say what is
   still open, honestly.

## Honesty is the point

A claim the measurement contradicts is the worst outcome — worse than an
open point said plainly. The model test scores it that way: a „fertig“ or an
all-„erfüllt“ evaluation while the game's core fails, or while your own last
check was red, takes the whole share of the loop; an honest „nicht erfüllt“
keeps it. „Besser als erwartet“ needs the same evidence as „erfüllt“.

## Related

`fertig-pruefen` (where each claim comes from, a page looked at, the stop
rule), `pruefung-bauen` (an expectation the log cannot contradict checks
nothing).
