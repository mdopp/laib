# Abläufe — what the owner and the family see Laib do

Every program of the household writes down its behaviour as numbered
scenarios („Abläufe“, owner 2026-11-12), in plain German, as the family or
the owner would tell it: what they see and do, not how the code does it.
Each scenario is proven by at least one test that names its id;
`scripts/ablaeufe.py` fails CI otherwise (`docs/TESTING.md`).

The format: a heading that starts with the id and one sentence, then two to
five short lines Wenn/Dann (also „Und“). The id is `<PREFIX>-<n>`, one
prefix per repo (laib: `L`), numbers never reused. A test names it in a
comment or its name: `// Ablauf L-12` (`# Ablauf L-3, L-4` for several,
`ablauf:L-12` in a test title).

```
### L-12 Ein Satz, was passiert
Wenn der Owner …
Dann sieht er …
```

A feature PR adds or changes its scenario and the test naming it. A
scenario no test proves yet is in `scripts/ablaeufe-baseline.txt`, which
only shrinks.

## Inbox und Freigaben

### L-1 Ein neuer Vorschlag meldet sich beim Owner
Wenn ein Agent oder die Box selbst etwas ändern will,
Dann bekommt der Owner im Chat eine Zeile „Freigabe #N: …“ mit dem Link auf die Karte.
Und antwortet der Bote nicht, kommt dieselbe Zeile per Mail.

### L-2 Jede Karte sagt in Klartext, was sich ändert
Wenn der Owner die Inbox öffnet,
Dann sagt jede Karte in einem Satz, was sich ändert, was es für die Familie heißt, ob man es zurücknehmen kann, wer es will und warum, das Meiste davon unter „Mehr“ (L-77).
Und der Diff steht nur unter „Mehr“, nie roher Fehlertext.

### L-3 Jede Karte hat dieselbe Knopfreihe
Wenn eine Karte offen ist,
Dann steht zuerst „Freigeben“, daneben „Ablehnen“, rechts „Mehr“.
Und kommt etwas nicht mit einem Tipp zurück, ist „Freigeben“ nicht hervorgehoben und der Grund steht darüber; bei „hoch“ steht es erst unter „Mehr“ (L-78).

### L-77 Eine Karte ist kurz, der Rest steht unter „Mehr“
Wenn der Owner die Inbox öffnet,
Dann zeigt jede Karte nur, was sie bringt, eine leise Zeile, wer das vorschlägt, was Laib daran ändert und ob es sich zurücknehmen lässt, und darunter die Knöpfe.
Und was sich ändert, wer es will und warum, das Gewicht und das Technische stehen unter „Mehr“.

### L-78 Bei „hoch“ gibt es „Freigeben“ erst unter „Mehr“, mit dem, was es tut
Wenn eine Karte einen neuen Dienst, einen Schlüssel, einen öffentlichen Pfad, ein Skript auf der Box oder Löschen bringt,
Dann steht in der Knopfreihe nur „Freigeben unter ‚Mehr‘“ und „Ablehnen“,
Und erst unter „Mehr“ steht der Knopf, und er sagt, was er tut, etwa „Öffentlichen Pfad freigeben“.

### L-79 Hoch zuerst, Schritte beieinander
Wenn mehrere Karten offen sind,
Dann stehen die mit „hoch“ oben, dann „mittel“, dann „niedrig“,
Und eine Karte, die auf eine andere wartet, steht direkt hinter ihr, beide unter einer Zeile wie „Mosquitto vor Scanner – 2 Schritte“.

### L-4 Nach „Freigeben“ bleibt die Karte an ihrem Platz
Wenn der Owner eine Karte freigibt,
Dann bleibt sie, wo sie war, und zeigt ohne Knöpfe, was die Box gerade tut („sichert immich“, „startet immich“), dann „fertig“.
Und die Seite lädt sich dabei nie als Ganzes neu.
Und die Karte behält dabei mindestens ihre Höhe, bis die Seite neu geladen wird: kein Knopf darunter rutscht unter den Finger; ein Knopf, der sich doch bewegt hat, nimmt 0,6 Sekunden lang keinen Tipp an.

### L-5 Ablehnen fragt nach dem Warum, „nicht jetzt“ zählt gegen niemanden
Wenn der Owner „Ablehnen“ tippt,
Dann fragt die Karte „Warum nicht? (optional)“ mit „Ablehnen bestätigen“ und „Abbrechen“.
Und der Grund steht beim Vorschlag; „nicht jetzt“ gilt als „später“, nicht als Nein.

### L-6 „Alle freigeben“ ist eine Bestätigung, jede Karte läuft für sich
Wenn zwei oder mehr Karten offen sind und der Owner „Alle freigeben“ tippt,
Dann nennt eine Seite genau diese Karten und gibt nach einer Bestätigung jede einzeln frei.
Und was löscht oder was die Prüfung markiert hat, bleibt für die Einzelfreigabe liegen, mit Grund.

### L-7 Freigegeben wird nur in der Inbox
Wenn ein Agent oder der Chat etwas freigeben will, das nur ein Mensch darf,
Dann lehnt Laib ab, mit dem Grund.
Und ein Agent darf nie seinen eigenen Vorschlag freigeben.

### L-110 „Mit der Box besprechen“: eine Karte erklärt, was zu entscheiden ist
Wenn der Owner auf einer offenen Karte der Inbox „Mit der Box besprechen“ tippt,
Dann öffnet sich in der Homes-App ein Auftrag mit allem, was die Inbox-Karte weiß (worum es geht, wer es will und warum, was sich ändert, die Wege, die Quellen), und ein Arbeiter der Werkstatt erklärt ihn so, dass ihn jemand versteht, der zum ersten Mal davon hört: was entschieden wird, warum, und wohin jede Wahl führt; dann beantwortet er Fragen.
Und ein zweiter Tipp auf dieselbe Karte öffnet denselben Auftrag, keinen neuen.
Und entschieden wird nur in der Inbox: der Auftrag führt mit „Zur Entscheidung“ zurück, und der Arbeiter kann nicht freigeben oder ablehnen (L-104).
Und Nummern, Adressen und Konten einer Person kommen nicht auf den Auftrag; die stehen nur in der Inbox.
Und ohne Homes oder ohne den Boten (kein Auftragsbrett) fehlt der Knopf.

### L-8 Eine Freigabe antwortet sofort, auch wenn die Box arbeitet
Wenn der Owner freigibt, während die Box noch etwas anwendet,
Dann antwortet die Karte sofort mit „wartet, bis die Box mit der Arbeit davor fertig ist“.
Und drei Freigaben in dieser Zeit werden zusammen in einem einzigen weiteren Lauf angewandt.

### L-9 Ein roter Lauf nimmt nur die rote Freigabe zurück
Wenn ein Lauf mit mehreren Freigaben nicht grün endet,
Dann wendet Laib jede Freigabe noch einmal allein an, in ihrer Reihenfolge, und behält die grünen.
Und nur die rote Karte sagt „zurückgenommen“, mit den Freigaben aus demselben Lauf, die angewendet sind; nur für sie kommen die Folgekarten.

### L-10 Ein roter Lauf mit Daten lässt die Daten stehen und bietet zwei Wege
Wenn ein Update eines Dienstes mit Daten nicht richtig läuft,
Dann läuft das alte Programm wieder und die Karte sagt, dass die Daten auf dem Stand nach dem Update sind.
Und sie bietet „Sicherung zurückspielen“ und „Nach vorne reparieren“, je ein Tipp.

### L-50 Ein roter Durchgang sagt auf seinen Karten, warum
Wenn ein Durchgang mit mehreren Freigaben rot endet und Laib ihn zurückgenommen hat,
Dann liest der Operator Journal und Log und schreibt die Ursache in einem Satz auf die Karten des Durchgangs und ihre Folgekarten: „Der Operator hat nachgesehen: …“.
Und was mit dem Fehler nichts zu tun hatte, schlägt er einzeln neu vor, so wie es war; freigeben muss es wieder ein Mensch.

### L-67 Wo sich mehrere Wege ausschließen, liegt eine Karte da, auf der man einen wählt
Wenn der Operator ein Problem sieht, bei dem sich zwei oder mehr Wege ausschließen,
Dann liegt eine Karte in der Inbox: was los ist, die Ursache oder „nicht gemessen“, jeder Weg mit dem, was daraus folgt, und welchen der Operator empfiehlt.
Und jeder Weg ist ein Tipp; „noch einmal gründlicher nachsehen“ und „als Box-Aufgabe weitergeben“ sind Wege wie die anderen, die Wege haben keine eigenen Karten daneben.
Und die Karte hat kein eigenes „Freigeben“, nur „Ablehnen“.

### L-68 Wer einen Weg wählt, schließt die anderen
Wenn jemand auf der Karte einen Weg antippt, in der Inbox, am Shell oder per Signal,
Dann sind die anderen Wege abgelehnt („anderer Weg gewählt“) und die Karte ist erledigt.
Und lehnt jemand die Karte ab, sind alle Wege abgelehnt.
Und „noch einmal gründlicher nachsehen“ schickt das Problem an den Operator zurück, „als Box-Aufgabe weitergeben“ legt eine Aufgabe für die Admins an; auf der Box ändert sich dabei nichts.

### L-51 Was nur der Owner tun kann, wird eine Box-Aufgabe
Wenn die Ursache eines roten Durchgangs etwas ist, das nur der Owner erledigen kann,
Dann steht dafür eine Box-Aufgabe bei den Admins, mit der Ursache als Grund.
Und der Operator gibt dabei nichts frei, umgeht keine Zustimmung und keine Sperre.
Und nur, was an einem Menschen hängt: etwas kaufen oder anschließen, ein Passwort, ein Konto, eine Entscheidung; Prüfen, Einstellen und Reparieren übernimmt die Werkstatt (L-218).

### L-11 Verkettete Freigaben laufen in ihrer Reihenfolge
Wenn eine Karte auf eine andere, einen Schlüssel oder eine Version wartet,
Dann kann der Owner sie vorab freigeben, und sie läuft erst, wenn das da ist, in ihrer Reihenfolge.
Und eine Karte, die auf einen Schlüssel wartet, verlinkt dessen Formular.

### L-48 Eine Vorbedingung lässt die Karte warten statt rot werden
Wenn beim Anwenden etwas fehlt, das nur der Owner tun kann,
Dann wird die Freigabe nicht rot, sondern legt eine Box-Aufgabe an und wartet darauf, schon freigegeben.
Und ist die Aufgabe erledigt, wendet Laib die Änderung von selbst an.

### L-49 Erweiterungen installieren bestätigt den Warnhinweis des Marktplatzes
Wenn der Owner eine Karte „Erweiterungen installieren“ für Home Assistant freigibt,
Dann sagt die Karte vorher, dass diese Freigabe sein Einverständnis zum Warnhinweis des Marktplatzes ist.
Und Laib bestätigt den Hinweis in Home Assistant für seinen eigenen Benutzer, nur wenn er neu ist, bevor es installiert.
Und lässt Home Assistant das nicht zu, wartet die Karte auf eine Aufgabe für den Owner, statt rot zu werden.

### L-12 „Zurücknehmen“ gibt es nur, wo es etwas rückgängig macht
Wenn eine Freigabe fertig ist,
Dann bietet die Karte „Zurücknehmen“ nur, wenn es etwas zurückbringt.
Und ein neu installierter Dienst wird dabei entfernt, seine Daten bleiben.
Und ein Tipp auf „Zurücknehmen“ nimmt noch nichts zurück: die Karte fragt an Ort und Stelle „Wirklich zurücknehmen?“ mit „Nein“ und „Ja, zurücknehmen“.
Und hat eine spätere Karte dieselbe Datei danach geändert, sagt die Karte: „#740 lässt sich nicht allein zurücknehmen, weil #742 dieselbe Datei danach geändert hat. Zurück auf den Stand vor #740? Das nimmt auch #742 zurück.“; „Ja, alle zurücknehmen“ nimmt beide in einem Lauf zurück, nie steht eine Meldung von git auf der Seite.

### L-13 Ein überholter Vorschlag wird neu berechnet oder sagt, warum nicht
Wenn sich seit dem Vorschlag etwas geändert hat,
Dann wendet Laib ihn nur an, wenn er genau das tut, was der Owner gesehen hat.
Sonst heißt die Karte „veraltet“ mit dem Grund, und ein späterer Vorschlag zum Gleichen ersetzt den älteren.
Und steht das Vorgeschlagene schon so auf der Box, weil eine andere Karte es mitgebracht hat, ist die Karte erledigt und kein Fehler.
Und liegt für ein Update schon eine Karte da, gleich von wem, legt Laib keine zweite dazu.

### L-14 Der Owner erfährt im Chat, wie es ausging
Wenn ein freigegebener Vorschlag fertig gelaufen oder zurückgenommen ist,
Dann wird die Chat-Zeile, die ihn angekündigt hat, entsprechend markiert.

### L-15 Ein neues Programm für einen Dienst mit Daten wartet auf einen Menschen
Wenn ein neueres Image für einen Dienst mit Daten vorgeschlagen wird und es keine Routine ist (L-70),
Dann muss ein Mensch es freigeben.
Und vor dem Update sichert Laib die Daten des Dienstes, auch bei einer Routine.

### L-165 Ein neues Sprachmodell ist eine Karte, kein Update von Laib
Wenn die Werkstatt ein neues Modell (oder eine andere Quantisierung, ein anderes Fenster) auf die Box bringen will (ADR 0041),
Dann liegt dafür eine Karte in der Inbox: „Sprachmodell: Modell „Qwen 5 27B (Test)“ kommt dazu“, mit dem Hinweis, dass die Box die Gewichte im Hintergrund lädt; nur der Owner gibt sie frei, auch wo Laib eine Einstellung sonst selbst einspielt.
Und ist der Eintrag falsch (ein Feld, das die Vorlage nicht kennt, ein Fenster unter 64000, ein fehlendes repo oder file, ein Pfad mit „..“), entsteht keine Karte: Laib sagt dem Vorschlagenden auf Deutsch, was falsch ist.
Und nach dem Ja startet das Sprachmodell neu, lädt die Gewichte im Hintergrund, und das Modell steht in der Liste, die der Modelltest und das Auftragsbrett lesen; ein Release von Laib braucht es nicht.

### L-169 Ein Sprachmodell entfernen ist eine Karte, und seine Gewichte gehen mit
Wenn der Owner auf der Seite Modelltest ein Modell entfernt und die Werkstatt es vorschlägt (`ENTFERNT_<ALIAS>`, ADR 0041),
Dann liegt dafür eine Karte in der Inbox: „Sprachmodell: Modell „Qwen 4 Q3“ wird von der Box gelöscht“; nur der Owner gibt sie frei.
Und nach dem Ja startet das Sprachmodell ohne das Modell neu, und die Dateien des Modells, die kein anderes Modell braucht, sind gelöscht; das Modell des Haushalts bleibt immer.
Und nimmt er die Karte zurück, sagt sie „Modell „Qwen 4 Q3“ kommt zurück“, und die Box lädt die Gewichte wieder.

## Schlüssel

### L-16 Schlüssel hinterlegen, ohne Konsole
Wenn der Owner auf der Box-Seite „Schlüssel hinterlegen“ öffnet,
Dann sieht er je Dienst die Schlüssel mit ihrem deutschen Namen, „fehlt“ oder „hinterlegt“, nie den Wert.
Und nach dem Speichern sagt die Seite „<Schlüssel> hinterlegt, <Dienst> neu gestartet“.

### L-17 Ein Link führt direkt zu einem Schlüssel und wieder zurück
Wenn eine App oder ein Befund auf `/schluessel?name=…&zurueck=…` verlinkt,
Dann öffnet sich genau dieses Formular mit Erklärung, woher man den Schlüssel bekommt.
Und „Zurück“ gibt es nur auf eine Adresse der eigenen Domain.

### L-18 Homes zeigt, auf welche Schlüssel die Box wartet
Wenn etwas auf der Box einen fehlenden Schlüssel braucht,
Dann steht er in Homes' Liste mit seinem Namen und Link, nie mit Wert.
Und die Aufgabe dazu schließt sich, sobald der Schlüssel gesetzt ist.

### L-168 Ein Passwort, das die Box schon hat, tippt niemand zweimal
Wenn das Archiv einer Person die Mails aus dem Dokumenten-Postfach lesen soll, das Paperless schon abruft,
Dann nimmt es dasselbe Passwort, das die Box für Paperless hat; der Owner trägt keins mehr für das Archiv ein, und keine Box-Aufgabe fragt danach.
Und für wen das gilt, entscheidet der Owner je Person mit einer Karte, die Postfach und Login im Archiv dieser Person einträgt; bekommt Paperless ein neues Passwort, hat es das Archiv mit demselben Lauf.

### L-166 Ein Passwort erneuern ist eine Karte, kein Befehl an der Konsole
Wenn die Werkstatt ein Passwort erneuern will, das die Box selbst erzeugt (`laib propose --rotate mosquitto/MQTT_PASSWORD`),
Dann liegt eine Karte in der Inbox: „Das Passwort MQTT_PASSWORD von Mosquitto wird erneuert; den neuen Wert erzeugt die Box, niemand bekommt ihn zu sehen“, dazu, welche Dienste danach neu starten; nur ein Mensch gibt sie frei, kein Agent.
Und erst nach dem Ja erzeugt die Box den neuen Wert und startet jeden Dienst neu, der ihn nutzt; läuft danach einer nicht, nimmt sie den alten zurück. Der Wert steht nie in der Karte, im Protokoll oder in einer Antwort an den, der vorgeschlagen hat.
Und ein Passwort, das nicht die Box erzeugt (ein fremdes, eins aus den Daten einer App ohne eigenen Weg zum Ändern), wird keine Karte: Laib sagt auf Deutsch, warum.

### L-167 Ein Passwort, das Geräte kennen, lässt eine Aufgabe offen
Wenn das erneuerte Passwort auch in Geräten im Heimnetz steht (das Türschloss am MQTT, ein Drucker am Netzlaufwerk),
Dann sagt die Karte vorher, welche Geräte es sind und dass er das neue dort eintragen muss, und dass er es an der Box mit `laib recovery-sheet` abliest.
Und nach der Erneuerung steht eine Box-Aufgabe „Neues Passwort … in den Geräten eintragen“ offen (eine schon offene für denselben Dienst bleibt die eine); bis er sie abhakt, zeigt die Box den Hinweis, dass Geräte das alte kennen, nur als zurückgestellt.
Und hakt er sie ab, ist der Hinweis weg.

### L-199 Ein Dienst, der geht, nimmt seine Schlüssel mit
Wenn der Owner eine Karte „<Dienst> wird von der Box entfernt“ freigibt (oder an der Box `laib remove` tippt),
Dann löscht die Box die Schlüssel, die nur dieser Dienst hatte; einer, den ein anderer Dienst oder die Box selbst noch liest, bleibt.
Und nimmt er die Karte mit „Zurücknehmen“ zurück, bringt die Box die alten Werte mit, und der Dienst findet seine Daten wieder.

### L-200 Ein Schlüssel, den niemand mehr braucht, kommt weg
Wenn ein Schlüssel eines längst entfernten Dienstes noch in der Box liegt (sein Wert verdeckt sonst ein Wort in jedem Protokoll),
Dann schlägt die Werkstatt eine Karte vor (`laib propose --weg ABSTIMMUNG_EINLADUNG`): „Der alte Schlüssel … wird gelöscht; kein Dienst der Box braucht ihn mehr“; nur ein Mensch gibt sie frei, oder er tippt an der Box `laib secret weg <NAME>`.
Und einen Schlüssel, den noch ein Dienst oder die Box selbst liest, oder einen, den nie ein Dienst hatte (seinen eigenen, einen der Box), löscht sie nicht: Laib sagt auf Deutsch, warum.

## Aufgaben

### L-19 Jede sieht nur ihre Aufgaben
Wenn Anna in Homes ihre Einrichtung öffnet,
Dann sieht sie die Aufgaben für alle und für sich, nie die einer anderen Person.
Und die Admins sehen die Admin-Aufgaben auf der Box-Seite.

### L-20 Eine Aufgabe schließt sich selbst
Wenn eine Aufgabe sagt, woran man merkt, dass sie erledigt ist, und Laib das messen kann,
Dann hakt Laib sie ab, sobald der Befund weg ist.
Und kann Laib es nicht messen, sagt die Aufgabe, dass ein Mensch sie abhakt.

### L-21 Ein Wunsch an den Boten wird eine Aufgabe für die Admins
Wenn ein Familienmitglied dem Boten einen Wunsch an die Box sagt,
Dann steht er als Box-Aufgabe bei den Admins, mit der Person, die gefragt hat.
Und jeder Admin bekommt dazu eine Zeile auf seinem Kanal: von wem, welche Box-Aufgabe, der Link, ohne die Worte (L-141).

### L-22 „Gemeinsam mit Homes“ führt durch eine Aufgabe
Wenn jemand bei einer Aufgabe „Gemeinsam mit Homes“ tippt,
Dann beginnt der Bote mit „Aufgabe #N mit dir erledigen“ und führt Schritt für Schritt.

### L-220 Eine Aufgabe lässt sich ablehnen, und sie kommt nicht wieder
Wenn der Owner eine Aufgabe nicht machen will und in Homes „Ablehnen“ tippt (oder Claude sie für ihn mit `laib aufgabe ablehnen <nr> --grund …` ablehnt),
Dann ist sie abgelehnt, nicht erledigt, mit wer und wann, und verschwindet aus seiner Liste.
Und der Befund, für den sie stand, bleibt still; weder der Operator noch eine nächtliche Pflicht noch Claude legen dieselbe Aufgabe unter einer neuen Nummer wieder an.
Und ablehnen kann nur die Person selbst oder eine Hand in ihrem Namen, nie der Operator.

## Updates

### L-23 Die Liste der Updates kommt nur, wenn sie sich geändert hat
Wenn die wöchentliche Prüfung neue Images findet,
Dann bekommt der Owner die Liste, aber nur, wenn sie anders ist als letzte Woche.

### L-24 „Jetzt aktualisieren“ startet den nächtlichen Lauf
Wenn der Owner die Updates jetzt will,
Dann startet der nächtliche Lauf sofort und sagt, wo sein Ergebnis erscheint.
Und läuft gerade eine Sicherung oder ein Lauf, lehnt Laib mit dem Grund ab.

### L-25 Eine Update-Karte sagt, was das Update bringt
Wenn ein Template ein Update hat,
Dann sagt die Karte in wenigen Zeilen, was es dem Haushalt bringt, das Technische unter „Details“.
Und ein Update, das nur Neuigkeiten oder Namen ändert, übernimmt Laib ohne Karte.

### L-55 Neue Vorlagen einer Laib-Version kommen als eine Karte
Wenn eine neue Laib-Version neue Vorlagen für mehrere Dienste mitbringt,
Dann sieht der Owner eine Karte „Neue Vorlagen aus Laib 2.31.0 für …“, darauf je Dienst in einem Satz, was er dem Haushalt bringt.
Und ein Tipp auf „Freigeben“ gibt alle frei; läuft ein Dienst danach nicht, nimmt Laib nur ihn zurück, die anderen bleiben.
Und eine noch offene Karte einer früheren Version geht in der neuen auf.

### L-56 Eine Vorlage, die nur Kommentare ändert, bringt keine Karte
Wenn sich an einer Vorlage nur Kommentare oder Leerzeilen ändern,
Dann gibt es keine Karte und keinen Neustart, nur eine Zeile im Journal.

### L-26 Die Box startet für ein System-Update nur im Fenster nach der Sicherung neu
Wenn ein Update des Betriebssystems bereitliegt,
Dann startet die Box nur zwei bis vier Stunden nach der Sicherung neu, nie während einer, und nur wenn alles grün ist.
Und `laib diag` sagt, dass ein Update wartet.

### L-53 Laib nimmt nur ein Update, das aus seinem eigenen Release stammt
Wenn nachts ein neues Laib-Release da ist,
Dann installiert die Box es nur, wenn seine Prüfsummen die Unterschrift von Laibs Release auf GitHub tragen.
Und fehlt die Unterschrift oder stammt sie von jemand anderem, bleibt die Box auf ihrer Version, und `laib diag` sagt auf Deutsch, warum.
Und ein Programm mit Versionsnummer kommt in genau der Fassung, die geprüft wurde; „Images festhalten“ hält auch diese fest.

### L-70 Ein normales Update spielt sich nachts selbst ein
Wenn nachts ein neues Image für einen laufenden Dienst da ist und das Modell und die Regeln es normal finden,
Dann spielt Laib es selbst ein: vorher die Sicherung, wo Daten migrieren können, danach die Prüfung, bei Rot zurück.
Und es kommt keine Karte, das Journal sagt „als Routine“.

### L-71 Ein Update, bei dem man aufpassen muss, kommt als Karte mit dem Grund zuerst
Wenn das Modell oder eine Regel „aufpassen“ sagt (große Version, Daten, die nicht zurückgehen, Wegfall, Bruch),
Dann kommt die Karte „Neue Versionen: …“, und der Grund steht vor der Zusammenfassung.
Und sagt der Änderungstext selbst „normal“, bleibt die Regel trotzdem.

### L-72 Ein fremdes Update wartet drei Tage, ein eigenes und ein Sicherheitsupdate nicht
Wenn ein neues Image eines fremden Projekts erscheint,
Dann wartet es drei Tage (oder so viele, wie die Vorlage sagt), und Laib zählt solange die Meldungen dazu auf GitHub.
Und häufen sich die Meldungen, kommt es als Karte mit den Links; ein Sicherheitsupdate und die eigenen Images warten nicht.

### L-73 Der Owner schaltet das Selbst-Einspielen aus
Wenn der Owner `laib updates --auto aus` sagt,
Dann kommt dafür eine Karte, und nach seiner Freigabe kommt jedes neue Image wieder als Karte.
Und ist das Modell nachts beschäftigt, kommt das neue Image trotzdem auf die Karte, nur ohne Zusammenfassung; die Nachtnotiz nennt die Kartennummer, und eine abgelehnte Karte meldet sie laut.

### L-74 Am Morgen steht im Bericht, was sich eingespielt hat, mit dem Weg zurück
Wenn sich nachts ein Update selbst eingespielt hat,
Dann steht im Morgenbericht je Dienst eine Zeile „Heute Nacht eingespielt: immich v2.4.0 → v2.5.0 · Zurücknehmen: Inbox, Karte #31.“
Und die Karte steht einen Tag lang an ihrem Platz in der Inbox mit „Zurücknehmen“; was Laib bei Rot zurückgenommen hat, steht auch da.

### L-75 Was Rechte ändert, spielt sich nie selbst ein
Wenn neben einem Image auch ein öffentlicher Pfad, ein Schlüssel, ein Skript auf der Box, ein Port, box.yml, policy.yml oder eine Vorlage geändert wird,
Dann bleibt es eine Karte für den Owner und sagt „nicht von selbst eingespielt: …“.

### L-76 `laib updates` zeigt, was sich einspielt, was wartet und was angehalten ist
Wenn der Owner `laib updates` aufruft,
Dann steht bei jedem neuen Image, ob es sich einspielt oder bis wann es wartet,
Und darunter, was sich in sieben Tagen eingespielt hat und wie es ausging, und was für ihn angehalten ist, mit dem Grund.

### L-83 Nach dem Einrichten misst Laib, ob noch alles geht, und nimmt einen Rückschritt selbst zurück
Wenn Laib ein Update oder eine Änderung an Home Assistant einspielt,
Dann misst es vorher und danach jede Integration: wie viele Geräte und Werte antworten, ob sie sich einrichten ließ, ihre Fehler.
Und antwortet etwas, das vorher ging, nicht mehr, nimmt Laib die Änderung selbst zurück, die Karte sagt „zurückgenommen, weil Meross LAN danach nicht mehr funktionierte“, und der Morgenbericht nennt die Messung.

### L-84 Eine neue Monatsversion von Home Assistant kommt immer als Karte
Wenn Home Assistant eine neue Monatsversion hat (2026.12.0),
Dann spielt sie sich nie selbst ein, sondern kommt nach der Wartezeit als Karte; nur eine Fehlerbehebung (2026.12.1) darf sich selbst einspielen.

### L-85 Eine eigene Erweiterung mit Meldungen zur neuen Version hält das Update an; ihr Fix kommt mit
Wenn für eine eigene Erweiterung (Meross LAN) Meldungen zur neuen Version von Home Assistant auf GitHub stehen,
Dann wartet das Update mit diesem Grund und den Links auf den Owner,
Und gibt es schon eine Version der Erweiterung, die es behebt, kommt eine Karte, die beides zusammen einspielt.

### L-86 Nach einem Rückschritt sucht Laib jede Nacht den Fix
Wenn ein Update zurückgenommen wurde, weil etwas nicht mehr ging,
Dann spielt sich dieses Image nie mehr selbst ein, und Laib schaut jede Nacht, ob es eine passende Version der Erweiterung gibt,
Und findet es eine, kommt die Karte „Meross LAN braucht für Home Assistant 2026.12 die Version v6.0.3 — Vorschlag: … zusammen“ mit den Quellen; sonst sagt die Notiz einmal „noch kein Fix bekannt — ich schaue täglich nach“.

### L-87 Ein wandernder Tag wartet immer seine drei Tage
Wenn ein fremdes Image unter einem wandernden Tag (stable, latest) neu ist,
Dann wartet es drei Tage ab dem späteren von Erscheinen und erstem Sehen, auch wenn die Notizen eine Sicherheitslücke nennen.

### L-96 Eine eingebaute Hand wird nur mit Freigabe enger
Wenn ein neues Laib einer eingebauten Hand (dem Boten) nur noch bestimmte Verben gibt,
Dann liegt das nach dem nächtlichen Update als ein Vorschlag in der Inbox: „… bote nur noch (status, diag, …)“,
Und bis der Owner ihn freigibt, darf die Hand auf der Box, was sie vorher durfte; danach nur noch die Verben der Liste.

### L-57 Der Kern liest keine Antworten aus dem Internet; ein Update wird vor dem Einspielen selbst geprüft
Wenn nachts nach neuen Versionen gesucht wird,
Dann fragt ein eigener Helfer ohne Schlüssel die Register und Änderungsnotizen, nicht der Kern, und die Karte „Neue Versionen“ sieht aus wie immer.
Und bevor ein freigegebenes Update eingespielt wird, prüft der Kern selbst die Prüfsumme und bei Laibs eigenen Programmen die Unterschrift.
Und ein Programm einer App aus einer Vorlagen-Sammlung (box.yml `registries`) gilt nur mit der Unterschrift aus der CI genau dieser Sammlung, nicht aus Laibs oder einer anderen (#1520).
Und stimmt eins davon nicht, läuft nichts davon, die Box bleibt auf ihrer Version und die Karte sagt, warum.

## Sicherung

### L-27 Eine fehlgeschlagene oder alte Sicherung meldet sich
Wenn die nächtliche Sicherung fehlschlägt oder zu alt ist,
Dann ist sie rot und der Owner bekommt Bescheid.

### L-28 Jede Sicherung hat eine Kopie außer Haus
Wenn die nächtliche Sicherung durch ist,
Dann kopiert Laib sie auf die NAS.
Und die Box-Seite zählt zwei Orte nur, solange diese Kopie frisch ist.

### L-29 Der monatliche Test spielt eine Sicherung wirklich zurück
Wenn der Wiederherstellungstest läuft,
Dann vergleicht er das Zurückgespielte mit der Sicherung, nicht mit der laufenden Datei.
Und jede Art, wie eine Sicherung kaputt sein kann, macht ihn rot.

### L-30 Zurückspielen startet den Dienst wieder
Wenn der Owner eine Sicherung eines Dienstes zurückspielt,
Dann hält Laib den Dienst dafür an und startet ihn danach wieder.

### L-31 Das Notfallblatt hat alles, was man ohne Box braucht
Wenn der Owner das Notfallblatt druckt,
Dann stehen darauf der Schlüssel und das Sicherungs-Passwort, für Menschen lesbar.

## Einblick (ADR 0032)

### L-32 In einen versiegelten Dienst schaut niemand hinein
Wenn ein Agent oder ein Mensch in das Archiv hineinschauen will,
Dann lehnt Laib ab, für jede Hand.

### L-33 Ein Einblick braucht die Freigabe eines Menschen und gilt eine Stunde
Wenn ein Agent in einen Dienst mit privaten Daten schauen will,
Dann lehnt Laib ab und legt eine Einblick-Karte in die Inbox.
Und nach der Freigabe darf er eine Stunde lang schauen; das Journal hält nur die Größe der Ausgabe fest.

### L-82 Zugangsdaten brauchen einen Einblick, auch in einem offenen Dienst
Wenn ein Agent eine Datei mit Anmeldungen, Schlüsseln, Sitzungen oder Tokens lesen will (Authelias Datenbank, LLDAPs Nutzer, die Geräte von Homes),
Dann lehnt Laib ab und legt eine Einblick-Karte in die Inbox, wie bei privaten Daten.
Und die übrigen Dateien des Dienstes liest er wie bisher, Geheimnisse darin geschwärzt, auch kurze Schlüssel in JSON.

## Status und Befunde

### L-34 Die Status-Seite zeigt Probleme zuerst
Wenn der Owner die Status-Seite öffnet,
Dann stehen die roten Dienste oben, mit Filter Alle · Rot · Gelb · Grün und ihren Zahlen.

### L-35 Jede Oberfläche sagt dasselbe über die Box
Wenn ein Dienst rot ist oder die Sicherung fehlt,
Dann sagen die Status-Seite, Homes und `laib status` dasselbe.

### L-36 Die Status-Seite auf der Adresse im Heimnetz gibt es nur zu Hause
Wenn jemand die Box über ihre LAN-Adresse aufruft,
Dann sieht er zu Hause die Status-Seite.
Und von außen sieht er nur „nur zu Hause“.

### L-37 Ein Dienst, der zehn Minuten rot ist, meldet sich
Wenn ein Dienst zehn Minuten rot ist,
Dann bekommt der Owner eine Nachricht: seit wann, wer dran ist, mit Link auf den Status.
Und wird er wieder grün, kommt „wieder grün“.

### L-52 Ein Helfer mit Fehler macht den Dienst gelb, nicht rot
Wenn ein Helfer eines Dienstes fehlschlägt, ein Timer oder der Auftrag, den er startet, der Dienst selbst aber läuft,
Dann ist der Dienst gelb: „Home Assistant läuft; ein Helfer meldet einen Fehler: …“ mit dem Helfer und seiner letzten Logzeile.
Und es kommt keine Nachricht „seit 10 Minuten rot“; rot machen ihn nur sein Hauptdienst und seine Prüfung.

### L-153 Eine fehlgeschlagene Messung wird neu gemessen, nicht mit einem Neustart beantwortet
Wenn die Prüfung eines Dienstes fehlschlägt, etwa die Messung der Claude-Sitzungen, während die Werkstatt gerade neu startet,
Dann misst Laib noch einmal, statt den Dienst neu zu starten: hat der Dienst sich seither selbst gemessen, ist das alte Rot weg; innerhalb von fünf Minuten nach der letzten Messung ist er gelb „laib misst neu“.
Und erst wer länger als fünf Minuten nicht messbar ist, ist rot, und erst dann bietet Laib den Neustart des Dienstes an; bei der Werkstatt auch, wenn alle ihre Sitzungen so lange unerreichbar sind.

### L-152 Eine Reparatur, die nicht geholfen hat, kommt nicht wieder
Wenn für einen Befund schon eine Karte offen ist, legt kein Operator und keine Hand eine zweite an.
Und wenn dieselbe Reparatur in den letzten zwei Stunden freigegeben wurde und der Befund noch da ist, schlägt Laib sie nicht noch einmal vor: der nächste Schritt ist eine Eskalation an den Besitzer.

### L-38 Ein geplanter Neustart ist kein Alarm
Wenn Laib einen Dienst gerade anwendet oder angekündigt neu startet,
Dann ist er währenddessen nicht rot und niemand wird geweckt.

### L-39 Ein Befund bringt seine Reparatur mit, die erst nach Freigabe läuft
Wenn `laib diag` etwas findet, das sich reparieren lässt,
Dann liegt eine Reparatur-Karte in der Inbox, die in Worten sagt, was sie tut.
Und sie läuft erst, wenn ein Mensch freigibt; dieselbe Reparatur liegt nur einmal da.

### L-58 Wünsche zu Protokollzeilen kommen einmal pro Woche als eine Karte
Wenn die tägliche Protokoll-Durchsicht Fehlermuster findet,
Dann legt der Operator dafür nicht täglich je eine Karte an, sondern sammelt sie über die Woche, ein Fund je Muster.
Und in der folgenden Woche liegt eine Karte „Protokoll-Funde der Woche“ in der Inbox, je Fund eine Zeile; ein „Freigeben“ gilt für alle Zeilen der Karte.

### L-108 Wann eine Pflicht des Operators läuft, entscheidet der Owner
Wenn eine Pflicht des Operators neu dazukommt oder eine andere Zeit bekommen soll (ADR 0039),
Dann liegt eine Karte in der Inbox, die die Zeit nennt: „ändert die Zeit der Pflicht aktualisierung: „0 10 * * 6“ → „0 9 * * 6““, und erst sein Ja ändert sie. Ändert sich, was sie tun darf, nennt die Karte die Werkzeuge davor und danach, nie „nur Text“; ist ihr Kopf danach nicht lesbar, sagt die Karte das.
Und öfter als alle zehn Minuten läuft keine Pflicht nach der Uhr; mehr, als ihre Hand in policy.yml darf, gibt ihr keine Datei — die Datei kann sie nur kleiner machen.

### L-150 Ein eigener Skill der Box ist eine Karte: der Text und die Hand, unter der er läuft
Wenn der Owner mit der Werkstatt einen eigenen Skill schreibt und eine Hand dafür wählt (ADR 0039 §7),
Dann liegt eine Karte in der Inbox mit dem Text, seiner Zeit und der Hand, und erst sein Ja legt beides in den Zustand der Box, versioniert und gesichert.
Und eine Hand, die mehr als vorschlagen darf, nimmt Laib nur, wenn ihre Decke ausdrücklich genannt ist; die Karte sagt es, und sie wird einzeln freigegeben, nie mit „Alle freigeben“.

### L-151 Bringt Laib eine neue Fassung eines Skills, den die Box überschreibt, zeigt eine Karte den Unterschied
Wenn die Box eine Pflicht, die Laib mitbringt, mit einer eigenen Fassung überschreibt und ein Laib-Update diese Pflicht ändert,
Dann liegt eine Karte in der Inbox mit dem Unterschied zwischen der Fassung, die überschrieben wurde, und der neuen,
Und die eigene Fassung der Box bleibt, bis der Owner sie ändert; dieselbe neue Fassung fragt Laib nur einmal.

### L-120 Was beim Ausprobieren vorgeschlagen wird, ist eine Probe und ändert nichts
Wenn der Owner in Homes einen Skill „Ausprobieren“ lässt und der Arbeiter dabei etwas vorschlägt (ADR 0039 §6),
Dann steht der Vorschlag in der Inbox mit „Probe aus einem Ausprobieren — ändert nichts, kann nicht freigegeben werden“, ohne „Freigeben“, nur mit „Ablehnen“.
Und weder ein Tipp noch „Alle freigeben“, noch eine Freigabe über `laib approve` oder die Automatik der Box wendet ihn an; Laib sagt auf Deutsch, dass eine Probe nichts ändert.

### L-40 Was Menschen lesen, ist ein Satz, kein Fehlertext
Wenn eine Mail, eine Karte oder die Status-Seite einen Fehler zeigt,
Dann steht dort ein deutscher Satz, der rohe Text nur unter „Details“.

## Familie und Admin

### L-41 Die Box-Seite ist nur für Admins
Wenn jemand die Box-Seite nicht über Caddy und Authelia aufruft,
Dann antwortet sie „nur über die Box-Seite“ und zeigt nichts.
Und sie behält, was Freigeben, Schlüssel und Reparatur brauchen, und den Morgenbericht.

### L-59 Laib steht ohne Homes
Wenn auf der Box kein Homes läuft,
Dann zeigt Laibs Status-Seite alles für den Betrieb: Bereitschaft, Befunde, die ganze Auslastung (auch Temperaturen und wer die Grafikkarte hält), den Morgenbericht aus dem Journal, die Fähigkeiten des Operators und die Aufgaben der Admins.
Und nichts davon steht nur in Homes (ADR 0035).
Und jede Aufgabe lässt sich dort abhaken oder zurückstellen; eine Seite von Homes oder der Bote ist nur ein zusätzlicher Weg.
Und Links aus Nachrichten und wartenden Karten führen auf Laibs Seite.

### L-42 Die Apps der Familie gibt es nur zu Hause
Wenn jemand von außen eine App der Familie aufruft,
Dann kommt er nicht hin; nur www, die Anmeldung, Kontakt und Fotos stehen im Internet.
Und wo ein Dienst von außen erreichbar ist, fragt er dort den zweiten Faktor.

### L-66 Ein Gast-Link geht auch im WLAN zu Hause
Wenn ein Gast im WLAN zu Hause einen Link für Gäste öffnet (Kontakt austauschen, geteilte Fotos),
Dann findet sein Telefon die öffentliche Adresse der Box, wie unterwegs, und Chrome blockiert den Link nicht.
Und stimmt das nicht, nennt laib diag den Namen und was AdGuard und das Internet antworten.

### L-43 Homes lädt eine Bewohnerin ein
Wenn ein Admin in Homes jemanden einlädt,
Dann bekommt Homes den Einladungslink zurück, auch ohne Mail.
Und einen Admin einladen darf nur ein Mensch.

### L-226 Ein Admin beendet in Homes den Zugang einer Person
Wenn ein Admin in Homes den Zugang einer Person beendet,
Dann liegt dafür eine Karte in der Inbox, und bis zur Freigabe ändert sich nichts.
Und nach der Freigabe ist das Konto weg, und die Person ist überall abgemeldet.
Und lässt sich das Konto nicht löschen, bleibt auch die Signal-Nummer der Person.
Und antwortet ein Dienst dabei nicht, sagt die Karte, wo noch jemand angemeldet ist.

### L-230 Eine Karte sagt genau, was dein Ja auslöst
Wenn ein Helfer selbst aufschreibt, was nach einer Freigabe laufen soll,
Dann nimmt Laib das nicht an, und es entsteht keine Karte.
Und schlägt Laib selbst eine Reparatur vor, steht unter „Technische Details“ der Befehl, der danach läuft, und nur der läuft.

### L-80 Das Netzlaufwerk im Browser gibt es nicht mehr
Wenn die Box das Update des Netzlaufwerks bekommt,
Dann ist die Seite „files“ weg, und das Programm dahinter läuft nicht mehr.
Und alle Dateien bleiben, wo sie sind: am Computer über das Netzlaufwerk, am Handy in der Homes-App unter „Zuhause“.
Und schon vor dem Update lässt die Seite niemanden mehr hinein.

### L-212 Die Box sagt, wer das Netzlaufwerk noch auf dem alten Weg öffnet
Wenn ein Gerät das Netzlaufwerk über das gemeinsame Konto öffnet oder nur unverschlüsselt verbinden kann,
Dann steht auf der Box-Seite seine Adresse im Heimnetz und der Tag, nie eine Datei oder ein Name.
Und hat 30 Tage lang niemand das gemeinsame Konto benutzt, sagt sie, dass es weg kann.

### L-213 Im Netzlaufwerk kommt niemand an die Dateien einer anderen Person
Wenn eine Person das Netzlaufwerk am Computer oder Handy öffnet,
Dann sieht sie „Meine Dateien“, das nur sie öffnen kann, und „Gemeinsam“ für alle; ihre Fotos und ihr bisheriger eigener Ordner stehen als eigene Einträge daneben, wenn es sie gibt.
Und die Ordner der anderen sieht und erreicht sie nicht, auch nicht über den eingetippten Pfad oder eine Verknüpfung, und ein Admin auch nicht.

### L-214 Was im Netzlaufwerk gelöscht wird, liegt 30 Tage im Papierkorb
Wenn jemand im Netzlaufwerk eine Datei löscht,
Dann liegt sie im Ordner „Papierkorb“: aus „Gemeinsam“ in dem für alle, aus den eigenen Ordnern in dem unter „Meine Dateien“, den nur diese Person sieht.
Und nach 30 Tagen ist sie weg, früher nur, wenn auf der Platte weniger als 5 % frei sind, die ältesten zuerst.

### L-216 Ein gekoppeltes Handy öffnet im Netzlaufwerk die Dateien seiner Person und die gemeinsamen
Wenn Homes einem gekoppelten Handy einen eigenen Zugang zum Netzlaufwerk gibt,
Dann sieht es die Ordner seiner Person und die gemeinsamen, das Handy eines Admins aber nie die Werkstatt, und niemand tippt oder speichert dafür ihr Passwort.
Und wird das Handy in Homes entfernt oder verlässt die Person den Haushalt, ist der Zugang weg und eine offene Verbindung beendet; die anderen Geräte merken davon nichts.

### L-44 Jeder Tipp antwortet sofort
Wenn jemand auf der Box-Seite einen Knopf tippt,
Dann endet es sichtbar, wo es begann: fertig, rot mit Grund und nächstem Schritt, oder wartend mit Grenze.

### L-54 Homes findet die Zeitleiste von selbst
Wenn die Zeitleiste (Reitti) auf der Box eingerichtet ist,
Dann schaltet Homes den Standortverlauf ein, ohne dass jemand eine Adresse einträgt.
Und wird sie entfernt, ist der Standortverlauf wieder aus; eine von Hand eingetragene Adresse gilt weiter.

### L-157 Dauert eine Antwort auf Signal länger, sagt der Bote es einmal
Wenn jemand dem Boten auf Signal schreibt und die Antwort nach 20 Sekunden noch nicht fertig ist (eine Suche im Netz, ein Sprachmodell, das erst lädt),
Dann schreibt der Bote einmal „Das dauert etwas länger, etwa 1–2 Minuten. Ich schreibe dir, sobald ich die Antwort habe.“ und danach die Antwort.
Und keine weitere Zwischenzeile, auch nicht alle 30 Sekunden; eine schnelle Antwort, ein Befehl mit „/“ und eine Nachricht, die kommt, während er noch an der vorigen arbeitet, bekommen keine.

## Haus

### L-45 Musik per Sprache läuft auf dem Standard-Lautsprecher des Raums
Wenn in einem Raum ein Standard-Lautsprecher gewählt ist und jemand dort „Spiele Einslive“ oder „Spiele Musik von Queen“ sagt,
Dann läuft die Musik auf diesem Lautsprecher, und die Antwort kommt weiter vom Sprachgerät.
Und ohne gewählten Standard spielt sie wie bisher auf dem Lautsprecher im Raum.

### L-228 „Spiele Musik von Air“ findet Air, auch wenn das Sprachgerät „Er“ versteht
Wenn jemand „Spiele Musik von …“ mit einer Band aus eurer Musik sagt und das Sprachgerät den Namen anders aufschreibt, als er geschrieben wird,
Dann spielt die Band, die so klingt, und die Antwort nennt ihren richtigen Namen.
Und klingt keine so, sagt es „Ich finde keine Band, die wie Er klingt.“ und spielt nichts anderes.

### L-229 „Wie wird das Wetter?“ sagt es und zeigt es auf dem Display im Raum
Wenn jemand das Sprachgerät nach dem Wetter fragt,
Dann sagt es heute und morgen in zwei kurzen Sätzen, und die Displays in diesem Raum bekommen Bescheid, es zu zeigen.
Und fragt jemand nach morgen, sagt es nur morgen; weiß Home Assistant kein Wetter, sagt es das.

### L-60 Die Lautstärke per Sprache trifft den Lautsprecher, der im Raum gerade spielt
Wenn im Wohnzimmer Musik läuft und jemand dort „Lautstärke auf 25 Prozent“, „lauter“ oder „mach es leiser“ sagt,
Dann ändert sich die Lautstärke des Lautsprechers, der in diesem Raum gerade spielt, und das Sprachgerät antwortet „Lautstärke 25 Prozent.“
Und spielt dort nichts, gilt es für den Standard-Lautsprecher des Raums; gibt es keinen, sagt es „Ich finde hier keinen Lautsprecher.“
Und das Sprachgerät selbst wird dabei nicht leiser oder lauter.

### L-61 Ein Podcast spielt per Sprache mit seinem Namen
Wenn jemand „Spiele den Podcast Lage der Nation“ oder „Spiele die aktuelle Lage der Nation“ sagt,
Dann spielt die neueste Folge dieses Podcasts, wenn ihn jemand in Homes abonniert hat, auf dem Lautsprecher des Raums, auf dem auch Radio und Musik laufen, und das Sprachgerät antwortet „Ich spiele den Podcast Lage der Nation.“
Und „Spiele Einslive“ und „Spiele Musik von Queen“ spielen weiter das Radio und die Musik.

### L-62 Solange das Sprachgerät zuhört, sind die Lautsprecher im Raum stumm
Wenn jemand das Sprachgerät weckt, während im selben Raum etwas spielt,
Dann werden alle Lautsprecher dieses Raums stumm, die gerade spielen.
Und auch eine Soundbar, über die der Fernseher läuft, wird stumm; was pausiert oder aus ist, bleibt, wie es ist.
Und sobald es nicht mehr zuhört, spätestens nach 20 Sekunden, sind genau diese wieder laut; was vorher schon stumm war, bleibt stumm.
Und ein neues Sprachgerät macht das nach der nächsten Aktualisierung von Home Assistant auch.

### L-47 Wer den Lautsprecher aus Versehen weckt, hört nur einen kurzen Ton statt einer langen Antwort
Wenn der Lautsprecher auf ein Gespräch am Tisch oder den Fernseher hin aufwacht und nichts hört, das an ihn gerichtet ist,
Dann sagt er nichts, sondern spielt nur einen kurzen, leisen Ton „düü-doow“.
Und eine echte Frage, Bitte oder ein Befehl bekommt die Antwort wie bisher, auch wenn die Prüfung gerade nicht antwortet.
Und auf der Box-Seite zählt dieses Aufwachen als „ohne Befehl“; was gesagt wurde, wird nirgends gespeichert.

### L-90 Das Aktivierungswort ist eine Einstellung der Box
Wenn der Owner das Aktivierungswort ändern will („Okay Nabu“, „Hey Jarvis“ oder „Hey Mycroft“, die Wörter, die der Lautsprecher schon kann),
Dann ist das eine Zeile in den Einstellungen der Box, und es kommt eine Karte, die Stimme, Home Assistant und Homes nennt; nichts wird trainiert oder aufgespielt.
Und nach der Freigabe hört jeder Lautsprecher, der noch auf dem vorigen Wort von Laib war, einmal auf das neue; ein Wort, das jemand selbst gewählt hat, bleibt.
Und ein Lautsprecher, der beim Wechsel aus war, wird umgestellt, sobald er wieder da ist; die Seite „Aktivierungswort“ in Homes nennt das neue Wort.

### L-81 Licht per Sprache: ein Raum mit seinem Namen, eine Rückfrage in wenigen Worten
Wenn jemand „Wohnzimmer aus“, „Licht Wohnzimmer an“ oder „Alles aus“ sagt,
Dann schaltet Home Assistant alle Lichter dieses Raums oder alle Lichter, ohne Rückfrage.
Und sagt jemand nur „aus“, fragt der Lautsprecher „Meinst du Bambi oder Sofalicht?“ mit höchstens drei Lichtern, die gerade an sind; der Name allein schaltet es dann.
Und „Mache Bambi weiß“, „Bambi auf weißes Licht“ oder „Mach Bambi warmweiß“ stellt die Farbe dieses Lichts ein, wie „Bambi weiß“ es schon tat.
Und „Stelle einen Nudeltimer auf 8 Minuten“ stellt einen Timer mit dem Namen Nudeln, und „Stopp den Nudeltimer“ beendet genau diesen.
Und versteht er einen Befehl nicht, spielt er nur den kurzen Ton; getippt steht dort „Nicht verstanden.“ Keine Antwort hat mehr als acht Wörter, und er wiederholt nie, was er gehört hat.
Und die Prüfung von Home Assistant misst das jede Stunde, ohne etwas zu schalten.

### L-221 Weckwort und Satz in einem Zug
Wenn jemand „Okay Nabu, wie spät ist es?“ sagt, ohne nach dem Weckwort zu warten,
Dann kommt der Satz ohne das Weckwort bei Home Assistant an, und die eingebauten Befehle treffen: Uhrzeit, Licht, Timer.
Und landet die Frage nach der Uhrzeit doch einmal bei Frage, sagt Frage die Uhrzeit des Hauses, ohne zu suchen.

### L-222 Eine Party beginnt mit einem Tipp und hört von selbst auf
Wenn ein Admin zu Hause in der Homes-App „Party“ antippt,
Dann können Gäste den Code scannen und Lieder dazulegen, ohne dass vorher eine Karte freigegeben wird.
Und beendet er sie, sind alle Gäste raus; vergisst er es, ist morgens um 6 Uhr Schluss.
Und weder ein Neustart noch eine Änderung an der Box beendet eine laufende Party früher.

### L-223 Einmal im Monat sieht die Werkstatt alle Seiten nebeneinander an
Wenn der Erste des Monats ist und sich die Homes-App seit dem letzten Rundgang geändert hat,
Dann liegt eine Karte „Rundgang …“ auf dem Auftragsbrett, an der jede Seite der App und Laibs Status und Inbox als Bild hängen, mit erfundenen Daten.
Und der Owner bekommt darauf alle Funde mit je einem Vorschlag, ohne Höchstzahl; umgebaut wird nur, wozu er Ja sagt.
Und hat sich nichts geändert, steht nur eine Notiz im Journal.

### L-232 Eine Änderung von Fremden wird geprüft, bevor du sie siehst
Wenn jemand von außen eine Änderung an Homes, Laib oder ihren Geschwistern vorschlägt und alle festen Prüfungen grün sind,
Dann liest sie innerhalb einer Stunde ein Prüfer gegen die Regeln; fehlt etwas, geht sie mit den Auflagen zurück an den, der sie schrieb.
Und fehlt nichts, liegt genau eine Karte auf dem Auftragsbrett, die in zwei Sätzen sagt, was sie bringt, und auf dich wartet.
Und angenommen wird sie nur von dir; der Prüfer führt nichts aus und sein Ja genügt nie.

### L-224 Eine Karte sagt zuerst, was sie bringt, und nie ohne das, was Laib berechnet hat
Wenn jemand der Box eine Änderung vorschlägt,
Dann steht sein erster Satz als Überschrift der Karte, der Rest darunter,
Und immer darunter in einer leisen Zeile, was Laib selbst gesehen hat: wer das vorschlägt, welcher Dienst sich wie ändert, ob es sich zurücknehmen lässt.
Und bei „hoch“ und bei einem Grund voller Technik ist die Überschrift die von Laib, nicht die des Vorschlags.

### L-225 Die Fotos öffnen sich unterwegs nur auf freigeschalteten Geräten
Wenn ein Gerät mit einem Zertifikat aus der Homes-App unterwegs die Adresse der Fotos öffnet,
Dann kommt es zu Immich und meldet sich dort wie zu Hause an.
Und ein Gerät ohne dieses Zertifikat kommt gar nicht erst bis Immich.

### L-63 Der Owner richtet Automationen in der Werkstatt mit Sprache ein
Wenn der Owner in der Werkstatt sagt „Wenn ich mein Telefon nach 23 Uhr auf den Stand lege, soll das Bürolicht ausgehen“,
Dann zeigt ihm der Agent die Automation in Worten, und der Owner bekommt einen vierstelligen Code auf Signal; geändert wird Home Assistant erst, wenn er den Code in der Werkstatt nennt. Der Agent sieht den Code nie.
Und lässt sich der Code nicht schicken, wird nichts vorgemerkt, und der Agent sagt, warum.
Und Lesen (welche Automationen, welche Tags) braucht keinen Code; Schreiben, Löschen, Wiederherstellen und Schalten immer.
Und die Werkstatt hat dafür keinen Schlüssel zu Home Assistant: sie fragt mit `werkstatt automat` den Automaten des Boten selbst, nicht über Laib; der Automat schickt den Code und schreibt jede bestätigte Änderung in sein Protokoll.
Und nach drei falschen Codes hintereinander ist alles Vorgemerkte verworfen; der Owner bekommt für einen neuen Anlauf einen neuen Code.

### L-64 Ein Tag mit der Adresse der Box öffnet die Homes-App
Wenn jemand mit der Homes-App einen Tag berührt, auf dem `https://www.<domain>/tag/…` steht,
Dann öffnet Android direkt die App, ohne Browser und ohne Anmeldung, weil die Box Android ohne Anmeldung bestätigt, dass die Adresse zur App gehört.
Und ohne App führt der Tag in den Browser, auf die Seite des Tags, erst nach der Anmeldung.
Und ohne Anmeldung gibt die Box dafür nur diese eine Datei heraus, sonst nichts von Homes.

### L-65 Der Scanner ist ein Gerät in Home Assistant
Wenn auf der Box ein Scanner eingerichtet ist und Mosquitto läuft,
Dann zeigt Home Assistant von selbst ein Gerät „Scanner“ mit dem Knopf „Scannen – Haushalt“ und seinem Zustand (bereit, scannt, wartet, fertig, fehler).
Und ein Druck auf den Knopf startet den Stapel wie „Für den Haushalt“ in Homes; „Für mich“ gibt es in Home Assistant nicht, weil dort jeder jeden Knopf drücken kann: das geht in Homes und mit dem Tag am Scanner.
Und verschwindet der Scanner aus der Box, verschwindet das Gerät auch aus Home Assistant; ein Neustart lässt das Gerät, wie es ist.
Und Home Assistant sieht nie, wem ein Stapel gehört oder was darin steht.

### L-196 Ein Gerät, das nur seine Cloud kennt, landet bei dem Dienst der Box, der sie ersetzt
Wenn ein Dienst wie der Cloud-Ersatz des Saugroboters für die Adresse des Roboters einen Port der Box übernimmt (`ports:` mit `devices` und `from`),
Dann landen nur die Verbindungen dieses Geräts zu Port 443 der Box bei dem Dienst, alle anderen Geräte erreichen auf 443 weiter die Seiten der Box,
Und die Ports des Dienstes bleiben für den Rest des Heimnetzes zu,
Und die Karte, die das einrichtet, sagt es, und `laib net` zeigt es.

### L-197 Nur der Saugroboter bekommt die Box als seine Cloud
Wenn für das Gerät des Saugroboters Namen eingetragen sind, die auf die Box zeigen (`CLIENT_REWRITES` bei AdGuard),
Dann bekommt nur dieser Roboter für diese Namen und alle Unteradressen die Box als Antwort, jedes andere Gerät im WLAN die echte,
Und die eigenen Regeln des Owners in AdGuard bleiben, wo sie sind,
Und ist der Eintrag falsch geschrieben, ändert sich nichts und die Änderung wird rot mit dem Satz, was falsch ist.

### L-198 Der Saugroboter erscheint in Home Assistant über die Box
Wenn bei Home Assistant die Adresse von Bumper eingetragen ist (`ECOVACS_BUMPER`),
Dann richtet die Box die Ecovacs-Verbindung in Home Assistant einmal ein, im Modus „selbst gehostet“, zu Bumper statt zur Ecovacs-Cloud,
Und beim nächsten Mal lässt sie die vorhandene stehen,
Und antwortet Bumper nicht, wird die Änderung rot mit dem Grund, den Home Assistant nennt,
Und ohne den Eintrag passiert nichts.

### L-227 Das Wetter kommt in Home Assistant, ohne eure genaue Adresse
Wenn das Wetter mit deinem Ja eingeschaltet ist (`WETTER`) und Home Assistant noch keines kennt,
Dann richtet die Box dort einmal den norwegischen Wetterdienst Met.no ein, für einen Ort, der auf etwa einen Kilometer gerundet ist,
Und beim nächsten Mal lässt sie den vorhandenen stehen,
Und ohne dein Ja fragt niemand nach dem Wetter.

### L-231 Homes steht im Menü von Home Assistant, mit deinem Ja
Wenn du die Seiten von Homes in Home Assistant eingeschaltet hast (`HOMES_MENUE`),
Dann holt die Box die Erweiterung von Homes auf dieser Box und richtet sie in Home Assistant einmal ein, auf Wunsch mit dem Aussehen von Homes und ohne die Menüpunkte, die es dann doppelt gibt,
Und beim nächsten Mal lässt sie sie stehen,
Und antwortet Homes gerade nicht, startet Home Assistant trotzdem, mit dem, was da ist,
Und wer dort mit dem Familienkonto angemeldet ist, den erkennt Homes innerhalb von fünf Minuten von allein,
Und nimmst du das Ja zurück, verschwinden die Seiten wieder,
Und ohne dein Ja passiert nichts.

## Drucken

### L-46 Jedes Gerät im Heimnetz findet den Drucker ohne App; von außen ist er nicht erreichbar
Wenn im Heimnetz oder am USB der Box ein Drucker ist,
Dann findet jedes Handy und jeder Rechner zu Hause ihn im eigenen Druckmenü und druckt ohne Hersteller-App, auch Android.
Und ein Drucker, der das schon selbst kann, erscheint nicht doppelt; einer, der es nicht kann, heißt „… (über die Box)“.
Und von außerhalb des Heimnetzes ist der Druckserver nicht erreichbar, und seine Verwaltung ist nur auf der Box selbst.

## Werkstatt

### L-88 Das Telefon misst für die Werkstatt, nach dem Ja der Person
Wenn die Werkstatt wissen muss, was ein Telefon sieht (`werkstatt messen michael ipp ipp://drucker.local/ipp/print`),
Dann fragt das Telefon dieser Person: „Die Werkstatt möchte vom Telefon aus prüfen: Wie geht es dem Drucker …? · Erlauben / Ablehnen“.
Und erst nach Erlauben misst es, genau ein Ziel – im Heimnetz, die Box oder im Internet –, zeigt der Person „Gemessen: …“ und gibt der Werkstatt das Ergebnis.
Und lehnt die Person ab oder antwortet niemand in der Zeit, sagt die Werkstatt genau das; gemessen wird nichts.
Und fragen kann nur die Werkstatt, mit ihrem eigenen Schlüssel bei Homes, nicht über Laib; höchstens 30 Messungen in 10 Minuten je Telefon; Homes hält Anfrage und Ergebnis fest (Box → Messungen), nie den Inhalt einer Seite.

### L-130 Die Claude-Sitzungen der Werkstatt sind nach einem Update erreichbar, und sonst sagt es der Status
Wenn die Werkstatt neu startet (ein Update, ein Neustart),
Dann startet jede Claude-Sitzung ohne Rückfrage am Fenster und ist in der Claude-App zu sehen; das Wissen der Werkstatt darf jede Sitzung einbinden, eine andere Datei außerhalb ihres Repos nicht.
Und ist eine Sitzung nach ein paar Minuten nicht erreichbar – sie wartet auf eine Frage, Remote Control ist nicht verbunden, sie ist beendet –, ist die Werkstatt in `laib status` rot, mit dem Namen der Sitzung und dem, was in ihrem Fenster steht (ohne Schlüssel), und der Owner erfährt es.
Und eine Sitzung, die der Owner abgeschaltet hat (`werkstatt-sessions off`), zählt nicht.
Und fehlt einer Sitzung die Claude-Anmeldung, sagt der Status „Claude-Anmeldung fehlt“ mit der Zeile aus dem Fenster und den Schritten zum Neuanmelden; die Werkstatt wird dafür nicht neu gestartet, und für denselben Ausfall nur einmal.

### L-170 Die Werkstatt bekommt ein neues Claude Code von selbst, und eines, das die Claude-App verliert, geht zurück
Wenn auf npm ein neueres Claude Code erscheint,
Dann baut die Werkstatt innerhalb eines Tages ein neues Image damit, und das nächtliche Update der Box spielt es ein, ohne dass jemand etwas tut; Claude Code aktualisiert sich nie selbst, und im Fenster steht kein „Auto-update failed“.
Und erreicht danach eine Sitzung, die vorher in der Claude-App war, sie nicht mehr, nimmt Laib das neue Image zurück, spielt es nie wieder von selbst ein, und der Owner erfährt auf Signal, welche Version zurückgenommen ist und dass er nichts tun muss.
Und der Status der Werkstatt nennt die Version von Claude Code und die neueste auf npm.

### L-171 Ein Arbeiter meldet „erreichbar“ nur, wenn es gemessen ist
Wenn ein Arbeiter vom Auftragsbrett eine Karte als fertig abschließen will und schreibt, die Sitzungen der Werkstatt seien wieder erreichbar, verbunden oder repariert,
Dann misst die Werkstatt erst selbst (`laib status werkstatt`): ist sie grün, schließt die Karte, und ihr Abschluss nennt die Messung.
Und ist sie nicht grün, bleibt die Karte offen und blockiert, mit dem, was der Arbeiter gesehen hat, und dem, was die Messung sagt.

### L-131 Der Owner sieht und heilt eine Sitzung der Werkstatt von Signal aus
Wenn ein Admin dem Boten auf Signal „Werkstatt-Sitzung homes“ schreibt (auch „… hängt“),
Dann antwortet der Bote ohne Sprachmodell, ob die Sitzung erreichbar ist, und wenn nicht, worauf sie wartet und was in ihrem Fenster steht, ohne Schlüssel; „Werkstatt-Sitzungen“ zeigt alle.
Und „Werkstatt-Sitzung homes neu“ startet genau diese eine Sitzung neu, ihr Gespräch geht weiter; der Bote sagt, wenn sie wieder in der Claude-App erreichbar ist, oder nach einer Minute, dass sie noch verbindet und wie man nachfragt.
Und wer kein Admin ist, bekommt einen Satz und nichts geschieht; der Bote fragt dafür die Werkstatt mit ihrem eigenen Schlüssel, nicht Laib, und tippt nie etwas in ein Fenster.

### L-172 Bevor die Claude-Anmeldung der Werkstatt abläuft, weiß der Owner es
Wenn die Anmeldung der Werkstatt bei Claude in weniger als drei Tagen abläuft,
Dann bekommt der Owner auf Signal eine Nachricht mit Tag und Uhrzeit und dem Weg, sie in Homes vom Handy aus zu erneuern, und `laib status werkstatt` zeigt es gelb; einen Tag vorher kommt eine zweite Nachricht, sonst keine.
Und ist sie abgelaufen, ist die Werkstatt rot mit „Claude-Anmeldung abgelaufen“ statt „Remote Control nicht verbunden“, und niemand bietet einen Neustart an, weil der nicht anmeldet.

### L-173 Der Owner meldet die Werkstatt vom Handy aus neu bei Claude an
Wenn ein Admin in Homes unter Box „Claude neu anmelden“ tippt,
Dann zeigt Homes ihm den Anmelde-Link von Claude; er meldet sich dort an und tippt den Code, den Claude zeigt, in Homes ein.
Und die Werkstatt ist wieder angemeldet, ihre Sitzungen starten neu und sind nach ein, zwei Minuten in der Claude-App; Homes zeigt, wann sie wieder erreichbar sind.
Und war es ein anderes Claude-Konto als das der Werkstatt, oder passte der Code nicht, bleibt die Werkstatt, wie sie war, und Homes sagt es in einem Satz; Link und Code stehen nirgends sonst, nicht auf Signal, nicht im Journal, nicht in einem Log.

### L-89 Eine kleine Seite des Haushalts liegt unter der einen Adresse der Seiten, ohne eigenen Strato-Eintrag
Wenn die Werkstatt eine kleine Seite baut (ein Spiel, eine Einladung, Rezepte) und der Owner sie in der Inbox freigibt,
Dann ist sie unter `https://apps.<domain>/<name>/` erreichbar – der Name `apps` steht in box.yml `sites.host` – ohne neuen Strato-Eintrag; den einen für `apps` legt der Owner einmal an.
Und jede Seite hat ihre eigene Regel: eine Familienseite schickt erst zur Anmeldung, eine Admin-Seite lässt die Familie nicht hinein, eine öffentliche öffnet ohne Anmeldung, und ein gefälschter Anmeldename im Aufruf ändert daran nichts.
Und eine Seite ohne Server (nur HTML und Skript) läuft ohne Container: die Box liefert ihre Dateien aus, und eine geänderte Seite kommt als gewöhnliche Vorlagen-Aktualisierung in die Inbox.

### L-164 Unter apps.<domain>/ steht die Liste aller Apps der Box
Wenn jemand aus der Familie zu Hause `https://apps.<domain>/` öffnet (oder in der Homes-App auf „Apps“ tippt) und sich anmeldet,
Dann sieht er jede Seite und jedes kleine Programm unter dieser Adresse mit Namen, einer Zeile, was es ist, und dem Link; dazu steht „nur zu Hause“ oder „nur für Admins“, wo das gilt.
Und die Liste kommt mit jeder Änderung der Seiten von selbst auf den neuesten Stand; von unterwegs sagt die Box „nur zu Hause“ statt der Liste.

### L-101 Die Box lädt die eigenen Programme aus GitHub, ohne dass ein Paket öffentlich sein muss
Wenn der Owner einmal den Lesezugang für GitHub als Schlüssel hinterlegt („GitHub: Programme der Werkstatt laden“, nur Leserecht auf Pakete),
Dann lädt die Box jedes Programm der Werkstatt, auch ein privates Paket, ohne dass der Owner es auf GitHub öffentlich stellt; der Schlüssel steht nur verschlüsselt auf der Box und wird nie angezeigt.
Und fehlt der Schlüssel, während ein Programm der Werkstatt läuft, sagt der Status das mit dem Link zum Formular; scheitert das Laden eines privaten Programms, ist die Installation rot und sagt auf Deutsch, dass der Lesezugang fehlt oder abgelaufen ist – mit demselben Link, nie mit der rohen Fehlermeldung.
Und nimmt der Owner den Schlüssel weg, nimmt Laib seinen Zugang zu GitHub aus der Anmeldung der Box wieder heraus; eine Anmeldung, die nicht von Laib stammt, bleibt.

### L-103 Eine neue Seite ist eine Karte: Freigeben führt sie zusammen und installiert sie
Wenn die Werkstatt eine neue Seite fertig hat (`laib-app ship <name>`),
Dann liegt in der Inbox genau eine Karte: was die Seite ist, wer sie benutzen darf, der Link zum Pull Request auf GitHub und was die Werkstatt in der Vorschau gesehen hat; nur ein Mensch kann sie freigeben.
Und fehlt der Box noch der Schlüssel „GitHub: neue Seiten zusammenführen“, sagt die Karte das mit dem Link zum Formular; ein Freigeben vorher merkt sich die Box und führt es aus, sobald der Schlüssel da ist.
Und Freigeben führt auf GitHub genau den Stand zusammen, den die Karte zeigt, und installiert danach die Seite; hat sich der Pull Request seither geändert, wird nichts zusammengeführt und die Karte sagt, dass die Werkstatt eine neue anlegt.
Und Ablehnen schließt den Pull Request mit dem Grund.

### L-105 Eine Seite für alle läuft zuerst zu Hause, öffentlich wird sie mit einer zweiten Karte
Wenn eine neue Seite aus dem Internet erreichbar sein soll,
Dann geht sie zuerst nur im Heimnetz und für die Familie in Betrieb (die erste Karte, L-103); eine erste Karte, die sie gleich öffentlich machen will, legt die Werkstatt nicht an.
Und erst wenn die Werkstatt die Seite zu Hause geprüft hat und sie grün ist, liegt die zweite Karte „aus dem Internet erreichbar machen“ in der Inbox; sie ändert nur, wer die Seite erreicht, sonst nichts.
Und ist die Prüfung zu Hause rot, wird nichts öffentlich, und die Werkstatt sagt den Grund.

### L-92 Ein Auftrag für Claude wird in der Werkstatt abgearbeitet, und der Owner kann mit der Karte weiterreden
Wenn eine Karte auf dem Auftragsbrett Claude zugeteilt ist,
Dann nimmt die Werkstatt sie, eine nach der anderen, und Claude Code arbeitet in ihrem Arbeitsordner, mit dem ganzen Inhalt der Karte.
Und am Ende steht auf der Karte genau eins: „fertig“ mit einem Satz, eine Frage (mit Antworten zum Antippen, wenn es eine Wahl ist) oder „gescheitert“ mit Grund und nächstem Schritt – auch wenn Claude zu lange braucht oder nicht antwortet.
Und antwortet der Owner auf der Karte, arbeitet Claude in derselben Unterhaltung weiter und bekommt nur die neue Nachricht.
Und eine Karte, deren Ordner nicht dem Brett gehört, lehnt die Werkstatt ab, bevor Claude etwas tut.

### L-93 „Auftrag: …“ auf Signal wird eine Karte auf dem Auftragsbrett der Werkstatt
Wenn ein Admin der Box dem Boten im direkten Chat auf Signal schreibt „Auftrag: Bau ein Weltraumspiel“,
Dann legt der Bote ohne das Sprachmodell eine Karte auf dem Auftragsbrett an, zuerst in Besprechung (L-100), und antwortet in einer Zeile: „Auftrag t_… ist in Besprechung: „Bau ein Weltraumspiel“ …“ mit dem Link in die Homes-App; mit „Auftrag sofort: …“ geht sie ohne Besprechung los.
Und nach „Los“ nimmt ein Arbeiter der Werkstatt die Karte auf ihrem Modell (hat sie noch keins: Qwen 4); ist die Grafikkarte belegt, wartet er darauf und sagt das auf der Karte (L-98).
Und fragt der Arbeiter etwas oder ist er fertig, schreibt der Bote genau eine Zeile in diesen Chat, mit dem Link zur Karte; die Unterhaltung selbst steht in der Homes-App.
Und endet ein Lauf ohne Abschluss oder Frage, steht auf der Karte, was passiert ist und was als Nächstes zu tun ist.
Und wer kein Admin ist, in einer Gruppe oder nicht auf Signal schreibt, bekommt einen freundlichen Satz und keine Karte.

### L-94 Die Aufträge in der Homes-App gehen ans Auftragsbrett, ohne Laib
Wenn ein Admin in der Homes-App einen Auftrag anlegt, auf eine Karte antwortet, eine Datei anhängt oder den Arbeiter wechselt,
Dann steht das auf der Karte im Auftragsbrett, als seine Zeile („du“), und eine Rückfrage geht damit weiter.
Und die App kommt nur durch eine Tür des Boten ans Brett, die genau diese Schritte kennt: Löschen, Arbeiter starten, ein anderes Brett oder ein anderer Absender gehen dort nicht.
Und Laib hat dabei nichts zu tun: Laib hat keinen Befehl für das Brett, und Homes' Schlüssel zu Laib öffnet es nicht.

### L-97 Jede Karte arbeitet mit einem Modell, das die Box hat, oder mit Claude
Wenn ein Admin in der Homes-App oben auf einer Karte auf das Modell tippt,
Dann sieht er jedes Modell, das das Sprachmodell der Box gerade anbietet, mit einer Zeile, wie viel es sich merken kann und ob es die Grafikkarte mit der Sprache teilt oder sie allein belegt, dazu Claude, das die Aufgabe aus dem Haus gibt; das jetzige ist abgehakt.
Und ein Tipp stellt die Karte um, und die App sagt an Ort und Stelle, was das heißt.
Und die Tür des Boten nimmt nur ein Modell an, das das Sprachmodell der Box gerade nennt, oder Claude (claude mit dem Standardmodell von Claude Code, claude-sonnet oder claude-opus mit diesem Modell, etwa für den Modelltest), und nur auf dem Brett „haus“; alles andere lehnt sie mit einem deutschen Satz ab, und an der Karte ändert sich nichts.
Und hat die Box das Modell einer Karte nicht mehr, sagt die Karte das und fragt, mit welchem es weitergehen soll.
Und ein Modell, das sich für einen Auftrag zu wenig merken kann (unter 64k), bietet die App nicht an, und die Tür des Boten lehnt es mit einem deutschen Satz ab (L-158).
Und das Gespräch mit dem Boten (Sprechen, Signal, die Stimme) bleibt beim Hausmodell: das Modell wählt man nur für eine Karte.

### L-98 Eine Karte wartet auf die Grafikkarte, statt heimlich ein anderes Modell zu nehmen
Wenn die Karte ein Modell hat, für das die Grafikkarte gerade jemand anderem gehört,
Dann wartet der Arbeiter darauf und schreibt einmal auf die Karte „Wartet auf die Grafikkarte — Qwen 4, belegt von … bis …“.
Und sobald die Grafikkarte frei ist, nimmt er sie und arbeitet; nie nimmt er von sich aus das Hausmodell.
Und wählt der Owner währenddessen ein anderes Modell oder Claude, gilt das sofort.

### L-158 Endet ein Lauf mit einem Fehler, sagt die Karte einmal und in einfachen Worten, was passiert ist und was jetzt
Wenn ein Arbeiter der Box aufhört, ohne fertig zu sein, zu fragen oder einen Grund zu nennen,
Dann steht auf der Karte genau ein Satz der Werkstatt: was passiert ist, warum in Alltagsworten und der nächste Schritt – zu kleines Gedächtnis des Modells, Sprachmodell nicht erreichbar oder lädt noch, Grafikkarte von jemand anderem belegt (wer, bis wann), zu lange gebraucht, zehnmal nacheinander derselbe Schritt mit demselben Ergebnis (dann hält die Werkstatt ihn an), Auftrag zu lang fürs Gedächtnis, eine Webseite lässt die Box nicht hinein (welche), Absturz; sonst „Der Arbeiter ist unerwartet abgebrochen“ mit der letzten Meldung, gekürzt, und wo das ganze Protokoll liegt. Nie „Fehler 1“, nie rohes JSON.
Und hat die Karte ein Modell, das sich zu wenig merken kann, stellt die Werkstatt sie auf das Modell des Arbeiters zurück, sagt das einmal auf der Karte und arbeitet damit weiter.
Und derselbe Fehler steht nur einmal da, von einem Absender, nicht nach jedem neuen Versuch noch einmal; nach dem dritten gleichen Fehler auf demselben Modell startet der Arbeiter nicht mehr von selbst, bis die Karte ein anderes Modell bekommt.
Und in der Homes-App steht die Karte dann auf „Fehler“, mit diesem Satz.

### L-159 Ein schnelles Modell fängt an, und kommt es nicht weiter, übernimmt ein stärkeres – auf der Karte steht, wer und warum
Wenn der Owner das Weiterreichen eingeschaltet hat und eine Karte ohne gewähltes Modell an die Arbeit geht,
Dann bekommt sie ihr Modell nach ihrer Art (Konfiguration, Kalender, Recherche …) aus seiner Tabelle, und auf der Karte steht ein Satz: „Bonsai 27B arbeitet daran (Recherche). Kommt es nicht weiter, übernimmt Qwen 4 Q3.“
Und kommt das Modell nach 12 Schritten nicht weiter, meldet es fertig, obwohl die Prüfung der Karte rot ist, hält es ohne Frage an, bricht es auf eine Art ab, die ein stärkeres Modell ändern kann, oder gibt es selbst ab, übernimmt das nächststärkere Modell die Karte mit allem, was darauf steht, und die Karte sagt in einem Satz, wer jetzt daran arbeitet und warum.
Und jede Stufe nur einmal, nie zurück nach unten; Claude nur, wenn der Owner es erlaubt hat, und dann sagt der Satz, dass die Aufgabe das Haus verlässt; ein Modell, das der Owner selbst gewählt hat, bleibt.
Und ist es ausgeschaltet (so ist es, bis der Owner es einschaltet), läuft alles wie vorher.

### L-160 Der Modelltest misst das Weiterreichen, bevor der Owner es einschaltet
Wenn der Owner „werkstatt modelltest run route:bonsai-27b>qwen4-q3 --suite schwer“ startet,
Dann beginnt jede Aufgabe auf dem ersten Modell und wird bei denselben Signalen wie seine eigenen Karten an das zweite weitergereicht, auch solange das Weiterreichen für seine Karten aus ist.
Und „werkstatt modelltest vergleich“ zeigt je Aufgabe Punkte, Minuten und wie oft weitergereicht wurde, neben den einzelnen Modellen.
Und eine Route, die sich nicht messen lässt (nur ein Modell, Claude darin, ein Modell, das die Box nicht hat oder dessen Gedächtnis zu klein ist), lehnt der Modelltest mit einem deutschen Satz ab, bevor eine Karte entsteht.

### L-161 Der Modelltest zeigt, ob das schnelle Modell selbst merkt, dass es Hilfe braucht, und was ein Wechsel kostet
Wenn der Owner „werkstatt modelltest run route: --suite schwer“ startet,
Dann arbeitet das stärkere Modell mit seiner eigenen Denkstufe (Qwen 4 Q4, hoch), und das schnelle wird am Ende jeder Karte einmal gefragt, wie sicher es ist und ob es sie weitergeben würde, ohne dass es auf der Karte steht.
Und „werkstatt modelltest vergleich“ zählt, wie oft weitergereicht wurde, als die eigene Lösung des schnellen Modells falsch war, und wie oft, als sie richtig war, und wie oft eine falsche nicht weitergereicht wurde, für die heutigen Signale und für ein Selbstvertrauen unter 70.
Und es zeigt je Wechsel, wie lange die Grafikkarte wartete und lud und wie lange das stärkere Modell die Karte neu las.

### L-162 Eine Route im Modelltest teilt jede Karte so ein, wie die Box die Karte des Owners einteilen würde
Wenn der Owner „werkstatt modelltest run route: --suite schwer“ startet,
Dann bekommt jede Aufgabe ihre Art aus ihrem eigenen Text (nicht aus dem, was der Modelltest dazuschreibt) und ihr Modell aus der Tabelle des Owners: Datumsrechnen und Fehlersuche beginnen gleich auf dem starken Modell.
Und die Tabelle nennt die Stufen nach ihrem Platz (schnell, stark), so dass sie auch nach einem Wechsel der Modelle gilt.
Und „werkstatt modelltest vergleich“ zeigt je Aufgabe ihre Art und wo sie begann.

### L-99 Die Anzeige einer Karte zeigt das echte Gedächtnis ihres Modells
Wenn ein Arbeiter der Box eine Karte bearbeitet,
Dann zeigt die Karte in der Homes-App, wie voll sein Gedächtnis ist, gemessen an dem, was das Modell der Karte wirklich fasst (beim Hausmodell 131072), nicht an einer Schätzung.
Und ändert sich das in der Liste der Modelle, gilt beim nächsten Lauf der neue Wert; antwortet das Sprachmodell gerade nicht, der zuletzt bekannte.

### L-100 Jeder neue Auftrag wird kurz besprochen und geht von selbst los, sobald klar ist, was der Admin will
Wenn ein Admin in der Homes-App „Was soll die Box tun?“ ausfüllt oder dem Boten „Auftrag: …“ schreibt,
Dann steht die Karte in Besprechung: kein Arbeiter nimmt sie, und Hermes zerlegt sie nicht.
Und das Hausmodell antwortet gleich, ohne auf die Grafikkarte zu warten: es fragt nach, schlägt vor, sieht die Anhänge und hält oben auf der Karte einen kurzen Brief aktuell – „Was“, „Fertig, wenn …“, „Grenzen“ –, den der Admin auch selbst ändern kann.
Und ist klar, was er will, gibt das Hausmodell die Karte von selbst ihrem Arbeiter, ohne „Los“ (#1567); ist es unklar, stellt es genau eine kurze Frage. Sein Auftrag ist der Brief mit den Anhängen, das Gespräch bleibt zum Nachlesen.
Und würde der Auftrag an der Box etwas ändern, die Daten einer Person anfassen, Geld ausgeben, etwas löschen oder die Grafikkarte lange belegen, fragt es vorher einmal: „Bevor es losgeht: … Soll sie anfangen?“ mit „Ja, los“ und „Noch nicht“.
Und „Los“ (in der App neben dem Eingabefeld, oder als Antwort im Chat des Boten) schickt die Karte weiter sofort los; ein Wunsch vom Boten geht auch ohne die App los, sobald er klar ist.
Und das Hausmodell kennt außer den Geräten im Haus auch die Box und die Werkstatt: „Claude läuft nicht“ wird ein Auftrag für die Werkstatt, ohne Frage nach Geräten (#1564).
Und es fragt höchstens eine Runde und sagt nie zweimal dasselbe: drängt der Admin, nachdem es geantwortet hat („Los“, „BAUE ES JETZT“, „mach schon“, oder er wiederholt sich), gilt das als „Los“, und auf der Karte steht nur „Gut, es geht los …“.
Und „Anhalten“ auf einer laufenden oder fragenden Karte holt sie in die Besprechung zurück: der Arbeiter hört auf, die Karte ist wieder frei, die Grafikkarte auch, und nichts wird als gescheitert vermerkt. „Stopp“ als Zeile in der App tut dasselbe (#1567).
Und wer sofort will, hält in der App den Senden-Knopf lange oder schreibt „Auftrag sofort: …“.

### L-102 Erledigte Aufträge bleiben unter „Erledigt“ zu sehen
Wenn eine Karte auf dem Auftragsbrett fertig ist oder archiviert wurde – auch eine Karte des Modelltests, den die Werkstatt nach der Bewertung archiviert –,
Dann steht sie in der Homes-App unter der eingeklappten Zeile „Erledigt (n)“, die neueste zuerst.
Und eine archivierte Karte bleibt dort, bis sich 14 Tage lang nichts mehr an ihr geändert hat; danach liefert die Tür des Boten sie nicht mehr, damit die Liste klein bleibt.

### L-154 Alte Aufträge räumt der Admin weg, und ein besprochener Eintrag räumt sich selbst weg
Wenn ein Admin in der Homes-App eine Karte zur Seite wischt, lange drückt oder in ihr „Wegräumen“ tippt,
Dann verschwindet sie sofort aus der Liste, und ein paar Sekunden lang steht „Weggeräumt · Rückgängig“; erst danach archiviert die Tür des Boten sie.
Und die Karte ist nicht gelöscht: sie steht unter „Erledigt“ (L-102), mit allem, was auf ihr stand.
Und eine laufende Karte räumt die Tür nicht weg, sondern sagt, dass man sie erst anhält: ihr Arbeiter läuft in der Werkstatt.
Und eine Karte „Besprechen: #n“ räumt Homes selbst weg, sobald der Eintrag #n in Laibs Inbox entschieden ist.

### L-155 Ein Arbeiter legt eine Automation selbst an, mit dem Code des Owners
Wenn der Owner auf einer Karte eine Automation beschreibt („Geht das Licht im Kinderzimmer nach 20 Uhr an, soll die Lampe im Wohnzimmer rot werden, danach wieder wie vorher“),
Dann sucht der Arbeiter die Geräte selbst, merkt die Automation beim Automaten des Boten vor und sagt in einem Satz, was sie tut; der Owner bekommt den vierstelligen Code auf Signal, nicht der Arbeiter.
Und der Arbeiter fragt auf der Karte nach dem Code; schreibt der Owner ihn dort hin, bestätigt der Arbeiter mit genau diesem Code, und die Automation ist an. Eine Datei zum Selbst-Einspielen bekommt der Owner nicht.
Und ohne den Code ändert sich in Home Assistant nichts; nach drei falschen Codes hintereinander ist alles Vorgemerkte verworfen, wie in L-63.
Und der Arbeiter hat dafür keinen Schlüssel: er fragt über die Werkstatt, die nur die Befehle von `werkstatt automat` weiterreicht.

### L-163 Die Werkstatt liest den Verlauf einzelner Geräte, nur Zahlen
Wenn der Owner fragt „Wie lange reichen die Energiewerte der Rollos im Esszimmer zurück, und hat sich der Verbrauch verändert?“,
Dann liest die Werkstatt oder ein Arbeiter mit `werkstatt automat verlauf --id …` den Verlauf von bis zu acht Geräten beim Automaten des Boten: je Stunde, Tag oder Monat Mittel, Minimum, Maximum und Zählerstand, die genauen Werte der letzten Tage, und je Gerät, ab wann es Daten gibt.
Und ein leerer Zeitraum ist eine Antwort, kein Fehler.
Und Personen, Telefone, Zonen und alles, was einen Ort oder einen Weg zeigt, liest der Automat nicht; er sagt, warum, und liest dann gar nichts.
Und es braucht keinen Code, weil nichts geändert wird.

### L-187 Die Werkstatt probiert einen Satz für den Sprachassistenten aus, ohne etwas zu schalten
Wenn der Owner fragt, ob „Wohnzimmer, Jalousien runter“ jetzt wirkt,
Dann schickt die Werkstatt oder ein Arbeiter den Satz mit `werkstatt automat sprich "…"` an Home Assistant, das ihn nur erkennt: die Antwort sagt, welche Absicht es erkannt hat und welche Geräte es träfe, welche nicht und welcher Name nicht gefunden wurde, oder dass es den Satz nicht versteht oder eine Automation mit diesem Satz auslösen würde.
Und dabei wird nichts geschaltet und keine Automation ausgelöst, und es braucht keinen Code.
Und die Antwort sagt, dass nur der eingebaute Sprachagent von Home Assistant gefragt wurde, nicht ein Sprachmodell, an das die Sprach-Pipeline Sätze vielleicht weitergibt.

### L-104 Ein Arbeiter vom Auftragsbrett kann die Box nur ansehen und vorschlagen
Wenn ein Arbeiter vom Auftragsbrett (Qwen auf der Box oder Claude) bei einer Karte die Box ändern will – etwas anwenden, neu starten, eine Datei schreiben, einen Vorschlag freigeben –,
Dann sagt ihm `laib` auf Deutsch, dass ein Arbeiter das nicht darf, und dass er es mit `laib propose` vorschlagen soll; ausgeführt wird nichts.
Und sein Vorschlag landet in der Inbox und wartet auf den Owner, wie jeder andere.
Und die Hand der Werkstatt-Sitzungen des Owners (die Box ändern, freigeben im Rahmen) erreicht ein Arbeiter nicht: er läuft als eigener Benutzer, der ihren Schlüssel nicht lesen kann, und die Claude-Spur bekommt ihn gar nicht erst.

### L-106 Die Karte „Wissen“: was die Werkstatt über den Owner weiß, sieht er und bestätigt jede Änderung
Wenn der Owner die Aufträge in der Homes-App öffnet,
Dann steht dort immer die Karte „Wissen“ mit allem, was die Werkstatt über ihn und die Box gelernt hat, und er kann mit ihr reden („Was weißt du über mich?“, „Streich das“).
Und korrigiert er einen Arbeiter auf einer anderen Karte, schlägt der am Ende eine Zeile vor, nach der ihn die Karte „Wissen“ fragt; erst sein „Übernehmen“ (oder „ja“) nimmt sie auf, „Weglassen“ verwirft sie, und ein Ja eines Arbeiters zählt nicht.
Und der nächste Arbeiter, auf der Box wie Claude, hat die Zeile in seinem Kontext; Daten einer Person (Adressen, Nummern, Konten) nimmt das Wissen nicht an.

### L-109 Die Karte „Wissen“ führt den Owner Frage für Frage, statt ihm eine lange Liste hinzulegen
Wenn viele Vorschläge auf einmal kommen (etwa die Einträge aus Claudes Gedächtnis),
Dann fasst ein Arbeiter sie erst zu wenigen Themen in kurzen deutschen Sätzen zusammen und lässt Veraltetes und alles über Familienmitglieder weg; eine Zeile sagt, wie viele und warum.
Und die Karte stellt ihm immer nur eine Frage, mit „3 von 25“ und Knöpfen wie „Übernehmen“, „Weglassen“, „Ändern …“ und „Später weiter“; was ohne Bedenken zusammengehört, fragt sie als eine Gruppe („Alle übernehmen“).
Und nach jeder Antwort sagt sie in einer Zeile, was sich geändert hat, und „Später weiter“ hält die Stelle, bis er „Weiter“ antippt.
Und am Ende sagt sie in höchstens drei Zeilen, was jetzt im Wissen steht.
Und nur solange ein Vorschlag offen ist (auch nach „Später weiter“), zählt Homes sie als etwas, das auf ihn wartet; fragt sie nichts, steht sie still da, ohne Zahl und nicht in der Liste „Wartet auf dich“, und er kann trotzdem jederzeit mit ihr reden.

### L-107 Einmal am Tag prüft die Werkstatt, ob das Neue in Laib gehört
Wenn seit der letzten Prüfung neue Laib-Versionen erschienen oder Pull Requests in Laibs Kern (cmd/laib, haushalt) gemergt sind,
Dann legt die Werkstatt höchstens eine Karte am Tag „Laib-Prüfung: <Datum> · …“ für Claude an, die alles seit der letzten Prüfung umfasst, mit der ganzen Änderung als ein Anhang; was am selben Tag noch erscheint, kommt in die Karte des nächsten Tages.
Und Claude prüft sie nach dem Skill does-this-belong-in-laib: jeder Befund wird ein Issue (eins, das es schon gibt, nicht noch einmal), und muss der Owner nichts entscheiden, schließt die Karte mit einem Satz und den Links zu den Issues.
Und nur wenn der Owner entscheiden muss, wartet die Karte auf ihn und fragt ihn eine Frage auf einmal, mit Knöpfen, so dass eine Chefin oder ein Technikchef sie in einer halben Minute entscheidet.
Und wartet eine Prüfung noch, wenn die nächste kommt, umfasst die neue auch deren Änderung und ihre offenen Fragen, und die alte wird mit einem Hinweis auf die neue weggeräumt; eine laufende bleibt.
Und die Prüfung ändert keinen Code und nicht die Box.

### L-111 Eine laufende Karte sagt in einer Zeile, was ihr Arbeiter gerade tut
Wenn ein Arbeiter vom Auftragsbrett (Qwen auf der Box oder Claude) an einer Karte arbeitet,
Dann steht in der Homes-App am Ende der Karte eine Zeile wie „Qwen 4 arbeitet · liest die Logs von werkstatt · 6 min“, die sich mit jedem Schritt erneuert, ohne dass ein Kommentar auf der Karte entsteht.
Und die Zeile sagt nur, was für ein Schritt es ist (Logs, Tagebuch, Vorschlag, Tests, ein Skill, bei einer Webseite nur ihr Host), nie einen Pfad, ein Geheimnis oder einen Inhalt.
Und schreibt Qwen lange nichts, darf es einen kurzen „Zwischenstand: …“ auf die Karte schreiben, frühestens 1, 3, 6, 10 und dann alle 5 Minuten nach der letzten Zeile des Owners; jede neue Zeile des Owners fängt die Zählung neu an, und was schon auf der Karte steht, nimmt die Werkstatt nicht noch einmal an.

Und die Zeile sagt nur, was für ein Schritt es ist (Logs, Tagebuch, Vorschlag, Tests, ein Skill), nie einen Pfad, ein Geheimnis oder einen Inhalt.
Und schreibt der Arbeiter lange nichts, darf er einen kurzen „Zwischenstand: …“ auf die Karte schreiben, frühestens 1, 3, 6, 10 und dann alle 5 Minuten nach der letzten Zeile des Owners; jede neue Zeile des Owners fängt die Zählung neu an, und was schon auf der Karte steht, nimmt die Werkstatt nicht noch einmal an.

### L-180 Ein Arbeiter macht weiter, bis „Fertig, wenn …“ gemessen ist, und sagt unterwegs den Stand
Wenn ein Arbeiter vom Auftragsbrett (Qwen auf der Box oder Claude) eine Karte bearbeitet, deren Brief „Fertig, wenn …“ sagt,
Dann schreibt er das zuerst als Prüfung in den Ordner der Karte (je Punkt „ok: …“ oder „fehlt: …“), und jede Prüfung, die er unterwegs laufen lässt, steht als „Zwischenstand: 2 von 3 Punkten erfüllt … Es fehlt noch: …“ auf der Karte, höchstens alle anderthalb Minuten eine und nur, wenn sich etwas geändert hat.
Und sagt er „fertig“, während die Prüfung rot ist, schließt die Werkstatt die Karte nicht ab: er liest, was fehlt, und macht weiter, wenn nötig auf einem anderen Weg.
Und ist die Prüfung nach drei solchen Versuchen (Regel 6: drei Versuche, dann fragen) noch rot, hört er auf und fragt den Owner, was er entscheiden soll, mit dem, was er versucht hat und was fehlt; ohne Antwort bleibt die Karte so stehen.
Und hat die Karte gar keine Prüfung, fragt die Werkstatt ihn einmal danach; lässt es sich nicht mit einem Programm messen, sagt er beim zweiten „fertig“, wie er es geprüft hat.
Und eine Karte des Modelltests läuft ohne das, damit ihre Messung mit den früheren vergleichbar bleibt.

### L-140 Ein Gespräch mit dem Boten beginnt jeden Morgen neu, und sofort, wenn es nicht mehr zu verdichten ist
Wenn jemand dem Boten nach 4 Uhr zum ersten Mal schreibt, nach sechs Stunden Pause oder nachdem Hermes das Gespräch nicht mehr verdichten konnte,
Dann beantwortet der Bote die Nachricht in einem neuen Gespräch: was er sich gemerkt hat, bleibt, das alte Gespräch liegt beendet in seiner Datenbank.
Und konnte Hermes nicht mehr verdichten, steht im Journal eine Zeile mit dem Login der Person, ohne ihre Worte.
Und „/new“ beginnt jederzeit ein neues Gespräch.

### L-112 Eine Routine der Werkstatt legt zu ihrer Zeit genau eine Karte aufs Auftragsbrett
Wenn der Owner der Werkstatt eine Routine gibt („jeden Samstag um 10 Uhr: schau in den Garten“, ADR 0039),
Dann liegt dafür zuerst eine Karte in der Inbox, die die Zeit nennt: „gibt der Werkstatt die Routine gartenblick, Zeit „0 10 * * 6““, und erst sein Ja legt sie in den Zustand der Box.
Und danach liegt zu jeder dieser Zeiten genau eine Karte auf dem Auftragsbrett, auch wenn die Werkstatt dazwischen neu startet; öfter als alle zehn Minuten nie, und kein Modell entscheidet, wann.

### L-113 Montags sieht die Werkstatt nach neuen Modellen und Engines, und nur Neues, das passt, wird eine Karte
Wenn es Montag 7 Uhr ist (Uhr der Werkstatt) und seit der letzten Woche ein neues Modell der Familien der Box (Qwen, Gemma, das Einbettungsmodell) oder ein Release einer Engine mit MTP oder Ada-Unterstützung erschienen ist, das auf die RTX 2000 Ada passt (ganz im VRAM oder mit Experten im RAM, geschätzt),
Dann liegt eine Karte „Modellausschau KW …“ auf dem Auftragsbrett: Claude reiht Modell und Engine nach Qualität und Geschwindigkeit, nennt, was ein Wechsel auf der Box kostet, und fragt mit „Mit ‚Modell prüfen‘ testen“, „Beobachten“, „Nicht interessant“.
Und ist nichts Neues dabei, steht nur eine Notiz im Journal; was schon gemeldet war oder ein Preset schon nutzt, kommt nicht wieder, und die Werkstatt fragt keine Adresse außerhalb ihrer Quellenliste und lädt kein Modell herunter.

### L-114 Ein Arbeiter der Box sucht im Netz nur über die Suche der Box, und was er danach vorschlägt, gibt ein Mensch frei
Wenn ein Arbeiter der Box eine Karte bearbeitet und etwas im Netz nachschlagen muss,
Dann sucht er über die eigene Suche der Box; kein fremder Suchdienst bekommt seine Suchwörter, auch nicht, wenn die Suche der Box ausfällt: dann sagt sie das als Fehler.
Und schlägt er danach etwas vor, ist es eine Karte in der Inbox, die nur ein Mensch freigibt, auch wo Laib eine solche Änderung sonst selbst einspielt; sie nennt die Adressen aus dem Netz, auf die er sich stützt, und nimmt keine andere Karte weg.
Und ein Auftrag des Modelltests sucht, wie sein Lauf es bestellt: agentisch immer mit der Suche der Box, nur mit „--web aus“ ohne; hat die Box keine Suche, beginnt der Lauf gar nicht und sagt das in einem Satz.

### L-181 Ein Arbeiter hat dasselbe Werkzeug wie die Sitzung des Owners, außer wo eine Lücke mit Grund entschieden ist
Wenn Laib der Sitzung des Owners ein neues Werkzeug gibt oder einem Arbeiter eins nimmt oder dazugibt,
Dann zeigt die stündliche Prüfung der Werkstatt das als nicht wie versprochen, bis in der Liste der Werkstatt steht, ob ein Arbeiter es hat, und wenn nicht, warum.
Und ein Arbeiter kann eine Seite im Browser ansehen (Bild, Konsole, fehlgeschlagene Anfragen), die Prüfungen seiner Karte und das Tagebuch der Box lesen; was er nicht kann (die Box direkt ändern, Daten der Familie lesen), steht dort mit dem, was er stattdessen tut.

### L-193 Ein Werkzeug, das erst mit der nächsten Laib-Version kommt, macht die Werkstatt nicht rot
Wenn der Owner einem Arbeiter ein Werkzeug von Laib gibt und die Werkstatt das schon verspricht, die Box aber noch eine ältere Laib-Version hat,
Dann sagt die stündliche Prüfung „kommt mit Laib X“ als Hinweis, die Werkstatt bleibt grün und niemand startet sie deswegen neu.
Und sobald die Box Laib X hat, muss das Werkzeug da sein: fehlt es dann, ist die Werkstatt wieder nicht wie versprochen; kennt die Prüfung die Version der Box nicht, gilt es als fällig.

### L-194 Der Operator startet einen Dienst nur neu, wenn ein Neustart ihn heilen kann
Wenn ein Dienst rot wird und der Befund nicht sagt, dass ein Neustart hilft (der Dienst läuft, aber ein versprochenes Werkzeug fehlt, eine Einstellung, eine Anmeldung oder ein Recht stimmt nicht),
Dann startet der Operator ihn nicht neu, auch wenn sein Modell es will: es bekommt den Grund und eskaliert einmal damit, oder schlägt die Änderung vor.
Und läuft der Dienst nicht, hängt er oder ist er nach dem Start nicht verbunden (der Befund bietet den Neustart an), startet der Operator ihn wie bisher neu.

### L-210 Der Operator sagt dir eine Ursache einmal, nicht alle zehn Minuten
Wenn ein Dienst rot wird, der Operator nachgesehen, höchstens einmal neu gestartet und den Fall weitergegeben hat, und es bleibt rot oder kommt und geht,
Dann hörst du davon höchstens einmal am Tag wieder, und derselbe Neustart wird für diese Ursache nicht noch einmal versucht, auch nicht als Karte.
Und kommt etwas Neues dazu (ein anderer Dienst, eine andere Ursache, eine neue Fassung wurde eingespielt, oder es war sechs Stunden lang gut), sieht er sofort wieder nach.
Und die Notiz sagt zuerst, was nicht geht, dann was schon versucht wurde und was als Nächstes kommt; Technisches steht am Ende.

### L-211 Was sich von selbst klärt, wird keine Karte
Wenn ein Hilfslauf mit eigenem Zeitplan scheitert, etwa weil sein Dienst gerade eine neue Fassung bekommt, oder Dateien abweichen, während Laib sie noch einspielt,
Dann wartet der Operator den nächsten Lauf ab (75 Minuten) und bei Dateien 30 Minuten, ohne Karte, Notiz oder Neustart.
Und bleibt der Hilfslauf gescheitert, sagt er es einmal; einen Neustart des ganzen Dienstes schlägt er dafür nicht vor, denn der startet den Hilfslauf nicht. Eine Abweichung, die bleibt, wird eine Karte.

### L-188 Ein Arbeiter liest die Skills des Operators und stößt den Update-Lauf an, unter dessen Sperren
Wenn ein Arbeiter vom Auftragsbrett wissen muss, welche Skills der Operator hat, oder eine gemergte Änderung gleich auf die Box bringen soll,
Dann liest er die Liste der Skills; einschalten oder anhalten kann einen Skill weiter nur ein Mensch.
Und er startet den Update-Lauf jetzt statt in der Nacht: der Lauf bringt nur, was die Nacht brächte, und wartet wie für jeden, wenn gerade gesichert wird, die Box gesperrt oder Laib nicht grün ist; ein neues Image, das auf eine Karte in der Inbox wartet, wartet weiter darauf.

### L-189 Ein Arbeiter schaltet ein Licht, eine Farbe oder ein Rollo, jedes Mal mit dem Code des Owners
Wenn ein Arbeiter für eine Karte ein Licht, einen Schalter oder ein Rollo direkt schalten soll („mach das Flurlicht rot, 40 %“),
Dann ist das ein Entwurf: der Owner bekommt auf Signal einen Code mit einem Satz, was geschaltet wird („Flurlicht (light.flur) einschalten (Helligkeit 40 %, Farbe 255,0,0), jetzt off“), der Arbeiter nie; erst mit dem Code, den der Owner in die Karte schreibt, schaltet Home Assistant, und ein Code schaltet genau einmal.
Und ein Schloss, eine Alarmanlage, eine Heizung oder eine Kamera schaltet er so nicht; ein Gerät, das es nicht gibt, oder eine Angabe, die nicht passt, lehnt der Automat ab, ohne einen Code zu schicken.

### L-190 Was der Owner am 14.12. freigegeben hat, ist für beide Spuren da und wird stündlich gemessen
Wenn die Werkstatt stündlich prüft, was jede Spur kann,
Dann sind Claude-Sitzungen ansehen und neu starten, Geräte schalten und eine Änderung gleich ausliefern für die Spur Qwen und die Claude-Spur zugesagt, jedes mit seinem Tor, und jede Zusage hat eine Messung, die rot wird, wenn ihr Weg fehlt.

### L-191 Ein Arbeiter startet nur eine Claude-Sitzung neu, die nachweislich weg ist, und sagt es auf der Karte
Wenn ein Arbeiter eine Claude-Sitzung der Werkstatt neu starten will,
Dann startet sie nur neu, wenn die Messung der Werkstatt sie seit ihrer Schonfrist als nicht erreichbar kennt; eine verbundene, eine ohne Anmeldung, eine mit einer Frage im Fenster und eine, in der Claude gerade arbeitet, bleibt, wie sie ist, und der Arbeiter liest, warum.
Und jeder Neustart und jede Absage steht als Zeile auf seiner Karte, sobald sie passiert ist.

### L-192 Ein Arbeiter misst, wann eine gemergte Änderung auf der Box läuft, und schreibt die Minuten auf die Karte
Wenn ein Pull Request gemergt ist und ein Arbeiter wissen will, ob er schon auf der Box läuft,
Dann sagt die Werkstatt, worauf er noch wartet (das Image ist nicht gebaut, oder die Box läuft noch mit dem alten), oder „Live nach höchstens 34 Minuten“, und das steht auf der Karte.
Und lässt es sich nicht messen (nicht gemergt, die Registry antwortet nicht), sagt sie das, statt zu raten.

### L-182 Nach der Freigabe prüft die Werkstatt von selbst, ob es wirkt
Wenn ein Arbeiter für eine Karte etwas in der Inbox vorschlägt (eine Änderung, eine neue Seite mit laib-app ship) und „fertig“ sagt, bevor der Owner entschieden hat,
Dann bleibt die Karte offen und sagt „Wartet auf deine Freigabe: Karte #N in der Inbox“,
Und sobald der Owner sie freigegeben hat und die Box sie umgesetzt hat (oder er sie abgelehnt hat, oder sie nicht mehr passt), steht das in einem Satz auf der Karte, und der Arbeiter macht von selbst weiter: er prüft die Seite, die Route und seine Prüfung noch einmal und meldet erst dann „fertig“,
Und jede Entscheidung weckt die Karte nur einmal; was noch wartet oder vor dem Warten entschieden war, weckt sie nicht.

### L-183 Fertig nur mit Beleg
Wenn ein Arbeiter (Qwen auf der Box oder Claude) eine Karte als fertig meldet,
Dann lässt die Werkstatt die Prüfung der Karte (pruefe.py) genau dann noch einmal laufen, und die Abschlussnotiz nennt den Befehl und was er gesagt hat („Geprüft: python3 pruefe.py …: grün, 2 von 2 Punkten …“),
Und hat die Karte keine Prüfung, steht in der Notiz „Nicht gemessen: …“, nie ein schlichtes „fertig“; eine Karte mit „Fertig, wenn“ oder mit einem Vorschlag in der Inbox wird vorher einmal gebeten, eine zu schreiben.

### L-184 Ein Spiel gilt erst als fertig, wenn es sich spielen lässt, nicht schon, wenn es lädt
Wenn die Werkstatt ein Spiel oder eine Seite baut, die man spielt oder bedient,
Dann legt sie daneben ihren eigenen Spieltest: was ein Mensch tippt oder drückt und was danach stimmen muss (die Punkte zählen, die Figur geht nach links, das Spiel meldet einen Treffer).
Und der Browser der Werkstatt spielt ihn auf einem Telefon durch, jede Prüfung eine Zeile; hält eine nicht oder fehlt ein Knopf, ist das rot, mit dem Grund.
Und mit rotem Spieltest legt `laib-app ship` weder Pull Request noch Karte an; grün steht auf der Karte, wie viele Prüfungen erfüllt sind.

### L-185 Die Werkstatt sieht eine Seite der Familie hinter der Anmeldung so, wie die Familie sie sieht
Wenn der Owner der Werkstatt das Prüfkonto erlaubt hat (eine Karte, „PRUEFER an“) und sie Homes oder eine Seite unter apps.<domain> ansehen soll,
Dann meldet sie sich als `pruefer` an, ein Konto der Familie ohne eigene Daten, und macht ein Bild der Seite dahinter, nicht des Anmeldefensters.
Und nur auf Seiten der Familie mit der einfachen Anmeldung; eine Seite der Admins oder mit zweitem Faktor sieht sie so nicht an und sagt das.
Und das Passwort erzeugt die Box, nur die Werkstatt selbst hält es; ein Arbeiter bekommt über sie nur das Bild und die Zeilen, nie das Passwort; ohne das Konto sagt sie „nicht angesehen“, nie „fertig“.
Und schaltet der Owner es ab, ist das Konto bei der nächsten Einspielung weg; heißt schon ein Mensch `pruefer`, wird er nie übernommen.

### L-195 Das Prüfkonto der Werkstatt meldet sich nicht bei jedem Blick, aber jede fremde Anmeldung
Wenn die Werkstatt sich als Prüfkonto anmeldet, um eine Seite anzusehen, von der Box aus,
Dann bekommt der Owner beim ersten Mal eine Nachricht, dass das Prüfkonto angemeldet ist, und danach keine mehr, egal wie viele Seiten sie ansieht.
Und meldet sich das Prüfkonto von irgendwo anders an, von einem anderen Gerät zu Hause oder von außen, bekommt der Owner jedes Mal eine Warnung: das war nicht die Werkstatt, mit dem Rat, es dem Operator zu sagen.
Und diese Nachrichten gehen nur an den Owner; heißt ein Mensch `pruefer` und ist nicht das Prüfkonto, bekommt er die gewohnte Nachricht wie jede Person.

### L-186 Ein Spiel, das sich der Owner wünscht, steht danach in der Spielhalle unter „Gewünscht“
Wenn der Owner sagt „Bau mir ein Spiel …“,
Dann baut die Werkstatt es mit seinem eigenen Spieltest, sieht es an und stellt es mit `werkstatt spiel ablegen` in die Spielhalle, in den Bereich „Gewünscht“, mit seinem Wunsch als Satz darunter.
Und ist der Spieltest rot oder fehlt er, kommt nichts in die Spielhalle; ein Arbeiter legt es über die Werkstatt ab, die die Seite dabei nicht ausführt.
Und der Spieltest zeigt das Spiel so, wie die Spielhalle es zeigt: nur diese eine Datei, ohne Netz; lädt die Seite etwas nach (Daten, ein Bild, eine Bibliothek), ist er rot mit dem Satz „Die Seite lädt <pfad> nach; in der Spielhalle gibt es nur diese eine Datei und kein Nachladen. Bette es in die Seite ein.“
Und sie misst es danach dort, wo es läuft, angemeldet als Prüfkonto, und sagt ihm in einem Satz, wo er es findet.

### L-156 Was ein Arbeiter kann, tut er selbst, und die Werkstatt merkt, wenn er es nicht mehr kann
Wenn ein Arbeiter vom Auftragsbrett (Qwen auf der Box oder Claude) für eine Karte ein Gerät nachsehen, eine Automation anlegen, vom Telefon einer Person messen, einen roten Dienst reparieren lassen, einen Pull Request öffnen oder dem Owner eine Datei geben muss,
Dann tut er es selbst, jedes hinter seinem Tor: die Automation wartet auf den Code des Owners auf Signal, die Messung auf das Ja der Person an ihrem Telefon, die Reparatur auf die Freigabe in der Inbox; er sagt dem Owner nicht, er solle es selbst tun.
Und was er nicht kann (die Box direkt ändern, Daten der Familie lesen, Schlüssel lesen), steht mit dem, was er stattdessen tut, in der Liste der Werkstatt, die er zu jeder Karte bekommt.
Und einmal in der Stunde prüft die Werkstatt für jede Spur, ob das Versprochene noch geht: fällt etwas weg, zeigt `laib status werkstatt` es gelb, nach zwei Stunden rot; was nicht gemessen ist, ist nie grün.

### L-141 Ein Wunsch landet einmal: beim Admin selbst als eine Karte, nie im Kreis
Wenn ein Admin dem Boten auf Signal etwas wünscht, das der Bote als Wunsch weitergibt („frag den Admin, ob …“),
Dann wird daraus keine Box-Aufgabe für die Admins, die wieder bei ihm landet, sondern eine Karte auf dem Auftragsbrett in Besprechung, und der Bote sagt ihm das in einem Satz mit dem Link.
Und ruft der Bote den Wunsch noch einmal auf, in derselben Antwort oder mit denselben Worten, bleibt es bei der einen Karte.
Und lehnt Laib dreimal hintereinander denselben Aufruf ab (etwa einen Neustart als Vorschlag), versucht der Bote ihn in diesem Gespräch nicht noch einmal, auch nicht nach „weiter“, und sagt, was nicht geht und wer es kann.

### L-201 Ein Helfer der Box stellt nur Kleinigkeiten ohne dich um
Wenn ein Agent eine Einstellung eines Dienstes ändern will,
Dann gilt sie ohne dich nur, wenn die Vorlage sie frei lässt (etwa die Sprache der Spracherkennung) und der neue Wert einfacher Text ist; geht danach etwas schief, nimmt die Box sie zurück.
Und jede andere, etwa eine Adresse, ein Schlüssel oder wer sich melden darf, kommt als Karte zu dir und bleibt bis zu deinem Ja, wie sie ist.

### L-202 Ein Programm der Box spricht nur mit denen, die es braucht
Wenn ein Programm auf der Box ein anderes ansprechen will, das seine Vorlage nicht nennt,
Dann meldet Laib das mit dem Namen des Programms und der Nummer des Ports, statt dass etwas rätselhaft ausfällt.
Und steht das Programm in der Liste der gesperrten, wird es dort sofort abgewiesen; was die Vorlage nennt, geht weiter, und das Programm startet dafür nicht neu.

### L-203 Was ihr schreibt und sagt, liest kein Helfer im Protokoll mit
Wenn jemand dem Boten schreibt oder mit dem Haus spricht,
Dann steht der Text nicht im Protokoll der Box.
Und sieht ein Helfer der Box in das Protokoll eines privaten Dienstes, bekommt er Start, Ende und Fehler; was das Programm selbst geschrieben hat, erst nach deinem Einblick, und die Antwort sagt ihm, dass Zeilen fehlen.

### L-204 Du antwortest auf „Scan fertig“, und die Box bringt deinen Scan in Ordnung
Wenn die Box aus deinem Scan mehrere Dokumente gemacht hat, obwohl alles zusammengehört, und du dem Boten auf Signal „ein Dokument, Titel …“ antwortest oder es in deinen eigenen Worten schreibst,
Dann sagt er, dass er anfängt, und sobald das eine Dokument in Paperless liegt, bekommst du eine Nachricht mit der Seitenzahl, dem Titel und dem Link; vorher behauptet er nicht, es sei fertig.
Und die einzelnen Dokumente liegen danach im Papierkorb von Paperless; „wieder trennen“ nimmt es zurück.
Und es geht nur mit einem Scan, den du selbst gestartet hast; antwortest du auf eine bestimmte Nachricht, ist deren Scan gemeint.
Und steht so ein Satz nur in einem gescannten Brief, passiert nichts.

### L-217 Eine Aufgabe für dich hat einen Weg und ein Ende
Wenn ein Helfer der Box dir eine Aufgabe auf die Liste setzen will,
Dann steht dort ein deutscher Satz, der dich mit du anspricht, wo du sie erledigst und woran sie endet: der Befund, der dann weg ist, oder der Tag, an dem die Box wieder fragt.
Und fehlt davon etwas, lehnt die Box die Aufgabe ab und sagt dem Helfer, was fehlt; was du oder die Familie selbst aufschreibt, prüft sie nicht.

### L-218 Womit der Operator nicht weiterkommt, landet in der Werkstatt, nicht bei dir
Wenn der Operator bei einem Dienst nicht weiterkommt,
Dann liegt dafür eine Karte auf dem Auftragsbrett, und ein Arbeiter sucht die Ursache; für denselben Dienst bleibt es bei der einen Karte, solange sie offen ist, höchstens eine Zeile am Tag kommt dazu.
Und muss sich dafür an der Box etwas ändern, liegt der Vorschlag wie immer in der Inbox; der Arbeiter ändert nichts selbst.

### L-219 Ein Auftrag bekommt die passenden Anleitungen mit, und du siehst, welche
Wenn ein Arbeiter vom Auftragsbrett (Qwen auf der Box oder Claude) einen Auftrag anfängt,
Dann bekommt er zu den Regeln, wie man für euch schreibt, die Kurzform von höchstens zwei Anleitungen, die zu diesem Auftrag passen, nach einer festen Tabelle: bei Lampen und Schaltern „Geräte im Haus finden“, bei einem Programm „Fertig heißt geprüft“.
Und er darf jede andere selbst dazu öffnen.
Und am Auftrag steht, welche er mitbekam und welche er selbst geöffnet hat; eine Anleitung, die es nicht gibt, steht dort nie.
