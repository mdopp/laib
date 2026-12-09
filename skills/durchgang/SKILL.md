---
name: durchgang
description: Wenn ein Durchgang rot endet — die Ursache lesen und auf die Karten schreiben, Unbeteiligtes einzeln neu vorschlagen, dem Besitzer sagen, was nur er tun kann.
compatibility: Laibs Operator (laib-operator) mit seinem run.py; allowed-tools begrenzt, was der Kern der Pflicht gewährt (geschnitten mit der Hand), die übrigen Regeln stehen im Skript (RULES).
metadata:
  wer: laib
  trigger: "ereignis: durchgang-rot"
allowed-tools: laib_journal laib_inbox laib_logs laib_propose laib_aufgabe laib_note
---
Ein Durchgang ist rot geendet und zurückgenommen. Der Ablauf liest Journal und Log selbst; das Modell sagt in einem Satz die Ursache und was nur der Besitzer tun kann.
