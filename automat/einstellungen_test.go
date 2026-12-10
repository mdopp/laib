package automat

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"regexp"
	"strings"
	"sync"
	"testing"
)

// fakeSettingsHA is Home Assistant for the settings tools: /api/states and,
// over its WebSocket, the entity registry (get, update), the area registry
// and Assist's exposure (homeassistant/expose_entity and its list, as
// homeassistant/exposed_entities.py answers them). It records each change.
type fakeSettingsHA struct {
	mu      sync.Mutex
	exposed map[string]bool           // entity → heard by conversation
	reg     map[string]map[string]any // entity → its registry entry
	changes []map[string]any          // the commands that changed something
}

func newFakeSettingsHA(t *testing.T) (*httptest.Server, *fakeSettingsHA) {
	f := &fakeSettingsHA{exposed: map[string]bool{"cover.garage": true}, reg: map[string]map[string]any{}}
	for id, name := range map[string]string{"cover.roller_shutter_2": "Jalousie Küche", "cover.roller_shutter_2_2": "Jalousie Wohnzimmer", "cover.garage": "Garagentor"} {
		f.reg[id] = map[string]any{"entity_id": id, "name": nil, "original_name": name, "aliases": []any{nil}, "area_id": nil}
	}
	ws := fakeWS(t, "tok", func(m map[string]any) any {
		f.mu.Lock()
		defer f.mu.Unlock()
		switch m["type"] {
		case "homeassistant/expose_entity/list":
			out := map[string]any{}
			for e, on := range f.exposed {
				if on {
					out[e] = map[string]bool{"conversation": true}
				}
			}
			return map[string]any{"exposed_entities": out}
		case "homeassistant/expose_entity":
			for _, e := range m["entity_ids"].([]any) {
				f.exposed[e.(string)] = m["should_expose"].(bool)
			}
			f.changes = append(f.changes, m)
			return map[string]any{"changed_entity_ids": m["entity_ids"]}
		case "config/entity_registry/get":
			return f.reg[m["entity_id"].(string)]
		case "config/entity_registry/update":
			e := f.reg[m["entity_id"].(string)]
			for k, v := range m {
				if k != "id" && k != "type" {
					e[k] = v
				}
			}
			f.changes = append(f.changes, m)
			return map[string]any{"entity_entry": e}
		case "config/area_registry/list":
			return []map[string]string{{"area_id": "wohnzimmer", "name": "Wohnzimmer"}, {"area_id": "kueche", "name": "Küche"}}
		}
		return nil
	})
	mux := http.NewServeMux()
	mux.Handle("/api/websocket", ws.Config.Handler)
	mux.HandleFunc("/api/states", func(w http.ResponseWriter, r *http.Request) {
		var out []map[string]any
		for id, e := range f.reg {
			out = append(out, map[string]any{"entity_id": id, "state": "open", "attributes": map[string]any{"friendly_name": e["original_name"]}})
		}
		json.NewEncoder(w).Encode(out)
	})
	s := httptest.NewServer(mux)
	t.Cleanup(s.Close)
	return s, f
}

// The owner's wish of 2026-12-10: „Wohnzimmer, Jalousien runter“ found no
// cover because none was exposed to Assist. On the Werkstatt's path the
// Automat drafts the exposure, sends the owner its code with a plain German
// sentence, and changes HA only on that code; the Bote's path has no such tool.
func TestTheWerkstattExposesEntitiesOnlyWithTheOwnersCode(t *testing.T) {
	ha, f := newFakeSettingsHA(t)
	notify, sent := fakeNotify(t, 200)
	h := Server(Config{HAURL: ha.URL, Token: "tok", Werkstatt: true, Notify: Notify{URL: notify.URL, Token: "k-notify", Person: "martin"}}, "test").Handler()
	out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "freigeben", "arguments": map[string]any{"ids": "cover.roller_shutter_2, cover.roller_shutter_2_2,cover.garage"}}))
	if isErr || len(*sent) != 1 {
		t.Fatalf("no draft: %q", out)
	}
	msg := (*sent)[0]["text"]
	if !strings.Contains(msg, "Jalousie Küche und Jalousie Wohnzimmer werden für den Sprachassistenten freigegeben.") {
		t.Errorf("the owner's message: %q", msg)
	}
	if len(f.changes) != 0 || f.exposed["cover.roller_shutter_2"] {
		t.Fatal("exposed before its code")
	}
	code := regexp.MustCompile(`Code (\d{4})`).FindStringSubmatch(msg)[1]
	if strings.Contains(out, code) {
		t.Fatalf("the code reached the agent: %q", out)
	}
	if out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": code}})); isErr {
		t.Fatalf("confirm: %q", out)
	}
	if !f.exposed["cover.roller_shutter_2"] || !f.exposed["cover.roller_shutter_2_2"] || len(f.changes) != 1 {
		t.Fatalf("after the code: %v %v", f.exposed, f.changes)
	}
	if c := f.changes[0]; c["assistants"].([]any)[0] != "conversation" || len(c["entity_ids"].([]any)) != 2 {
		t.Errorf("the call: %v (garage was already exposed)", c)
	}
	if out, _ := text(call(t, h, "tools/call", map[string]any{"name": "freigeben", "arguments": map[string]any{"ids": "cover.roller_shutter_2"}})); !strings.HasPrefix(out, "Nichts zu tun") || len(*sent) != 1 {
		t.Errorf("exposed again: %q", out)
	}
	if out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "freigeben", "arguments": map[string]any{"ids": "cover.weg,cover.roller_shutter_2"}})); !isErr || !strings.Contains(out, "cover.weg") || len(*sent) != 1 {
		t.Errorf("an unknown entity was drafted: %q", out)
	}
	_, code = draftCode(t, h, sent, "verbergen", map[string]any{"ids": "cover.garage"})
	text(call(t, h, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": code}}))
	if f.exposed["cover.garage"] || !f.exposed["cover.roller_shutter_2"] {
		t.Errorf("verbergen: %v", f.exposed)
	}
	bote := Server(Config{HAURL: ha.URL, Token: "tok"}, "test").Handler()
	if tools, _ := json.Marshal(call(t, bote, "tools/list", map[string]any{})); strings.Contains(string(tools), `"freigeben"`) || !strings.Contains(string(tools), `"automation_schreiben"`) {
		t.Errorf("the Bote's path lists HA's settings: %s", tools)
	}
}

// Name, aliases and area go through config/entity_registry/update, each
// only on the owner's code; HA's marker for the entity's own name stays.
func TestTheWerkstattRenamesAliasesAndPlacesAnEntityWithTheOwnersCode(t *testing.T) {
	ha, f := newFakeSettingsHA(t)
	notify, sent := fakeNotify(t, 200)
	h := Server(Config{HAURL: ha.URL, Token: "tok", Werkstatt: true, Notify: Notify{URL: notify.URL, Token: "k-notify", Person: "martin"}}, "test").Handler()
	for _, c := range []struct {
		tool string
		args map[string]any
		says string
		key  string
		want any
	}{
		{"umbenennen", map[string]any{"id": "cover.roller_shutter_2_2", "name": "Wohnzimmer Jalousie"}, "„Jalousie Wohnzimmer“ (cover.roller_shutter_2_2) heißt dann „Wohnzimmer Jalousie“.", "name", "Wohnzimmer Jalousie"},
		{"alias", map[string]any{"id": "cover.roller_shutter_2_2", "aliase": "Rollo, Rollladen"}, "hört dann auch auf: „Rollo“ und „Rollladen“.", "aliases", []any{nil, "Rollo", "Rollladen"}},
		{"bereich", map[string]any{"id": "cover.roller_shutter_2_2", "bereich": "wohnzimmer"}, "gehört dann zum Bereich Wohnzimmer.", "area_id", "wohnzimmer"},
	} {
		n := len(f.changes)
		msg, code := draftCode(t, h, sent, c.tool, c.args)
		if !strings.Contains(msg, c.says) || len(f.changes) != n {
			t.Errorf("%s: %q, changed before the code: %v", c.tool, msg, len(f.changes) != n)
		}
		if out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": code}})); isErr {
			t.Fatalf("%s: %q", c.tool, out)
		}
		got, _ := json.Marshal(f.reg["cover.roller_shutter_2_2"][c.key])
		want, _ := json.Marshal(c.want)
		if string(got) != string(want) {
			t.Errorf("%s: %s = %s, want %s", c.tool, c.key, got, want)
		}
	}
	if out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "bereich", "arguments": map[string]any{"id": "cover.garage", "bereich": "Keller"}})); !isErr || !strings.Contains(out, "Wohnzimmer, Küche") {
		t.Errorf("an unknown area: %q", out)
	}
}

// draftCode calls a drafting tool and returns the owner's message and its code.
func draftCode(t *testing.T, h http.Handler, sent *[]map[string]string, tool string, args map[string]any) (string, string) {
	t.Helper()
	before := len(*sent)
	out, isErr := text(call(t, h, "tools/call", map[string]any{"name": tool, "arguments": args}))
	if isErr || len(*sent) != before+1 {
		t.Fatalf("%s: no code sent: %q", tool, out)
	}
	msg := (*sent)[len(*sent)-1]["text"]
	return msg, regexp.MustCompile(`Code (\d{4})`).FindStringSubmatch(msg)[1]
}
