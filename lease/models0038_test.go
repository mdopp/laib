package lease

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

// ADR 0038 (owner 2026-12-05): a card of the Auftragsbrett may work on any
// model llama offers. The catalogue is the one list Homes and the board's
// door read: each preset with its label, short name and window, and the
// window a lease for it opens — so „teilt die Grafikkarte mit der Sprache“
// and „Sprache solange langsamer“ come from presets.json, not from a list
// in Homes.
func TestTheCatalogueSaysWhatEachPresetDoesToTheCard(t *testing.T) {
	router := router42(t)
	cfg := config42(t, router.URL)
	cfg.Household = "qwen3.6-35b-a3b"
	cfg.Presets = []Preset{
		{Alias: "gemma-4-e4b", Label: "Gemma 4 E4B", Ctx: 32768},
		{Alias: "gemma-4-12b", Label: "Gemma 4 12B", Short: "Gemma 12B", Ctx: 131072},
		{Alias: "qwen3.6-35b-a3b", Label: "Qwen 3.6 35B-A3B", Short: "Qwen 3.6", Ctx: 131072},
	}
	s, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	srv := httptest.NewServer(s.Handler())
	t.Cleanup(srv.Close)
	resp, err := http.Get(srv.URL + "/v1/models")
	if err != nil {
		t.Fatal(err)
	}
	var listing struct {
		Data []struct {
			ID        string `json:"id"`
			Label     string `json:"label"`
			Short     string `json:"short"`
			Ctx       int    `json:"ctx"`
			Household bool   `json:"household"`
			Window    *struct {
				Name  string   `json:"name"`
				Voice string   `json:"voice"`
				Stops []string `json:"stops"`
			} `json:"window"`
		} `json:"data"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&listing); err != nil || len(listing.Data) != 3 {
		t.Fatalf("catalogue %+v %v", listing, err)
	}
	house, e4b, g12 := listing.Data[0], listing.Data[1], listing.Data[2]
	if house.ID != "qwen3.6-35b-a3b" || !house.Household || house.Window != nil || house.Short != "Qwen 3.6" || house.Ctx != 131072 {
		t.Errorf("the household's preset answers without a lease: %+v", house)
	}
	if e4b.Short != "Gemma 4 E4B" || e4b.Label != "Gemma 4 E4B" || e4b.Household {
		t.Errorf("a preset without a short name has its label: %+v", e4b)
	}
	if g12.Window == nil || g12.Window.Name != "shared" || g12.Window.Voice != "gpu" || len(g12.Window.Stops) != 0 {
		t.Errorf("gemma-4-12b opens the narrowest window, shared, beside the voice: %+v", g12.Window)
	}
	// a preset only the full window allows stops the voice's Whisper and puts it on the CPU
	cfg.Presets = append(cfg.Presets, Preset{Alias: "qwen4-35b-a3b", Label: "Qwen 4 35B-A3B (Test)", Short: "Qwen 4", Ctx: 32768})
	s2, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	m := map[string]any{}
	s2.describe(m, "qwen4-35b-a3b")
	w, _ := m["window"].(map[string]any)
	if w["name"] != "full" || w["voice"] != "cpu" || len(w["stops"].([]string)) != 2 || m["short"] != "Qwen 4" {
		t.Errorf("qwen4 opens full: %v", m)
	}
}
