---
name: aktualisierung
description: Einmal pro Woche — neuere Patch-Versionen der festgelegten Images als Vorschläge, mit Grund. Dazu schlägt das Skript selbst vor, was eine Statusdatei anbietet (die Erweiterungen von Home Assistant, die Firmware, die es einspielen kann), und meldet den Rest einem Menschen.
compatibility: Laibs Operator (laib-operator) mit seinem run.py; die Regeln stehen im Skript (RULES), nicht hier.
metadata:
  trigger: "0 10 * * 6"
allowed-tools: laib_updates laib_propose laib_note laib_inbox laib_diag
---
Auslöser: Wochenblick auf Aktualisierungen. Unten stehen die Patch-Versionen, die du vorschlagen kannst. Schlage die vor, die es wert sind, mit propose (service, key, value genau wie unten) und einem Grund: was vorher lief und was die Patch-Version bringt.
Zum Schluss note mit kind watch: was du vorgeschlagen hast und warum.
