package inbox

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/state"
)

// ADR 0037 §9: the kernel holds what the skill holds — Home Assistant's
// monthly release, an image that brought a step back — whatever the
// Operator files as routine. Ablauf L-84
func TestRoutineWhyHoldsAMonthlyReleaseAndAStepBack(t *testing.T) {
	now := time.Date(2026, 12, 6, 5, 30, 0, 0, time.UTC)
	const third = "ghcr.io/immich-app/immich-server:release"
	seenAt(t, d2, now.Add(-73*time.Hour))
	st := &state.State{Services: map[string]*state.Service{"immich": {Name: "immich", Contract: state.Contract{Title: "Immich", Updates: state.ImageRule{Image: "IMAGE", Auto: "patch"}}}}}
	p := routineProposal(third)
	p.Changes[0].OldVersion, p.Changes[0].NewVersion = "2026.11.3", "2026.12.0"
	if why := routineWhy(st, p, "", now); !strings.Contains(why, "Immich 2026.12.0 ist eine neue Version, keine Fehlerbehebung von 2026.11.3") {
		t.Fatalf("a monthly release passed: %q", why)
	}
	p.Changes[0].NewVersion = "2026.11.4"
	if why := routineWhy(st, p, "", now); why != "" {
		t.Fatalf("a patch step: %q", why)
	}
	home := t.TempDir()
	os.WriteFile(filepath.Join(home, "rueckschritte.json"), []byte(`{"`+third+"@"+d2+`":{"why":"Meross LAN antwortet nicht"}}`), 0o644)
	if why := routineWhy(st, p, home, now); !strings.Contains(why, "brachte einen Rückschritt (Meross LAN antwortet nicht)") {
		t.Fatalf("a step back passed: %q", why)
	}
}

func TestFloatingAndPatchOnly(t *testing.T) {
	for img, want := range map[string]bool{"ghcr.io/home-assistant/home-assistant:stable@sha256:1": true, "docker.io/x/y:latest": true, "localhost:5000/x/y": true,
		"ghcr.io/x/y:v2.5.0@sha256:1": false, "docker.io/x/y:2026.11.3": false, "ubuntu:22.04": false, "ubuntu": true} {
		if Floating(img) != want {
			t.Errorf("Floating(%s) != %v", img, want)
		}
	}
	st := &state.State{Services: map[string]*state.Service{"ha": {Contract: state.Contract{Updates: state.ImageRule{Image: "HA_IMAGE", Auto: "patch"}}}, "x": {}}}
	for _, c := range []struct {
		svc, key, old, new string
		ok                 bool
	}{{"ha", "HA_IMAGE", "2026.11.3", "2026.11.4", true}, {"ha", "HA_IMAGE", "2026.11.3", "2026.12.0", false}, {"ha", "HA_IMAGE", "2026.11.0", "2026.12.1", false},
		{"ha", "HA_IMAGE", "", "", false}, {"ha", "MATTER_IMAGE", "1.0", "2.0", true}, {"x", "IMAGE", "1", "2", true}} {
		if got := PatchOnly(st, c.svc, c.key, c.old, c.new) == ""; got != c.ok {
			t.Errorf("%s %s %s → %s: %v", c.svc, c.key, c.old, c.new, got)
		}
	}
}
