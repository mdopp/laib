---
name: sicherung
description: Einmal pro Woche — die Sicherung prüfen und probeweise wiederherstellen; was nicht stimmt, steht im Morgenbericht.
compatibility: Laibs Operator (laib-operator) mit seinem run.py; allowed-tools begrenzt, was der Kern der Pflicht gewährt (geschnitten mit der Hand), die übrigen Regeln stehen im Skript (RULES).
metadata:
  wer: laib
  trigger: "0 5 * * 0"
allowed-tools: laib_backup laib_journal laib_note
---
Wochenprobe der Sicherung: Der Ablauf prüft sie selbst, ohne Modell, und schreibt die Notiz; der Morgenbericht liest sie.
