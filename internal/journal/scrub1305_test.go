package journal

import (
	"encoding/json"
	"strings"
	"testing"
)

// fake Z-Wave keys, made up for the test: 32 hex characters each
var zwaveKeys1305 = map[string]string{
	"s0_legacy_key":                   strings.Repeat("a0", 16),
	"s2_access_control_key":           strings.Repeat("b1", 16),
	"s2_authenticated_key":            strings.Repeat("c2", 16),
	"s2_unauthenticated_key":          strings.Repeat("d3", 16),
	"lr_s2_access_control_key":        strings.Repeat("e4", 16),
	"lr_s2_authenticated_key":         strings.Repeat("f5", 16),
	"Network_Key":                     "short1",
	"api_key":                         "k9",
	"client_secret":                   "cs7",
	"Password":                        "pw",
	"private_key":                     "pk8",
	"access_token":                    "tok5",
	"pin_hash":                        "ph3",
	"secret_count_number_not_a_value": "12",
}

// 2026-11-29 (#1305): laib read of HA's .storage/core.config_entries showed
// the zwave_js entry's S0/S2 keys in clear, a short secret of the box
// turned plain area ids into placeholders, and "save_password": true came
// back as unquoted [geschwärzt], which is no JSON.
func TestScrubRedactsJSONByKeyNameAndKeepsJSON(t *testing.T) {
	data := map[string]any{"host": "core-zwave-js", "url": "ws://localhost:3000"}
	for k, v := range zwaveKeys1305 {
		data[k] = v
	}
	entries := map[string]any{"version": 1, "key": "core.config_entries", "data": map[string]any{"entries": []any{
		map[string]any{"domain": "zwave_js", "title": "Z-Wave", "data": data, "options": map[string]any{"nested": map[string]any{"S2_Authenticated_Key": "x1"}}},
		map[string]any{"domain": "mqtt", "data": map[string]any{"save_password": true, "token_expires": 1733000000, "password": nil}},
	}}}
	areas := map[string]any{"data": map[string]any{"areas": []any{
		map[string]any{"area_id": "wahlkreis", "name": "Wahl"},
		map[string]any{"area_id": "wohnzimmer_oben", "floor_id": "oben-links"},
	}}}
	known := map[string]string{"ABSTIMMUNG_EINLADUNG": "wahl", "SHORT_TOO": "oben"}
	for name, v := range map[string]any{"config_entries": entries, "area_registry": areas} {
		for _, indent := range []string{"", "  "} {
			b, _ := json.MarshalIndent(v, "", indent)
			if indent == "" {
				b, _ = json.Marshal(v)
			}
			out := Scrub(string(b), known)
			var back map[string]any
			if err := json.Unmarshal([]byte(out), &back); err != nil {
				t.Fatalf("%s (indent %q): the scrubbed file is no JSON: %v\n%s", name, indent, err, out)
			}
			for k, val := range zwaveKeys1305 {
				if k == "secret_count_number_not_a_value" {
					continue
				}
				if strings.Contains(out, `"`+val+`"`) {
					t.Errorf("%s: %s's value came through", name, k)
				}
			}
			for _, keep := range []string{`"wahlkreis"`, `"wohnzimmer_oben"`, `"oben-links"`, `"Wahl"`, "core.config_entries", "ws://localhost:3000", `"save_password": true`, `"password": null`} {
				if name == "area_registry" && !strings.Contains(keep, "wahl") && !strings.Contains(keep, "oben") && keep != `"Wahl"` {
					continue
				}
				if name == "config_entries" && (strings.Contains(keep, "wahl") || strings.Contains(keep, "oben") || keep == `"Wahl"`) {
					continue
				}
				if indent == "" {
					keep = strings.ReplaceAll(keep, ": ", ":")
				}
				if !strings.Contains(out, keep) {
					t.Errorf("%s (indent %q): %s was changed:\n%s", name, indent, keep, out)
				}
			}
			if name == "config_entries" && strings.Contains(out, "x1") {
				t.Errorf("a nested key of another case came through:\n%s", out)
			}
		}
	}
}

// A short secret still goes where it stands alone, and a placeholder a
// template wrote stays.
func TestScrubShortSecretAloneAndPlaceholder(t *testing.T) {
	out := Scrub(`{"word": "wahl", "line": "die Einladung: wahl.", "token": "${secret:X}"}`, map[string]string{"ABSTIMMUNG_EINLADUNG": "wahl"})
	if strings.Count(out, "${secret:ABSTIMMUNG_EINLADUNG}") != 2 || !strings.Contains(out, `"token": "${secret:X}"`) {
		t.Fatalf("short secret or placeholder:\n%s", out)
	}
}
