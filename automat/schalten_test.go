package automat

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
)

// fakeSwitchHA answers /api/states with a light, a cover and a lock, and records each service call.
func fakeSwitchHA(t *testing.T) (*httptest.Server, func() []map[string]any) {
	var mu sync.Mutex
	var calls []map[string]any
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer tok" {
			w.WriteHeader(401)
			return
		}
		switch {
		case r.URL.Path == "/api/states":
			json.NewEncoder(w).Encode([]map[string]any{
				{"entity_id": "light.flur", "state": "off", "attributes": map[string]any{"friendly_name": "Flurlicht"}},
				{"entity_id": "cover.kueche", "state": "open", "attributes": map[string]any{"friendly_name": "Jalousie Küche"}},
				{"entity_id": "lock.haustuer", "state": "locked", "attributes": map[string]any{"friendly_name": "Haustür"}}})
		case strings.HasPrefix(r.URL.Path, "/api/services/") && r.Method == "POST":
			var b map[string]any
			json.NewDecoder(r.Body).Decode(&b)
			mu.Lock()
			calls = append(calls, map[string]any{"path": r.URL.Path, "data": b})
			mu.Unlock()
			w.Write([]byte("[]"))
		default:
			w.WriteHeader(404)
		}
	}))
	t.Cleanup(s.Close)
	return s, func() []map[string]any { mu.Lock(); defer mu.Unlock(); return append([]map[string]any(nil), calls...) }
}

// Ablauf L-189, laib#1565 (the owner, „2 ja“): the Werkstatt switches a light, its colour or a cover
// directly, each switch only with the owner's code on Signal, as an automation's change: the draft says
// in plain German what will happen, the code never reaches the agent, and Home Assistant changes on
// the code only. Only lights, switches and covers; an argument that does not fit is refused, not
// dropped. The Bote's path does not carry the tool.
func TestTheWerkstattSwitchesADeviceOnlyWithTheOwnersCode(t *testing.T) {
	ha, calls := fakeSwitchHA(t)
	notify, sent := fakeNotify(t, 200)
	h := Server(Config{HAURL: ha.URL, Token: "tok", Werkstatt: true, Notify: Notify{URL: notify.URL, Token: "k-notify", Person: "martin"}}, "test").Handler()

	msg, code := draftCode(t, h, sent, "geraet_schalten", map[string]any{"id": "light.flur", "aktion": "an", "helligkeit": 40, "farbe": "255, 0, 0"})
	if !strings.Contains(msg, "Flurlicht (light.flur) einschalten (Helligkeit 40 %, Farbe 255,0,0), jetzt off.") {
		t.Errorf("the owner's message: %q", msg)
	}
	if len(calls()) != 0 {
		t.Fatal("switched before the code")
	}
	if out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": code}})); isErr || !strings.Contains(out, "geschaltet: Flurlicht") {
		t.Fatalf("confirm: %q", out)
	}
	got := calls()
	if len(got) != 1 || got[0]["path"] != "/api/services/light/turn_on" {
		t.Fatalf("the call: %v", got)
	}
	if b, _ := json.Marshal(got[0]["data"]); string(b) != `{"brightness_pct":40,"entity_id":"light.flur","rgb_color":[255,0,0]}` {
		t.Errorf("the data: %s", b)
	}
	// the same code twice does nothing: a code is one switch
	if _, isErr := text(call(t, h, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": code}})); !isErr || len(calls()) != 1 {
		t.Error("a code switched twice")
	}

	msg, code = draftCode(t, h, sent, "geraet_schalten", map[string]any{"id": "cover.kueche", "aktion": "position", "position": "30"})
	if !strings.Contains(msg, "Jalousie Küche (cover.kueche) stellen (auf 30 % offen)") {
		t.Errorf("the cover's message: %q", msg)
	}
	text(call(t, h, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": code}}))
	if got := calls(); len(got) != 2 || got[1]["path"] != "/api/services/cover/set_cover_position" || got[1]["data"].(map[string]any)["position"] != float64(30) {
		t.Errorf("the cover's call: %v", got)
	}

	before := len(*sent)
	for _, c := range []struct {
		args map[string]any
		says string
	}{
		{map[string]any{"id": "lock.haustuer", "aktion": "an"}, "nur Licht, Schalter und Rollos"},
		{map[string]any{"id": "light.keller", "aktion": "an"}, "gibt es in Home Assistant nicht"},
		{map[string]any{"id": "light.flur", "aktion": "oeffnen"}, "an, aus, umschalten"},
		{map[string]any{"id": "light.flur", "aktion": "an", "helligkeit": 140}, "nicht zwischen 0 und 100"},
		{map[string]any{"id": "light.flur", "aktion": "aus", "farbe": "red"}, "nur mit einem Licht und aktion an"},
		{map[string]any{"id": "light.flur", "aktion": "an", "farbe": "red", "kelvin": 3000}, "nicht beides"},
		{map[string]any{"id": "light.flur", "aktion": "an", "farbe": "300,0,0"}, "0 bis 255"},
		{map[string]any{"id": "cover.kueche", "aktion": "position"}, "gehört zu aktion position"},
		{map[string]any{"id": "light.flur; rm", "aktion": "an"}, "eine entity_id"},
	} {
		if out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "geraet_schalten", "arguments": c.args})); !isErr || !strings.Contains(out, c.says) {
			t.Errorf("%v: %q, want refused with %q", c.args, out, c.says)
		}
	}
	if len(*sent) != before || len(calls()) != 2 {
		t.Errorf("a refused switch sent a code or switched: %d codes, %d calls", len(*sent)-before, len(calls()))
	}

	bote := Server(Config{HAURL: ha.URL, Token: "tok"}, "test").Handler()
	if tools, _ := json.Marshal(call(t, bote, "tools/list", map[string]any{})); strings.Contains(string(tools), `"geraet_schalten"`) {
		t.Error("the Bote's path lists geraet_schalten")
	}
}
