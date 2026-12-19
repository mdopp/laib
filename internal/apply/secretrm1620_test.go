package apply

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/plan"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

// laib#1620, the box on 2026-12-19 09:17: pi's retirement dropped
// LAIB_PI_TOKEN from the Werkstatt's unit. apply removed the podman secret
// with the unit files, while the old container still ran with it; the
// measurement before the restart is podman exec into that container, and
// podman exec looks up every secret the container started with: „no secret
// with name or id "laib.werkstatt.werkstatt.LAIB_PI_TOKEN": no such secret“,
// exit 255. werkstatt-messung.service stayed failed, and the Operator filed a
// restart that could not fix it. A secret no unit names any more goes only
// after its service restarted into the unit without it.
func TestASecretAChangedUnitDropsGoesAfterTheRestart(t *testing.T) {
	home := t.TempDir()
	paths := boxfs.Paths{Home: home, State: filepath.Join(home, "state"), Quadlet: filepath.Join(home, "q"), Render: filepath.Join(home, "r"), Systemd: filepath.Join(home, "s")}
	os.MkdirAll(paths.State, 0o755)
	os.WriteFile(filepath.Join(paths.State, "box.yml"), []byte("domain: x.home\n"), 0o644)
	unit := "[Container]\nImage=x/shop:1\nEnvironment=A=${A}\nEnvironment=B=${B}\n\n[Install]\nWantedBy=default.target\n"
	svc := &state.Service{Name: "shop", Dir: t.TempDir(), Values: map[string]state.Value{"A": {Secret: "SHOP_A"}, "B": {Secret: "SHOP_B"}},
		Contract: state.Contract{Secrets: []state.Secret{{Name: "SHOP_A"}, {Name: "SHOP_B"}}, Measure: &state.Measure{Unit: "shop-messung.service", File: "${DATA_DIR}/shop/messung.json"}},
		Units:    map[string]string{"shop.container": unit}}
	st := &state.State{Box: state.Box{Domain: "x.home", DataDir: filepath.Join(home, "d")}, Services: map[string]*state.Service{"shop": svc}}
	real, hook := sysd.Run, RunHook
	t.Cleanup(func() { sysd.Run, RunHook = real, hook })
	RunHook = func(context.Context, HookSpec) (string, error) { return "", nil }

	store := map[string]string{} // podman's secrets
	var started []string         // the secrets the running container started with
	var steps []string
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		line := name + " " + strings.Join(args, " ")
		switch {
		case name == "git":
			return runGit(t, args...)
		case strings.Contains(line, "is-active"):
			return "active", nil
		case line == "podman secret ls --format {{.Name}}":
			return strings.Join(slices.Sorted(func(y func(string) bool) {
				for n := range store {
					if !y(n) {
						return
					}
				}
			}), "\n"), nil
		case strings.HasPrefix(line, "podman secret inspect"):
			var out []string
			for _, n := range args[5:] {
				b, _ := json.Marshal(store[n])
				out = append(out, n+" "+string(b))
			}
			return strings.Join(out, "\n"), nil
		case strings.HasPrefix(line, "podman secret create"):
			store[args[len(args)-2]] = sysd.Stdin(ctx)
		case strings.HasPrefix(line, "podman secret rm"):
			steps = append(steps, "rm "+args[2])
			delete(store, args[2])
		case strings.Contains(line, "restart shop.service"): // the container starts with the unit's secrets
			steps = append(steps, "restart")
			b, _ := os.ReadFile(filepath.Join(paths.Quadlet, "shop", "shop.container"))
			started = nil
			for _, l := range strings.Split(string(b), "\n") {
				if n, ok := strings.CutPrefix(l, "Secret="); ok {
					started = append(started, strings.SplitN(n, ",", 2)[0])
				}
			}
		case strings.Contains(line, "start shop-messung.service"): // podman exec into the running container
			steps = append(steps, "messung")
			for _, n := range started {
				if _, ok := store[n]; !ok {
					return fmt.Sprintf("Error: no secret with name or id %q: no such secret", n), fmt.Errorf("exit 255")
				}
			}
			p := state.MeasurePath(st, svc)
			os.MkdirAll(filepath.Dir(p), 0o755)
			return "", os.WriteFile(p, []byte(`{"teile":{"rc":{"name":"Remote Control","gesamt":1}}}`), 0o644)
		}
		return "", nil
	}
	sec := map[string]string{"SHOP_A": "a-1620", "SHOP_B": "b-1620"}
	applied := func() Result {
		t.Helper()
		p, err := plan.Compute(context.Background(), st, sec, paths, "")
		if err != nil {
			t.Fatal(err)
		}
		res, err := Run(context.Background(), st, p, paths, sec, "test")
		if err != nil {
			t.Fatal(err)
		}
		return res
	}
	if res := applied(); !res.Green || len(store) != 2 {
		t.Fatalf("the first apply: %+v %v", res, store)
	}
	// the template drops B, as #1620 dropped pi's token from the Werkstatt; the image moves too
	delete(sec, "SHOP_B")
	delete(svc.Values, "B")
	svc.Contract.Secrets = svc.Contract.Secrets[:1]
	svc.Units["shop.container"] = strings.Replace(strings.Replace(unit, "Environment=B=${B}\n", "", 1), "x/shop:1", "x/shop:2", 1)
	steps = nil
	res := applied()
	if !slices.Equal(steps, []string{"messung", "restart", "rm laib.shop.shop.B", "messung"}) {
		t.Fatalf("the secret must go after the restart, the measurement before still reaching the old container: %v", steps)
	}
	if !res.Green || len(res.Gemessen) != 1 || strings.Contains(res.Gemessen[0].Nachher, "nicht messbar") {
		t.Fatalf("measured before and after, green: %+v", res)
	}
	if _, ok := store["laib.shop.shop.B"]; ok || !slices.Contains(res.Written, "podman secret laib.shop.shop.B") {
		t.Fatalf("the dropped secret must be gone and said: %v %v", store, res.Written)
	}
}
