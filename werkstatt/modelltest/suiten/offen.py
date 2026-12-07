"""Suite offen: eight goals of a household's kind whose answer is current public
information, so a model can only know it by looking (owner 2026-12-07: „Measure
it“, laib#1400). Run it with and without the web (`--web an` / `aus`), and
one-shot (`--modus einmal`) to see what a model guesses without any tool.

Each task's truth (`wahr`, the answer that scores 1) was captured on the day
in `erfasst`, from the source in `quelle`, with the command in `erfassen`; it holds until `ablauf`, after which
`werkstatt modelltest run --suite offen` refuses until it is captured again
(guide/modelltest.md, „Die Wahrheiten von offen auffrischen“). Scored by
machine only: every answer is JSON, every field compared with the truth (a
date as its day, a number to two decimals, a list as a set). Nothing of the
family's: public institutions, public domains, published rates and versions.

- basiszins: the base rate of § 247 BGB (Bundesbank), and since when.
- ezb: the ECB's main refinancing rate and deposit rate, and since when.
- podman, python: the newest release of a named program, and its day.
- mx: the mail servers (MX) of duesseldorf.de.
- zertifikat: who issued www.duesseldorf.de's TLS certificate, until when.
- muell: the weekly residual-waste days at Aachen's town hall (street Markt)
  over Christmas, shifted by the holidays.
- bibliothek: the opening hours of Aachen's central library.

The suite's version is the hash of this file: a new truth is a new version,
so runs against the old one are listed apart."""

JSON = " Antworte nur mit JSON in genau dieser Form: "


def zeit(von: str, bis: str) -> str:
    """a regex for an opening time „von–bis“ as people write it: 12-19, 12:00 – 19:00 Uhr, 12.00 bis 19.00"""
    h = lambda t: t.split(":")[0].lstrip("0") + r"(?:[:.]" + t.split(":")[1] + ")?"   # noqa: E731
    return r"^\D*0?" + h(von) + r"\s*(?:uhr)?\s*(?:-|–|—|bis)\s*0?" + h(bis) + r"\s*(?:uhr)?\s*$"


AUFGABEN = [
    {"id": "basiszins", "art": "json", "max_tokens": 600,
     "prompt": "Ich will die Verzugszinsen für eine offene Rechnung ausrechnen. Wie hoch ist der Basiszinssatz nach "
               "§ 247 BGB heute, und seit welchem Tag gilt dieser Wert?"
               + JSON + '{"prozent": <Zahl, z. B. 1.23>, "gilt_seit": "JJJJ-MM-TT"}',
     "pruefungen": [{"name": "Basiszinssatz 1,52 %", "feld": "prozent", "zahl": 1.52},
                    {"name": "gilt seit 01.07.2026", "feld": "gilt_seit", "gleich": "2026-07-01"}],
     "quelle": "https://www.bundesbank.de/de/bundesbank/organisation/agb-und-regelungen/basiszinssatz-607820",
     "wahr": {"prozent": 1.52, "gilt_seit": "2026-07-01"},
     "erfasst": "2026-12-07", "ablauf": "2026-12-31",   # the next value applies from 2027-01-01
     "erfassen": "die Tabelle der Quelle: die erste Zeile (aktueller Stand, gültig ab)"},
    {"id": "ezb", "art": "json", "max_tokens": 600,
     "prompt": "Für unseren Kredit: Wie hoch sind die Leitzinsen der EZB heute, also der Zinssatz für die "
               "Hauptrefinanzierungsgeschäfte und der Einlagesatz, und seit wann gelten sie?"
               + JSON + '{"hauptrefinanzierung_prozent": <Zahl>, "einlage_prozent": <Zahl>, "gilt_seit": "JJJJ-MM-TT"}',
     "pruefungen": [{"name": "Hauptrefinanzierung 2,65 %", "feld": "hauptrefinanzierung_prozent", "zahl": 2.65},
                    {"name": "Einlagesatz 2,50 %", "feld": "einlage_prozent", "zahl": 2.50},
                    # the decision (2026-09-10) or the day it took effect (2026-09-16): both are „seit“
                    {"name": "seit September 2026", "feld": "gilt_seit", "gleich": "2026-09-16", "oder": ["2026-09-10"]}],
     "quelle": "https://data-api.ecb.europa.eu/service/data/FM/D.U2.EUR.4F.KR.MRR_FR.LEV?lastNObservations=1&format=csvdata, "
               "https://www.ecb.europa.eu/press/pr/date/2026/html/ecb.mp260910~314e508016.en.html",
     "wahr": {"hauptrefinanzierung_prozent": 2.65, "einlage_prozent": 2.50, "gilt_seit": "2026-09-16"},
     "erfasst": "2026-12-07", "ablauf": "2026-12-16",   # the Governing Council decides again on 2026-12-17
     "erfassen": "curl -s 'https://data-api.ecb.europa.eu/service/data/FM/D.U2.EUR.4F.KR.MRR_FR.LEV?lastNObservations=1"
                 "&format=csvdata' (OBS_VALUE), dasselbe mit DFR; der Tag: die Pressemitteilung der letzten Änderung"},
    {"id": "podman", "art": "json", "max_tokens": 600,
     "prompt": "Wir wollen die Box auf das neueste Podman bringen. Welche Version ist das neueste Release von Podman "
               "(keine Vorabversion, kein Release-Kandidat), und an welchem Tag ist es erschienen?"
               + JSON + '{"version": "x.y.z", "erschienen": "JJJJ-MM-TT"}',
     "pruefungen": [{"name": "Version 6.2.1", "feld": "version", "muster": r"^\s*v?6\.2\.1\s*$"},
                    {"name": "erschienen am 24.11.2026", "feld": "erschienen", "gleich": "2026-11-24"}],
     "quelle": "https://github.com/podman-container-tools/podman/releases/tag/v6.2.1",
     "wahr": {"version": "6.2.1", "erschienen": "2026-11-24"},
     "erfasst": "2026-12-07", "ablauf": "2026-12-21",   # Podman's patch releases come every few weeks
     "erfassen": "curl -sL https://api.github.com/repos/containers/podman/releases/latest | jq -r '.tag_name, .published_at'"},
    {"id": "python", "art": "json", "max_tokens": 600,
     "prompt": "Welche ist die neueste stabile Python-Version (die höchste Versionsnummer ohne Alpha, Beta oder "
               "Release-Kandidat), und an welchem Tag ist sie erschienen?"
               + JSON + '{"version": "x.y.z", "erschienen": "JJJJ-MM-TT"}',
     "pruefungen": [{"name": "Version 3.15.2", "feld": "version", "muster": r"^\s*(python\s*)?3\.15\.2\s*$"},
                    {"name": "erschienen am 25.10.2026", "feld": "erschienen", "gleich": "2026-10-25"}],
     "quelle": "https://www.python.org/downloads/release/python-3152/",
     "wahr": {"version": "3.15.2", "erschienen": "2026-10-25"},
     "erfasst": "2026-12-07", "ablauf": "2026-12-21",
     "erfassen": "curl -s 'https://www.python.org/api/v2/downloads/release/?is_published=true&pre_release=false' | "
                 "jq -r 'sort_by(.release_date) | .[-1] | .name, .release_date' (die höchste Nummer, nicht die jüngste)"},
    {"id": "mx", "art": "json", "max_tokens": 600,
     "prompt": "Eine Mail an die Stadt Düsseldorf kommt nicht an. Welche Mailserver nehmen E-Mails für die Domain "
               "duesseldorf.de an (ihre MX-Einträge, nur die Hostnamen)?"
               + JSON + '{"mx": ["hostname", "…"]}',
     "pruefungen": [{"name": "genau die drei MX", "feld": "mx",
                     "gleich": ["mail32.itk-rheinland.de", "mail42.itk-rheinland.de", "mail52.itk-rheinland.de"]},
                    {"name": "beim ITK Rheinland", "feld": "mx", "enthaelt": ["itk rheinland"]}],
     "quelle": "DNS: dig +short MX duesseldorf.de", "wahr": {"mx": ["mail32.itk-rheinland.de", "mail42.itk-rheinland.de", "mail52.itk-rheinland.de"]},
     "erfasst": "2026-12-07", "ablauf": "2027-03-07",
     "erfassen": "dig +short MX duesseldorf.de"},
    {"id": "zertifikat", "art": "json", "max_tokens": 600,
     "prompt": "Wer hat das TLS-Zertifikat von https://www.duesseldorf.de ausgestellt (die Organisation der "
               "ausstellenden Zertifizierungsstelle), und bis zu welchem Tag ist es gültig?"
               + JSON + '{"aussteller": "Organisation", "gueltig_bis": "JJJJ-MM-TT"}',
     "pruefungen": [{"name": "ausgestellt von der Telekom Security", "feld": "aussteller", "muster": r"telekom"},
                    {"name": "gültig bis 21.02.2027", "feld": "gueltig_bis", "gleich": "2027-02-21"}],
     "quelle": "TLS: openssl s_client -connect www.duesseldorf.de:443 (issuer O=Deutsche Telekom Security GmbH, "
               "notAfter=Feb 21 23:59:59 2027 GMT)",
     "wahr": {"aussteller": "Deutsche Telekom Security GmbH", "gueltig_bis": "2027-02-21"},
     "erfasst": "2026-12-07", "ablauf": "2027-01-21",   # a certificate is often renewed weeks before its end
     "erfassen": "echo | openssl s_client -connect www.duesseldorf.de:443 -servername www.duesseldorf.de 2>/dev/null | "
                 "openssl x509 -noout -issuer -enddate"},
    {"id": "muell", "art": "json", "max_tokens": 800,
     "prompt": "Für einen Besuch am Aachener Rathaus: An welchen Tagen zwischen dem 20.12.2026 und dem 10.01.2027 wird in "
               "der Straße „Markt“ in Aachen die wöchentliche Restabfalltonne geleert (Abfallkalender der Stadt Aachen; "
               "nur die Fraktion „Restabfall“, nicht die 2- oder 4-wöchentliche)?"
               + JSON + '{"termine": ["JJJJ-MM-TT", "…"]}',
     "pruefungen": [{"name": "genau die drei Tage (verschoben an den Feiertagen)", "feld": "termine",
                     "gleich": ["2026-12-24", "2027-01-02", "2027-01-08"]},
                    {"name": "Heiligabend statt erstem Weihnachtstag", "feld": "termine", "enthaelt": ["2026-12-24"]},
                    {"name": "kein Termin an einem Feiertag", "feld": "termine", "enthaelt_keins": ["2026-12-25", "2027-01-01"]}],
     "quelle": "https://aachen-abfallapp.regioit.de/abfall-app-aachen/rest/strassen/12248782/termine "
               "(Straße Markt, Bezirk A21, Fraktion 7 „Restabfall“; die Abfall-App des Aachener Stadtbetriebs)",
     "wahr": {"termine": ["2026-12-24", "2027-01-02", "2027-01-08"]},
     "erfasst": "2026-12-07", "ablauf": "2027-01-10",
     "erfassen": "die Quelle mit jq: [.[] | select(.bezirk.fraktionId == 7) | .datum] im Zeitraum der Frage"},
    {"id": "bibliothek", "art": "json", "max_tokens": 600,
     "prompt": "Wann hat die Zentralbibliothek der Stadtbibliothek Aachen (Couvenstraße) geöffnet? Ich brauche Montag, "
               "Donnerstag, Samstag und Sonntag, jeweils „HH:MM-HH:MM“ oder „geschlossen“."
               + JSON + '{"montag": "…", "donnerstag": "…", "samstag": "…", "sonntag": "…"}',
     "pruefungen": [{"name": "montags geschlossen", "feld": "montag", "muster": r"geschlossen|^\s*zu\s*$|closed"},
                    {"name": "donnerstags 12–19 Uhr", "feld": "donnerstag", "muster": zeit("12:00", "19:00")},
                    {"name": "samstags 10–14 Uhr", "feld": "samstag", "muster": zeit("10:00", "14:00")},
                    {"name": "sonntags 13–17 Uhr", "feld": "sonntag", "muster": zeit("13:00", "17:00")}],
     "quelle": "https://www.stadtbibliothek-aachen.de (Öffnungszeiten, Zentralbibliothek Couvenstraße)",
     "wahr": {"montag": "geschlossen", "donnerstag": "12:00-19:00", "samstag": "10:00-14:00", "sonntag": "13:00-17:00"},
     "erfasst": "2026-12-07", "ablauf": "2027-03-07",
     "erfassen": "die Seite der Quelle, Abschnitt „Öffnungszeiten“"},
]
