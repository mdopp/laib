package registry

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/diag"
	"github.com/mdopp/laib/internal/state"
)

// ADR 0037 §9, field bug 2026-12-03: Home Assistant's monthly 2026.12.0 is a
// card, never a routine (the template's updates.auto: patch), its 2026.11.4
// may apply itself after its soak; an image that once brought a step back
// never applies itself again and says so; the soak counts from the later of
// first seen and the upstream's release. Ablauf L-84, L-87
func TestReadyHoldsAMonthlyReleaseAndAStepBack(t *testing.T) {
	home := t.TempDir()
	st := &state.State{Services: map[string]*state.Service{"home-assistant": {Name: "home-assistant",
		Values:   map[string]state.Value{"HA_INSTALL": {Literal: "update.meross_lan_update=v6.0.2"}},
		Contract: state.Contract{Title: "Home Assistant", Updates: state.ImageRule{Image: "HA_IMAGE", Auto: "patch", Extensions: "HA_INSTALL"}}}}}
	const img = "ghcr.io/home-assistant/home-assistant"
	row := func(old, new, digest string) []ImageUpdate {
		return []ImageUpdate{{Service: "home-assistant", Key: "HA_IMAGE", Image: img, Current: "stable", Digest: digest, OldVersion: old, NewVersion: new}}
	}
	seen := time.Now().Add(-time.Hour)
	diag.SeeBehind(home, seen, map[string]string{"home-assistant HA_IMAGE": "sha256:c9"})

	ups := row("2026.11.3", "2026.12.0", "sha256:c9")
	ready(home, st, ups)
	if ups[0].Ready == "" || !strings.Contains(ups[0].Hold, "Home Assistant 2026.12.0 ist eine neue Version") || ups[0].Install != "update.meross_lan_update=v6.0.2" {
		t.Fatalf("the monthly release: %+v", ups[0])
	}
	for _, step := range [][2]string{{"2026.11.3", "2026.12.1"}, {"2026.11.3", ""}, {"2026.11.3", "2026.11.3"}} {
		ups := row(step[0], step[1], "sha256:c9")
		if ready(home, st, ups); ups[0].Hold == "" {
			t.Errorf("%s → %s applied itself", step[0], step[1])
		}
	}
	ups = row("2026.11.3", "2026.11.4", "sha256:c9")
	ready(home, st, ups)
	if want := seen.Add(72 * time.Hour).UTC().Format(time.RFC3339); ups[0].Hold != "" || ups[0].Ready != want {
		t.Fatalf("a patch step waits its soak from first seen: %+v, want %s", ups[0], want)
	}
	released := time.Now().Add(time.Hour).UTC().Truncate(time.Second) // the release later than first seen (a tag that moved before its release)
	diag.SeeReleased(home, map[string][2]string{"home-assistant HA_IMAGE": {"sha256:c9", released.Format(time.RFC3339)}})
	ups = row("2026.11.3", "2026.11.4", "sha256:c9")
	ready(home, st, ups)
	if want := released.Add(72 * time.Hour).Format(time.RFC3339); ups[0].Ready != want {
		t.Fatalf("the soak counts from the later release: %s, want %s", ups[0].Ready, want)
	}

	b, _ := json.Marshal(map[string]any{img + ":stable@sha256:c9": map[string]any{"at": time.Now(), "teile": []string{"meross_lan"}, "why": "Meross LAN (meross_lan) 3 von 3 Entitäten nicht erreichbar"}})
	os.WriteFile(filepath.Join(home, "rueckschritte.json"), b, 0o644)
	ups = row("2026.11.3", "2026.11.4", "sha256:c9")
	ready(home, st, ups)
	if ups[0].Ready != "" || ups[0].BrokeParts[0] != "meross_lan" || !strings.Contains(readyWord(ups[0]), "nie von selbst: brachte einen Rückschritt") {
		t.Fatalf("a step back applied itself again: %+v", ups[0])
	}
	// field bug 2026-12-10: the list files no card, it names who does
	if w := readyWord(ImageUpdate{Digest: "sha256:c9"}); w != " (als Karte der nächtlichen Pflicht versionen: updates.auto ist aus)" {
		t.Fatalf("updates.auto aus: %q", w)
	}
}
