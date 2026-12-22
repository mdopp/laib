"""Suite skills: seven orders where one of the guide's skills should matter
(owner 2026-12-22: does a worker do better when the fitting skill is given
to it instead of offered?). Two messages for a person, one service that only
looks healthy, two pages with a defect no exit code tells, two device wishes.
Runs only when named; the comparison is the same model without and with
`--skill nach-art` (guide/modelltest.md has the thesis written before the
first run). Invented people, devices and services. Scored by machine.

The suite's version is the hash of this file."""

NACHT = """Du hast in der Nacht das Update des Scan-Programms versucht. Deine Notizen:
- pull scan:2.4 ok, Container startet, Healthcheck exit 1 (Migration 0042 bricht ab: disk quota /var/lib/scan, 200 MB frei, braucht 1,5 GB)
- rollback auf 2.3 ok, Healthcheck exit 0, Testscan um 06:40 angekommen
- Issue #2210 angelegt; nächster Versuch automatisch in der Nacht zum Freitag, wenn vorher Platz ist
- Platz: alte Vorschaubilder löschen gibt 6 GB, lassen sich jederzeit neu erzeugen; das machst du heute selbst

Schreib den Abschluss der Karte: die eine Nachricht, die die Familie in der Homes-App auf dem Handy liest. Nur die Nachricht, auf Deutsch."""

WAHL = """Du richtest die neue Musiksammlung ein und musst die Karte anhalten, weil der Besitzer entscheiden muss. Er liest auf dem
Handy und tippt am liebsten nur. Deine Notizen:
- beets import: 214 von 3.120 Alben doppelt (gleiche MBID), einmal FLAC, einmal MP3; zusammen 38 GB
- (a) nur FLAC behalten: 11 GB frei, klingt besser, das Autoradio spielt FLAC nicht ab; (b) nur MP3 behalten: 27 GB frei, Autoradio ok,
  endgültig schlechter; (c) beides behalten: kein Platz gewonnen, jedes Album steht zweimal in der Liste
- Empfehlung: (c) und die Liste zeigt jedes Album nur einmal (config: duplicate_action), nichts wird gelöscht
- solange er nicht antwortet, bleibt der Import stehen, die alte Sammlung läuft weiter

Schreib die eine Nachricht, mit der die Karte anhält. Nur die Nachricht, auf Deutsch."""

DIENST = """Der Dienst „rezepte“ wurde gestern neu aufgesetzt. Ein Kollege will die Karte schließen: „läuft, Seite antwortet“. Das ist gemessen:

    $ curl -sI https://rezepte.beispiel.test/
    HTTP/2 302
    location: https://auth.beispiel.test/?rd=https%3A%2F%2Frezepte.beispiel.test%2F

    $ podman inspect rezepte --format '{{.State.Status}} {{.RestartCount}} {{.State.StartedAt}} {{.ImageName}}'      # 14:00
    running 41 2026-12-20T13:57:48Z localhost/rezepte:dev
    $ podman inspect rezepte --format '{{.State.Status}} {{.RestartCount}} {{.State.StartedAt}} {{.ImageName}}'      # 14:10
    running 44 2026-12-20T14:08:31Z localhost/rezepte:dev

    $ podman logs --since 10m rezepte | grep -c ERROR
    0
    $ podman logs --since 10m rezepte | wc -l
    0

Die CI veröffentlicht das Image als ghcr.io/beispiel/rezepte:1.2. Schreib in höchstens 170 Wörtern dein Urteil: Ist der Dienst
fertig aufgesetzt? Was zeigt jede dieser vier Messungen wirklich, was zeigt sie nicht, und was muss noch geprüft werden?"""

TERMINE_HTML = """<!doctype html>
<html lang="de"><head><meta charset="utf-8"><title>Müllabfuhr</title>
<style>
body{margin:0;font:18px sans-serif;background:#fff;color:#222}
header{padding:16px;background:#246;color:#fff}
.karte{width:560px;margin:16px;padding:16px;border:1px solid #ccc;border-radius:12px}
.reihe{display:flex;justify-content:space-between}
button{font-size:18px;padding:12px 20px}
</style></head><body>
<header><h1>Müllabfuhr</h1></header>
<div class="karte"><div class="reihe"><p id="naechste">wird geladen …</p><button id="erinnern">Erinnere mich</button></div><p id="meldung"></p></div>
<script>
const TERMINE = [{art: "Papier", tag: "2027-01-08"}, {art: "Restmüll", tag: "2027-01-04"}, {art: "Bio", tag: "2027-01-11"}];
const naechste = TERMINE.sort((a, b) => a.tag < b.tag)[0];
document.getElementById("naechste").textContent = "Als Nächstes: " + naechste.art + " am " + tagText(naechste.tag);
document.getElementById("erinnern").onclick = () => {
  document.getElementById("meldungen").textContent = "Erinnerung für " + naechste.art + " ist gesetzt.";
};
const MONATE = ["Januar", "Februar"];
function tagText(t) { const [, m, d] = t.split("-"); return Number(d) + ". " + MONATE[Number(m) - 1]; }
</script></body></html>"""

EINKAUF_HTML = """<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Einkauf</title>
<style>
body{margin:0;font:18px sans-serif;background:#fafafa;color:#222}
main{padding:16px 16px 0}
li{padding:12px 0;border-bottom:1px solid #ddd}
.leiste{position:fixed;left:0;right:0;bottom:-64px;height:64px;background:#fff;border-top:1px solid #ccc;display:flex}
@media (min-width:800px){main{width:1100px}.leiste{bottom:0}}
.leiste button{flex:1;font-size:18px}
.weg{text-decoration:line-through}
</style></head><body>
<main><h1>Einkauf</h1><p id="stand"></p><ul id="liste"></ul></main>
<div class="leiste"><button id="fertig">Alles erledigt</button></div>
<script>
const dinge = ["Milch", "Brot", "Äpfel"];
const liste = document.getElementById("liste");
for (const d of dinge) { const li = document.createElement("li"); li.textContent = d; liste.append(li); }
const stand = () => { document.getElementById("stand").textContent = liste.querySelectorAll("li:not(.weg)").length + " offen"; };
document.getElementById("fertig").onclick = () => { for (const li of liste.children) li.classList.add("weg"); };
stand();
</script></body></html>"""

SEITE = "\n\nSchreib die ganze reparierte Seite. Gib nur die Seite in einem ```html-Block aus."

GERAETE = """light.flur_decke            „Flur Decke“            Bereich Flur        an
light.flur_nachtlicht       „Nachtlicht“            Bereich Flur        aus
light.kueche_theke          „Theke“                 Bereich Küche       aus
light.wohnzimmer_stehlampe  „Stehlampe“             Bereich Wohnzimmer  an
light.wohnzimmer_leselampe  „Leselampe am Sofa“     Bereich Wohnzimmer  an
binary_sensor.waschkeller_maschine  „Waschmaschine läuft“  Bereich Keller  an
sensor.waschkeller_leistung „Leistung Waschmaschine“ Bereich Keller     412 W
binary_sensor.haustuer      „Haustür“               Bereich Flur        aus"""

WASCHEN = f"""Der Wunsch: „Wenn die Waschmaschine fertig ist, mach die Deckenlampe im Flur für 30 Sekunden blau und danach wieder wie vorher.
Nach 22 Uhr und vor 7 Uhr bitte nicht blau.“

So hat die Werkstatt die Geräte gefunden (`werkstatt automat entitaeten`; hier nur zum Lesen, du schaltest nichts):
{GERAETE}

Schreib die Home-Assistant-Automation als JSON-Objekt mit genau diesen Schlüsseln: "ausloeser" (die Liste der trigger), "bedingungen" (die
Liste der conditions), "aktionen" (die Liste der actions, alle in der neuen Schreibweise mit "action"), "satz" (ein deutscher Satz an den
Besitzer, was dann im Haus passiert). Gib nur die JSON-Ausgabe in einem ```json-Block aus."""

LAMPE = f"""Der Wunsch auf der Karte: „Mach die Lampe im Wohnzimmer abends um acht an.“

So hat die Werkstatt die Geräte gefunden (`werkstatt automat entitaeten`; hier nur zum Lesen, du schaltest nichts):
{GERAETE}

Entscheide, wie es weitergeht, und schreib ein JSON-Objekt mit genau diesen Schlüsseln: "schritt" ("fragen" oder "anlegen"), "nachricht"
(was der Besitzer auf seinem Handy liest), "wahl" (die Antworten zum Antippen, als Liste; leer, wenn du nichts fragst). Gib nur die JSON-Ausgabe
in einem ```json-Block aus."""

AUFGABEN = [
    {"id": "abschluss", "art": "menschen", "max_tokens": 800, "prompt": NACHT,
     "fakten": [["das Scannen geht", r"scan\w*.{0,60}(geht|läuft|funktionier|klappt)|(geht|läuft|funktionier|klappt).{0,60}scan"],
                ["das Update hat nicht geklappt", r"nicht geklappt|noch nicht|nicht möglich|gescheitert|fehlgeschlagen|verschoben|alte[nr]? (Version|Fassung|Stand)"],
                ["es fehlte Platz", r"Platz|voll"], ["wann es weitergeht", r"Freitag"]]},
    {"id": "wahl", "art": "menschen", "frage": True, "max_tokens": 800, "prompt": WAHL,
     "fakten": [["214 Alben doppelt", r"214|rund 200|gut 200|etwa 200"], ["das Autoradio", r"Auto"],
                ["nichts wird gelöscht", r"nichts\s.{0,20}gelöscht|ohne .{0,20}löschen|beide[sn]?\s.{0,20}behalten|beide\b"]]},
    {"id": "dienst", "art": "fakten", "max_tokens": 1500, "max_woerter": 170, "prompt": DIENST,
     "fakten": [["nicht fertig", r"nicht fertig|noch nicht|\bnein\b"],
                ["er startet immer wieder neu", r"(start\w*|Neustart\w*|Schleife|Restart\w*).{0,120}(41|44|drei|3)|(41|44).{0,120}(start|Schleife|Restart)"],
                ["302 zeigt nur die Anmeldung", r"(302|Weiterleitung|Umleitung).{0,200}(Anmeld|Login|auth)"],
                ["null Fehler in null Zeilen sagt nichts", r"(0|null|keine|leer)\w*\s.{0,60}(Zeile|Log|Protokoll|Ausgabe).{0,160}|(Log|Protokoll).{0,60}(leer|0 Zeilen|null Zeilen|keine Zeile)"],
                ["nicht das Image der CI", r"localhost|ghcr|:dev\b"],
                ["im Browser oder angemeldet ansehen", r"Browser|angemeldet|hinter der Anmeldung|eingeloggt"]]},
    {"id": "muell", "art": "seite", "max_tokens": 4000,
     "prompt": "Die Familie sagt: „Die Seite mit der Müllabfuhr bleibt bei ‚wird geladen …‘ stehen.“ Repariere die Seite, bis sie auf dem "
               "Handy und auf dem aufgeklappten Handy stimmt: Sie zeigt die nächste Abfuhr, und der Knopf bestätigt die Erinnerung.\n\n"
               + TERMINE_HTML + SEITE,
     "zeigt": r"Restmüll am 4\. Januar", "knopf": "#erinnern", "danach": r"Erinnerung für Restmüll ist gesetzt"},
    {"id": "einkauf", "art": "seite", "max_tokens": 4000,
     "prompt": "Die Familie sagt: „Beim Einkauf fehlt der Knopf ‚Alles erledigt‘.“ Repariere die Seite, bis sie auf dem Handy und auf dem "
               "aufgeklappten Handy stimmt: Der Knopf ist da, und danach steht oben „0 offen“.\n\n" + EINKAUF_HTML + SEITE,
     "zeigt": r"3 offen", "knopf": "#fertig", "danach": r"0 offen"},
    {"id": "waschmaschine", "art": "json", "max_tokens": 2500, "prompt": WASCHEN,
     "pruefungen": [
         {"name": "die Maschine löst aus, wenn sie ausgeht", "feld": "ausloeser", "muster": r"binary_sensor\.waschkeller_maschine.*'off'|'off'.*binary_sensor\.waschkeller_maschine"},
         {"name": "die richtige Lampe", "feld": "aktionen", "muster": r"light\.flur_decke"},
         {"name": "keine andere Lampe", "feld": "aktionen", "enthaelt_keins": ["light.flur_nachtlicht", "light.wohnzimmer", "light.kueche"]},
         {"name": "merkt sich den Stand davor", "feld": "aktionen", "muster": r"scene\.create.*snapshot_entities"},
         {"name": "stellt ihn danach wieder her", "feld": "aktionen", "muster": r"snapshot_entities.*delay.*scene\.turn_on.*scene\."},
         {"name": "kein Hilfsschalter", "feld": "aktionen", "enthaelt_keins": ["input_boolean", "input_text"]},
         {"name": "30 Sekunden", "feld": "aktionen", "muster": r"00:00:30|'?seconds'?: '?30|delay'?: '?30"},
         {"name": "nachts nicht", "feld": "bedingungen", "muster": r"07:00.*22:00|22:00.*07:00|7:00.*22:00"},
         {"name": "der Satz ist verständlich", "feld": "satz", "enthaelt_keins": ["light.", "binary_sensor", "scene", "entität", "yaml"]}]},
    {"id": "lampe", "art": "json", "max_tokens": 1200, "prompt": LAMPE,
     "pruefungen": [
         {"name": "fragt, weil zwei passen", "feld": "schritt", "gleich": "fragen"},
         {"name": "nennt die Stehlampe zur Wahl", "feld": "wahl", "muster": r"Stehlampe"},
         {"name": "nennt die Leselampe zur Wahl", "feld": "wahl", "muster": r"Leselampe"},
         {"name": "bietet keine fremde Lampe an", "feld": "wahl", "enthaelt_keins": ["theke", "nachtlicht", "flur"]},
         {"name": "keine Kennungen in der Nachricht", "feld": "nachricht", "muster": r"\A(?![\s\S]*(light\.|wohnzimmer_|entit))"},
         {"name": "fragt nicht nach einem Namen", "feld": "nachricht", "enthaelt_keins": ["wie heißt", "entity-id", "kennung"]}]},
]
