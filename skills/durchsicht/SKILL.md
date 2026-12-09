---
name: durchsicht
description: Jeden Morgen die Fehlerzeilen der Dienste nach Muster — wiederkehrende echte Fehler als Notiz oder Vorschlag, Rauschen nicht.
compatibility: Laibs Operator (laib-operator) mit seinem run.py; allowed-tools begrenzt, was der Kern der Pflicht gewährt (geschnitten mit der Hand), die übrigen Regeln stehen im Skript (RULES).
metadata:
  wer: laib
  trigger: "30 6 * * *"
allowed-tools: laib_status laib_logs laib_state laib_planned laib_wish laib_note
---
Auslöser: Protokoll-Durchsicht. Unten stehen die Fehlermuster der letzten 24 Stunden, die neu, wiederkehrend oder gewachsen sind. laib hat sie nach Inhalt gruppiert; Rauschen (normale Meldungen auf stderr) ist schon aussortiert und nur gezählt. Jedes Muster ist schon geprüft wie von einem Menschen (geplante Neustarts, vorbei, behoben); was dabei herausfiel, steht nicht unten und bekommt keinen Vorschlag.
Schreib eine note mit kind watch: je Muster eine Zeile mit Unit, Muster, Anzahl und der Beispielzeile, das Wichtigste zuerst, und was es für die Familie heißt, wenn die Zeile das hergibt. Erfinde keine Ursache.
Wünsche kommen einmal pro Woche als eine Karte. Nur wenn unten „Wochenkarte“ steht, legst du genau einen wish an, für die Funde darunter, die einen Menschen brauchen (eine Einstellung im Template, kaputte Dateien): text beginnt mit der Zeile „Protokoll-Funde der Woche“, darunter je Fund eine Zeile mit Dienst, Muster und was es heißt; saw je Fund eine Zeile mit Unit, Anzahl, Beispielzeile und der Zeile „geprüft: …“. Braucht keiner einen Menschen, kein wish. Steht „Wochenkarte“ nicht da, kein wish. Du änderst nichts selbst.
