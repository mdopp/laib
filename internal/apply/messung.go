package apply

import (
	"cmp"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"maps"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/plan"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

// Field bug 2026-12-03 (ADR 0037 §9): Home Assistant 2026.12.0 came up, its
// health answered 200, and the apply was green — while the Meross extension
// had crashed and the garage door was gone. Health says a service runs, not
// that what it did before still works. So a service that declares a
// measurement (laib.yml measure:) is measured before the apply restarts it
// and again after: a part that worked before and does not now is a
// Rückschritt, the apply is red, and a red approval goes back as every red
// one does. The image that brought it is remembered (Broken): it never
// applies itself again, and laib updates names it for the fix.

// Teil is one part of a measurement: an integration and its entities.
type Teil struct {
	Name           string `json:"name,omitempty"`
	Gesamt         int    `json:"gesamt"`
	Kaputt         int    `json:"kaputt"`
	Fehlgeschlagen bool   `json:"fehlgeschlagen,omitempty"`
	Fehler         int    `json:"fehler,omitempty"`
	Beispiel       string `json:"beispiel,omitempty"`
	Version        string `json:"version,omitempty"`
	Quelle         string `json:"quelle,omitempty"` // an extension's GitHub repository, owner/name
	Update         string `json:"update,omitempty"` // the update entity that installs it at a version
}

// Messung is what a service's measure unit writes.
type Messung struct {
	At      string          `json:"at"`
	Version string          `json:"version,omitempty"`
	Teile   map[string]Teil `json:"teile"`
}

// Gemessen is one service's measurement around an apply, for the journal.
type Gemessen struct {
	Service, Vorher, Nachher string
	Rueckschritte            []string
}

// MeasureWait and MeasureRetry pace the measurement after a restart: a
// service that restarts once more (Home Assistant after its extensions)
// has this long to come back to what it was (a test shortens them).
var MeasureWait, MeasureRetry = 5 * time.Minute, 20 * time.Second

// Measure runs the service's measure unit and reads its file; tests swap it.
var Measure = func(ctx context.Context, st *state.State, svc *state.Service) (Messung, error) {
	var m Messung
	if out, err := sysd.Run(ctx, "systemctl", "--user", "start", svc.Contract.Measure.Unit); err != nil {
		return m, fmt.Errorf("%s: %s", svc.Contract.Measure.Unit, cmp.Or(out, err.Error()))
	}
	return ReadMessung(st, svc)
}

// ReadMessung is the service's last measurement as its unit wrote it.
func ReadMessung(st *state.State, svc *state.Service) (Messung, error) {
	var m Messung
	b, err := os.ReadFile(state.MeasurePath(st, svc))
	if err == nil {
		err = json.Unmarshal(b, &m)
	}
	if err == nil && m.Teile == nil {
		err = errors.New("die Messung nennt keine Teile")
	}
	return m, err
}

// Rueckschritte: the parts that worked before and do not now, in words —
// one that could be set up and now cannot, or one whose answering entities
// dropped to none or by half (at least two). Fewer errors or a part that
// was already down is no step back; a new part is none either.
func Rueckschritte(vorher, nachher Messung) []string {
	var out []string
	for _, k := range slices.Sorted(maps.Keys(vorher.Teile)) {
		b, a, ok := vorher.Teile[k], nachher.Teile[k], true
		if _, ok = nachher.Teile[k]; !ok {
			a = Teil{Gesamt: b.Gesamt, Kaputt: b.Gesamt, Name: b.Name} // gone from the list: nothing of it answers
		}
		okB, okA := b.Gesamt-b.Kaputt, a.Gesamt-a.Kaputt
		why := ""
		switch {
		case !b.Fehlgeschlagen && a.Fehlgeschlagen:
			why = "lässt sich nicht mehr einrichten"
		case okB > 0 && (okA <= 0 || okB-okA >= max(2, (okB+1)/2)):
			why = fmt.Sprintf("%d von %d Entitäten nicht erreichbar (vorher %d)", a.Kaputt, a.Gesamt, b.Kaputt)
		default:
			continue
		}
		if a.Beispiel != "" {
			why += ": " + oneLine(a.Beispiel, 200)
		}
		out = append(out, fmt.Sprintf("%s (%s) %s", cmp.Or(b.Name, k), k, why))
	}
	return out
}

// Summe is a measurement in one line: its parts and what answers.
func (m Messung) Summe() string {
	all, bad, failed := 0, 0, 0
	for _, t := range m.Teile {
		all, bad = all+t.Gesamt, bad+t.Kaputt
		if t.Fehlgeschlagen {
			failed++
		}
	}
	s := fmt.Sprintf("%d Teile, %d von %d antworten", len(m.Teile), all-bad, all)
	if failed > 0 {
		s += fmt.Sprintf(", %d nicht eingerichtet", failed)
	}
	if m.Version != "" {
		s = m.Version + ": " + s
	}
	return s
}

// measureAfter measures again until the parts are back or MeasureWait is
// over: a step back must hold until then to count.
func measureAfter(ctx context.Context, st *state.State, svc *state.Service, vorher Messung) (Messung, []string, error) {
	deadline := time.Now().Add(MeasureWait)
	for {
		m, err := Measure(ctx, st, svc)
		bad := Rueckschritte(vorher, m)
		if err == nil && len(bad) == 0 || time.Now().After(deadline) || ctx.Err() != nil {
			if err != nil {
				bad = nil // not measured is no step back: health and the units speak for it
			}
			return m, bad, err
		}
		time.Sleep(MeasureRetry)
	}
}

func oneLine(s string, n int) string {
	s = strings.Join(strings.Fields(s), " ")
	if len(s) > n {
		s = strings.ToValidUTF8(s[:n], "") + "…"
	}
	return s
}

// Kaputt is an image that brought a step back: when, and what broke.
type Kaputt struct {
	At    time.Time `json:"at"`
	Teile []string  `json:"teile"`
	Why   string    `json:"why"`
}

func brokenFile(home string) string { return filepath.Join(home, "rueckschritte.json") }

// Broken: the images (name:tag@digest) that brought a step back, from the file apply keeps.
func Broken(home string) map[string]Kaputt {
	out := map[string]Kaputt{}
	b, _ := os.ReadFile(brokenFile(home))
	json.Unmarshal(b, &out)
	return out
}

// markBroken remembers the images an apply brought with a step back; the
// newest 50.
func markBroken(home string, images []string, teile []string, why string) {
	all := Broken(home)
	for _, img := range images {
		if strings.Contains(img, "@") {
			all[img] = Kaputt{At: time.Now().UTC(), Teile: teile, Why: why}
		}
	}
	for len(all) > 50 {
		oldest := slices.MinFunc(slices.Collect(maps.Keys(all)), func(a, b string) int { return all[a].At.Compare(all[b].At) })
		delete(all, oldest)
	}
	b, _ := json.Marshal(all)
	os.WriteFile(brokenFile(home), b, 0o644)
}

// teilKeys are the parts a step back names, by their key in parentheses.
func teilKeys(vorher Messung, bad []string) []string {
	var out []string
	for k := range vorher.Teile {
		if slices.ContainsFunc(bad, func(b string) bool { return strings.Contains(b, "("+k+") ") }) {
			out = append(out, k)
		}
	}
	slices.Sort(out)
	return out
}

// measureBefore measures the services about to restart that declare it.
func measureBefore(ctx context.Context, st *state.State, restart []string) map[string]Messung {
	vorher := map[string]Messung{}
	for _, name := range restart {
		if st.Services[name].Contract.Measure != nil {
			say(ctx, false, "misst %s vorher", name)
			if m, err := Measure(ctx, st, st.Services[name]); err == nil {
				vorher[name] = m
			}
		}
	}
	return vorher
}

// measureAll measures again what was measured before and is not red
// already; the parts that broke, as the card's reason ("" for none).
func measureAll(ctx context.Context, st *state.State, paths boxfs.Paths, targets []string, vorher map[string]Messung, red map[string]bool, images map[string][]string, res *Result) string {
	var broke []string
	for _, name := range targets {
		if m, ok := vorher[name]; ok && !red[name] {
			broke = append(broke, measured(ctx, st, paths, name, m, images[name], res)...)
		}
	}
	if len(broke) == 0 {
		return ""
	}
	return strings.Join(broke, ", ") + " danach nicht mehr funktionierte"
}

// measured measures a service after the apply and compares (ADR 0037 §9):
// a step back is a red check, and the images this apply brought it are
// remembered. It returns the parts that broke, by name.
func measured(ctx context.Context, st *state.State, paths boxfs.Paths, name string, vorher Messung, images []string, res *Result) []string {
	say(ctx, false, "misst %s nachher", name)
	nachher, bad, err := measureAfter(ctx, st, st.Services[name], vorher)
	g := Gemessen{Service: name, Vorher: vorher.Summe(), Nachher: nachher.Summe(), Rueckschritte: bad}
	if err != nil {
		g.Nachher = "nicht messbar: " + oneLine(err.Error(), 160)
	}
	res.Gemessen = append(res.Gemessen, g)
	if len(bad) == 0 {
		return nil
	}
	keys := teilKeys(vorher, bad)
	res.Checks = append(res.Checks, Check{Service: name, What: "Messung", Detail: "Rückschritt: " + strings.Join(bad, "; ")})
	markBroken(paths.Home, images, keys, strings.Join(bad, "; "))
	var names []string
	for _, k := range keys {
		names = append(names, cmp.Or(vorher.Teile[k].Name, k))
	}
	return names
}

// changedImages: per service, the images this plan put in place of others.
func changedImages(p *plan.Plan, previous map[string]string) map[string][]string {
	out := map[string][]string{}
	for _, c := range p.Changes {
		if img := imageOf(p.Output[c.Path]); c.Kind == "change" && strings.HasSuffix(c.Path, ".container") && previous[c.Path] != img {
			out[plan.ServiceOf(c.Path)] = append(out[plan.ServiceOf(c.Path)], img)
		}
	}
	return out
}
