package apply

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/plan"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

const (
	goodImage = "docker.io/traefik/whoami:v1.10@sha256:1111111111111111111111111111111111111111111111111111111111111111"
	badImage  = "docker.io/traefik/whoami:v1.11@sha256:2222222222222222222222222222222222222222222222222222222222222222"
)

// fakeHA is the measure unit of a fake Home Assistant: it reads which image
// the service's unit runs and writes the measurement — on badImage the
// extension meross_lan loses every entity, as Home Assistant 2026.12.0 did
// (field bug 2026-12-03); after `recover` more measurements it is back.
func fakeHA(t *testing.T, st *state.State, paths boxfs.Paths, recover int) *int {
	t.Helper()
	runs, running := new(int), ""
	sysd.Run = func(_ context.Context, name string, args ...string) (string, error) {
		line := name + " " + strings.Join(args, " ")
		switch {
		case name == "git":
			return runGit(t, args...)
		case strings.Contains(line, "is-active"):
			return "active", nil
		case strings.Contains(line, "restart whoami.service"): // what runs is what the unit said at its restart
			unit, _ := os.ReadFile(filepath.Join(paths.Quadlet, "whoami", "whoami.container"))
			running = imageOf(string(unit))
		case strings.Contains(line, "start whoami-messung.service"):
			if running == "" {
				return "Unit whoami-messung.service not found.", os.ErrNotExist
			}
			*runs++
			meross := Teil{Name: "Meross LAN", Gesamt: 3, Version: "6.0.2", Quelle: "krahabb/meross_lan", Update: "update.meross_lan_update"}
			if running == badImage && (recover == 0 || *runs < recover) {
				meross.Kaputt, meross.Fehler = 3, 2
				meross.Beispiel = "AttributeError: module 'homeassistant.helpers.entity' has no attribute 'UNDEFINED'"
			}
			m := Messung{Version: running, Teile: map[string]Teil{"meross_lan": meross, "hue": {Name: "Philips Hue", Gesamt: 12, Kaputt: 1}}}
			b, _ := json.Marshal(m)
			p := state.MeasurePath(st, st.Services["whoami"])
			os.MkdirAll(filepath.Dir(p), 0o755)
			return "", os.WriteFile(p, b, 0o644)
		}
		return "", nil
	}
	return runs
}

func measuredBox(t *testing.T) (*state.State, boxfs.Paths) {
	t.Helper()
	st, err := state.Load("../../testdata/golden/basic/state")
	if err != nil {
		t.Fatal(err)
	}
	for _, s := range st.Services {
		s.Contract.Health.HTTP = ""
	}
	home := t.TempDir()
	repo := filepath.Join(home, "state")
	copyTree(t, "../../testdata/golden/basic/state", repo)
	paths := boxfs.Paths{Home: home, State: repo, Quadlet: filepath.Join(home, "q"), Render: filepath.Join(home, "r"), Systemd: filepath.Join(home, "s"), Lock: filepath.Join(home, "lock")}
	st.Box.DataDir = filepath.Join(home, "data")
	st.Services["whoami"].Contract.Measure = &state.Measure{Unit: "whoami-messung.service", File: "${DATA_DIR}/whoami/messung.json"}
	st.Services["whoami"].Values["IMAGE"] = state.Value{Literal: goodImage}
	real, wait, retry := RunHook, MeasureWait, MeasureRetry
	t.Cleanup(func() { RunHook, MeasureWait, MeasureRetry = real, wait, retry })
	RunHook = func(context.Context, HookSpec) (string, error) { return "", nil }
	MeasureWait, MeasureRetry = 300*time.Millisecond, 10*time.Millisecond
	return st, paths
}

func applyOnce(t *testing.T, st *state.State, paths boxfs.Paths, only string) Result {
	t.Helper()
	p, err := plan.Compute(context.Background(), st, nil, paths, only)
	if err != nil {
		t.Fatal(err)
	}
	res, err := Run(context.Background(), st, p, paths, nil, "test")
	if err != nil {
		t.Fatal(err)
	}
	return res
}

// ADR 0037 §9, field bug 2026-12-03: a service that declares a measurement
// is measured before the apply restarts it and after; a part that worked
// and does not now makes the apply red — though every unit runs and health
// answers — and the image that brought it is remembered as a step back.
// Ablauf L-83
func TestAStepBackAfterAnImageMakesTheApplyRed(t *testing.T) {
	st, paths := measuredBox(t)
	fakeHA(t, st, paths, 0)
	if res := applyOnce(t, st, paths, ""); !res.Green || len(res.Gemessen) != 0 {
		t.Fatalf("the first apply has nothing running to compare with: %+v", res.Gemessen)
	}
	st.Services["whoami"].Values["IMAGE"] = state.Value{Literal: badImage}
	var said []string
	ctx := WithProgress(context.Background(), func(step string, red bool) {
		if red {
			said = append(said, step)
		}
	})
	p, _ := plan.Compute(ctx, st, nil, paths, "whoami")
	res, err := Run(ctx, st, p, paths, nil, "Freigaben #696")
	if err != nil {
		t.Fatal(err)
	}
	if res.Green {
		t.Fatalf("the step back did not make the apply red: %+v", res.Checks)
	}
	var check Check
	for _, c := range res.Checks {
		if c.What == "Messung" {
			check = c
		}
	}
	if check.Service != "whoami" || !strings.Contains(check.Detail, "Meross LAN (meross_lan) 3 von 3 Entitäten nicht erreichbar (vorher 0): AttributeError") || strings.Contains(check.Detail, "hue") {
		t.Fatalf("the check: %+v", check)
	}
	if len(said) == 0 || said[len(said)-1] != "Meross LAN danach nicht mehr funktionierte" {
		t.Fatalf("the card's reason (weil …): %q", said)
	}
	if len(res.Gemessen) != 1 || !strings.Contains(res.Gemessen[0].Nachher, "11 von 15 antworten") || !strings.Contains(res.Gemessen[0].Vorher, "14 von 15") {
		t.Fatalf("what was measured: %+v", res.Gemessen)
	}
	k, ok := Broken(paths.Home)[badImage]
	if !ok || len(k.Teile) != 1 || k.Teile[0] != "meross_lan" {
		t.Fatalf("the image that broke it is not remembered: %+v", Broken(paths.Home))
	}
	if _, ok := Broken(paths.Home)[goodImage]; ok {
		t.Fatal("the image it ran before is no step back")
	}
}

// A part that comes back within the wait (Home Assistant restarts once more
// for its extensions) is no step back; nor is a box that measures nothing.
// Ablauf L-83
func TestAPartBackWithinTheWaitIsGreen(t *testing.T) {
	st, paths := measuredBox(t)
	runs := fakeHA(t, st, paths, 4)
	applyOnce(t, st, paths, "")
	st.Services["whoami"].Values["IMAGE"] = state.Value{Literal: badImage}
	res := applyOnce(t, st, paths, "whoami")
	if !res.Green || len(res.Gemessen) != 1 || len(res.Gemessen[0].Rueckschritte) != 0 || *runs < 4 {
		t.Fatalf("back within the wait: %+v (%d measurements)", res, *runs)
	}
	if len(Broken(paths.Home)) != 0 {
		t.Fatal("a part that came back marked the image")
	}
}

func TestRueckschritte(t *testing.T) {
	m := func(teile map[string]Teil) Messung { return Messung{Teile: teile} }
	for name, c := range map[string]struct {
		before, after Messung
		want          string
	}{
		"all gone":         {m(map[string]Teil{"a": {Gesamt: 4}}), m(map[string]Teil{"a": {Gesamt: 4, Kaputt: 4}}), "(a) 4 von 4 Entitäten"},
		"half gone":        {m(map[string]Teil{"a": {Gesamt: 10}}), m(map[string]Teil{"a": {Gesamt: 10, Kaputt: 5}}), "5 von 10"},
		"one of ten":       {m(map[string]Teil{"a": {Gesamt: 10}}), m(map[string]Teil{"a": {Gesamt: 10, Kaputt: 1}}), ""},
		"set up no more":   {m(map[string]Teil{"a": {Gesamt: 0}}), m(map[string]Teil{"a": {Fehlgeschlagen: true}}), "lässt sich nicht mehr einrichten"},
		"down before":      {m(map[string]Teil{"a": {Gesamt: 2, Kaputt: 2}}), m(map[string]Teil{"a": {Gesamt: 2, Kaputt: 2}}), ""},
		"gone from list":   {m(map[string]Teil{"a": {Gesamt: 2}}), m(map[string]Teil{}), "2 von 2"},
		"new part":         {m(map[string]Teil{}), m(map[string]Teil{"b": {Gesamt: 2, Kaputt: 2}}), ""},
		"only more errors": {m(map[string]Teil{"a": {Gesamt: 2}}), m(map[string]Teil{"a": {Gesamt: 2, Fehler: 9}}), ""},
	} {
		got := strings.Join(Rueckschritte(c.before, c.after), "; ")
		if c.want == "" && got != "" || c.want != "" && !strings.Contains(got, c.want) {
			t.Errorf("%s: %q, want %q", name, got, c.want)
		}
	}
}
