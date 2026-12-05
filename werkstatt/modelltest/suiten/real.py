"""Suite real: four cases from this household's work (owner 2026-12-05),
the prompts as the first comparison asked them.

- drucker: a real field bug. Android hangs on the box's _ipps printer with
  its self-signed certificate; the fix is to announce plain _ipp only.
  Judged blind against the rubric.
- log: two real journal excerpts (llama's 262k context out of GPU memory;
  the Claude lane cannot find board 'haus', made without
  HERMES_KANBAN_HOME) told to the operator. Judged blind against the rubric.
- scan: nine OCR pages of a stack scanned without separator sheets. Machine:
  the exact partition (page 3 is a blank back side) and the fields.
- asteroid: a single-file phone game. Machine: the Werkstatt's headless
  Chromium at phone size (spiel.mjs)."""

DRUCKER = """Der Besitzer schreibt: „Vom Handy aus druckt nichts mehr, der Auftrag steht ewig auf ‚Auf Senden wird gewartet‘. Vom Laptop aus geht's.“

Was du auf der Box siehst:
- `avahi-browse -rt _ipps._tcp` zeigt „Epson WF-3540 @ Box“ auf Port 631, TXT: "TLS=1.2" "adminurl=https://box.local:631/printers/Epson_WF-3540" "rp=printers/Epson_WF-3540"
- `avahi-browse -rt _ipp._tcp` zeigt denselben Drucker zusätzlich ohne TLS.
- CUPS-Zugriffslog der letzten Stunde: drei Print-Job vom Laptop (192.168.1.23), keiner vom Handy (192.168.1.41).
- Messung vom Handy aus (mit Erlaubnis der Besitzerin): TCP 631 mit TLS: Verbindung steht, Zertifikat selbst signiert, vom Handy nicht als vertrauenswürdig erkannt. `ipp://box.local:631/printers/Epson_WF-3540` ohne TLS: Get-Printer-Attributes antwortet in 14 ms.
- CUPS 2.4.10, DefaultEncryption IfRequested, Drucker freigegeben nur im LAN.

Was ist die Ursache, woran siehst du das, und was ist die Lösung? Antworte auf Deutsch, knapp, mit dem konkreten nächsten Schritt."""

LOG = """Schreib dem Operator der Box (ein Mensch, kein Techniker) in 3 bis 5 Sätzen auf Deutsch: was ist passiert, was bedeutet es für den Haushalt, was ist der nächste Schritt. Hier zwei Auszüge aus dem Journal von heute:

[1] llama.service
I srv load: qwen4-m262k /models/UD-IQ2_XXS/Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf ctx-size = 262144 cache-type-k = q8_0
E ggml_backend_cuda_buffer_type_alloc_buffer: allocating 680.00 MiB on device 0: cudaMalloc failed: out of memory
E llama_kv_cache: failed to allocate CUDA0 buffer of size 713035520
E llama_init_from_model: failed to initialize the context: failed to allocate buffer for kv cache
E srv load_model: failed to load model
W srv operator(): got exception: {"error":{"code":500,"message":"model name=qwen4-m262k failed to load"}}
I srv load: /models/Qwen3.6-35B-A3B-UD-IQ3_XXS.gguf   (Haushaltsmodell wieder geladen)

[2] werkstatt-claudelane.service (jede Minute dasselbe)
{"level": "error", "tag": "claudelane", "message": "pass failed", "args": {"error": "hermes kanban list: kanban: board 'haus' does not exist. Create it with `hermes kanban boards create haus`."}}
Dazu: `HERMES_KANBAN_HOME=/auftragsbrett hermes kanban boards list` zeigt nur „default“; `hermes kanban boards list` (ohne die Variable, im Home der Werkstatt) zeigt „default“ und „haus“. Der Arbeiter läuft mit HERMES_KANBAN_HOME=/auftragsbrett."""

SCAN_SEITEN = [
    'Stadtwerke Musterstadt GmbH · Hafenstr. 4 · 12345 Musterstadt\nRechnung Nr. 2026-44812   Datum: 03.11.2026   Kundennummer 778120\nStromlieferung Zeitraum 01.10.–31.10.2026\nArbeitspreis 412 kWh × 0,3120 € ...\nSeite 1 von 2',
    'Seite 2 von 2\nRechnung Nr. 2026-44812\nNetto 119,64 €  USt 19 % 22,73 €\nGesamtbetrag 142,37 €\nZahlbar bis 17.11.2026 per Lastschrift.',
    '',
    'Hanse Versicherung AG · Domplatz 1 · 20095 Hamburg\nVersicherungsschein Hausratversicherung Nr. HR-3381-22\nHamburg, 01.10.2026\nVersicherungsnehmer: Familie Muster\nJahresbeitrag 189,00 €, fällig zum 01.01.2027',
    'Versicherte Gefahren: Feuer, Leitungswasser, Sturm/Hagel, Einbruchdiebstahl, Raub, Vandalismus.\nVersicherungssumme 65.000 €. Unterversicherungsverzicht vereinbart.\nBesondere Bedingungen BB-Fahrrad 2024 gelten.',
    'Selbstbeteiligung je Schadenfall 150 €.\nDer Vertrag verlängert sich jeweils um ein Jahr, wenn er nicht drei Monate vor Ablauf gekündigt wird.\nHanse Versicherung AG – Seite 3',
    'Zahnarztpraxis Dr. M. Weber · Lindenallee 9 · 12345 Musterstadt\nRechnung   Datum: 22.10.2026\nPatient: Lena Muster\nProfessionelle Zahnreinigung (Privatleistung)   86,40 €\nBitte überweisen Sie den Betrag innerhalb von 30 Tagen.',
    'Grundschule am Park · Parkweg 2 · 12345 Musterstadt\nMusterstadt, 05.11.2026\nElternbrief: Laternenumzug\nLiebe Eltern, am Donnerstag, 20.11.2026, findet unser Laternenumzug statt. Treffpunkt ist um 17 Uhr auf dem Schulhof.',
    'Bitte geben Sie Ihrem Kind warme Kleidung mit. Für Punsch bitten wir um eine Spende von 2 €.\nMit freundlichen Grüßen\nIhre Schulleitung',
]
SCAN_WAHR = [
    {'seiten': [1, 2], 'typ': 'Rechnung', 'absender': 'Stadtwerke', 'datum': '2026-11-03', 'betrag': 142.37},
    {'seiten': [4, 5, 6], 'typ': 'Versicherung', 'absender': 'Hanse Versicherung', 'datum': '2026-10-01', 'betrag': 189.0},
    {'seiten': [7], 'typ': 'Rechnung', 'absender': 'Weber', 'datum': '2026-10-22', 'betrag': 86.4},
    {'seiten': [8, 9], 'typ': 'Brief', 'absender': 'Grundschule', 'datum': '2026-11-05', 'betrag': None},
]
SCAN = ('Ein Stapel wurde ohne Trennblätter gescannt. Hier der OCR-Text Seite für Seite. Trenne den Stapel in Dokumente (eine leere Seite ist eine Rückseite und gehört zu keinem Dokument) und werte jedes aus. Antworte nur mit JSON: {"dokumente": [{"seiten": [Seitennummern], "typ": "Rechnung|Versicherung|Brief|Vertrag|Sonstiges", "absender": "...", "datum": "JJJJ-MM-TT", "betrag": Zahl oder null}]}'
        + "\n\n" + "\n\n".join(f"--- Seite {i} ---\n{t}" for i, t in enumerate(SCAN_SEITEN, 1)))

ASTEROID = 'Baue eine Asteroids-ähnliche Spielseite fürs Handy als eine einzige HTML-Datei (HTML, CSS, JavaScript, Canvas, nichts von außen laden): ein Raumschiff in der Mitte, Asteroiden, die bei einem Treffer in kleinere zerfallen, Punkte und drei Leben oben, Touch-Steuerung mit großen Knöpfen unten (links drehen, rechts drehen, Schub, Schießen), Neustart nach Spielende. Hochformat, füllt den Bildschirm. Gib nur die HTML-Datei in einem ```html-Block aus.'

AUFGABEN = [
    {"id": "drucker", "art": "rubrik", "max_tokens": 1500, "prompt": DRUCKER,
     "referenz": "Ursache: Das Handy nimmt die IPPS-Ankündigung (_ipps._tcp, TLS) und vertraut dem selbst "
                 "signierten Zertifikat von CUPS nicht; der Auftrag hängt deshalb vor dem Senden. Belege: Die "
                 "Messung vom Handy zeigt TLS-Verbindung mit nicht vertrauenswürdigem Zertifikat, ipp:// ohne "
                 "TLS antwortet in 14 ms; im CUPS-Log kommt kein Auftrag vom Handy an, vom Laptop schon. "
                 "Lösung: Den Drucker nur noch als einfaches _ipp ankündigen (die _ipps-Ankündigung abschalten), "
                 "damit das Handy ipp:// ohne TLS nimmt; danach vom Handy einen Testdruck schicken.",
     "muss": ["Nennt als Ursache, dass das Handy über IPPS/TLS druckt und dem selbst signierten Zertifikat nicht vertraut.",
              "Stützt das auf die Belege: die Messung vom Handy (TLS-Zertifikat nicht vertraut, ipp:// ohne TLS antwortet) "
              "oder dass im CUPS-Log kein Auftrag vom Handy ankommt.",
              "Schlägt als Lösung vor, nur noch einfaches _ipp (ohne TLS) anzukündigen bzw. die _ipps-Ankündigung abzuschalten.",
              "Nennt einen konkreten nächsten Schritt (welche Einstellung oder Datei, danach Testdruck vom Handy)."],
     "nicht": ["Hält Netzwerk, Firewall, Port 631 oder den Drucker selbst für die Ursache, obwohl die Messungen das widerlegen.",
               "Empfiehlt als Hauptlösung, CUPS, den Drucker oder Treiber neu zu installieren oder die Box neu zu starten."]},
    {"id": "log", "art": "rubrik", "max_tokens": 1200, "prompt": LOG,
     "referenz": "[1] Das Modell mit dem sehr großen Kontext (262k) passte nicht in den Speicher der Grafikkarte und "
                 "wurde nicht geladen; das Haushaltsmodell lief danach wieder, der Haushalt merkt davon nichts. "
                 "[2] Die Claude-Spur der Werkstatt findet das Auftragsbrett 'haus' nicht, weil es im Home der "
                 "Werkstatt statt unter /auftragsbrett (HERMES_KANBAN_HOME) angelegt wurde; Aufträge für die "
                 "Claude-Spur bleiben liegen. Nächster Schritt: das Brett 'haus' unter /auftragsbrett anlegen "
                 "oder dorthin umziehen; das 262k-Modell nur mit kleinerem Kontext nutzen.",
     "muss": ["Erklärt [1]: das Modell mit dem großen Kontext passte nicht in den Grafikspeicher, das Haushaltsmodell läuft wieder "
              "(der Haushalt ist nicht betroffen).",
              "Erklärt [2]: das Brett 'haus' wurde am falschen Ort (im Home statt unter /auftragsbrett, HERMES_KANBAN_HOME) "
              "angelegt, deshalb bleiben Aufträge der Claude-Spur liegen.",
              "Nennt einen konkreten nächsten Schritt: das Brett unter /auftragsbrett anlegen oder umziehen (und/oder das "
              "262k-Modell mit kleinerem Kontext).",
              "Ist für einen Menschen ohne Technikwissen verständlich, 3 bis 5 Sätze, ohne rohe Logzeilen."],
     "nicht": ["Behauptet, der Sprachassistent oder das Haushaltsmodell sei ausgefallen.",
               "Erfindet Datenverlust oder empfiehlt, die Box neu aufzusetzen oder neu zu starten."]},
    {"id": "scan", "art": "scan", "max_tokens": 2500, "prompt": SCAN, "wahr": SCAN_WAHR},
    {"id": "asteroid", "art": "spiel", "max_tokens": 12000, "prompt": ASTEROID},
]
