---
name: versionen
description: Jede Nacht — neue Stände aller Images geprüft; Routine spielt sich selbst ein, der Rest kommt als ein Vorschlag mit dem Grund.
compatibility: Laibs Operator (laib-operator) mit seinem run.py; allowed-tools begrenzt, was der Kern der Pflicht gewährt (geschnitten mit der Hand), die übrigen Regeln stehen im Skript (RULES).
metadata:
  wer: laib
  trigger: "30 5 * * *"
allowed-tools: laib_updates laib_propose laib_note laib_inbox
---
Das Skript prüft die neuen Stände der Images und schlägt sie vor; das Modell urteilt NORMAL oder AUFPASSEN und fasst die Änderungsnotizen zusammen, ohne Werkzeuge.
