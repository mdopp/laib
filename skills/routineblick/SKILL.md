---
# The ten-minute look (ADR 0023 §6): what the tick did before skills. No script: the Operator's Go reads
# diag first (#543): unchanged since the last look, no model and no note; a finding diag offers a repair
# for (not red, red is vorfall's) becomes one repair proposal, filed once until it changes; findings
# already noted reach the model only as a count. #550: its context is diag and the last journal lines, in
# its own budget; updates and firmware are aktualisierung's. #1168/#1181: a finding's neue_aufgabe becomes
# that task, added by the runner (aufgabe is not on the model's menu).
name: routineblick
description: Alle zehn Minuten ein Blick auf die Box — eine Zeile, wenn sich etwas geändert hat.
compatibility: Laibs Operator (laib-operator); allowed-tools begrenzt, was der Kern der Pflicht gewährt (geschnitten mit der Hand); den Blick vorher (diag; unverändert heißt kein Modell) macht der Operator selbst.
metadata:
  wer: laib
  trigger: "takt"
allowed-tools: laib_status laib_diag laib_repair laib_aufgabe laib_note
---
Auslöser: Routineblick. Prüfe status und diag. Wenn alles grün ist, note mit kind watch in einem Satz; sonst beschreibe in der Notiz, was neu gelb oder rot ist oder nicht mehr da ist.
Was diag als schon gemeldet zusammenfasst, wiederholst du nicht. Reparaturen, die diag anbietet, sind schon vorgeschlagen; das hängt laib selbst an deine Notiz an.
