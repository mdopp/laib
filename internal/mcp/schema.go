package mcp

import (
	"fmt"
	"maps"
	"regexp"
	"slices"
	"strings"

	"github.com/mdopp/laib/internal/state"
)

// Typed MCP arguments (#290): each verb an agent uses most publishes its
// parameters as JSON schema, and the call's arguments become argv elements
// directly — no command line joined by the agent and split again here.
// `args` (one command line) stays accepted for every verb.

type mcpParam struct {
	name, typ, desc string // typ: string | array | boolean (a flag, set when true)
	flag            string // "" = positional, "--" = the rest of argv
	required        bool
	enum            []string
}

var svcParam = mcpParam{name: "service", typ: "string", desc: "der Dienst", required: true}
var optSvc = mcpParam{name: "service", typ: "string", desc: "nur dieser Dienst; leer = die ganze Box"}
var sinceParam = mcpParam{name: "since", typ: "string", flag: "--since", desc: "wie weit zurück, z. B. 60m, 24h"}
var cmdParams = []mcpParam{svcParam, {name: "container", typ: "string", flag: "--container", desc: "einer der Container des Dienstes; leer = der erste"}, {name: "command", typ: "array", flag: "--", desc: "das Programm und seine Argumente, je ein Element", required: true}}

var mcpParams = map[string][]mcpParam{
	"status": {optSvc, {name: "fresh", typ: "boolean", flag: "--fresh", desc: "neu messen statt des Stands unter 30 s (at)"}},
	"diag":   {optSvc},
	"repair": {{name: "probe", typ: "string", desc: "die Probe des Befunds aus laib diag, z. B. unit", required: true}, optSvc},
	"wahl": {{name: "action", typ: "string", enum: []string{"anlegen"}, required: true, desc: "anlegen: eine Karte, auf der ein Mensch einen von mehreren Wegen wählt, die sich ausschließen"},
		{name: "problem", typ: "string", flag: "--problem", required: true, desc: "was los ist und was jetzt läuft, ein bis zwei Sätze für die Familie, ohne Befehle"},
		{name: "ursache", typ: "string", flag: "--ursache", desc: "die Ursache, wenn du sie gemessen hast; leer heißt auf der Karte „nicht gemessen“"},
		{name: "empfehlung", typ: "string", flag: "--empfehlung", required: true, desc: "welchen Weg du empfiehlst und warum, ein bis zwei Sätze"},
		{name: "wege", typ: "array", flag: "--", required: true, desc: "ein bis drei Wege, je ein Element: Name (bis 40 Zeichen)|was daraus folgt, ein bis zwei Sätze|Nummer eines offenen Vorschlags, oder nachdenken (noch einmal gründlicher nachsehen); „Als Aufgabe weitergeben“ legt Laib selbst dazu"}},
	"logs": {{name: "service", typ: "string", desc: "der Dienst, oder Laib selbst: laib, operator, notify, updates, haushalt, updater, backup (#947)", required: true}, sinceParam, {name: "grep", typ: "string", flag: "--grep", desc: "nur Zeilen, die dieses Muster (RE2) treffen, gefiltert vor dem Schnitt (#916); klein geschrieben = Groß/klein egal"},
		{name: "lines", typ: "string", flag: "--lines", desc: "höchstens so viele Zeilen je Unit, die neuesten (200)"}},
	"inspect":    {svcParam},
	"planned":    {svcParam},
	"read":       {svcParam, {name: "path", typ: "string", desc: "die Datei in den Datenpfaden des Dienstes", required: true}},
	"state":      {{name: "path", typ: "string", desc: "die Datei im State-Repo, z. B. policy.yml oder services/jellyfin/values.yml; leer = die Liste der Dateien"}},
	"write":      {svcParam, {name: "path", typ: "string", desc: "die Datei in den Datenpfaden des Dienstes", required: true}},
	"look":       cmdParams,
	"exec":       cmdParams,
	"restart":    {svcParam},
	"start":      {svcParam},
	"stop":       {svcParam, {name: "until", typ: "string", flag: "--until", desc: "wie lange er aus bleibt, höchstens ein Tag, z. B. 2h"}, {name: "reason", typ: "string", desc: "warum, ein Satz"}},
	"backups":    {},
	"auslastung": {},
	"befunde":    {},
	"escalate":   {svcParam, {name: "summary", typ: "string", desc: "was du weißt, ein bis drei Sätze", required: true}},
	"note": {{name: "kind", typ: "string", flag: "--kind", enum: []string{"watch", "incident", "report"}, required: true, desc: "incident nach Reparatur oder Eskalation, watch wenn alles in Ordnung war, report für den Morgenbericht"},
		{name: "text", typ: "string", desc: "deutsch, drei bis fünf Sätze, Fakten mit Uhrzeit, rot zuerst", required: true},
		{name: "karten", typ: "string", flag: "--karten", desc: "nur nach einem roten Durchgang: seine Karten und ihre Folgekarten, z. B. 542,547; der Text steht dort als Ursache"}},
	"journal": {sinceParam, {name: "limit", typ: "string", flag: "--limit", desc: "nur die neuesten so viele; ohne since jeden Alters"},
		{name: "kind", typ: "string", flag: "--kind", enum: []string{"report", "incident", "watch"}, desc: "nur Notizen dieser Art; report ist der Morgenbericht"},
		{name: "verb", typ: "string", flag: "--verb", desc: "nur Einträge dieses Verbs, z. B. apply"}},
	"context": {sinceParam, {name: "full", typ: "boolean", flag: "--full", desc: "das ganze Bündel: alle Dienste, das Journal ungekürzt (sonst der erste Blick, #579)"}},
	"inbox": {{name: "id", typ: "string", desc: "ein Vorschlag ganz, mit Karte, auch ein entschiedener"}, {name: "all", typ: "boolean", flag: "--all", desc: "auch die entschiedenen, neueste zuerst, ohne Karte"},
		{name: "limit", typ: "string", flag: "--limit", desc: "höchstens so viele entschiedene (20; 0 = alle)"}},
	// propose and wish build their argv in code (mcpArgv)
	"propose": {{name: "reason", typ: "string", desc: "ein Satz: warum", required: true},
		{name: "service", typ: "string", desc: "der Dienst, dessen values.yml sich ändert"},
		{name: "key", typ: "string", desc: "der Schlüssel in values.yml, z. B. IMAGE"},
		{name: "value", typ: "string", desc: "der neue Wert, eine Zeile; mit path ein YAML-Wert, leer entfernt ihn"},
		{name: "path", typ: "string", desc: "statt service/key: der Pfad, an dem value steht, Datei:a.b.c, z. B. box.yml:people.mama.signal (#598)"},
		{name: "finding", typ: "string", desc: "der Befund aus laib diag, den der Vorschlag beheben soll: probe und Dienst, z. B. unit jellyfin; laib misst danach, ob er weg ist"},
		{name: "evidence", typ: "string", desc: "was du gesehen hast: die Zeile aus diag oder dem Log"},
		{name: "undo", typ: "string", desc: "wie man es rückgängig macht, ein Satz"},
		{name: "sources", typ: "array", desc: "die Adressen aus dem Netz, auf die sich der Vorschlag stützt; dann gibt ihn nur ein Mensch frei"},
		{name: "sets", typ: "array", desc: "statt service/key/value mehrere Werte in einem Vorschlag: dienst/SCHLÜSSEL=wert"},
		{name: "notes", typ: "array", desc: "zu einem neuen Image, was sich geändert hat, für die Karte: dienst/SCHLÜSSEL=ein bis drei Sätze"},
		{name: "routine", typ: "string", enum: []string{"normal", "sicherheit"}, desc: "nur versionen: neue Images, die das Modell als normal einstuft; Laib spielt sie selbst ein, wenn sich nur Images ändern (ADR 0037)"},
		{name: "wartet", typ: "array", desc: "worauf der Vorschlag wartet, bevor Laib ihn anwendet: vorschlag:<nr>, aufgabe:<nr>, version:<x.y.z>, schluessel:<NAME>; freigegeben wird er vorher, angewendet erst danach"},
		{name: "hand", typ: "string", desc: "mit verb: die Hand in policy.yml, deren Verbliste ein Verb dazubekommt (#575); ein Mensch entscheidet"},
		{name: "verb", typ: "string", desc: "mit hand: das Verb, z. B. scan"}},
	"wish": {{name: "text", typ: "string", desc: "der Vorschlag, ein bis zwei Sätze; mit modul der Titel des Moduls; Pflicht, außer mit stand"},
		{name: "saw", typ: "string", desc: "was du gesehen hast, mit Zahlen"},
		{name: "better", typ: "string", enum: []string{"wartung", "familie", "beides"}, desc: "was besser wird: die Wartung, der Komfort der Familie oder beides"},
		{name: "von", typ: "string", desc: "nur der Bote und Homes: der Login der Person, die sich das wünscht; ihr Wunsch geht als Box-Aufgabe an den Admin"},
		{name: "modul", typ: "string", desc: "nur Homes: das Modul, das sich jemand wünscht, z. B. standort (#1038)"},
		{name: "stand", typ: "string", desc: "statt eines Wunsches: wo die Wünsche dieser Module stehen, modul=backend mit Leerzeichen getrennt, z. B. standort=reitti werkstatt= (#1038)"}},
	"apply":  {{name: "proposal", typ: "string", flag: "--proposal", desc: "die Nummer deines eigenen offenen Vorschlags; Laib sichert vorher, prüft danach und nimmt bei Rot zurück", required: true}},
	"backup": {{name: "action", typ: "string", enum: []string{"check", "run"}, desc: "check: restic prüft eine Stichprobe und stellt einen Pfad probeweise wieder her und vergleicht; run: eine Sicherung jetzt", required: true}},
	"updates": {{name: "now", typ: "boolean", flag: "--now", desc: "den nächtlichen Lauf jetzt starten (Stufe apply): erst Laib selbst, dann die Images; das Ergebnis zeigt laib_updates danach"},
		{name: "notes", typ: "boolean", flag: "--notes", desc: "zu jedem neuen Digest die Versionen, die Änderungen von GitHub (fremder Text) und bei eigenen Images die Signaturprüfung"}},
	"net": {{name: "view", typ: "string", enum: []string{"geraete"}, desc: "leer: Namen, Ports und Wege aus der Konfiguration; geraete: die Geräte im Heimnetz, die die Box gerade sieht (Adresse, MAC, Name, Hersteller)"},
		{name: "wecken", typ: "boolean", flag: "--wecken", desc: "geraete: vorher einmal bei jeder Adresse im /24 anklopfen (ein UDP-Paket, kein Portscan), dauert etwa 3 s"}},
	"person_invite": {{name: "user", typ: "string", desc: "der Benutzername in LLDAP, klein, ohne Leerzeichen", required: true},
		{name: "first", typ: "string", flag: "--first", desc: "Vorname", required: true}, {name: "last", typ: "string", flag: "--last", desc: "Nachname"},
		{name: "email", typ: "string", flag: "--email", desc: "wohin der Link zum Passwort geht", required: true},
		{name: "group", typ: "string", flag: "--group", enum: []string{"family", "admins"}, desc: "neu: family, wenn leer; beim erneuten Senden bleibt die Gruppe"},
		{name: "resend", typ: "boolean", flag: "--resend", desc: "den Link für einen eingeladenen Benutzer noch einmal schicken"},
		{name: "signal", typ: "string", flag: "--signal", desc: "die Signal-Nummer, +49…: wird ein Vorschlag für box.yml people, den ein Mensch freigibt"}},
	"person_signal": {{name: "user", typ: "string", desc: "der Name in box.yml people, klein (wie der Benutzername)", required: true},
		{name: "number", typ: "string", desc: "die Signal-Nummer mit Ländervorwahl, +49…", required: true}},
	"person_pending": {},
	"module": {{name: "action", typ: "string", enum: []string{"aus"}, required: true, desc: "aus: welche Module von Homes aus bleiben, obwohl ihr Dienst läuft; ein Vorschlag, den ein Admin in der Inbox freigibt"},
		{name: "liste", typ: "string", desc: "die Module mit Komma, z. B. podcasts,energie; leer: alle, deren Dienst auf der Box läuft (#1036)"},
		{name: "grund", typ: "string", flag: "--grund", desc: "ein Satz für die Familie, was sich ändert, z. B. „Podcasts verschwinden aus Homes und der App.“; leer: Laib nennt die Module"}},
	"messen": {{name: "wer", typ: "string", desc: "wessen Telefon misst: ein Login aus box.yml people (ihr Telefon, das zuerst antwortet) oder die Kennung eines gekoppelten Telefons; die Person sagt dort Ja oder Nein", required: true},
		{name: "art", typ: "string", enum: []string{"ping", "tcp", "dns", "mdns", "http", "ipp", "netinfo"}, required: true, desc: "ping (ICMP, sonst TCP), tcp (ein Port, mit tls das Zertifikat), dns (der Resolver des Telefons), mdns (ein .local-Name oder eine Dienstart wie _ipp._tcp), http (GET, mit kopf HEAD), ipp (Get-Printer-Attributes), netinfo (das Netz des Telefons)"},
		{name: "ziel", typ: "string", desc: "genau ein Ziel: Name, Adresse, http(s)://… oder ipp(s)://…; im Heimnetz, die Box oder im Internet; leer nur bei netinfo"},
		{name: "port", typ: "string", flag: "--port", desc: "tcp: der eine Port; ping: statt 443/80 für den TCP-Ersatz"},
		{name: "tls", typ: "boolean", flag: "--tls", desc: "tcp: auch den TLS-Handschlag und das Zertifikat"},
		{name: "kopf", typ: "boolean", flag: "--kopf", desc: "http: HEAD statt GET"},
		{name: "zeit", typ: "string", flag: "--zeit", desc: "wie lange die Person zum Ja hat, 10s bis 10m (10m)"}},
	"tell": {{name: "person", typ: "string", desc: "der Benutzername in box.yml people, klein", required: true},
		{name: "text", typ: "string", desc: "ein kurzer deutscher Satz, höchstens 1000 Zeichen", required: true}},
	"automat": {{name: "action", typ: "string", enum: []string{"entitaeten", "tags", "automationen", "lesen", "schreiben", "loeschen", "wiederherstellen", "einschalten", "ausschalten", "bestaetigen"}, required: true, desc: "lesen: entitaeten, tags (die NFC-Tags mit Namen), automationen, lesen; ändern, jedes erst mit dem Code, den der Besitzer auf seinen Kanal bekommt: schreiben, loeschen, wiederherstellen, einschalten, ausschalten; bestaetigen: der Code, den er dir im Gespräch nennt"},
		{name: "id", typ: "string", flag: "--id", desc: "die Automation, ihr Slug aus automationen (flur_licht_aus); schreiben: leer = aus dem alias"}, {name: "yaml", typ: "string", flag: "--yaml", desc: "schreiben: die Automation in HAs YAML (alias, triggers, conditions, actions)"}, {name: "domain", typ: "string", flag: "--domain", desc: "entitaeten: light, switch, person …"},
		{name: "suche", typ: "string", flag: "--suche", desc: "entitaeten: Teil des Namens oder der id"}, {name: "code", typ: "string", flag: "--code", desc: "bestaetigen: die vier Ziffern, wie der Besitzer sie dir gesagt hat; du kennst sie sonst nicht"}},
	"calendar": {{name: "action", typ: "string", enum: []string{"subscribe", "every", "unsubscribe", "list"}, required: true}, {name: "person", typ: "string", desc: "wem der Kalender gehört (LLDAP-Benutzer, homes für die Familie: das Haushaltskonto)"},
		{name: "name", typ: "string", desc: "kurz, klein, a-z 0-9 -"}, {name: "kind", typ: "string", enum: []string{"google", "abo"}, desc: "google: Googles geheime iCal-Adresse; abo: ein öffentlicher Kalender"},
		{name: "title", typ: "string", desc: "der Name, den die Familie sieht"},
		{name: "every", typ: "string", flag: "--every", desc: "subscribe, every: wie oft abgeglichen wird, z. B. 30m, 12h, 30d; leer: Google bei jedem Lauf, ein öffentliches Abo einmal im Monat"}},
	"zuhause": {{name: "action", typ: "string", enum: []string{"show", "set"}, required: true},
		{name: "street", typ: "string", flag: "--street", desc: "Straße und Hausnummer"}, {name: "postcode", typ: "string", flag: "--postcode", desc: "Postleitzahl"},
		{name: "city", typ: "string", flag: "--city", desc: "Ort"}, {name: "country", typ: "string", flag: "--country", desc: "Land, zwei Buchstaben (DE)"},
		{name: "latitude", typ: "string", flag: "--latitude", desc: "Breitengrad, z. B. 52.1234; mit longitude"}, {name: "longitude", typ: "string", flag: "--longitude", desc: "Längengrad, z. B. 8.0456"},
		{name: "elevation", typ: "string", flag: "--elevation", desc: "Höhe in Metern, ganze Zahl"}},
	"scan": {{name: "action", typ: "string", enum: []string{"status", "start", "weiter", "abschliessen", "verwerfen", "redo", "suchen", "pruefen", "probe", "einrichten"}, required: true,
		desc: "status: was der Scanner gerade tut; start: einen Stapel scannen; nach einem Abbruch weiter, abschliessen oder verwerfen; redo: einen Stapel aus dem Archiv neu trennen; suchen: Scanner im Netz und am USB der Box suchen; pruefen: den Scanner ohne Papier prüfen; probe: eine Probeseite, nicht nach Paperless; einrichten: ein Vorschlag für den Scanner"},
		{name: "geraet", typ: "string", flag: "--geraet", desc: "einrichten: das SANE-Gerät aus suche.funde oder von Hand, epson2:net:192.168.1.5 oder für einen USB-Scanner sein Backend, fujitsu"},
		{name: "person", typ: "string", flag: "--person", desc: "wem die Abschlussmeldung gilt (box.yml people); leer: notify.person"},
		{name: "fuer", typ: "string", flag: "--fuer", enum: []string{"person", "haushalt"}, desc: "start: wem der Stapel gehört; person: nur der Person in person, die anderen in der Familie sehen ihn nicht; leer: dem Haushalt"},
		{name: "stapel", typ: "string", flag: "--stapel", desc: "redo: der Stapel, JJJJ-MM-TTThh-mm-ss"}},
	"auftrag": {{name: "action", typ: "string", enum: []string{"liste", "zeige", "anhang", "neu", "schreibe", "antworte", "haenge-an", "arbeiter"}, required: true,
		desc: "liste: die Aufträge, die Box-Aufgaben von heute und die offenen Freigaben; zeige: ein Auftrag mit seinem Verlauf; anhang: eine Datei des Auftrags (base64); neu: ein Auftrag für Qwen 4; schreibe, antworte: eine Zeile von dir, eine Rückfrage geht damit weiter; haenge-an: eine Datei (base64 in stdin); arbeiter: wer daran arbeitet"},
		{name: "id", typ: "string", flag: "--id", desc: "der Auftrag, seine id aus liste"},
		{name: "anhang", typ: "string", flag: "--anhang", desc: "anhang: die Nummer der Datei aus zeige"},
		{name: "titel", typ: "string", flag: "--titel", desc: "neu: was zu tun ist, eine Zeile"},
		{name: "text", typ: "string", flag: "--text", desc: "neu: der Wunsch ausführlich; schreibe: deine Zeile"},
		{name: "wahl", typ: "string", flag: "--wahl", desc: "antworte: die gewählte Antwort, wie sie der Arbeiter angeboten hat"},
		{name: "name", typ: "string", flag: "--name", desc: "haenge-an: der Dateiname"}, {name: "typ", typ: "string", flag: "--typ", desc: "haenge-an: der MIME-Typ, z. B. image/png"},
		{name: "auf", typ: "string", flag: "--auf", enum: []string{"qwen", "claude"}, desc: "arbeiter: qwen (Qwen 4 auf der Box, belegt die Grafikkarte) oder claude (Claude Code, verlässt das Haus)"}},
	"aufgabe": {{name: "action", typ: "string", enum: []string{"list", "zeigen", "add", "erledigt", "zurueckstellen"}, required: true,
		desc: "list: die offenen Box-Aufgaben; zeigen: eine; add: eine neue (ops, claude, Homes); erledigt, zurueckstellen: abhaken oder die Erinnerung verschieben (Menschen, claude, Homes)"},
		{name: "id", typ: "string", desc: "zeigen, erledigt, zurueckstellen: die Nummer der Aufgabe"},
		{name: "titel", typ: "string", desc: "add: was zu tun ist, eine Zeile, deutsch"},
		{name: "warum", typ: "string", flag: "--warum", desc: "add: warum, ein Satz"},
		{name: "erinnern", typ: "string", flag: "--erinnern", desc: "add, zurueckstellen: ab diesem Tag erinnert diag wieder, JJJJ-MM-TT"},
		{name: "fertig_wenn", typ: "string", flag: "--fertig-wenn", desc: "add: der Befund aus laib diag, den die Aufgabe abdeckt: Probe, wahlweise Dienst oder Thema, z. B. raid, watchdog, backup offsite; Laib hakt sie ab, wenn er weg ist"},
		{name: "fuer", typ: "string", flag: "--fuer", desc: "add: für wen: admins (leer), alle oder person:<login>"},
		{name: "weg", typ: "string", flag: "--weg", desc: "add: wie man sie erledigt: laib (auf Laibs Status-Seite; dort steht jede Admin-Aufgabe), eine Seite von Homes (/stimme), gespraech (gemeinsam mit dem Boten) oder schluessel:NAME"},
		{name: "von", typ: "string", flag: "--von", desc: "nur Homes und der Bote: der Login der Person, für die sie handeln; sie sehen nur deren eigene Aufgaben"},
		{name: "alle", typ: "boolean", flag: "--alle", desc: "list: auch die erledigten"},
		{name: "faellig", typ: "boolean", flag: "--faellig", desc: "list: nur die, deren Erinnerung fällig ist"}},
	"skill": {{name: "action", typ: "string", enum: []string{"list", "enable", "pause"}, required: true}, {name: "name", typ: "string", desc: "die Fähigkeit"}},
}

var (
	valueKeyRe = regexp.MustCompile(`^[A-Z][A-Z0-9_]{0,60}$`)
	betterText = map[string]string{"wartung": "die Wartung", "familie": "der Komfort der Familie", "beides": "die Wartung und der Komfort der Familie"}
)

// mcpSchema is a verb's input schema: its typed parameters, the installed
// services as the service enum; a verb without parameters takes `args`.
func mcpSchema(st *state.State, verb string) map[string]any {
	params, ok := mcpParams[verb]
	if !ok {
		return InputSchema(verb)
	}
	props := map[string]any{}
	required := []string{}
	for _, p := range params {
		prop := map[string]any{"type": p.typ, "description": p.desc}
		if p.typ == "array" {
			prop["items"] = map[string]any{"type": "string"}
		}
		if p.name == "service" && len(st.Services) > 0 {
			prop["enum"] = slices.Sorted(maps.Keys(st.Services))
		}
		if len(p.enum) > 0 {
			prop["enum"] = p.enum
		}
		props[p.name] = prop
		if p.required {
			required = append(required, p.name)
		}
	}
	if verb == "propose" {
		props["patch"] = map[string]any{"type": "string", "description": "statt service/key/value: ein unified diff gegen das Zustands-Repo"}
	}
	if verb == "write" {
		props["stdin"] = map[string]any{"type": "string", "description": "der Inhalt der Datei"}
	}
	if desc, ok := map[string]string{"calendar": "subscribe: die Kalender-Adresse (https:// oder webcal://); sie kommt in keiner Antwort vor", "automat": "schreiben: das YAML, statt yaml", "auftrag": "haenge-an: die Datei, base64, höchstens 25 MB"}[verb]; ok {
		props["stdin"] = map[string]any{"type": "string", "description": desc}
	}
	return map[string]any{"type": "object", "properties": props, "required": required}
}

// Argv turns a call's arguments into the verb's argv and stdin. Typed
// arguments are checked against the schema first; anything outside it is
// an error and the verb never runs.
func Argv(st *state.State, verb string, a map[string]any) ([]string, string, error) {
	stdin, _ := a["stdin"].(string)
	if p, _ := a["patch"].(string); p != "" {
		stdin = p
	}
	params, typed := mcpParams[verb]
	raw, hasRaw := a["args"]
	if !typed || hasRaw {
		s, ok := raw.(string)
		if hasRaw && !ok {
			return nil, "", fmt.Errorf("args muss ein String sein")
		}
		argv := SplitArgs(s)
		if a["patch"] != nil {
			argv = append([]string{"--patch"}, argv...)
		}
		return argv, stdin, nil
	}
	val := map[string]string{}
	lists := map[string][]string{} // an array parameter's items, by name
	for k, v := range a {
		if k == "patch" || k == "stdin" {
			continue
		}
		i := slices.IndexFunc(params, func(p mcpParam) bool { return p.name == k })
		if i < 0 {
			return nil, "", fmt.Errorf("unbekannter Parameter %q (erlaubt: %s)", k, names(params))
		}
		p := params[i]
		if p.typ == "array" {
			items, ok := v.([]any)
			for _, it := range items {
				s, isStr := it.(string)
				ok = ok && isStr
				lists[k] = append(lists[k], s)
			}
			if !ok || len(items) == 0 {
				return nil, "", fmt.Errorf("%s muss eine Liste von Strings sein", k)
			}
			continue
		}
		if p.typ == "boolean" {
			b, ok := v.(bool)
			if !ok {
				return nil, "", fmt.Errorf("%s muss true oder false sein", k)
			}
			if b {
				val[k] = "true"
			}
			continue
		}
		s, ok := v.(string)
		if !ok {
			return nil, "", fmt.Errorf("%s muss ein String sein", k)
		}
		switch {
		case p.name == "service" && s != "" && st.Services[s] == nil:
			return nil, "", fmt.Errorf("Dienst %q gibt es nicht; installiert: %s", s, strings.Join(slices.Sorted(maps.Keys(st.Services)), ", "))
		case len(p.enum) > 0 && !slices.Contains(p.enum, s):
			return nil, "", fmt.Errorf("%s muss eines von %s sein, nicht %q", k, strings.Join(p.enum, ", "), s)
		case k == "key" && !valueKeyRe.MatchString(s):
			return nil, "", fmt.Errorf("key %q ist kein values.yml-Schlüssel (GROSSBUCHSTABEN, kein Pfad)", s)
		case k == "value" && strings.ContainsAny(s, "\n\r"):
			return nil, "", fmt.Errorf("value darf keine Zeilenumbrüche enthalten")
		}
		val[k] = s
	}
	for _, p := range params {
		if p.required && val[p.name] == "" && (p.typ != "array" || len(lists[p.name]) == 0) {
			return nil, "", fmt.Errorf("Parameter %s fehlt", p.name)
		}
	}
	switch verb {
	case "propose":
		argv := []string{val["reason"]}
		if val["path"] != "" {
			argv = append(argv, "--path", val["path"]+"="+val["value"])
		} else if val["service"] != "" || val["key"] != "" || val["value"] != "" {
			if val["service"] == "" || val["key"] == "" {
				return nil, "", fmt.Errorf("service, key und value gehören zusammen")
			}
			argv = append(argv, "--set", "services/"+val["service"]+"/values.yml:"+val["key"]+"="+val["value"])
		}
		if (val["hand"] == "") != (val["verb"] == "") {
			return nil, "", fmt.Errorf("hand und verb gehören zusammen")
		} else if val["hand"] != "" {
			argv = append(argv, "--grant", val["hand"], val["verb"])
		}
		for _, k := range []string{"finding", "evidence", "undo", "routine"} {
			if val[k] != "" {
				argv = append(argv, "--"+k, val[k])
			}
		}
		more, err := listsArgv(st, lists)
		if err != nil {
			return nil, "", err
		}
		argv = append(argv, more...)
		if a["patch"] != nil {
			argv = append([]string{"--patch"}, argv...)
		}
		return argv, stdin, nil
	case "backup":
		if val["action"] == "check" {
			return []string{"check"}, stdin, nil
		}
		return nil, stdin, nil
	case "wish":
		argv, err := wishArgv(val)
		return argv, stdin, err
	}
	var argv []string
	for _, p := range params {
		switch {
		case p.flag == "--" && len(lists[p.name]) > 0:
			argv = append(argv, append([]string{"--"}, lists[p.name]...)...)
		case val[p.name] == "":
		case p.typ == "boolean":
			argv = append(argv, p.flag)
		case p.flag != "":
			argv = append(argv, p.flag, val[p.name])
		default:
			argv = append(argv, val[p.name])
		}
	}
	return argv, stdin, nil
}

// listsArgv: propose's sources (#544), and its sets — several values in
// one card, each dienst/SCHLÜSSEL=wert of an installed service — with
// their notes (ADR 0034).
func listsArgv(st *state.State, lists map[string][]string) ([]string, error) {
	var argv []string
	for _, src := range lists["sources"] {
		argv = append(argv, "--source", src)
	}
	for _, s := range lists["sets"] {
		svc, kv, _ := strings.Cut(s, "/")
		k, v, ok := strings.Cut(kv, "=")
		if !ok || st.Services[svc] == nil || !valueKeyRe.MatchString(k) || strings.ContainsAny(v, "\n\r") {
			return nil, fmt.Errorf("sets: %q ist nicht dienst/SCHLÜSSEL=wert eines installierten Dienstes", s)
		}
		argv = append(argv, "--set", "services/"+svc+"/values.yml:"+k+"="+v)
	}
	for _, n := range lists["notes"] {
		argv = append(argv, "--note", n)
	}
	for _, w := range lists["wartet"] {
		argv = append(argv, "--wartet", w)
	}
	return argv, nil
}

// wishArgv is laib_wish's argv: stand's pairs, or the text with what was
// seen and what gets better, after Homes' module (#1038) and who asked.
func wishArgv(val map[string]string) ([]string, error) {
	if val["stand"] != "" {
		return append([]string{"stand"}, strings.Fields(val["stand"])...), nil
	}
	text := val["text"]
	if text == "" {
		return nil, fmt.Errorf("Parameter text fehlt")
	}
	if val["saw"] != "" {
		text += "\n\nGesehen: " + val["saw"]
	}
	if val["better"] != "" {
		text += "\nBesser wird: " + betterText[val["better"]]
	}
	var argv []string
	for _, k := range []string{"modul", "von"} {
		if val[k] != "" {
			argv = append(argv, "--"+k, val[k])
		}
	}
	return append(argv, text), nil
}

func names(ps []mcpParam) string {
	var out []string
	for _, p := range ps {
		out = append(out, p.name)
	}
	return strings.Join(out, ", ")
}
