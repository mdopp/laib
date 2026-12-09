---
name: modelltest-plan
description: Nachts jede Stunde von 1 bis 5 Uhr — die Modelltests, die der Besitzer auf der Seite Modelltest geplant hat, einer nach dem anderen; nur wenn niemand die Grafikkarte hält und kein anderer Test läuft.
compatibility: Eine Routine der Werkstatt (ADR 0039 §5), gestartet von werkstatt-routinen; ihr run.py startet `werkstatt modelltest plan` im Hintergrund und legt keine Karte. Die Tests legen ihre eigenen Karten „Modelltest:“, wie jeder Test.
metadata:
  trigger: "0 1-5 * * *"
---
Die geplanten Modelltests der Seite Modelltest (apps.<domain>/modelltest/, „Planen“). Das Skript fragt die Seite nach ihrem Plan und arbeitet ihn ab: je Eintrag ein Test, der seinen Stand an die Seite meldet (läuft, fertig, Fehler mit dem Satz). Es startet nur, solange niemand die Grafikkarte hält und kein anderer Modelltest läuft, und beginnt nach sechs Stunden keinen neuen mehr. Diese Routine legt selbst keine Karte.
