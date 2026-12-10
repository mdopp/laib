package state

import (
	"encoding/json"
	"os"
	"strings"
	"testing"

	"gopkg.in/yaml.v3"
)

// ADR 0041: llama's entries describe its presets. Every preset the template
// ships passes them as a preset of the box would, so the box can restate any
// of them in its own values (another quant, another window), and a preset
// the box adds needs no field the template does not have.
func TestEveryShippedPresetIsAValidBoxPreset(t *testing.T) {
	var c Contract
	b, _ := os.ReadFile("../../templates/llama/laib.yml")
	if err := yaml.Unmarshal(b, &c); err != nil {
		t.Fatal(err)
	}
	var presets struct{ Presets []map[string]any }
	b, _ = os.ReadFile("../../templates/llama/presets.json")
	if err := json.Unmarshal(b, &presets); err != nil || len(presets.Presets) < 5 {
		t.Fatalf("%v %d", err, len(presets.Presets))
	}
	svc := &Service{Name: "llama", Contract: c, Values: map[string]Value{"IMAGE": {Literal: "x"}, "PRESET_LEER": {}}}
	for _, p := range presets.Presets {
		v, _ := json.Marshal(p)
		svc.Values[EntryKey("PRESET_", p["alias"].(string))] = Value{Literal: string(v)}
	}
	if err := svc.checkEntries(); err != nil {
		t.Errorf("a shipped preset is no valid box preset:\n%v", err)
	}
	svc.Values["PRESET_X"] = Value{Literal: `{"alias":"x","label":"X\nmodel-draft = /etc/passwd","repo":"a/b","file":"x.gguf","ctx":65536}`}
	if err := svc.checkEntries(); err == nil || !strings.Contains(err.Error(), "label muss text sein") {
		t.Errorf("a line break would write its own line into presets.ini: %v", err)
	}
}
