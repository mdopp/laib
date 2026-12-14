package automat

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
)

// fakeAssist is Home Assistant for sprich: /api/states, and over its WebSocket
// conversation/agent/homeassistant/debug answering with debug (as core's
// default_agent.async_debug_recognize shapes it); every other path is recorded,
// so a test sees a service call that must not happen.
func fakeAssist(t *testing.T, debug any) (*httptest.Server, *[]map[string]any, *[]string) {
	var mu sync.Mutex
	var cmds []map[string]any
	var other []string
	ws := fakeWS(t, "tok", func(m map[string]any) any {
		mu.Lock()
		defer mu.Unlock()
		cmds = append(cmds, m)
		if m["type"] != "conversation/agent/homeassistant/debug" {
			return nil
		}
		return map[string]any{"results": []any{debug}}
	})
	mux := http.NewServeMux()
	mux.Handle("/api/websocket", ws.Config.Handler)
	mux.HandleFunc("/api/states", func(w http.ResponseWriter, r *http.Request) {
		json.NewEncoder(w).Encode([]map[string]any{
			{"entity_id": "light.flur", "state": "off", "attributes": map[string]any{"friendly_name": "Flur Licht"}},
			{"entity_id": "light.kueche", "state": "off", "attributes": map[string]any{"friendly_name": "Küche Licht"}},
		})
	})
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		other = append(other, r.Method+" "+r.URL.Path)
		mu.Unlock()
		w.Write([]byte("[]"))
	})
	s := httptest.NewServer(mux)
	t.Cleanup(s.Close)
	return s, &cmds, &other
}

func sprichMit(t *testing.T, debug any, args map[string]any) (string, bool, []map[string]any, []string) {
	t.Helper()
	ha, cmds, other := fakeAssist(t, debug)
	h := Server(Config{HAURL: ha.URL, Token: "tok", Werkstatt: true}, "test").Handler()
	out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "sprich", "arguments": args}))
	return out, isErr, *cmds, *other
}

// Ablauf L-187 (owner 2026-12-14, audit Q2 A): a sentence for the voice, tried
// without switching. The Automat asks HA's Assist debug which intent and which
// devices it would hit, says so in German, and calls no service at all.
func TestSprichSaysTheIntentAndTheDevicesAndSwitchesNothing(t *testing.T) {
	debug := map[string]any{"match": true, "source": "builtin", "intent": map[string]any{"name": "HassTurnOn"},
		"slots": map[string]any{"name": "Flur Licht"}, "sentence_template": "[schalte] {name} an",
		"targets":         map[string]any{"light.flur": map[string]any{"matched": true}, "light.kueche": map[string]any{"matched": false}},
		"unmatched_slots": map[string]any{}}
	out, isErr, cmds, other := sprichMit(t, debug, map[string]any{"satz": "Schalte das Flur Licht an", "sprache": "de"})
	if isErr || !strings.HasPrefix(out, "Nur geprüft, nichts geschaltet.") || !strings.Contains(out, "Erkannt: HassTurnOn (eingebauter Satz „[schalte] {name} an“)") ||
		!strings.Contains(out, "Träfe: light.flur (Flur Licht)") || !strings.Contains(out, "nicht getroffen: light.kueche (Küche Licht)") ||
		!strings.Contains(out, "eingebaute Sprachagent") {
		t.Fatalf("answer: %q", out)
	}
	var debugCmd map[string]any
	for _, c := range cmds {
		if c["type"] == "conversation/agent/homeassistant/debug" {
			debugCmd = c
		} else if c["type"] != nil {
			t.Fatalf("a WebSocket command besides the debug: %v", c)
		}
	}
	if s, _ := debugCmd["sentences"].([]any); len(s) != 1 || s[0] != "Schalte das Flur Licht an" || debugCmd["language"] != "de" {
		t.Fatalf("the debug command: %v", debugCmd)
	}
	if len(other) != 0 {
		t.Fatalf("sprich touched HA beyond reading: %v", other)
	}
}

// Ablauf L-187: a sentence HA does not understand, one an automation's sentence
// trigger catches, and one with a name HA did not find, each said as it is.
func TestSprichSaysNoIntentTriggerAndUnmatched(t *testing.T) {
	out, isErr, _, other := sprichMit(t, nil, map[string]any{"satz": "Mach mal irgendwas"})
	if isErr || !strings.Contains(out, "versteht den Satz nicht (kein Intent)") || len(other) != 0 {
		t.Fatalf("no intent: %q %v", out, other)
	}
	out, _, cmds, other := sprichMit(t, map[string]any{"match": true, "source": "trigger", "sentence_template": "gute nacht"}, map[string]any{"satz": "Gute Nacht"})
	if !strings.Contains(out, "löst die Automation mit dem Satz „gute nacht“ aus (sie liefe dann; hier lief sie nicht)") || len(other) != 0 {
		t.Fatalf("trigger: %q %v", out, other)
	}
	for _, c := range cmds {
		if _, ok := c["language"]; ok {
			t.Fatalf("no sprache: HA's own language, not one the Automat picks: %v", c)
		}
	}
	out, _, _, _ = sprichMit(t, map[string]any{"match": false, "source": "builtin", "intent": map[string]any{"name": "HassTurnOn"},
		"targets": map[string]any{}, "unmatched_slots": map[string]any{"name": "Wohnzimmerlampe"}}, map[string]any{"satz": "Schalte die Wohnzimmerlampe an"})
	if !strings.Contains(out, "Träfe: kein Gerät") || !strings.Contains(out, "offen (nicht gefunden): name „Wohnzimmerlampe“") ||
		!strings.Contains(out, "So würde Home Assistant den Satz nicht ausführen") {
		t.Fatalf("unmatched: %q", out)
	}
	if out, isErr, _, _ := sprichMit(t, nil, map[string]any{"satz": "  "}); !isErr {
		t.Fatalf("an empty sentence: %q", out)
	}
}

// The Bote's path does not carry it: the Werkstatt's tool, beside HA's settings.
func TestSprichIsTheWerkstattsOnly(t *testing.T) {
	ha, _, _ := fakeAssist(t, nil)
	bote := Server(Config{HAURL: ha.URL, Token: "tok"}, "test")
	for _, tl := range bote.Tools {
		if tl.Name == "sprich" {
			t.Fatal("sprich on the Bote's path")
		}
	}
}
