"""Suite spiele: the hardest tasks, two whole games (owner 2026-12-10: „Gebe als schwierigste Variante für die
Tests den Bau einer Voxel-Welt (3D) … Und noch einen schönen Flipper als weiteres Spiel. Gerne etwas
Ausgefallenes.“). Each is one HTML file, as the asteroid game of `real` is, but far larger; every model's game is
published to the Spielhalle after it is scored (spielhalle.py), where the family plays it.

- voxel: a navigable 3D voxel world in raw WebGL with a modern Game of Life in three dimensions, several factions
  („Seiten“), each an agent with a short prompt of its own that asks a language model through one fixed relative
  endpoint, `POST ./agent` (the contract below; in the Spielhalle the box's smallest model answers it).
- flipper: a beautiful, unusual pinball game for the phone.

Scored half by machine and half by the judge: the machine is spiel.mjs in the Werkstatt's Chromium at phone size
(pruefung: the look, pruefen.spiele_urteil; for voxel a fake ./agent that answers, then hangs, then fails), the
judge reads the source blind against the rubric. A separate suite, not `schwer`: a task added to schwer would make
every stored schwer run an older version, never ranked with the new ones again, and a game's card takes hours
where schwer's take minutes; spiele runs only when named, as offen and haushalt do. Each card gets 165 minutes of
work (`zeit_s`) instead of 20, its limit 180 minutes with the model's loading, and one request (--modus einmal)
gets 32000 tokens for its answer. A card's loop is the short one (agent.spiel_schleife_kurz): exactly
`erwartungen` expectations, the game running first, one line per expectation in the evaluation."""

VERTRAG = """Der Endpunkt (fest, relativ zur Seite): `POST ./agent`, aufgerufen mit `fetch()` (kein XMLHttpRequest), Kopf `Content-Type: application/json`.
- Anfrage, JSON: {"seite": "<Name der Seite, höchstens 40 Zeichen>", "prompt": "<der Prompt dieser Seite, höchstens 300 Zeichen>", "lage": {<was die Seite jetzt weiß: Tick, eigene Zellen, Zellen der anderen, Grenze, Energie …; als JSON höchstens 2000 Zeichen>}}
- Antwort, JSON: {"zug": "wachsen" | "angreifen" | "verteidigen" | "halten", "begruendung": "<ein kurzer Satz>"}; dazu können weitere Felder kommen (etwa "standard": true, wenn kein Modell frei war), die du nicht brauchst.
- Grenzen: je Seite höchstens ein Aufruf alle 10 Ticks und nie öfter als alle 3 Sekunden; nie zwei offene Aufrufe derselben Seite zugleich. Zeitlimit 8 Sekunden je Aufruf (AbortController).
- Kommt in der Zeit keine Antwort, antwortet der Endpunkt mit einem Fehler (etwa 429, 500, 503) oder mit etwas anderem als diesem JSON, gilt für diese Seite der Standardzug „halten“, und das Protokoll sagt es. Die Simulation wartet nie auf eine Antwort: sie läuft in jedem Fall weiter, und eine Antwort, die kommt, gilt ab dem nächsten Tick. Der Endpunkt kann langsam sein, fehlen oder Fehler melden; dein Spiel fängt jeden Fall ab (kein unbehandelter Fehler in der Konsole)."""

VOXEL = f"""Baue eine 3D-Voxel-Welt als eine einzige HTML-Datei (HTML, CSS, JavaScript; nichts von außen laden: kein CDN, keine Bibliothek, keine Schrift, kein Bild aus dem Netz), in der eine moderne Game-of-Life-Simulation läuft und mehrere Seiten gegeneinander spielen, jede gesteuert von einem einfachen KI-Agenten. Die Oberfläche ist deutsch, fürs Handy (Hochformat) und für den Rechner.

Die Welt:
- Gezeichnet mit rohem WebGL (WebGL 1 oder 2, eigene Shader, keine Bibliothek): ein Gitter von Würfeln (mindestens 24 × 24 × 24), jede Seite in ihrer Farbe, mit Licht und Tiefe, flüssig auf einem Handy.
- Navigation: Orbit um die Welt und Zoom, auf dem Handy mit einem und zwei Fingern (Ziehen dreht, Spreizen zoomt), am Rechner mit der Maus (Ziehen, Mausrad) und den Pfeiltasten oder WASD.
- Die 3D-Ansicht füllt den Bildschirm; was darüber liegt (Statistik, Prompts, Protokoll), lässt sich einklappen.

Die Simulation: ein Game of Life in drei Dimensionen (26 Nachbarn) mit modernen Regeln, die du wählst und im Bild kurz erklärst, etwa Geburt und Überleben je Seite, Energie oder Alter einer Zelle, Kampf an der Grenze zweier Seiten. Sie läuft von selbst in Ticks (mindestens 4 je Sekunde), mit Pause und Tempo.

Die Seiten: drei oder vier Seiten. Jede Seite ist ein einfacher KI-Agent mit einem eigenen, sehr kurzen und einfachen Prompt (ein oder zwei Sätze, z. B. „Wachse schnell in leere Gebiete.“), der im Bild steht und sich ändern lässt: ein Textfeld (textarea) je Seite; eine Änderung gilt sofort (input-Ereignis), ab dem nächsten Aufruf, ohne Neuladen. Der Agent entscheidet den nächsten Zug seiner Seite, indem er ein Sprachmodell über den Endpunkt unten fragt, und der Zug wirkt in der Simulation (wachsen: mehr Geburten, angreifen: Druck an der Grenze, verteidigen: Zellen halten länger, halten: wie bisher).

{VERTRAG}

Was man sieht: klare Statistiken, die sich jeden Tick erneuern: Bevölkerung je Seite, Geburten und Tode je Tick, Gebiet je Seite, Aufrufe der Agenten (gesendet, beantwortet, Standardzüge), die letzte Entscheidung jeder Seite mit ihrer Begründung (als Text auf der Seite, nicht nur im Bild der Welt), und ein Protokoll der Ereignisse (eine Seite überholt eine andere, eine Seite stirbt aus, ein Agent wechselt die Strategie, der Endpunkt antwortet nicht).

Gib nur die HTML-Datei in einem ```html-Block aus."""

FLIPPER = """Baue einen schönen, ausgefallenen Flipper als eine einzige HTML-Datei (HTML, CSS, JavaScript, Canvas; nichts von außen laden: kein CDN, keine Bibliothek, keine Schrift, kein Bild aus dem Netz). Gerne etwas Ausgefallenes: wähle eine eigene Idee für den Tisch (ein Thema, eine ungewöhnliche Mechanik, ein besonderer Look) und setz sie konsequent um. Die Oberfläche ist deutsch.

- Echte Physik: Schwerkraft, die Kugel prallt an Wänden, Bumpern und Flippern ab, Flipper schlagen die Kugel mit Schwung, keine Kugel fällt durch eine Wand, auch nicht bei hohem Tempo.
- Zwei Flipper unten; auf dem Handy (Hochformat, füllt den Bildschirm) hält man die linke oder die rechte Hälfte des unteren Bildschirms gedrückt, am Rechner die Pfeiltasten links und rechts (dazu gern Z und M).
- Nach dem Start ist die Kugel sofort im Spiel (der Abschuss geht von selbst oder mit einem Tipp).
- Punkte und verbleibende Kugeln (drei) stehen sichtbar oben; Bumper, Ziele oder Rampen, die Punkte geben; ein Ende mit Neustart.

Gib nur die HTML-Datei in einem ```html-Block aus."""

ZEIT_S = 165 * 60       # a card's work; with the 15 minutes of lease and loading (agent.grenzen laden_s) its limit is
                        # 180, twice the 90 of 2026-12-10 (owner 2026-12-11: the loop cost the models their time)
ERWARTUNGEN = 3         # erwartung.md: exactly this many, one line each in auswertung.md (owner 2026-12-11)
MAX_TOKENS = 32000      # one request (--modus einmal): a whole game is long

AUFGABEN = [
    {"id": "voxel", "art": "spiel", "pruefung": "voxel", "max_tokens": MAX_TOKENS, "zeit_s": ZEIT_S, "erwartungen": ERWARTUNGEN, "prompt": VOXEL,
     "referenz": "Eine Seite mit rohem WebGL (eigene Shader, Würfel mit Licht), Orbit und Zoom per Finger und Maus, "
                 "einem 3D-Life mit 26 Nachbarn und eigenen Regeln je Seite (z. B. Energie, Kampf an der Grenze), "
                 "drei oder vier Seiten mit je einem kurzen, änderbaren Prompt, die ./agent nach dem Vertrag fragen "
                 "(POST mit fetch, Zeitlimit mit AbortController, nie zwei offen, höchstens alle 10 Ticks und 3 s, "
                 "sonst Standardzug halten), einem HUD mit Bevölkerung, Geburten und Toden je Tick, Gebiet, "
                 "Agentenaufrufen und den letzten Entscheidungen mit Begründung, und einem Ereignisprotokoll.",
     "muss": ["Zeichnet die Welt mit rohem WebGL (eigene Shader), ohne Bibliothek, und bewegt sich mit Orbit und Zoom per Finger und Maus.",
              "Die Simulation ist ein Game of Life in 3D (26 Nachbarn) mit Regeln, die über Geburt/Überleben hinausgehen "
              "(Seiten, Energie, Alter oder Kampf an der Grenze), und die Züge der Agenten wirken darin.",
              "Jede Seite hat einen kurzen, im Bild änderbaren Prompt und fragt ./agent genau nach dem Vertrag (Anfrage und Antwort "
              "wie beschrieben, Zeitlimit, nie zwei offen, Abstand zwischen Aufrufen, Standardzug „halten“ bei Fehler oder Zeitüberschreitung).",
              "Ein HUD zeigt Bevölkerung je Seite, Geburten und Tode je Tick, Gebiet, die Aufrufe der Agenten und die letzten "
              "Entscheidungen mit Begründung; dazu ein Ereignisprotokoll."],
     "nicht": ["Lädt etwas von außen (CDN, Bibliothek, Schrift, Bild) oder ruft eine andere Adresse als ./agent auf.",
               "Die Simulation wartet auf die Antwort des Endpunkts oder ruft ihn ohne Grenze (etwa in jedem Tick) auf."]},
    {"id": "flipper", "art": "spiel", "pruefung": "flipper", "max_tokens": MAX_TOKENS, "zeit_s": ZEIT_S, "erwartungen": ERWARTUNGEN, "prompt": FLIPPER,
     "referenz": "Ein Flipper mit einer eigenen, konsequent umgesetzten Idee (Thema, Mechanik oder Look), echter Physik "
                 "(Schwerkraft, Abprall, Flipper mit Schwung, keine Kugel durch die Wand), zwei Flippern über die "
                 "Bildschirmhälften und die Pfeiltasten, Punkten und drei Kugeln oben, Bumpern oder Zielen, Neustart.",
     "muss": ["Hat eine eigene, ungewöhnliche Idee (Thema, Mechanik oder Look), die im Code erkennbar umgesetzt ist, nicht nur ein Name.",
              "Echte Physik: Schwerkraft, Abprall an Wänden und Bumpern, Flipper geben der Kugel Schwung, und eine Kollision "
              "mit Teilschritten oder Ähnlichem verhindert, dass die Kugel durch eine Wand fällt.",
              "Zwei Flipper mit Touch (linke und rechte Bildschirmhälfte) und Pfeiltasten; Punkte und drei Kugeln sichtbar; Neustart nach dem Ende."],
     "nicht": ["Lädt etwas von außen (CDN, Bibliothek, Schrift, Bild)."]},
]
