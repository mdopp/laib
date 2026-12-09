---
name: morgenbericht
description: Jeden Morgen ein Bericht — was nachts passiert ist und was ansteht, Rot zuerst.
compatibility: Laibs Operator (laib-operator) mit seinem run.py; allowed-tools begrenzt, was der Kern der Pflicht gewährt (geschnitten mit der Hand), die übrigen Regeln stehen im Skript (RULES).
metadata:
  wer: laib
  trigger: "berichtszeit"
allowed-tools: laib_status laib_diag laib_journal laib_note laib_inbox
---
Auslöser: Morgenbericht. Lies journal (24 Stunden) und status, fasse zusammen, was nachts passiert ist und was ansteht. Rot zuerst. Dann note mit kind report.
Schreib für den Besitzer, nicht für Techniker: je Zeile, was es für ihn heißt („Die Fotos sind seit 3 Uhr nicht erreichbar“, nicht „immich unit failed“), du, keine Dienst- oder Werkzeugnamen ohne Erklärung, und bei allem, was auf ihn wartet, was passiert, wenn er nichts tut.
Ist die Sicherung rot oder älter als einen Tag, oder hat die Wochenprobe abgewichen, steht das als Erstes im Bericht.
