package diag

import (
	"context"
	"encoding/json"
	"fmt"
	"maps"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"

	"github.com/mdopp/laib/internal/apply"
	"github.com/mdopp/laib/internal/sysd"
)

// Behind (#528): since when `laib updates` has seen an image behind its
// channel — a floating tag's or a pin's newer digest, a pinned version's
// patch release — keyed "<service> <KEY>". laib updates writes
// Home/updates.json, diag reads it.
type Behind struct {
	Want  string    `json:"want"`
	Since time.Time `json:"since"`
	Seen  time.Time `json:"seen"` // since when Want is the channel's newest (ADR 0037: a soak counts from here)
	// Released: the upstream's release of Want's version, when laib updates
	// --notes found it; a soak counts from it when it is later (ADR 0037 §9)
	Released time.Time `json:"released,omitzero"`
}

func readBehind(home string) map[string]Behind {
	out := map[string]Behind{}
	b, _ := os.ReadFile(filepath.Join(home, "updates.json"))
	json.Unmarshal(b, &out)
	return out
}

// SeeBehind records what is behind now; a key that stays behind keeps its
// since, even when its channel moved again.
func SeeBehind(home string, now time.Time, want map[string]string) {
	old, out := readBehind(home), map[string]Behind{}
	for k, w := range want {
		out[k] = Behind{Want: w, Since: now, Seen: now}
		if o, ok := old[k]; ok {
			out[k] = Behind{Want: w, Since: o.Since, Seen: now}
			if o.Want == w && !o.Seen.IsZero() {
				out[k] = o
			}
		}
	}
	b, _ := json.Marshal(out)
	os.WriteFile(filepath.Join(home, "updates.json"), b, 0o644)
}

// SeeReleased records the upstream's release of a key's newest digest, as
// --notes read it; another digest than the one behind is left alone.
func SeeReleased(home string, released map[string][2]string) {
	all, changed := readBehind(home), false
	for k, r := range released {
		t, err := time.Parse(time.RFC3339, r[1])
		if b, ok := all[k]; ok && err == nil && b.Want == r[0] && !b.Released.Equal(t) {
			b.Released, changed = t, true
			all[k] = b
		}
	}
	if changed {
		b, _ := json.Marshal(all)
		os.WriteFile(filepath.Join(home, "updates.json"), b, 0o644)
	}
}

// Seen (ADR 0037): the newest digest laib updates found for a service's
// value key, and since when: since laib first saw that very digest, or its
// upstream's release when that is later (§9); "" when none is behind.
func Seen(home, service, key string) (string, time.Time) {
	b := readBehind(home)[service+" "+key]
	if b.Released.After(b.Seen) {
		return b.Want, b.Released
	}
	return b.Want, b.Seen
}

// imageFindings: yellow for an image more than 30 days behind, and for a box
// where nobody keeps the images current — laib-images.timer not running —
// or where podman's own timer runs beside it.
func imageFindings(ctx context.Context, home, only string, now time.Time) (out []Finding) {
	behind := readBehind(home)
	for _, k := range slices.Sorted(maps.Keys(behind)) {
		svc, key, _ := strings.Cut(k, " ")
		if d := now.Sub(behind[k].Since); d > 30*24*time.Hour && (only == "" || only == svc) {
			out = append(out, Finding{Severity: "gelb", Probe: "updates", Service: svc, Detail: fmt.Sprintf("%s liegt seit %d Tagen hinter seinem Kanal (%s)", key, int(d.Hours()/24), behind[k].Want),
				Fix: "laib updates; ein Dienst mit Daten wartet auf den Vorschlag im Eingang, einer ohne auf die Nacht (laib journal --verb updates zeigt eine Rücknahme)"})
		}
	}
	if only != "" {
		return out
	}
	if sysd.Active(ctx, "laib-images.timer") != "active" {
		out = append(out, Finding{Severity: "gelb", Probe: "updates", Detail: "laib-images.timer läuft nicht: niemand hält die Images aktuell (er ersetzt podman-auto-update.timer, #528)", Fix: "laib apply (rendert und startet laib-images.timer)"})
	}
	if sysd.Active(ctx, "podman-auto-update.timer") == "active" {
		out = append(out, Finding{Severity: "gelb", Probe: "updates", Detail: "podman-auto-update.timer läuft neben laib-images.timer: ein zweiter Update-Weg ohne Laibs Sperre, Prüfung und Rücknahme", Fix: "systemctl --user mask --now podman-auto-update.timer (install-box.sh --box-config)"})
	}
	return out
}

// storageFinding (#1071): what podman's images take, as info. Sizes count a
// layer two images share in both, so the sums are upper bounds; an image
// without a container may still be one a stopped unit names, which the
// nightly run keeps.
func storageFinding(ctx context.Context) []Finding {
	imgs, err := apply.StoredImages(ctx)
	if err != nil || len(imgs) == 0 {
		return nil
	}
	var all, idle int64
	n := 0
	for _, i := range imgs {
		all += i.Size
		if i.Containers == 0 {
			idle, n = idle+i.Size, n+1
		}
	}
	return []Finding{{Severity: "info", Probe: "abbilder", Detail: fmt.Sprintf("%d Container-Abbilder belegen höchstens %s, %d davon ohne Container höchstens %s (gemeinsame Schichten zählen mehrfach)",
		len(imgs), apply.Gigabytes(uint64(all)), n, apply.Gigabytes(uint64(idle))), Fix: "laib journal --verb updates (die Nacht räumt nach einem grünen Lauf auf)"}}
}
