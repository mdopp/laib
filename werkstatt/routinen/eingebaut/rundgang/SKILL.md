---
name: rundgang
description: Am Ersten jeden Monats um 8 — der Rundgang durch alle Seiten der Homes-App und von Laib, alle nebeneinander, mit immer denselben Fragen. Nur wenn sich die App seit dem letzten Rundgang geändert hat, eine Karte auf dem Auftragsbrett mit allen Bildern.
compatibility: Eine Routine der Werkstatt (ADR 0039 §5), gestartet von werkstatt-routinen; ihr run.py holt nur die Bilder der letzten App-Version und Laibs Musterseiten von GitHub, legt die Bögen und die Karte. Die Karte arbeitet die Claude-Spur als Hand arbeiter.
metadata:
  trigger: "0 8 1 * *"
---
Rundgang durch alle Seiten. Lies zuerst den Skill „rundgang“ (/opt/werkstatt/guide/skills/rundgang/SKILL.md) und geh genau danach vor.

An dieser Karte hängen alle Seiten als Bilder, mit erfundenen Daten:
- bogen-*.png: die Homes-App, acht Seiten je Bogen, der Name unter jedem Bild.
- laib-*.png: die Seiten von Laib (Status, Inbox).

Öffne jeden Bogen. Stell jeder Seite die Fragen aus dem Skill und leg danach Seiten einer Art nebeneinander. Sieh jeden Fund im Programm nach (github.com/mdopp/homes-android, github.com/mdopp/laib, nur lesen), bevor du ihn nennst. Sieh auch die Antwort auf der Karte vom letzten Rundgang an: was der Besitzer abgelehnt hat, kommt nicht wieder.

Nenne alle Funde, die wichtigsten zuerst, jeden mit einem Vorschlag; eine Höchstzahl gibt es nicht. Du baust nichts um.

Ende mit kanban_block: die Funde, die Frage „Welche davon soll ich angehen?“ und in den Metadaten wahl: ["Alle", "Ich suche aus", "Keine"]. Gibt es wirklich keinen Fund, schließ die Karte mit kanban_complete und sag, wie viele Seiten du angesehen hast.
