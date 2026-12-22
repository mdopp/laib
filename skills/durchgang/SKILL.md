---
name: durchgang
description: Wenn ein Durchgang rot endet — die Ursache lesen und auf die Karten schreiben, Unbeteiligtes einzeln neu vorschlagen, dem Besitzer sagen, was nur er tun kann, alles Technische an die Werkstatt geben.
compatibility: Laibs Operator (laib-operator) mit seinem run.py; allowed-tools begrenzt, was der Kern der Pflicht gewährt (geschnitten mit der Hand), die übrigen Regeln stehen im Skript (RULES).
metadata:
  trigger: "ereignis: durchgang-rot"
allowed-tools: laib_journal laib_inbox laib_logs laib_propose laib_aufgabe laib_note
---
Ein Durchgang ist rot geendet und zurückgenommen. Der Ablauf liest Journal und Log selbst; das Modell sagt je in einem Satz die Ursache, was nur ein Mensch tun kann und was Arbeit für die Werkstatt ist.
