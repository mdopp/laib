// Package automat is the Bote's hand for Home Assistant's configuration:
// automations are read, written and deleted over HA's REST API
// (/api/config/automation/config/<id>), which HA's own MCP server does not
// offer (#26). Writes are meant to run behind Hermes' `trust: untrusted`,
// so the admin confirms each one on Signal. sprich (sprich.go) is the
// voice's dry run on the Werkstatt's path: HA's Assist debug recognizes a
// sentence and executes nothing.
package automat

import (
	"bytes"
	"cmp"
	"context"
	"crypto/rand"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"sync"
	"time"

	"github.com/mdopp/laib/mcpserver"
	"gopkg.in/yaml.v3"
)

// Config is where Home Assistant is and how to talk to it.
type Config struct {
	HAURL string // http://host.containers.internal:8123
	Token string // long-lived access token
	Data  string // where deleted automations are kept for restore (#48)
	// Werkstatt: the Werkstatt's listener (homes ADR 0004 §3, laib#1284,
	// #1358). Every change waits for a code, restore and switch too; the
	// Automat sends the code to Notify.Person through bote-notify and hands
	// the agent only the text, so the model never sees it.
	Werkstatt bool
	Notify    Notify
}

// Notify is bote-notify in the pod and whom a Werkstatt code goes to:
// box.yml notify.person.
type Notify struct{ URL, Token, Person string }

type client struct {
	cfg  Config
	http *http.Client

	mu      sync.Mutex
	pending map[string]pendingChange // confirmation code → what will happen
	wrong   int                      // wrong codes in a row; three drop every draft on the Werkstatt's path
}

// pendingChange is a change waiting for its code (#48): the model shows
// it, the person confirms, only then does Home Assistant change. On the
// Bote's path write and delete wait; on the Werkstatt's (Config.Werkstatt) every
// change does, restore and switch too (homes ADR 0004 §3).
type pendingChange struct {
	Kind    string // write | delete | restore | switch | expose | registry | assistant | device
	ID      string
	Alias   string
	Config  map[string]any
	On      bool           // switch: on or off; expose: freigeben or verbergen
	IDs     []string       // expose: the entities (einstellungen.go)
	Update  map[string]any // registry: the fields of config/entity_registry/update; device: the service's data
	Device  string         // registry: the device that moves to Area, before Update
	Area    string
	Service string // device: domain/service (schalten.go)
	Created time.Time
}

// newCode is four digits the person repeats back.
func newCode() string {
	var b [2]byte
	rand.Read(b[:])
	return fmt.Sprintf("%04d", (int(b[0])<<8|int(b[1]))%10000)
}

func (c *client) keep(p pendingChange) string {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.pending == nil {
		c.pending = map[string]pendingChange{}
	}
	for code, p := range c.pending {
		if time.Since(p.Created) > 10*time.Minute {
			delete(c.pending, code)
		}
	}
	code := newCode()
	for c.pending[code].ID != "" {
		code = newCode()
	}
	p.Created = time.Now()
	c.pending[code] = p
	return code
}

func (c *client) take(code string) (pendingChange, bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	p, ok := c.pending[code]
	if ok {
		delete(c.pending, code)
	}
	if ok && time.Since(p.Created) > 10*time.Minute {
		return pendingChange{}, false
	}
	return p, ok
}

// trash keeps a deleted automation's config for restore.
func (c *client) trash(id string, cfg map[string]any) error {
	if c.cfg.Data == "" {
		return nil
	}
	dir := filepath.Join(c.cfg.Data, "geloescht")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}
	y, _ := yaml.Marshal(cfg)
	return os.WriteFile(filepath.Join(dir, id+".yaml"), y, 0o644)
}

func (c *client) do(ctx context.Context, method, path string, body any) ([]byte, int, error) {
	var rd io.Reader
	if body != nil {
		b, _ := json.Marshal(body)
		rd = bytes.NewReader(b)
	}
	req, err := http.NewRequestWithContext(ctx, method, strings.TrimRight(c.cfg.HAURL, "/")+path, rd)
	if err != nil {
		return nil, 0, err
	}
	req.Header.Set("Authorization", "Bearer "+c.cfg.Token)
	req.Header.Set("Content-Type", "application/json")
	resp, err := c.http.Do(req)
	if err != nil {
		return nil, 0, err
	}
	defer resp.Body.Close()
	out, _ := io.ReadAll(io.LimitReader(resp.Body, 4<<20))
	return out, resp.StatusCode, nil
}

// ok is one call to Home Assistant that must answer 200.
func (c *client) ok(ctx context.Context, method, path string, body any) error {
	b, code, err := c.do(ctx, method, path, body)
	if err != nil {
		return err
	}
	if code != 200 {
		return fmt.Errorf("home assistant: %d %s", code, string(b))
	}
	return nil
}

var idRe = regexp.MustCompile(`^[a-z0-9_]{1,64}$`)

// Slug turns a sentence into an automation id: "Flur Licht aus" → flur_licht_aus.
func Slug(s string) string {
	s = strings.ToLower(s)
	s = strings.NewReplacer("ä", "ae", "ö", "oe", "ü", "ue", "ß", "ss").Replace(s)
	var b strings.Builder
	last := '_'
	for _, r := range s {
		switch {
		case r >= 'a' && r <= 'z', r >= '0' && r <= '9':
			b.WriteRune(r)
			last = r
		default:
			if last != '_' {
				b.WriteRune('_')
				last = '_'
			}
		}
	}
	return strings.Trim(b.String(), "_")
}

// state is one row of /api/states.
type state struct {
	EntityID   string         `json:"entity_id"`
	State      string         `json:"state"`
	Attributes map[string]any `json:"attributes"`
}

func (c *client) states(ctx context.Context) ([]state, error) {
	b, code, err := c.do(ctx, "GET", "/api/states", nil)
	if err != nil {
		return nil, err
	}
	if code != 200 {
		return nil, fmt.Errorf("home assistant: /api/states → %d", code)
	}
	var out []state
	return out, json.Unmarshal(b, &out)
}

// Server builds the MCP endpoint.
func Server(cfg Config, version string) *mcpserver.Server {
	c := &client{cfg: cfg, http: &http.Client{Timeout: 20 * time.Second}}
	str := mcpserver.Str
	obj := func(props map[string]any, required ...string) map[string]any {
		return map[string]any{"type": "object", "properties": props, "required": required}
	}
	srv := &mcpserver.Server{
		Name: "automat", Version: version,
		Instructions: "Automationen in Home Assistant lesen, anlegen, ändern, schalten, löschen. Schreiben und Löschen passieren nie sofort: die Antwort nennt einen vierstelligen Code; zeige der Person, was passieren würde, und rufe automation_bestaetigen erst, wenn sie den Code selbst genannt hat — nie von dir aus. Die id ist ein Slug (flur_licht_aus). Jede geschriebene Automation trägt 'laib:' in der Beschreibung. " + PhoneTriggers,
		Tools: []mcpserver.Tool{
			{Name: "entitaeten", Description: "Entitäten von Home Assistant: id, Name, Zustand. Filter: domain (light, switch, media_player, binary_sensor, person …) und/oder suche (Teil des Namens oder der id).",
				Schema: obj(map[string]any{"domain": map[string]any{"type": "string"}, "suche": map[string]any{"type": "string"}}),
				Call: func(ctx context.Context, a map[string]any) (string, error) {
					sts, err := c.states(ctx)
					if err != nil {
						return "", err
					}
					dom, q := str(a, "domain"), strings.ToLower(str(a, "suche"))
					var lines []string
					for _, s := range sts {
						if dom != "" && !strings.HasPrefix(s.EntityID, dom+".") {
							continue
						}
						name, _ := s.Attributes["friendly_name"].(string)
						if q != "" && !strings.Contains(strings.ToLower(s.EntityID+" "+name), q) {
							continue
						}
						lines = append(lines, fmt.Sprintf("%s · %s · %s", s.EntityID, name, s.State))
					}
					sort.Strings(lines)
					if len(lines) > 200 {
						lines = append(lines[:200], fmt.Sprintf("… %d weitere, enger filtern", len(lines)-200))
					}
					if len(lines) == 0 {
						return "keine Entität passt", nil
					}
					return strings.Join(lines, "\n"), nil
				}},
			{Name: "automationen", Description: "Alle Automationen: id, Name, an/aus, zuletzt ausgelöst.",
				Schema: obj(map[string]any{}),
				Call: func(ctx context.Context, a map[string]any) (string, error) {
					sts, err := c.states(ctx)
					if err != nil {
						return "", err
					}
					var lines []string
					for _, s := range sts {
						if !strings.HasPrefix(s.EntityID, "automation.") {
							continue
						}
						id, _ := s.Attributes["id"].(string)
						name, _ := s.Attributes["friendly_name"].(string)
						last, _ := s.Attributes["last_triggered"].(string)
						lines = append(lines, fmt.Sprintf("%s · %s · %s · zuletzt %s", id, name, s.State, orDash(last)))
					}
					sort.Strings(lines)
					if len(lines) == 0 {
						return "keine Automationen", nil
					}
					return strings.Join(lines, "\n"), nil
				}},
			{Name: "automation_lesen", Description: "Eine Automation als YAML (id aus `automationen`).",
				Schema: obj(map[string]any{"id": map[string]any{"type": "string"}}, "id"),
				Call: func(ctx context.Context, a map[string]any) (string, error) {
					id := str(a, "id")
					if !idRe.MatchString(id) {
						return "", fmt.Errorf("id %q: nur a-z, 0-9, _", id)
					}
					b, code, err := c.do(ctx, "GET", "/api/config/automation/config/"+url.PathEscape(id), nil)
					if err != nil {
						return "", err
					}
					if code == 404 {
						return "", fmt.Errorf("keine Automation %s", id)
					}
					if code != 200 {
						return "", fmt.Errorf("home assistant: %d %s", code, string(b))
					}
					var cfg map[string]any
					json.Unmarshal(b, &cfg)
					y, _ := yaml.Marshal(cfg)
					return string(y), nil
				}},
			{Name: "automation_schreiben", Description: "Automation anlegen oder ersetzen. yaml: alias, description, trigger(s), condition(s), action(s) wie in HAs Automations-YAML. Erst zeigen und bestätigen lassen; HA lädt sofort neu. Auslöser vom Telefon: siehe tags.",
				Schema: obj(map[string]any{"id": map[string]any{"type": "string", "description": "Slug, z.B. flur_licht_aus; leer = aus dem alias gebildet"}, "yaml": map[string]any{"type": "string"}}, "yaml"),
				Call: func(ctx context.Context, a map[string]any) (string, error) {
					var cfg map[string]any
					if err := yaml.Unmarshal([]byte(str(a, "yaml")), &cfg); err != nil {
						return "", fmt.Errorf("yaml: %w", err)
					}
					alias, _ := cfg["alias"].(string)
					id := str(a, "id")
					if id == "" {
						id = Slug(alias)
					}
					if !idRe.MatchString(id) {
						return "", fmt.Errorf("id %q: nur a-z, 0-9, _ (alias oder id angeben)", id)
					}
					if alias == "" {
						return "", fmt.Errorf("alias fehlt")
					}
					hasTrigger := cfg["trigger"] != nil || cfg["triggers"] != nil
					hasAction := cfg["action"] != nil || cfg["actions"] != nil
					if !hasTrigger || !hasAction {
						return "", fmt.Errorf("eine Automation braucht trigger(s) und action(s)")
					}
					desc, _ := cfg["description"].(string)
					if !strings.Contains(desc, "laib:") {
						cfg["description"] = strings.TrimSpace("laib: über den Boten angelegt. " + desc)
					}
					cfg["id"] = id
					y, _ := yaml.Marshal(cfg)
					return c.draft(ctx, pendingChange{Kind: "write", ID: id, Alias: alias, Config: cfg}, fmt.Sprintf("Vorgemerkt, noch nicht geschrieben: %s (%s). Das wird angelegt:\n%s", alias, id, string(y)))
				}},
			{Name: "automation_loeschen", Description: "Automation löschen (id). Wird erst mit dem Code ausgeführt, den diese Antwort nennt; die alte Automation bleibt zum Wiederherstellen aufgehoben.",
				Schema: obj(map[string]any{"id": map[string]any{"type": "string"}}, "id"),
				Call: func(ctx context.Context, a map[string]any) (string, error) {
					id := str(a, "id")
					if !idRe.MatchString(id) {
						return "", fmt.Errorf("id %q: nur a-z, 0-9, _", id)
					}
					b, code, err := c.do(ctx, "GET", "/api/config/automation/config/"+url.PathEscape(id), nil)
					if err != nil {
						return "", err
					}
					if code == 404 {
						return "", fmt.Errorf("keine Automation %s", id)
					}
					var cfg map[string]any
					json.Unmarshal(b, &cfg)
					alias, _ := cfg["alias"].(string)
					return c.draft(ctx, pendingChange{Kind: "delete", ID: id, Alias: alias, Config: cfg}, fmt.Sprintf("Vorgemerkt, noch nicht gelöscht: %s (%s); automation_wiederherstellen %s holt sie danach zurück.", alias, id, id))
				}},
			{Name: "automation_bestaetigen", Description: "Führt eine vorgemerkte Änderung aus: der vierstellige Code aus der Antwort von automation_schreiben oder automation_loeschen, wie die Person ihn genannt hat. Nie mit einem Code aufrufen, den die Person nicht selbst gesagt hat.",
				Schema: obj(map[string]any{"code": map[string]any{"type": "string"}}, "code"),
				Call:   func(ctx context.Context, a map[string]any) (string, error) { return c.confirm(ctx, str(a, "code")) }},
			{Name: "automation_wiederherstellen", Description: "Holt eine gelöschte Automation zurück (id).",
				Schema: obj(map[string]any{"id": map[string]any{"type": "string"}}, "id"),
				Call:   func(ctx context.Context, a map[string]any) (string, error) { return c.restore(ctx, str(a, "id")) }},
			{Name: "automation_schalten", Description: "Automation an- oder ausschalten (entity_id automation.<id>, an: true/false).",
				Schema: obj(map[string]any{"id": map[string]any{"type": "string"}, "an": map[string]any{"type": "boolean"}}, "id", "an"),
				Call: func(ctx context.Context, a map[string]any) (string, error) {
					on, _ := a["an"].(bool)
					return c.switchAutomation(ctx, str(a, "id"), on)
				}},
			{Name: "tags", Description: "Die NFC-Tags aus Home Assistants Tag-Liste: id · Name (benannt in der Homes-App). " + PhoneTriggers,
				Schema: obj(map[string]any{}),
				Call:   func(ctx context.Context, a map[string]any) (string, error) { return c.tags(ctx) }},
			{Name: "verlauf", Description: "Der aufgezeichnete Verlauf einzelner Entitäten, nur Zahlen, als JSON: Home Assistants Langzeit-Statistik im Raster (stunde, tag, monat: mean, min, max, sum, state, change) und die genauen Werte der letzten Tage; je Entität, ab wann es Daten gibt (statistik_ab, detail_ab). id: bis zu 8 entity_ids mit Komma; von/bis: JJJJ-MM-TT (UTC). Nur sensor, cover, light, switch, climate, binary_sensor; nichts, was einen Ort zeigt.",
				Schema: obj(map[string]any{"id": map[string]any{"type": "string"}, "von": map[string]any{"type": "string"}, "bis": map[string]any{"type": "string"}, "raster": map[string]any{"type": "string", "enum": []string{"stunde", "tag", "monat"}}}, "id"),
				Call:   c.verlauf},
			{Name: "automation_verwerfen", Description: "Verwirft eine vorgemerkte Änderung (code), ohne sie auszuführen.",
				Schema: obj(map[string]any{"code": map[string]any{"type": "string"}}, "code"),
				Call: func(ctx context.Context, a map[string]any) (string, error) {
					c.take(str(a, "code"))
					return "verworfen", nil
				}},
		},
	}
	srv.Tools = append(srv.Tools, c.settingsTools()...) // HA's settings: the Werkstatt's path only
	srv.Tools = append(srv.Tools, c.switchTools()...)   // a device switched directly: the Werkstatt's path only (laib#1565)
	return srv
}

// draft keeps p for its code. On the Bote's path the answer names the
// code; on the Werkstatt's the code goes to the person on their channel
// through bote-notify, never into the answer (laib#1284); if it cannot go,
// nothing is kept.
func (c *client) draft(ctx context.Context, p pendingChange, text string) (string, error) {
	n := c.cfg.Notify
	if !c.cfg.Werkstatt {
		return fmt.Sprintf("%s\nZum Ausführen den Code %s bestätigen (automation_bestaetigen). Gilt zehn Minuten.", text, c.keep(p)), nil
	}
	if n.URL == "" || n.Token == "" || n.Person == "" {
		return "", fmt.Errorf("Nichts vorgemerkt: ich kann dir den Code nicht schicken, in box.yml notify.person steht niemand mit einem Kanal des Boten.")
	}
	code := c.keep(p)
	msg := fmt.Sprintf("Code %s für die Werkstatt: %s Nenn ihn dort, wenn es so sein soll; er gilt zehn Minuten.", code, strings.SplitN(text, "\n", 2)[0])
	body, _ := json.Marshal(map[string]string{"an": n.Person, "text": msg})
	req, _ := http.NewRequestWithContext(ctx, http.MethodPost, strings.TrimRight(n.URL, "/")+"/mitteilung", bytes.NewReader(body))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+n.Token)
	var r struct{ Kanal string }
	status := 0
	resp, err := (&http.Client{Timeout: time.Minute}).Do(req) // bote-notify tries every channel within 50 s
	if err == nil {
		status = resp.StatusCode
		json.NewDecoder(resp.Body).Decode(&r)
		resp.Body.Close()
	}
	if status != http.StatusOK {
		c.take(code)
		why := map[int]string{0: "antwortet nicht", 401: "nimmt den Schlüssel nicht an", 404: n.Person + " hat dort keinen Kanal", 429: "zu viele Nachrichten in dieser Minute", 502: "kein Kanal hat angenommen"}[status]
		return "", fmt.Errorf("Nichts vorgemerkt: der Code ließ sich %s nicht schicken (Bote: %s).", n.Person, cmp.Or(why, fmt.Sprintf("HTTP %d", status)))
	}
	log.Printf("automat: code for %s %s sent to %s over %s", p.Kind, p.ID, n.Person, r.Kanal)
	kanal := cmp.Or(map[string]string{"signal": "Signal", "telegram": "Telegram", "matrix": "Matrix", "discord": "Discord"}[r.Kanal], r.Kanal, "deinem Kanal")
	return fmt.Sprintf("%s\nIch habe dir den Code auf %s geschickt. Sag ihn mir, dann speichere ich.", text, kanal), nil
}

// PhoneTriggers is how the Homes app's reports reach HA (homes ADR 0004
// §1), for the model that writes an automation from a sentence.
const PhoneTriggers = "Die Homes-App meldet das Telefon als HA-Ereignisse, person ist der Homes-Login: ein berührter NFC-Tag ist tag_scanned {tag_id, person}, Laden ist homes_laden {person, zustand: an|aus, ladeart: kabellos|kabel|usb|\"\"}. „Wenn ich den Tag ‚Bürotür‘ berühre“ ist trigger: tag mit der tag_id aus tags; gilt es nur für eine Person, trigger: event, event_type: tag_scanned, event_data {tag_id, person}. „Wenn mein Telefon auf den Stand kommt“ ist trigger: event, event_type: homes_laden, event_data {person, zustand: an, ladeart: kabellos}; Uhrzeit, Wochentag, wer zu Hause ist, sind HAs eigene conditions."

// confirm runs the change a code holds (#48, homes ADR 0004 §3). On the
// Werkstatt's path three wrong codes in a row drop every draft: four digits
// are not guessed one after the other.
func (c *client) confirm(ctx context.Context, code string) (string, error) {
	p, ok := c.take(code)
	c.mu.Lock()
	c.wrong = map[bool]int{true: 0, false: c.wrong + 1}[ok]
	dropped := c.cfg.Werkstatt && c.wrong >= 3
	if dropped {
		c.pending, c.wrong = nil, 0
	}
	c.mu.Unlock()
	switch {
	case dropped:
		return "", fmt.Errorf("Drei falsche Codes hintereinander: alle vorgemerkten Änderungen sind verworfen. Merk die Änderung neu vor; der Besitzer bekommt einen neuen Code.")
	case !ok:
		return "", fmt.Errorf("kein vorgemerkter Vorgang mit diesem Code (oder älter als zehn Minuten)")
	}
	out, err := c.run(ctx, p)
	if c.cfg.Werkstatt {
		log.Printf("automat: the Werkstatt's %s %s confirmed with the owner's code: %v", p.Kind, p.ID, cmp.Or[any](err, "done"))
	}
	return out, err
}

// run makes the change p in Home Assistant.
func (c *client) run(ctx context.Context, p pendingChange) (string, error) {
	path := "/api/config/automation/config/" + url.PathEscape(p.ID)
	switch p.Kind {
	case "write", "restore":
		if err := c.ok(ctx, "POST", path, p.Config); err != nil {
			return "", err
		}
		return fmt.Sprintf("%s: %s (%s) — automation.%s", map[string]string{"write": "geschrieben", "restore": "wiederhergestellt"}[p.Kind], p.Alias, p.ID, p.ID), nil
	case "delete":
		if err := c.trash(p.ID, p.Config); err != nil {
			return "", fmt.Errorf("aufheben vor dem Löschen: %w", err)
		}
		if err := c.ok(ctx, "DELETE", path, nil); err != nil {
			return "", err
		}
		return fmt.Sprintf("gelöscht: %s (%s); automation_wiederherstellen %s holt sie zurück", p.Alias, p.ID, p.ID), nil
	case "switch":
		svc := map[bool]string{true: "turn_on", false: "turn_off"}[p.On]
		if err := c.ok(ctx, "POST", "/api/services/automation/"+svc, map[string]any{"entity_id": "automation." + p.ID}); err != nil {
			return "", err
		}
		return fmt.Sprintf("automation.%s: %s", p.ID, svc), nil
	}
	if p.Kind == "device" {
		return c.runDevice(ctx, p)
	}
	return c.runSetting(ctx, p)
}

// restore brings a deleted automation back: at once on the Bote's path,
// for its code on the Werkstatt's.
func (c *client) restore(ctx context.Context, id string) (string, error) {
	if !idRe.MatchString(id) {
		return "", fmt.Errorf("id %q: nur a-z, 0-9, _", id)
	}
	if c.cfg.Data == "" {
		return "", fmt.Errorf("nichts Aufgehobenes für %s: kein Datenverzeichnis", id)
	}
	y, err := os.ReadFile(filepath.Join(c.cfg.Data, "geloescht", id+".yaml"))
	if err != nil {
		return "", fmt.Errorf("nichts Aufgehobenes für %s", id)
	}
	var cfg map[string]any
	if err := yaml.Unmarshal(y, &cfg); err != nil {
		return "", err
	}
	alias, _ := cfg["alias"].(string)
	p := pendingChange{Kind: "restore", ID: id, Alias: alias, Config: cfg}
	if !c.cfg.Werkstatt {
		return c.run(ctx, p)
	}
	return c.draft(ctx, p, fmt.Sprintf("Vorgemerkt, noch nicht wiederhergestellt: %s (%s).", alias, id))
}

// switchAutomation switches an automation on or off: at once on the Bote's
// path, for its code on the Werkstatt's.
func (c *client) switchAutomation(ctx context.Context, id string, on bool) (string, error) {
	if !idRe.MatchString(id) {
		return "", fmt.Errorf("id %q: nur a-z, 0-9, _", id)
	}
	p := pendingChange{Kind: "switch", ID: id, On: on}
	if !c.cfg.Werkstatt {
		return c.run(ctx, p)
	}
	return c.draft(ctx, p, fmt.Sprintf("Vorgemerkt, noch nicht geschaltet: automation.%s %s.", id, map[bool]string{true: "einschalten", false: "ausschalten"}[on]))
}

// tags is HA's tag registry by name (tag/list): an entry names its id
// "id", "tag_id" is read too should HA say it that way.
func (c *client) tags(ctx context.Context) (string, error) {
	var raw []struct {
		ID    string `json:"id"`
		TagID string `json:"tag_id"`
		Name  string `json:"name"`
	}
	if err := c.command(ctx, map[string]any{"type": "tag/list"}, &raw); err != nil {
		return "", err
	}
	var lines []string
	for _, t := range raw {
		id := t.ID
		if id == "" {
			id = t.TagID
		}
		lines = append(lines, fmt.Sprintf("%s · %s", id, cmp.Or(t.Name, "(ohne Namen)")))
	}
	sort.Strings(lines)
	if len(lines) == 0 {
		return "keine Tags in Home Assistant; benannt werden sie in der Homes-App (Mehr → Auslöser)", nil
	}
	return strings.Join(lines, "\n"), nil
}

func orDash(s string) string {
	if s == "" {
		return "nie"
	}
	return s
}
