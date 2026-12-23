package automat

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"regexp"
	"slices"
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
	devices []map[string]any          // the device registry
	voices  []map[string]string       // Assist's pipelines; "p1" is preferred
	selects map[string]string         // a satellite's chosen assistant
	changes []map[string]any          // the commands that changed something
}

func newFakeSettingsHA(t *testing.T) (*httptest.Server, *fakeSettingsHA) {
	f := &fakeSettingsHA{exposed: map[string]bool{"cover.garage": true}, reg: map[string]map[string]any{}}
	for id, name := range map[string]string{"cover.roller_shutter_2": "Jalousie Küche", "cover.roller_shutter_2_2": "Jalousie Wohnzimmer", "cover.garage": "Garagentor"} {
		f.reg[id] = map[string]any{"entity_id": id, "name": nil, "original_name": name, "aliases": []any{nil}, "area_id": nil}
	}
	// the owner's speaker of 2026-12-23: no name of its own, its own room Küche, its device in the Kinderzimmer
	f.reg["media_player.nest"] = map[string]any{"entity_id": "media_player.nest", "name": nil, "original_name": nil, "device_id": "d1", "area_id": "kueche"}
	f.reg["sensor.nest_wlan"] = map[string]any{"entity_id": "sensor.nest_wlan", "name": nil, "original_name": "WLAN", "device_id": "d1", "area_id": nil}
	f.devices = []map[string]any{{"id": "d0", "name": "Anderes", "name_by_user": nil, "area_id": nil}, {"id": "d1", "name": "Nest", "name_by_user": nil, "area_id": "kinderzimmer"}}
	f.voices = []map[string]string{{"id": "p1", "name": "Homes"}, {"id": "p2", "name": "Alt"}, {"id": "p3", "name": "Küche"}}
	f.selects = map[string]string{"select.voice_assistent": "Küche"}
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
		case "config/device_registry/list":
			return f.devices
		case "config/device_registry/update":
			for _, d := range f.devices {
				if d["id"] == m["device_id"] {
					d["area_id"] = m["area_id"]
				}
			}
			f.changes = append(f.changes, m)
			return map[string]any{}
		case "assist_pipeline/pipeline/list":
			return map[string]any{"pipelines": f.voices, "preferred_pipeline": "p1"}
		case "assist_pipeline/pipeline/delete":
			f.voices = slices.DeleteFunc(f.voices, func(v map[string]string) bool { return v["id"] == m["pipeline_id"] })
			f.changes = append(f.changes, m)
			return nil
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
		for id, state := range f.selects {
			out = append(out, map[string]any{"entity_id": id, "state": state, "attributes": map[string]any{}})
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

// HA files a repair for an entity that has a room but no name of its own
// (entity_own_area_without_own_name, the owner's six speakers, 2026-12-23):
// such an entity stands for its device, so the device moves and the entity's
// own room goes, with one code. An entity with its own name moves alone.
func TestTheRoomGoesToTheDeviceAnEntityStandsFor(t *testing.T) {
	ha, f := newFakeSettingsHA(t)
	notify, sent := fakeNotify(t, 200)
	h := Server(Config{HAURL: ha.URL, Token: "tok", Werkstatt: true, Notify: Notify{URL: notify.URL, Token: "k-notify", Person: "martin"}}, "test").Handler()
	confirm := func(code string) {
		t.Helper()
		if out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": code}})); isErr {
			t.Fatalf("confirm: %q", out)
		}
	}
	msg, code := draftCode(t, h, sent, "bereich", map[string]any{"id": "media_player.nest", "bereich": "Wohnzimmer"})
	if !strings.Contains(msg, "Das Gerät „Nest“ (media_player.nest) gehört dann zum Bereich Wohnzimmer.") || len(f.changes) != 0 {
		t.Errorf("draft: %q, changes %v", msg, f.changes)
	}
	confirm(code)
	if f.devices[1]["area_id"] != "wohnzimmer" || f.reg["media_player.nest"]["area_id"] != nil || f.devices[0]["area_id"] != nil {
		t.Errorf("after the code: %v %v", f.devices, f.reg["media_player.nest"])
	}
	_, code = draftCode(t, h, sent, "bereich", map[string]any{"id": "media_player.nest", "bereich": "kueche"})
	n := len(f.changes)
	confirm(code)
	if f.devices[1]["area_id"] != "kueche" || len(f.changes) != n+1 {
		t.Errorf("without a room of its own only the device changes: %v", f.changes[n:])
	}
	msg, code = draftCode(t, h, sent, "bereich", map[string]any{"id": "sensor.nest_wlan", "bereich": "Wohnzimmer"})
	confirm(code)
	if !strings.Contains(msg, "„WLAN“ (sensor.nest_wlan) gehört dann") || f.reg["sensor.nest_wlan"]["area_id"] != "wohnzimmer" || f.devices[1]["area_id"] != "kueche" {
		t.Errorf("an entity with its own name moves alone: %q %v", msg, f.devices)
	}
	msg, code = draftCode(t, h, sent, "bereich", map[string]any{"id": "sensor.nest_wlan"})
	confirm(code)
	if !strings.Contains(msg, "es gilt der Raum seines Geräts") || f.reg["sensor.nest_wlan"]["area_id"] != nil {
		t.Errorf("no room of its own: %q", msg)
	}
}

// A voice assistant left over goes on the owner's code; the preferred one, one a device uses and an unknown one never.
func TestTheWerkstattDeletesOnlyAnUnusedVoiceAssistant(t *testing.T) {
	ha, f := newFakeSettingsHA(t)
	notify, sent := fakeNotify(t, 200)
	h := Server(Config{HAURL: ha.URL, Token: "tok", Werkstatt: true, Notify: Notify{URL: notify.URL, Token: "k-notify", Person: "martin"}}, "test").Handler()
	for name, says := range map[string]string{"Homes": "bevorzugte", "Küche": "select.voice_assistent", "Weg": "Homes, Alt, Küche"} {
		if out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "assistent_loeschen", "arguments": map[string]any{"name": name}})); !isErr || !strings.Contains(out, says) || len(*sent) != 0 {
			t.Errorf("%s: %q", name, out)
		}
	}
	msg, code := draftCode(t, h, sent, "assistent_loeschen", map[string]any{"name": "Alt"})
	if !strings.Contains(msg, "„Alt“ wird gelöscht und lässt sich nicht zurückholen") || len(f.voices) != 3 {
		t.Errorf("draft: %q %v", msg, f.voices)
	}
	if out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": code}})); isErr || len(f.voices) != 2 || f.voices[1]["name"] != "Küche" {
		t.Errorf("after the code: %q %v", out, f.voices)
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
