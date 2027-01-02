---
name: fremde-aenderungen
description: Jede Stunde — ob jemand von außen eine Änderung an Homes, Laib oder ihren Geschwistern vorschlägt. Sind alle festen Prüfungen grün, liest sie ein Prüfer gegen die Regeln; was sie nicht erfüllt, geht mit Auflagen zurück, was sie erfüllt, kommt als Karte zum Besitzer.
compatibility: Eine Routine der Werkstatt (ADR 0039 §5), gestartet von werkstatt-routinen; ihr run.py holt den Prüfer aus github.com/mdopp/blaupause (nur main) und legt die Karten. Der Prüfer liest nur, er führt nichts aus.
metadata:
  trigger: "20 * * * *"
---
Die Änderungen anderer. Das Skript fragt GitHub und legt je Änderung, der nach den Regeln nichts fehlt, eine Karte, die auf den Besitzer wartet. Angenommen ist sie damit nicht: das entscheidet nur er, bei GitHub.
