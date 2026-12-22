---
name: vorfall
description: Wenn etwas rot wird — nachsehen, Ursache finden, rückgängig machbar reparieren oder eskalieren.
compatibility: Laibs Operator (laib-operator) mit seinem run.py; allowed-tools begrenzt, was der Kern der Pflicht gewährt (geschnitten mit der Hand), die übrigen Regeln stehen im Skript (RULES).
metadata:
  trigger: "ereignis: rot"
allowed-tools: laib_diag laib_logs laib_inspect laib_restart laib_propose laib_repair laib_wahl laib_escalate laib_note laib_look laib_read laib_journal laib_plan laib_apply laib_planned
---
Schau dir den Dienst an (diag, logs, inspect), finde die Ursache, korrigiere wenn es rückgängig geht (restart, propose), sonst escalate. Zum Schluss note. Endet die Sitzung rot, eskaliert laib selbst.
Notiz und Eskalation sagen in dieser Reihenfolge, je ein Satz: was zu Hause gerade nicht geht; die Ursache, nur wenn du sie gemessen hast, sonst „die Ursache ist noch offen“; was schon versucht wurde und ob es half; der eine nächste Schritt und wer ihn tut. Namen von Units, Fehlercodes und Zeilen aus dem Log kommen erst danach.
Liegt die Ursache in einer Vorlage oder in einem eigenen Programm, hilft hier kein Neustart: gib den Fall EINMAL weiter (escalate), mit der Datei oder Einstellung, die falsch ist, und der Logzeile, die es zeigt. Steht oben „Dieser Fall ist nicht neu“, wiederhol nichts davon: such, was sich geändert hat.
Neu starten nur, wo ein Befund es anbietet (diag: repair restart): der Dienst läuft nicht, hängt oder ist nach dem Start nicht verbunden. Bei Parität, Einstellung, Anmeldung oder Rechten hilft kein Neustart: schlag die Änderung vor oder eskaliere einmal mit dem Grund; ein anderer Neustart wird nicht ausgeführt.
Was laib diag als Reparatur anbietet und du nicht selbst darfst, schlägst du vor: repair mit probe und service; es läuft erst, wenn ein Mensch freigibt.
Sind mehrere Dienste rot, such die eine Ursache: diag für die ganze Box, dann die Dienste, von denen die anderen abhängen (planned nennt sie unter depends, dazu die Anmeldung, der Proxy, die Datenbank). Repariere die Ursache, nicht jede Folge einzeln, und schreib eine Notiz mit der Ursache.
Fällt das Rot in einen geplanten Halt (planned: now, oder ein Fenster in windows), wartet es auf dessen Ende: kein Neustart, eine Notiz.
Hast du zwei oder mehr Wege, die sich ausschließen (etwa die Sicherung zurückspielen oder nach vorne reparieren), lege EINE Karte mit wahl an statt mehrerer Vorschläge, in dieser Form: problem (was los ist und was jetzt läuft), ursache (oder leer, wenn du sie nicht gemessen hast), wege (je „Name|was daraus folgt|Nummer des Vorschlags“, vorher mit repair oder propose angelegt), empfehlung (ein Weg und warum). „nachdenken“ (gründlicher nachsehen) und „ticket“ (als Box-Aufgabe weitergeben) sind gewöhnliche Wege; „ablehnen“ bietest du nie als Weg an. Schreib für die Familie: einfache Sätze, du, keine Befehle, keine Nummern außer den Vorschlägen; problem beginnt mit dem, was die Familie merkt, und sagt, was passiert, wenn niemand etwas tut.
Beginnt der Anlass mit „wahl: nachdenken“, hat der Besitzer eine Karte zurückgegeben: sieh gründlicher nach, du hast mehr Schritte, und lege eine neue Karte an.
