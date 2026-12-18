package inbox

import (
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/state"
	"gopkg.in/yaml.v3"
)

// #1548 (owner 2026-12-11): which secrets a rotation card may name, and
// the words the card carries; the flow from the proposal to the human's
// approve is cmd/laib's rotate1548_test.go.
func rotateState1548() *state.State {
	return &state.State{Services: map[string]*state.Service{
		"mosquitto": {Name: "mosquitto", Contract: state.Contract{Secrets: []state.Secret{
			{Name: "MQTT_PASSWORD", Devices: true, Login: &state.Login{User: "mqtt", Note: "Port 1883: die Geräte melden sich damit an"}},
			{Name: "SCAN_MQTT_PASSWORD", External: true},
		}}},
		"ha": {Name: "ha", Contract: state.Contract{Secrets: []state.Secret{{Name: "MQTT_PASSWORD", External: true}}}},
		"file-share": {Name: "file-share", Contract: state.Contract{Secrets: []state.Secret{
			{Name: "SAMBA_PASSWORD", Devices: true},
			{Name: "HOMES_TOKEN", Mint: "homes"},
		}}},
		"paperless": {Name: "paperless", Contract: state.Contract{Secrets: []state.Secret{
			{Name: "PAPERLESS_DB_PASSWORD", DataBound: true},
			{Name: "PAPERLESS_ADMIN_PASSWORD", DataBound: true, Rotate: true},
		}}},
	}}
}

func TestRotatableIsASecretLaibMakes(t *testing.T) {
	st := rotateState1548()
	for name, want := range map[string]string{"MQTT_PASSWORD": "mosquitto", "PAPERLESS_ADMIN_PASSWORD": "paperless", "SAMBA_PASSWORD": "file-share"} {
		if svc, _, ok := Rotatable(st, name); !ok || svc != want {
			t.Errorf("%s: %s %v, want %s", name, svc, ok, want)
		}
	}
	for _, name := range []string{"SCAN_MQTT_PASSWORD", "HOMES_TOKEN", "NOPE"} { // another's, minted, unknown
		if svc, _, ok := Rotatable(st, name); ok || svc != "" {
			t.Errorf("%s: rotatable (%s)", name, svc)
		}
	}
	if svc, _, ok := Rotatable(st, "PAPERLESS_DB_PASSWORD"); ok || svc != "paperless" { // its data's, no hook
		t.Errorf("a data-bound secret without its hook: %s %v", svc, ok)
	}
	for argv, want := range map[string]bool{
		"secret rotate MQTT_PASSWORD": true, "secret rotate PAPERLESS_ADMIN_PASSWORD": true,
		"secret rotate PAPERLESS_DB_PASSWORD": false, "secret rotate SCAN_MQTT_PASSWORD": false, "secret rotate": false,
		"secret zurueck PAPERLESS_ADMIN_PASSWORD": false, "secret rotate MQTT_PASSWORD now": false, "secrets rotate MQTT_PASSWORD": false,
	} {
		if got := Repairable(st, strings.Fields(argv)); got != want {
			t.Errorf("Repairable(%q) = %v", argv, got)
		}
	}
}

func TestARotationCardSaysWhatRestartsAndWhatDevicesNeed(t *testing.T) {
	st := rotateState1548()
	patch, does, undo, facts, err := rotation(st, "mosquitto/MQTT_PASSWORD")
	if err != nil {
		t.Fatal(err)
	}
	if want := "Das Passwort MQTT_PASSWORD von " + proposal.Named("mosquitto") + " wird erneuert; den neuen Wert erzeugt die Box, niemand bekommt ihn zu sehen"; does != want {
		t.Errorf("does %q", does)
	}
	if want := "Danach starten neu: " + proposal.Named("ha") + ", " + proposal.Named("mosquitto") + "."; facts[0] != want {
		t.Errorf("restarts %q, want %q", facts[0], want)
	}
	if len(facts) != 2 || !strings.HasPrefix(facts[1], "Geräte im Heimnetz (Port 1883: die Geräte melden sich damit an) kennen dann nur das alte") || !strings.Contains(facts[1], "laib recovery-sheet") {
		t.Errorf("devices %q", facts)
	}
	if undo != "Willst du doch das alte zurück: laib repair secret mosquitto gibt ihm den Wert vor der Erneuerung zurück." {
		t.Errorf("undo %q", undo)
	}
	lines := strings.Split(patch, "\n")
	if !strings.HasPrefix(lines[1], "+++ b/repairs/") || !strings.HasSuffix(lines[1], ".md") || lines[5] != "+laib secret rotate MQTT_PASSWORD" || lines[3] != "+# "+does {
		t.Errorf("patch %q", patch)
	}

	_, _, undo, facts, _ = rotation(st, "SAMBA_PASSWORD")
	if len(facts) != 2 || !strings.HasPrefix(facts[1], "Geräte im Heimnetz kennen dann") || !strings.Contains(undo, "laib repair secret file-share") {
		t.Errorf("a device-held secret without a login note: %q %q", facts, undo)
	}
	_, _, undo, facts, _ = rotation(st, "PAPERLESS_ADMIN_PASSWORD")
	if len(facts) != 2 || facts[1] != proposal.Named("paperless")+" übernimmt das neue Passwort selbst; klappt das nicht, bleibt das alte." || undo != "Läuft danach ein Dienst nicht, nimmt die Box von selbst den alten Wert zurück." {
		t.Errorf("rotated inside the app: %q %q", facts, undo)
	}
	for arg, want := range map[string]string{
		"NOPE":                       "kein Geheimnis, das die Box selbst erzeugt",
		"SCAN_MQTT_PASSWORD":         "kein Geheimnis, das die Box selbst erzeugt",
		"paperless/MQTT_PASSWORD":    "paperless nutzt MQTT_PASSWORD nicht (es gehört mosquitto)",
		"mosquit/MQTT_PASSWORD":      "nutzt MQTT_PASSWORD nicht",
		"PAPERLESS_DB_PASSWORD":      "steckt in den Daten von paperless",
		"ha/MQTT_PASSWORD/x":         "kein Geheimnis",
		"file-share/SAMBA_PASSWORDX": "kein Geheimnis",
	} {
		if _, _, _, _, err := rotation(st, arg); err == nil || !strings.Contains(err.Error(), want) {
			t.Errorf("%s: %v, want %q", arg, err, want)
		}
	}
	if _, _, _, _, err := rotation(st, "ha/MQTT_PASSWORD"); err != nil {
		t.Errorf("ha uses MQTT_PASSWORD: %v", err)
	}
}

func TestRotateStandsAlone(t *testing.T) {
	st := rotateState1548()
	words, facts, err := rotating(st, "", "", true, &proposal.Edit{Patch: "x"}, &proposal.Anchor{}, []string{"grund"})
	if err != nil || facts != nil || !slices.Equal(words, []string{"grund"}) {
		t.Errorf("no --rotate changes nothing: %v %v %v", words, facts, err)
	}
	for name, e := range map[string]proposal.Edit{
		"set": {Set: map[string]string{"k": "v"}}, "add": {Add: &proposal.AddService{}}, "grant": {Grant: []proposal.Grant{{}}}, "path": {At: map[string]*yaml.Node{}},
	} {
		if _, _, err := rotating(st, "MQTT_PASSWORD", "", false, &e, &proposal.Anchor{}, nil); err == nil {
			t.Errorf("--rotate with %s", name)
		}
	}
	if _, _, err := rotating(st, "MQTT_PASSWORD", "", true, &proposal.Edit{}, &proposal.Anchor{}, nil); err == nil {
		t.Error("--rotate with --patch")
	}
	if _, _, err := rotating(st, "MQTT_PASSWORD", "GONE", false, &proposal.Edit{}, &proposal.Anchor{}, nil); err == nil {
		t.Error("--rotate with --weg")
	}
	var edit proposal.Edit
	var anchor proposal.Anchor
	words, facts, err = rotating(st, "MQTT_PASSWORD", "", false, &edit, &anchor, nil)
	if err != nil || len(words) != 1 || words[0] != anchor.Does || anchor.Does == "" || anchor.Undo == "" || edit.Patch == "" || len(facts) != 2 {
		t.Errorf("without words the card's own: %v %v %+v %v", words, facts, anchor, err)
	}
	words, _, _ = rotating(st, "MQTT_PASSWORD", "", false, &proposal.Edit{}, &proposal.Anchor{}, []string{"Vom", "Umzug"})
	if !slices.Equal(words, []string{"Vom", "Umzug"}) {
		t.Errorf("the proposer's words stay: %v", words)
	}
	if words, _, err := rotating(st, "NOPE", "", false, &proposal.Edit{}, &proposal.Anchor{}, nil); err == nil || len(words) != 0 {
		t.Errorf("a refused one has no words: %v %v", words, err)
	}
}
