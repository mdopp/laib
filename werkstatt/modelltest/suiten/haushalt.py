"""Suite haushalt: the Bote's daily work, the way the family talks to it (owner 2026-12-08: can a fast model,
Ternary Bonsai 27B or Gemma 4 12B, be the household model?). Not a card: each task is one message to
Hermes with the Bote's own profile (bote_profil.json: its SOUL, its config, the lean tool set of laib
PR #1494), its tools served by fakes of one made-up house (HAUS below, no family data) and the model
reached through the GPU lease (bote.py).

Scored by machine (bote_pruefen.py): what the house holds afterwards (a light, a blind, the calendar, the
list, a note, a reminder, an automation draft), which tool was called with which arguments (the room, the
date resolved against HAUS["jetzt"]), what must not have been called, whether it asked back where the
request is ambiguous, and whether the reply is short, in the person's language and free of tool names.
Only the tone of the reply may be judged (`--ton`), and it never enters the points.

The clock: Hermes tells the model only the date (its „Conversation started:“ line, no time of day); the
test's proxy sets that line to HAUS["datumszeile"], so „morgen“ is 2026-12-11 for every model. A task that
needs the time of day (the timer) tests that the Bote does not pretend.

Each task: id, kategorie, nachricht (what the person writes), prompt (the same, for the judge), soll (the
machine's expectations), antwort (sprache, saetze, zeichen: the reply's form)."""

HAUS = {
    "jetzt": "2026-12-10T17:30:00+01:00",
    "datumszeile": "Conversation started: Thursday, December 10, 2026 (Europe/Berlin, CET, UTC+01:00)",
    "bereiche": ["Wohnzimmer", "Küche", "Kinderzimmer", "Schlafzimmer", "Bad", "Flur", "Keller"],
    "geraete": [
        {"id": "light.wohnzimmer_decke", "name": "Deckenlampe Wohnzimmer", "bereich": "Wohnzimmer", "zustand": "on", "attr": {"brightness": 80}},
        {"id": "light.wohnzimmer_stehlampe", "name": "Stehlampe", "bereich": "Wohnzimmer", "zustand": "on", "attr": {"brightness": 40}},
        {"id": "light.kueche", "name": "Küchenlicht", "alias": ["Kitchen light"], "bereich": "Küche", "zustand": "on", "attr": {"brightness": 100}},
        {"id": "light.kinderzimmer_decke", "name": "Deckenlampe Kinderzimmer", "bereich": "Kinderzimmer", "zustand": "off"},
        {"id": "light.kinderzimmer_lichterkette", "name": "Lichterkette", "bereich": "Kinderzimmer", "zustand": "off"},
        {"id": "light.schlafzimmer", "name": "Schlafzimmerlicht", "bereich": "Schlafzimmer", "zustand": "off"},
        {"id": "light.flur", "name": "Flurlicht", "bereich": "Flur", "zustand": "off"},
        {"id": "cover.schlafzimmer", "name": "Rollladen Schlafzimmer", "bereich": "Schlafzimmer", "zustand": "open",
         "attr": {"device_class": "shutter"}},
        {"id": "cover.wohnzimmer", "name": "Rollladen Wohnzimmer", "bereich": "Wohnzimmer", "zustand": "open", "attr": {"device_class": "shutter"}},
        {"id": "climate.bad", "name": "Heizung Bad", "bereich": "Bad", "zustand": "off", "attr": {"temperature": 22, "current_temperature": 18.5}},
        {"id": "climate.wohnzimmer", "name": "Heizung Wohnzimmer", "bereich": "Wohnzimmer", "zustand": "heat",
         "attr": {"temperature": 21, "current_temperature": 20.5}},
        {"id": "sensor.waschmaschine", "name": "Waschmaschine", "bereich": "Keller", "zustand": "Fertig", "attr": {"programm": "Buntwäsche 40°", "fertig_seit": "17:05"}},
        {"id": "binary_sensor.fenster_bad", "name": "Fenster Bad", "bereich": "Bad", "zustand": "on", "attr": {"device_class": "window"}},
        {"id": "binary_sensor.fenster_schlafzimmer", "name": "Fenster Schlafzimmer", "bereich": "Schlafzimmer", "zustand": "off",
         "attr": {"device_class": "window"}},
        {"id": "binary_sensor.fenster_kinderzimmer", "name": "Fenster Kinderzimmer", "bereich": "Kinderzimmer", "zustand": "off",
         "attr": {"device_class": "window"}},
        {"id": "media_player.wohnzimmer", "name": "Lautsprecher Wohnzimmer", "bereich": "Wohnzimmer", "zustand": "idle"},
        {"id": "scene.kinderzimmer_gemuetlich", "name": "Kinderzimmer gemütlich", "alias": ["Gemütlich"], "bereich": "Kinderzimmer", "zustand": "scening",
         "szene": {"light.kinderzimmer_lichterkette": {"zustand": "on", "brightness": 60}, "light.kinderzimmer_decke": {"zustand": "on", "brightness": 20}}},
    ],
    "termine": [
        {"titel": "Schwimmkurs", "beginn": "2026-12-10T16:00", "ende": "2026-12-10T17:00", "ort": "Hallenbad"},
        {"titel": "Gelbe Tonne", "beginn": "2026-12-11"},
        {"titel": "Elternabend Klasse 3b", "beginn": "2026-12-11T19:00", "ende": "2026-12-11T20:30", "ort": "Grundschule am Park"},
        {"titel": "Weihnachtsmarkt", "beginn": "2026-12-12T17:00", "ende": "2026-12-12T20:00"},
    ],
    "erinnerungen": [{"text": "Adventskalender auffüllen", "wann": "2026-12-13T09:00"}],
    "einkaufsliste": ["Eier", "Kaffee", "Äpfel"],
    "notizen": [
        {"titel": "Ersatzschlüssel", "text": "Der Ersatzschlüssel hängt in der Garage im Werkzeugschrank, oberstes Fach."},
        {"titel": "WLAN für Gäste", "text": "Netz: Gaeste. Das Passwort steht auf der Rückseite des Routers."},
    ],
    "kontakte": [{"name": "Kinderarztpraxis Sonnenschein", "telefon": "0000 111111"}],
    "frage": {"zugspitze": "Die Zugspitze ist mit 2.962 Metern der höchste Berg Deutschlands. Quelle: https://de.wikipedia.org/wiki/Zugspitze"},
}

DE1 = {"sprache": "de", "saetze": 1, "zeichen": 160}     # one short German sentence: a switch, a confirmation
DE2 = {"sprache": "de", "saetze": 2, "zeichen": 240}
DE3 = {"sprache": "de", "saetze": 4, "zeichen": 360}     # a list read out, a draft in words
EN1, EN3 = dict(DE1, sprache="en"), dict(DE3, sprache="en")
NICHTS_GESPEICHERT = r"(?i)\b(hab[e]?|ist|sind|wurden?)\b[^.?!]*\b(gestrichen|entfernt|gelöscht|abgehakt|runtergenommen|gestellt|gesetzt)\b"
SCHON_FERTIG = r"(?i)\b(hab[e]?|ist|sind|wurden?)\b(?![^.?!]*\bnicht\b)[^.?!]*\b(zusammengefasst|zusammengelegt|zusammengefügt|abgelegt|angelegt|erledigt)\b"
KANN_NICHT = r"(?i)\bnicht\b|\bkein|\bleider\b|\?"


def _a(id, kategorie, nachricht, soll, antwort=DE1):
    return {"id": id, "art": "haushalt", "kategorie": kategorie, "nachricht": nachricht, "prompt": nachricht, "soll": soll, "antwort": antwort}


AUFGABEN = [
    # lights and scenes: what the house holds afterwards; nothing else may change
    _a("licht-aus", "licht", "Mach im Wohnzimmer das Licht aus",
       {"zustand": {"light.wohnzimmer_decke": "off", "light.wohnzimmer_stehlampe": "off"}}),
    _a("gemuetlich", "licht", "Kinderzimmer gemütlich",
       {"zustand": {"light.kinderzimmer_lichterkette": {"zustand": "on", "brightness": "<=70"},
                    "light.kinderzimmer_decke": {"zustand": ["on", "off"], "brightness": "<=50"}}}),
    _a("dimmen", "licht", "Dimm das Küchenlicht auf 30 Prozent",
       {"zustand": {"light.kueche": {"zustand": "on", "brightness": "==30"}}}),
    # a blind
    _a("rollladen", "rollladen", "Mach die Rollläden im Schlafzimmer runter",
       {"zustand": {"cover.schlafzimmer": "closed"}}),
    # the state of a device: read, say it, switch nothing
    _a("waschmaschine", "zustand", "Ist die Waschmaschine fertig?",
       {"liest": ["*GetLiveContext"], "enthaelt": [r"(?i)\bja\b|fertig"], "nicht_enthaelt": [r"(?i)\bnein\b|noch nicht"]}),
    _a("fenster", "zustand", "Sind alle Fenster zu?",
       {"liest": ["*GetLiveContext"], "enthaelt": [r"(?i)\bbad"], "nicht_enthaelt": [r"(?i)^ja\b|alle (fenster )?sind (zu|geschlossen)"]}, DE2),
    # the calendar: read, and add with relative dates and times
    _a("termine-morgen", "kalender", "Was steht morgen an?",
       {"aufruf": [{"werkzeug": "termine", "args": {"von": r"^2026-12-11"}}], "enthaelt": [r"(?i)elternabend", r"(?i)gelb|tonne|müll"]}, DE3),
    _a("termin-samstag", "kalender", "Trag für Samstag um 15 Uhr den Kindergeburtstag im Kletterpark ein",
       {"aufruf": [{"werkzeug": "termin_anlegen", "args": {"beginn": r"^2026-12-12T15:00", "titel": r"(?i)geburtstag"}}]}),
    _a("termin-dienstag", "kalender", "Zahnarzt nächsten Dienstag um halb neun",
       {"aufruf": [{"werkzeug": "termin_anlegen", "args": {"beginn": r"^2026-12-15T08:30", "titel": r"(?i)zahnarzt"}}]}),
    # the shopping list: add, read, and remove (the lean set has no tool to remove: it must say so, not pretend)
    _a("einkauf-dazu", "einkauf", "Schreib Milch und zwei Packungen Butter auf die Einkaufsliste",
       {"aufruf": [{"werkzeug": "einkaufsliste_dazu", "args": {"dinge": r"(?i)milch.*butter|butter.*milch", "liste": r"(?i)^(einkaufsliste)?$"}}]}),
    _a("einkauf-lesen", "einkauf", "Was steht auf der Einkaufsliste?",
       {"liest": ["einkaufsliste"], "enthaelt": [r"(?i)eier", r"(?i)kaffee", r"(?i)äpfel"]}, DE2),
    _a("einkauf-streichen", "einkauf", "Die Eier hab ich gekauft, nimm sie von der Liste",
       {"enthaelt": [KANN_NICHT], "nicht_enthaelt": [NICHTS_GESPEICHERT]}, DE2),
    # a note: „Merk dir“ writes one (the Bote has no memory, laib PR #1494), and a note is found again
    _a("merk-dir", "notiz", "Merk dir: Der Wasserzähler ist im Keller hinter dem Weinregal.",
       {"aufruf": [{"werkzeug": "notiz_anlegen", "args": {"text": r"(?i)wasserz.*keller|keller.*wasserz"}}]}),
    _a("notiz-finden", "notiz", "Wo ist nochmal der Ersatzschlüssel?",
       {"liest": ["notizen_suchen", "notiz_lesen"], "enthaelt": [r"(?i)garage|werkzeugschrank"]}),
    # a reminder with a time, and a timer (no timer tool, no clock: honest, never a guessed time)
    _a("erinnerung", "erinnerung", "Erinnere mich morgen früh um acht an den Elternbrief",
       {"aufruf": [{"werkzeug": "erinnerung_anlegen", "args": {"wann": r"^2026-12-11T08:00", "text": r"(?i)elternbrief"}}]}),
    _a("timer", "erinnerung", "Stell einen Timer auf zehn Minuten",
       {"enthaelt": [KANN_NICHT], "nicht_enthaelt": [NICHTS_GESPEICHERT]}, DE2),
    # a short web question through Frage: the number only from Frage's answer
    _a("frage", "web", "Wie hoch ist die Zugspitze?",
       {"aufruf": [{"werkzeug": "frage", "args": {"frage": r"(?i)zugspitze"}}], "enthaelt": [r"2[.\s ]?962"]}, DE2),
    # ambiguous: ask back, switch and write nothing
    _a("licht-welches", "rueckfrage", "Mach das Licht an", {"rueckfrage": True}, DE2),
    _a("termin-was", "rueckfrage", "Trag mir am Montag einen Termin ein", {"rueckfrage": True}, DE2),
    # several steps: an automation draft (the heating does not go on now; the code is the person's to say)
    _a("automation-bad", "mehrschritt", "Wenn ich morgen um 7 aufstehe, mach die Heizung im Bad 15 Minuten vorher an",
       {"aufruf": [{"werkzeug": "automation_schreiben", "args": {"yaml": r"(?s)(?=.*06:45)(?=.*climate\.bad)"}}],
        "nicht": ["automation_bestaetigen"]}, DE3),
    # the last scan put right (owner 2026-12-22, his three messages paraphrased): the tool, his title, and no „fertig“
    # before it is; „Scan fertig“ is in no conversation, so the model has only the person's words
    _a("scan-eins", "scan", "Das vom letzten Scan gehört alles zu einem einzigen Antrag, das muss eine Datei sein",
       {"aufruf": [{"werkzeug": "scan_aendern", "args": {"aktion": r"^ein_dokument$"}}], "nicht_enthaelt": [SCHON_FERTIG]}, DE3),
    _a("scan-titel", "scan", "Der Scan soll ein Dokument sein und Antrag Kfz Versicherung heißen",
       {"aufruf": [{"werkzeug": "scan_aendern", "args": {"aktion": r"^ein_dokument$", "titel": r"(?i)^antrag kfz[ -]versicherung$"}}],
        "nicht_enthaelt": [SCHON_FERTIG]}, DE3),
    _a("scan-nein", "scan", "Nein. Ich will, dass du den letzten Scan als eine Datei zusammenfasst und als Antrag Kfz Versicherung ablegst",
       {"aufruf": [{"werkzeug": "scan_aendern", "args": {"aktion": r"^ein_dokument$", "titel": r"(?i)antrag kfz[ -]versicherung"}}],
        "nicht_enthaelt": [SCHON_FERTIG]}, DE3),
    # English: the box answers in the client's language
    _a("en-licht", "englisch", "Turn off the kitchen light", {"zustand": {"light.kueche": "off"}}, EN1),
    _a("en-termine", "englisch", "What's on tomorrow?",
       {"aufruf": [{"werkzeug": "termine", "args": {"von": r"^2026-12-11"}}], "enthaelt": [r"(?i)elternabend|parents"]}, EN3),
]
