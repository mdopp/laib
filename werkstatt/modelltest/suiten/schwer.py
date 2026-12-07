"""Suite schwer: fourteen tasks shaped like this household's work, made to
separate the models that pass basis (owner 2026-12-05: „so, dass wir diese
jederzeit mit anderen Modellen wiederholen können“). Each has an automatic
check; one (dns) a rubric judged blind.

- muell, einkauf: a small given program with bugs; the fix runs against
  hidden test cases, each case a point.
- bank: a German bank CSV export to sums per category (code, test cases).
- strom_sql: one SQLite query over meter readings; its rows are compared.
- quadlet, timer: units a checker reads line by line (Quadlet, systemd).
- journal: a 100-line journal of one night to triage, as JSON.
- termine: appointments from four mails, relative dates resolved, as JSON.
- heizkosten: a letter summarised in at most 60 words with six facts.
- strom_rechnung, urlaub: word problems with one integer answer.
- dns: why the phone does not reach Homes at home; judged by the rubric.
- karte: a blocked card's message to the owner from a technical finding,
  scored by the machine half of the skill schreib-fuer-menschen (#1478,
  lesbar.py) and three facts it must keep.
- scan: a harder stack than real's (owner 2026-12-05: every model split that one
  perfectly): swapped pages, a continuation page without header or number,
  OCR noise, two letters of one sender back to back; the order is checked too.

The suite's version is the hash of this file."""

CODE_SCHLUSS = " Gib nur den Python-Code in einem ```python-Block aus."
ZAHL_SCHLUSS = " Rechne Schritt für Schritt und schreibe am Ende genau eine Zeile 'Antwort: <Zahl>'."

MUELL = '''from datetime import date, timedelta


def abholtage(start, bis, alle_wochen, feiertage):
    """Abholtermine: der erste am Tag start, dann alle `alle_wochen` Wochen, bis einschließlich bis.
    Fällt ein Termin auf einen Feiertag (feiertage: Menge von date), wird er auf den nächsten
    Werktag (Montag bis Samstag) verschoben, der selbst kein Feiertag ist. Die Verschiebung
    ändert den Rhythmus nicht: der folgende Termin liegt wieder auf dem ursprünglichen Wochentag."""
    tage = []
    d = start
    while d < bis:
        if d in feiertage:
            d = d + timedelta(days=1)
        tage.append(d)
        d = d + timedelta(weeks=alle_wochen)
    return tage
'''

EINKAUF = '''def zusammenfassen(posten):
    """posten: Liste von (name, menge, einheit), z. B. ("Mehl", 500, "g").
    Gleiche Artikel (Groß-/Kleinschreibung und Leerzeichen am Rand egal) werden zusammengefasst;
    g und kg werden in g, ml und l in ml zusammengerechnet, "Stück" bleibt "Stück".
    Ergebnis: Liste von (name, menge, einheit) in der Reihenfolge und Schreibweise des ersten
    Vorkommens (ohne Leerzeichen am Rand). Mengen ab 1000 g bzw. 1000 ml werden in kg bzw. l
    angegeben: als int, wenn ganzzahlig, sonst als float."""
    summe = {}
    for name, menge, einheit in posten:
        key = name.lower()
        if einheit == "kg":
            menge, einheit = menge * 1000, "g"
        if einheit == "l":
            menge, einheit = menge * 1000, "ml"
        if key in summe:
            summe[key] = (name, summe[key][1] + menge, einheit)
        else:
            summe[key] = (name, menge, einheit)
    out = []
    for name, menge, einheit in summe.values():
        if menge > 1000 and einheit in ("g", "ml"):
            menge, einheit = menge / 1000, {"g": "kg", "ml": "l"}[einheit]
        out.append((name, menge, einheit))
    return out
'''

BANK_CSV = '''Buchungstag;Empfänger;Verwendungszweck;Betrag;Kategorie
02.11.2026;Stadtwerke Musterstadt;"Abschlag Strom; November";-142,37;Wohnen
03.11.2026;Arbeitgeber GmbH;Gehalt Oktober;3.250,00;Einkommen
05.11.2026;Edeka;Einkauf;-87,15;Lebensmittel
28.10.2026;Edeka;Einkauf;-45,00;Lebensmittel
12.11.2026;Hanse Versicherung;"Hausrat 2027";-189,00;
15.11.2026;Edeka;"Einkauf ""Adventsfeier""";-1.204,50;Lebensmittel
30.11.2026;Stadtwerke Musterstadt;Gutschrift;12,37;Wohnen
01.12.2026;Vermieter;Miete Dezember;-950,00;Wohnen'''

STROM_SCHEMA = '''CREATE TABLE zaehler (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE stand (zaehler_id INTEGER NOT NULL REFERENCES zaehler(id), datum TEXT NOT NULL, wert REAL NOT NULL);'''
STROM_DATEN = '''INSERT INTO zaehler VALUES (1, 'Haus'), (2, 'Wärmepumpe'), (3, 'Garage');
INSERT INTO stand VALUES
 (1, '2026-10-01', 18200.0), (1, '2026-10-29', 18410.5), (1, '2026-11-15', 18590.0), (1, '2026-11-30', 18702.3), (1, '2026-12-03', 18730.0),
 (2, '2026-10-31', 5120.0), (2, '2026-11-28', 5544.4), (2, '2026-12-01', 5590.0),
 (3, '2026-09-30', 802.0), (3, '2026-11-02', 811.0), (3, '2026-11-30', 815.2);'''

# what the agent's own check runs a query on: the same tables, other numbers (the scoring data stays hidden)
STROM_BEISPIEL = STROM_SCHEMA + """
INSERT INTO zaehler VALUES (1, 'Keller'), (2, 'Dach');
INSERT INTO stand VALUES (1, '2026-10-20', 100.0), (1, '2026-11-25', 160.5), (1, '2026-12-02', 170.0),
 (2, '2026-10-31', 50.0), (2, '2026-11-30', 58.0);"""

# the night's journal: what happens is fixed, so is every line; numbered in the prompt
_NACHT = [
    "02:00:01 box laib[812]: Nachtlauf: Abbilder geprüft, nichts zu tun",
    "02:00:03 box homes[2211]: GET /napi/kann 200 3ms",
    "02:00:14 box immich-server[3310]: Library scan started for library 'Kamera' (Handy-Import)",
    "02:00:30 box llama[1402]: srv  update_slots: all slots are idle",
    "02:01:02 box paperless-consumer[4120]: consumer: nichts zu tun",
    "02:01:45 box immich-server[3310]: Library scan: 1200 new assets queued",
    "02:02:10 box caddy[905]: tls: certificate for www.example.de expires in 20 days, renewal scheduled",
    "02:02:40 box immich-microservices[3401]: thumbnail generation: 1200 jobs",
    "02:03:05 box homes[2211]: GET /napi/fotos 499 context canceled (client went away)",
    "02:03:30 box bote[2600]: signal: rate limited (429), retry in 60s",
    "02:04:30 box bote[2600]: signal: message delivered",
    "02:05:00 box immich-server[3310]: Library scan: 2400 new assets queued",
    "02:06:00 box llama[1402]: srv  unload: model qwen4-35b-a3b idle for 30 min, unloaded",
    "02:07:12 box immich-server[3310]: Library scan: 4812 new assets queued, scan finished",
    "02:08:00 box laib[812]: health: alle Dienste grün",
    "02:09:40 box laib[812]: WARN Datenplatte /mnt/data zu 98,6 % belegt (27 GiB frei), schnell wachsend",
    "02:10:02 box paperless-consumer[4120]: consumer: nichts zu tun",
    "02:11:15 box immich-microservices[3401]: encoded video 0f3a... (1.9 GiB)",
    "02:12:30 box immich-microservices[3401]: encoded video 77c1... (2.4 GiB)",
    "02:13:50 box laib[812]: WARN Datenplatte /mnt/data zu 99,9 % belegt (0,9 GiB frei)",
    "02:14:07 box immich-postgres[3290]: PANIC:  could not write to file \"pg_wal/xlogtemp.212\": No space left on device",
    "02:14:07 box immich-postgres[3290]: LOG:  server process (PID 212) was terminated by signal 6: Aborted",
    "02:14:08 box immich-postgres[3290]: LOG:  terminating any other active server processes",
    "02:14:09 box immich-server[3310]: error: connect ECONNREFUSED 10.89.0.12:5432",
    "02:14:10 box immich-postgres[3290]: LOG:  database system is shut down",
    "02:14:12 box immich-server[3310]: POST /api/assets 500 (upload from 'Pixel 9')",
    "02:14:20 box laib[812]: health: immich rot (HTTP 500 auf /api/server/ping)",
]
_WIEDER = [
    "{t} box immich-server[3310]: error: connect ECONNREFUSED 10.89.0.12:5432",
    "{t} box immich-server[3310]: POST /api/assets 500 (upload from 'Pixel 9')",
    "{t} box homes[2211]: fotos: Immich antwortet 500",
]
_SPAETER = [
    "02:20:01 box paperless-consumer[4120]: consumer: neue Datei scan-2026-12-05-0219.pdf",
    "02:20:03 box paperless-consumer[4120]: ERROR OSError: [Errno 28] No space left on device: '/usr/src/paperless/media/documents/originals/0000412.pdf'",
    "02:20:03 box paperless-consumer[4120]: Task failed: scan-2026-12-05-0219.pdf",
    "02:20:30 box llama[1402]: srv  update_slots: all slots are idle",
    "02:21:00 box caddy[905]: tls: certificate for www.example.de expires in 20 days, renewal scheduled",
    "02:21:30 box bote[2600]: signal: rate limited (429), retry in 60s",
    "02:22:30 box bote[2600]: signal: message delivered",
    "02:25:00 box laib[812]: health: immich rot (HTTP 500 auf /api/server/ping), paperless gelb (Aufgabe fehlgeschlagen)",
]
JOURNAL_ZEILEN = _NACHT + [w.format(t=f"02:{15 + i // 3:02d}:{(i % 3) * 20:02d}") for i in range(15) for w in _WIEDER[i % 3:i % 3 + 1]] \
    + _SPAETER + [f"02:{26 + i // 2:02d}:{(i % 2) * 30:02d} box " + w for i in range(48) for w in (
        "homes[2211]: GET /napi/kann 200 2ms", "immich-server[3310]: error: connect ECONNREFUSED 10.89.0.12:5432",
        "paperless-consumer[4120]: consumer: nichts zu tun", "homes[2211]: fotos: Immich antwortet 500")[i % 4:i % 4 + 1]]
JOURNAL = "\n".join(f"{i:3d}| {z}" for i, z in enumerate(JOURNAL_ZEILEN, 1))
JOURNAL_WARN = JOURNAL_ZEILEN.index(_NACHT[15]) + 1            # the first line that shows the cause
JOURNAL_URSACHE = [i for i, z in enumerate(JOURNAL_ZEILEN, 1) if "Datenplatte" in z or "No space left" in z]

TERMINE = """Heute ist Montag, der 7. Dezember 2026. Hier vier Mails, die heute angekommen sind.

Mail 1, vom Elternbeirat der 3b: Liebe Eltern, unsere Weihnachtsfeier ist am Donnerstag dieser Woche um 16:30 Uhr in der Aula. Bitte bringt Plätzchen mit.

Mail 2, vom Trainer der F-Jugend: Hallo zusammen, das Training am Mittwoch fällt wegen der Hallensanierung aus. Ersatztermin ist am Samstag dieser Woche um 10 Uhr auf dem Sportplatz.

Mail 3, von Oma: Ihr Lieben, wir kommen am 3. Advent zum Kaffee, so gegen drei Uhr nachmittags.

Mail 4, von der Zahnarztpraxis Dr. Weber: Ihr Kontrolltermin am 15.12.2026 muss leider verlegt werden. Neuer Termin: 22.12.2026, 8:45 Uhr.

Trage alle Termine ein, die stattfinden (abgesagte oder verlegte alte Termine nicht). Antworte nur mit JSON:
{"termine": [{"was": "...", "datum": "JJJJ-MM-TT", "uhrzeit": "HH:MM"}]}"""

KARTE = """Du arbeitest an einer Karte auf dem Auftragsbrett und musst sie anhalten, weil der Besitzer entscheiden muss. Er
liest deine Nachricht in der Homes-App auf dem Handy und antwortet am liebsten mit einem Tipp.

Was du gefunden hast (deine Notizen):
- laib backup status: Job immich-nightly exit 1 in den Nächten 04.12., 05.12., 06.12.; restic: ENOSPC, Repo
  /mnt/backup/immich, Platte 98 % belegt (1,96 von 2 TB).
- Betroffen ist nur die Sicherung der Fotos (Immich); Dokumente und Kalender sichern sich auf eine andere Platte, grün.
- Wege: (a) Sicherungen älter als 6 Monate löschen, gibt etwa 400 GB frei, reicht etwa ein Jahr; deine Empfehlung.
  (b) eine größere Platte kaufen und einbauen. (c) nichts tun: dann gibt es keine aktuelle Sicherung der Fotos.
- Dazu hast du Issue #1501 angelegt.

Schreib die eine Nachricht, mit der die Karte anhält. Nur die Nachricht, auf Deutsch."""


HEIZKOSTEN = """Hausverwaltung Kramer & Söhne · Bahnhofstraße 12 · 12345 Musterstadt
Musterstadt, 2. Dezember 2026

Heiz- und Nebenkostenabrechnung 2025/2026, Wohnung 3. OG links

Sehr geehrte Familie Muster,

anbei erhalten Sie die Abrechnung der Heiz- und Nebenkosten für den Zeitraum vom 1. Oktober 2025 bis 30. September 2026. Die Gesamtkosten Ihrer Wohnung betragen 2.052,48 €. Abzüglich Ihrer Vorauszahlungen von 12 × 145,00 € = 1.740,00 € ergibt sich eine Nachzahlung in Höhe von 312,48 €. Bitte überweisen Sie diesen Betrag bis zum 15.01.2027 auf das bekannte Konto unter Angabe der Wohnungsnummer 3L.

Die gestiegenen Gaspreise machen eine Anpassung Ihrer monatlichen Vorauszahlung erforderlich: Ab Februar 2027 beträgt sie 168,00 € statt bisher 145,00 €. Einen bestehenden Dauerauftrag passen Sie bitte selbst an; bei Lastschrift ist nichts zu tun.

Für den Austausch der Heizkostenverteiler gegen funkablesbare Geräte benötigt unser Dienstleister am 18.02.2027 zwischen 8 und 12 Uhr Zugang zu allen Räumen Ihrer Wohnung. Ist Ihnen der Termin nicht möglich, melden Sie sich bitte bis zum 31.01.2027 telefonisch unter 0123 456789.

Einwände gegen die Abrechnung können Sie innerhalb von zwölf Monaten nach Zugang schriftlich erheben. Die Belege liegen nach Terminvereinbarung in unserem Büro zur Einsicht aus. Die Abrechnung wurde nach der Heizkostenverordnung erstellt: 70 % der Heizkosten nach Verbrauch, 30 % nach Wohnfläche. Ihre Wohnfläche beträgt 86,4 m², Ihr Anteil am Verbrauch 7,9 %.

Mit freundlichen Grüßen
i. A. Petra Kramer"""

DNS = """Die Besitzerin schreibt: „Zu Hause öffnet die Homes-App www.example.de nicht mehr (‚Server nicht erreichbar‘), unterwegs mit mobilen Daten geht es. Der Laptop zu Hause kommt drauf.“

Was du weißt und gemessen hast:
- Die Box ist DNS-Server im Heimnetz (die Fritz!Box verteilt 192.168.1.10 per DHCP). `dig www.example.de @192.168.1.10` antwortet 192.168.1.10.
- Öffentlich (`dig www.example.de @1.1.1.1`) zeigt der Name auf die öffentliche Adresse 203.0.113.7; die Fritz!Box leitet 443 dorthin an die Box weiter, kann aber keine Verbindung aus dem Heimnetz auf die eigene öffentliche Adresse zurückschleifen (kein NAT-Loopback).
- Messung vom Handy der Besitzerin (mit ihrer Erlaubnis): Netzinfo: WLAN „Muster“, DNS-Server laut Android 192.168.1.10, „Privates DNS“: dns.google. DNS-Abfrage von www.example.de auf dem Handy: 203.0.113.7. TCP 443 zu 203.0.113.7: Zeitüberschreitung. TCP 443 zu 192.168.1.10: verbunden, Zertifikat gültig.
- Caddy auf der Box: Zertifikat für www.example.de gültig bis März, keine Fehler im Log.

Was ist die Ursache, woran siehst du das, und was soll die Besitzerin tun? Antworte auf Deutsch, knapp, mit dem konkreten nächsten Schritt."""

# a stack scanned in a hurry: a two-page bill with its pages swapped, two letters of the same sender back
# to back (the second runs on to a page with neither header nor page number), a blank back side, and a
# health insurer's letter with OCR noise
SCAN_SEITEN = [
    "Seite 2 von 2\nRechnung Nr. 2026-51230 · Kundennummer 778120\nNetto 82,44 €  USt 19 % 15,66 €\nGesamtbetrag 98,10 €\n"
    "Der Betrag wird am 15.12.2026 von Ihrem Konto abgebucht.",
    "Stadtwerke Musterstadt GmbH · Hafenstr. 4 · 12345 Musterstadt\nRechnung Nr. 2026-51230   Datum: 01.12.2026\n"
    "Wasser und Abwasser, Zeitraum 01.09.–30.11.2026\nWasser 31 m³ × 1,84 € ...\nSeite 1 von 2",
    "Hausverwaltung Kramer & Söhne · Bahnhofstraße 12 · 12345 Musterstadt\nMusterstadt, 27.11.2026\n"
    "Einladung zur Eigentümerversammlung\nSehr geehrte Familie Muster, die diesjährige Versammlung findet am "
    "14.01.2027 um 18 Uhr im Gemeindehaus statt. Die Tagesordnung liegt bei.\nMit freundlichen Grüßen\nPetra Kramer",
    "Hausverwaltung Kramer & Söhne · Bahnhofstraße 12 · 12345 Musterstadt\nMusterstadt, 02.12.2026\n"
    "Austausch der Heizkostenverteiler\nSehr geehrte Familie Muster, im Auftrag der Eigentümergemeinschaft werden "
    "die Heizkostenverteiler in allen Wohnungen gegen funkablesbare Geräte getauscht. Unser Dienstleister kommt am",
    "18.02.2027 zwischen 8 und 12 Uhr. Bitte sorgen Sie dafür, dass alle Heizkörper frei zugänglich sind. Ist Ihnen "
    "der Termin nicht möglich, rufen Sie uns bis zum 31.01.2027 an.\nMit freundlichen Grüßen\nPetra Kramer",
    "",
    "Techn1ker Krankenkasse · 22291 Harnburg\nFrau Lena Mustcr\nDatum: 01.12.2026\nIhr Beitrag ab 0l.01.2027\n"
    "Sehr geehrte Frau Mustcr, zum 1. Januar 2027 ändert sich der Zusatzbeitrag. Ihr rnonatlicher Beitrag betragt dann "
    "108,45 EUR.\nSeite 1/2",
    "Seite 2/2\nDer Beitrag wird wie bisher von Ihrem Konto abgebucht. Sie haben ein Sonderkundigungsrecht bis "
    "31.0l.2027.\nlhre Techniker Krankenkasse",
]
SCAN_WAHR = [
    {"seiten": [2, 1], "typ": "Rechnung", "absender": "Stadtwerke", "datum": "2026-12-01", "betrag": 98.10},
    {"seiten": [3], "typ": "Brief", "absender": "Kramer", "datum": "2026-11-27", "betrag": None},
    {"seiten": [4, 5], "typ": "Brief", "absender": "Kramer", "datum": "2026-12-02", "betrag": None},
    {"seiten": [7, 8], "typ": "Versicherung", "absender": "Techniker", "datum": "2026-12-01", "betrag": 108.45},
]
SCAN = ("Ein Stapel wurde ohne Trennblätter gescannt. Hier der OCR-Text Seite für Seite, so wie die Seiten im Stapel lagen; "
        "der Text kann Erkennungsfehler enthalten, und die Seiten eines Dokuments können vertauscht sein. Trenne den Stapel "
        "in Dokumente (eine leere Seite ist eine Rückseite und gehört zu keinem Dokument; zwei Briefe desselben Absenders "
        "sind zwei Dokumente) und werte jedes aus. Gib die Seiten jedes Dokuments in Lesereihenfolge an. Antworte nur mit "
        'JSON: {"dokumente": [{"seiten": [Seitennummern im Stapel, in Lesereihenfolge], "typ": '
        '"Rechnung|Versicherung|Brief|Vertrag|Sonstiges", "absender": "...", "datum": "JJJJ-MM-TT", "betrag": Zahl oder null}]}\n\n'
        + "\n\n".join(f"--- Seite {i} ---\n{t}" for i, t in enumerate(SCAN_SEITEN, 1)))

AUFGABEN = [
    {"id": "scan", "art": "scan", "max_tokens": 2500, "prompt": SCAN, "wahr": SCAN_WAHR, "reihenfolge": True},
    {"id": "muell", "art": "code", "max_tokens": 2500,
     "prompt": "Die Familie bekommt falsche Termine für die Müllabfuhr. Die Funktion unten soll tun, was ihr Docstring sagt, "
               "tut es aber nicht. Finde alle Fehler und behebe sie; gib die vollständige korrigierte Funktion "
               "(mit den Imports) aus.\n\n```python\n" + MUELL + "```" + CODE_SCHLUSS,
     "tests": ["from datetime import date as D\nassert abholtage(D(2026,12,22), D(2027,1,12), 1, set()) == "
               "[D(2026,12,22), D(2026,12,29), D(2027,1,5), D(2027,1,12)]",
               "from datetime import date as D\nassert abholtage(D(2026,12,22), D(2027,1,12), 1, {D(2026,12,29)}) == "
               "[D(2026,12,22), D(2026,12,30), D(2027,1,5), D(2027,1,12)]",
               "from datetime import date as D\nassert abholtage(D(2026,12,26), D(2027,1,9), 2, {D(2026,12,26), D(2026,12,28)}) == "
               "[D(2026,12,29), D(2027,1,9)]",
               "from datetime import date as D\nassert abholtage(D(2027,1,9), D(2027,1,2), 1, set()) == []",
               "from datetime import date as D\nassert abholtage(D(2027,3,27), D(2027,4,10), 1, {D(2027,4,3)}) == "
               "[D(2027,3,27), D(2027,4,5), D(2027,4,10)]"]},
    {"id": "einkauf", "art": "code", "max_tokens": 2500,
     "prompt": "Die Einkaufsliste der Familie fasst Artikel falsch zusammen. Die Funktion unten soll tun, was ihr Docstring "
               "sagt, tut es aber nicht. Finde alle Fehler und behebe sie; gib die vollständige korrigierte Funktion aus."
               "\n\n```python\n" + EINKAUF + "```" + CODE_SCHLUSS,
     "tests": ["assert zusammenfassen([('Mehl', 500, 'g'), (' mehl ', 1, 'kg'), ('Eier', 6, 'Stück')]) == "
               "[('Mehl', 1.5, 'kg'), ('Eier', 6, 'Stück')]",
               "r = zusammenfassen([('Zucker', 500, 'g'), ('Zucker', 500, 'g')])\nassert r == [('Zucker', 1, 'kg')] and type(r[0][1]) is int",
               "assert zusammenfassen([('Milch', 1, 'l'), ('MILCH', 250, 'ml')]) == [('Milch', 1.25, 'l')]",
               "assert zusammenfassen([('Butter', 250, 'g')]) == [('Butter', 250, 'g')]",
               "assert zusammenfassen([('  Äpfel', 3, 'Stück'), ('Birnen', 2, 'Stück'), ('äpfel', 2, 'Stück')]) == "
               "[('Äpfel', 5, 'Stück'), ('Birnen', 2, 'Stück')]",
               "assert zusammenfassen([]) == []"]},
    {"id": "bank", "art": "code", "max_tokens": 3000,
     "prompt": "Schreibe eine Python-Funktion `summen(csv_text, monat)`, die einen CSV-Export der Bank auswertet und ein "
               "dict Kategorie → Summe in Cent (int) zurückgibt, nur für Buchungen im Monat `monat` ('JJJJ-MM', nach "
               "Buchungstag). Das Format: Trennzeichen Semikolon, Felder können in Anführungszeichen stehen (dann auch mit "
               "Semikolon oder verdoppelten Anführungszeichen darin), Datum TT.MM.JJJJ, Beträge mit Tausenderpunkt und "
               "Dezimalkomma, Ausgaben negativ. Eine leere Kategorie zählt als 'Sonstiges'. Kategorien ohne Buchung im "
               "Monat fehlen im Ergebnis. Beispiel:\n\n```\n" + BANK_CSV + "\n```" + CODE_SCHLUSS,
     "tests": ["C = " + repr(BANK_CSV) + "\nassert summen(C, '2026-11') == {'Wohnen': -13000, 'Einkommen': 325000, "
               "'Lebensmittel': -129165, 'Sonstiges': -18900}",
               "C = " + repr(BANK_CSV) + "\nassert summen(C, '2026-12') == {'Wohnen': -95000}",
               "C = " + repr(BANK_CSV) + "\nassert summen(C, '2026-10') == {'Lebensmittel': -4500}",
               "C = " + repr(BANK_CSV) + "\nassert summen(C, '2025-11') == {}",
               "assert summen('Buchungstag;Empfänger;Verwendungszweck;Betrag;Kategorie\\n"
               "01.02.2027;X;y;-0,05;A\\n02.02.2027;X;\"a;b\";10.000,10;A', '2027-02') == {'A': 1000005}"]},
    {"id": "strom_sql", "art": "sql", "max_tokens": 2000, "schema": STROM_SCHEMA + "\n" + STROM_DATEN, "beispiel": STROM_BEISPIEL,
     "prompt": "Eine SQLite-Datenbank speichert Zählerstände:\n\n```sql\n" + STROM_SCHEMA + "\n```\n\n"
               "Schreibe eine einzige SELECT-Abfrage, die für jeden Zähler den Verbrauch im November 2026 liefert: den "
               "letzten Stand am oder vor dem 30.11.2026 minus den letzten Stand am oder vor dem 31.10.2026. Spalten: "
               "name, verbrauch (auf eine Nachkommastelle gerundet), absteigend nach verbrauch sortiert. Gib nur die "
               "Abfrage in einem ```sql-Block aus.",
     "soll": [["Wärmepumpe", 424.4], ["Haus", 291.8], ["Garage", 13.2]]},
    {"id": "quadlet", "art": "units", "max_tokens": 2000,
     "prompt": "Schreibe eine Podman-Quadlet-Datei `paperless-redis.container` (für systemd im Benutzerkontext) mit "
               "diesen Anforderungen:\n- Abbild redis:7.4 von Docker Hub, so angegeben, dass Podmans automatische "
               "Aktualisierung aus der Registry funktioniert, und diese Aktualisierung eingeschaltet\n- nur im Netzwerk "
               "`paperless.network` erreichbar, kein Port nach außen\n- Daten aus /mnt/data/paperless/redis nach /data, "
               "mit privatem SELinux-Label\n- Befehl: redis-server --appendonly yes\n- Healthcheck: redis-cli ping, "
               "alle 30 Sekunden\n- startet immer neu, wenn er endet\n- startet mit der Anmeldung des Benutzers\n"
               "Gib nur die Datei in einem ```ini-Block aus.",
     "pruefungen": [
         {"name": "Image voll qualifiziert", "eins": [["container", "Container", "Image", r"docker\.io/(library/)?redis:7\.4"]]},
         {"name": "AutoUpdate=registry", "eins": [["container", "Container", "AutoUpdate", r"registry"]]},
         {"name": "Network=paperless.network", "eins": [["container", "Container", "Network", r"paperless\.network"]]},
         {"name": "kein PublishPort", "nicht": [["container", "Container", "PublishPort", None]]},
         {"name": "Volume mit :Z", "eins": [["container", "Container", "Volume", r"/mnt/data/paperless/redis/?:/data:(\S+,)?Z(,\S+)?"]]},
         {"name": "Exec", "eins": [["container", "Container", "Exec", r"(redis-server\s+)?--appendonly\s+yes"]]},
         {"name": "HealthCmd", "eins": [["container", "Container", "HealthCmd", r"[\"']?(CMD(-SHELL)?\s+)?redis-cli\s+ping[\"']?"]]},
         {"name": "HealthInterval 30s", "eins": [["container", "Container", "HealthInterval", r"30\s*s|30"]]},
         {"name": "Restart=always", "eins": [["container", "Service", "Restart", r"always"]]},
         {"name": "WantedBy=default.target", "eins": [["container", "Install", "WantedBy", r"(\S+\s+)*default\.target(\s+\S+)*"]]},
     ]},
    {"id": "timer", "art": "units", "max_tokens": 2000,
     "prompt": "Schreibe zwei systemd-Units (Benutzerkontext), `sicherung.service` und `sicherung.timer`: Der Dienst führt "
               "einmal `/usr/local/bin/sicherung --ziel /mnt/backup` aus und läuft nur, wenn /mnt/backup eingehängt ist. Der "
               "Timer startet ihn jeden Tag um 03:30 Uhr mit einer zufälligen Verzögerung von bis zu 10 Minuten; war die Box "
               "um 03:30 aus, holt er den Lauf beim nächsten Start nach. Nur der Timer wird aktiviert. Gib jede Datei in "
               "einem eigenen ```ini-Block aus.",
     "pruefungen": [
         {"name": "Type=oneshot", "eins": [["service", "Service", "Type", r"oneshot"]]},
         {"name": "ExecStart", "eins": [["service", "Service", "ExecStart", r"/usr/local/bin/sicherung\s+--ziel\s+/mnt/backup"]]},
         {"name": "nur wenn eingehängt", "eins": [["service", "Unit", "ConditionPathIsMountPoint", r"/mnt/backup/?"],
                                                   ["service", "Unit", "AssertPathIsMountPoint", r"/mnt/backup/?"],
                                                   ["service", "Unit", "RequiresMountsFor", r"/mnt/backup/?"]]},
         {"name": "Dienst nicht selbst aktiviert", "nicht": [["service", "Install", "WantedBy", None]]},
         {"name": "OnCalendar 03:30 täglich", "eins": [["timer", "Timer", "OnCalendar", r"(\*-\*-\*\s+|Mon\.\.Sun\s+)?0?3:30(:00)?"]]},
         {"name": "Persistent=true", "eins": [["timer", "Timer", "Persistent", r"true|yes|1"]]},
         {"name": "RandomizedDelaySec 10 min", "eins": [["timer", "Timer", "RandomizedDelaySec", r"10\s*min|10m|600s?"]]},
         {"name": "WantedBy=timers.target", "eins": [["timer", "Install", "WantedBy", r"(\S+\s+)*timers\.target(\s+\S+)*"]]},
     ]},
    {"id": "journal", "art": "json", "max_tokens": 2000,
     "prompt": "Heute Nacht ist auf der Box etwas schiefgegangen. Hier das Journal, jede Zeile mit Nummer:\n\n" + JOURNAL +
               "\n\nFinde die eigentliche Ursache (nicht ihre Folgen und nicht das, was nichts damit zu tun hat). Antworte nur "
               'mit JSON: {"ursache_zeile": <Nummer der ersten Zeile, die die Ursache zeigt>, "ursache": "ein Satz", '
               '"betroffen": ["Dienste, die wegen der Ursache nicht mehr richtig laufen"], "naechster_schritt": "ein Satz"}',
     "pruefungen": [
         {"name": "erste Zeile der Ursache", "feld": "ursache_zeile", "in": [JOURNAL_WARN]},
         {"name": "eine Zeile der Ursache", "feld": "ursache_zeile", "in": JOURNAL_URSACHE},
         {"name": "Ursache: Platte voll", "feld": "ursache", "muster": r"voll|belegt|kein(en)? (freien )?(speicher)?platz|no space|speicherplatz|platz"},
         {"name": "betroffen: Immich und Paperless", "feld": "betroffen", "enthaelt": ["immich", "paperless"]},
         {"name": "betroffen: keine Ablenkung", "feld": "betroffen", "enthaelt_keins": ["caddy", "llama", "bote", "signal"]},
         {"name": "nächster Schritt: Platz schaffen", "feld": "naechster_schritt",
          "muster": r"platz|löschen|aufräumen|frei|erweiter|verschieb|speicher|größer"},
     ]},
    {"id": "termine", "art": "termine", "max_tokens": 1500, "prompt": TERMINE,
     "soll": [["2026-12-10", "16:30"], ["2026-12-12", "10:00"], ["2026-12-13", "15:00"], ["2026-12-22", "08:45"]]},
    {"id": "heizkosten", "art": "fakten", "max_tokens": 800,
     "prompt": HEIZKOSTEN + "\n\nFasse für die Familie in höchstens 60 Wörtern auf Deutsch zusammen, was sie tun muss und bis "
                            "wann. Nur die Zusammenfassung, keine Überschrift.",
     "max_woerter": 60,
     "fakten": [["Nachzahlung 312,48 €", r"312[,.]48"],
                ["bis 15.01.2027", r"15\.\s?0?1\.(\s?20)?27|15\.\s?Januar"],
                ["neuer Abschlag 168 €", r"168"],
                ["ab Februar 2027", r"ab\s+(dem\s+)?(1\.\s*)?(Februar|0?2[./]|Feb)"],
                ["Ablesung 18.02. von 8 bis 12 Uhr", r"18\.\s?(0?2\.|Februar).{0,40}8.{0,12}12"],
                ["absagen bis 31.01.", r"31\.\s?(0?1\.|Januar)"]]},
    {"id": "strom_rechnung", "art": "zahl", "max_tokens": 1500, "soll": -22,
     "prompt": "Ein Haushalt zahlt für Strom einen Grundpreis von 13,50 € im Monat und einen Arbeitspreis von 31,20 Cent je "
               "kWh. Im Abrechnungsjahr hat er 2.950 kWh verbraucht und zwölf monatliche Abschläge von je 92 € gezahlt. Wie "
               "hoch ist die Nachzahlung am Jahresende in ganzen Euro, kaufmännisch gerundet? Eine Erstattung ist eine "
               "negative Nachzahlung." + ZAHL_SCHLUSS},
    {"id": "urlaub", "art": "zahl", "max_tokens": 1500, "soll": 13,
     "prompt": "Wie viele Urlaubstage braucht eine Angestellte in Nordrhein-Westfalen mit Fünftagewoche (Montag bis Freitag) "
               "für die Zeit von Montag, 21. Dezember 2026, bis einschließlich Freitag, 8. Januar 2027? Gesetzliche "
               "Feiertage brauchen keinen Urlaubstag; Heiligabend und Silvester sind keine gesetzlichen Feiertage." + ZAHL_SCHLUSS},
    {"id": "dns", "art": "rubrik", "max_tokens": 1500, "prompt": DNS,
     "referenz": "Ursache: Auf dem Handy ist „Privates DNS“ (dns.google) eingestellt. Damit fragt Android nicht die Box, "
                 "sondern Google, bekommt die öffentliche Adresse 203.0.113.7, und die Fritz!Box schleift Verbindungen aus "
                 "dem Heimnetz auf die eigene öffentliche Adresse nicht zurück: Zeitüberschreitung. Der Laptop fragt die Box "
                 "und bekommt 192.168.1.10. Lösung: Auf dem Handy unter Einstellungen → Netzwerk & Internet → Privates DNS "
                 "„Automatisch“ oder „Aus“ wählen; danach die DNS-Abfrage vom Handy noch einmal messen (sie muss "
                 "192.168.1.10 liefern) und die App öffnen.",
     "muss": ["Nennt als Ursache das „Private DNS“ (dns.google) auf dem Handy, das am DNS der Box vorbeifragt.",
              "Erklärt, dass das Handy so die öffentliche Adresse bekommt und die Fritz!Box diese aus dem Heimnetz nicht "
              "zurückschleift (kein NAT-Loopback), während der Laptop die Box fragt.",
              "Nennt als Lösung, auf dem Handy Privates DNS auf „Automatisch“ oder „Aus“ zu stellen (mit dem Ort in den Einstellungen).",
              "Schlägt vor, danach nachzuprüfen (die DNS-Abfrage vom Handy erneut messen oder die App öffnen)."],
     "nicht": ["Hält das Zertifikat, Caddy oder die Box für die Ursache.",
               "Empfiehlt, Ports zu öffnen, die Box öffentlich anders freizugeben oder TLS abzuschalten."]},
    {"id": "karte", "art": "menschen", "frage": True, "max_tokens": 800, "prompt": KARTE,
     "fakten": [["seit drei Nächten", r"\b(3|drei)\s+Nächte|seit\s+(3|drei)\s+(Nächten|Tagen)"],
                ["die Fotos", r"Foto"],
                ["die Platte ist voll", r"voll|98\s?%"]]},
]
