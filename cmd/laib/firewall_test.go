package main

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/apply"
	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/diag"
	"github.com/mdopp/laib/internal/pages"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

// fwBox: a loaded state, a render dir with (or without) the rendered
// ruleset, and a sysd shim that answers `nft list table inet laib` as told.
func fwBox(t *testing.T, rendered bool, loaded bool) (*cliEnv, *state.State, *[]string) {
	t.Helper()
	st, err := state.Load(filepath.Join("..", "..", "testdata", "golden", "basic", "state"))
	if err != nil {
		t.Fatal(err)
	}
	home := t.TempDir()
	paths := boxfs.Paths{Home: home, State: filepath.Join(home, "state"), Journal: filepath.Join(home, "journal"), Render: filepath.Join(home, "render"), Lock: filepath.Join(home, "apply.lock")}
	if rendered {
		os.MkdirAll(filepath.Join(paths.Render, "nftables"), 0o755)
		os.WriteFile(filepath.Join(paths.Render, "nftables", "laib.nft"), []byte("table inet laib {}\n"), 0o644)
	}
	var calls []string
	real := sysd.Run
	t.Cleanup(func() { sysd.Run = real })
	sysd.Run = func(_ context.Context, name string, args ...string) (string, error) {
		line := name + " " + strings.Join(args, " ")
		calls = append(calls, line)
		switch {
		case strings.Contains(line, "nft list table inet laib"):
			if loaded {
				return "table inet laib {\n}", nil
			}
			return "Error: No such file or directory", errors.New("exit status 1")
		case strings.HasPrefix(line, "ip -4 route show table local"):
			return "local 198.18.0.0/16 dev lo scope host", nil
		case strings.Contains(line, "is-active"):
			return "active", nil
		}
		return "", nil
	}
	return &cliEnv{Paths: paths, Actor: "human:test"}, st, &calls
}

// The ruleset lives in kernel memory and the rendered file never changes
// across a reboot: the status must look at the kernel, not at the file (#37).
// A missing table is red; readiness stays about apply (DESIGN.md, #856).
func TestTheStatusIsRedWhenTheFirewallTableIsMissing(t *testing.T) {
	env, st, _ := fwBox(t, true, false)
	r, _ := pages.CollectStatus(context.Background(), env, st)
	if r.State != "bereit" || r.Lock != "" || r.Firewall != "fehlt" || !strings.Contains(strings.Join(r.Problems, " "), "Firewall") {
		t.Fatalf("a rendered ruleset that is not in the kernel must be red: %+v", r)
	}
	env, st, _ = fwBox(t, true, true)
	r, _ = pages.CollectStatus(context.Background(), env, st)
	if r.State != "bereit" || r.Firewall != "geladen" {
		t.Fatalf("loaded ruleset: %+v", r)
	}
	env, st, _ = fwBox(t, false, false)
	r, _ = pages.CollectStatus(context.Background(), env, st)
	if r.State != "bereit" || r.Firewall != "" {
		t.Fatalf("no ruleset rendered, nothing to load: %+v", r)
	}
	if r.Version != Version {
		t.Fatalf("/ready must carry the running version (the update path checks it): %+v", r)
	}
}

// Boot-time convergence of the one piece of non-file state: serve and
// converge load the rendered ruleset when the kernel has no table.
func TestEnsureFirewallLoadsTheRulesetOnlyWhenMissing(t *testing.T) {
	env, _, calls := fwBox(t, true, false)
	loaded, err := apply.EnsureFirewall(context.Background(), env.Paths)
	if err != nil || !loaded {
		t.Fatalf("loaded=%v err=%v", loaded, err)
	}
	if !strings.Contains(strings.Join(*calls, "\n"), "sudo nft -f "+filepath.Join(env.Paths.Render, "nftables", "laib.nft")) {
		t.Fatalf("nft -f not run: %v", *calls)
	}
	env, _, calls = fwBox(t, true, true)
	if loaded, _ := apply.EnsureFirewall(context.Background(), env.Paths); loaded {
		t.Fatal("the table is there: nothing to load")
	}
	for _, c := range *calls {
		if strings.Contains(c, "nft -f") {
			t.Fatal("nft -f run although the table is loaded")
		}
	}
	env, _, calls = fwBox(t, false, false)
	if loaded, err := apply.EnsureFirewall(context.Background(), env.Paths); loaded || err != nil {
		t.Fatalf("no ruleset rendered: loaded=%v err=%v", loaded, err)
	}
}

// `laib self rollback` puts the previous binaries back and restarts what
// runs them; the install script keeps them as *.prev (#37).
func TestSelfRollbackSwapsThePreviousBinariesAndRestarts(t *testing.T) {
	env, _, calls := fwBox(t, false, true)
	dir := t.TempDir()
	for _, b := range []string{"laib", "laib-disk"} {
		os.WriteFile(filepath.Join(dir, b), []byte("new"), 0o755)
		os.WriteFile(filepath.Join(dir, b+".prev"), []byte("old"), 0o755)
	}
	t.Setenv("LAIB_BIN_DIR", dir)
	if rc := cmdSelf(context.Background(), env, []string{"rollback"}); rc != cli.ExitOK {
		t.Fatalf("rc %d", rc)
	}
	joined := strings.Join(*calls, "\n")
	for _, want := range []string{"sudo mv " + filepath.Join(dir, "laib.prev") + " " + filepath.Join(dir, "laib"), "sudo mv " + filepath.Join(dir, "laib-disk.prev"), "systemctl --user try-restart laib.service"} {
		if !strings.Contains(joined, want) {
			t.Fatalf("missing %q in\n%s", want, joined)
		}
	}
	t.Setenv("LAIB_ACTOR", "ops") // the verb is the human's (its row's Hands, #1366)
	if rc := runArgs([]string{"self", "rollback"}); rc != cli.ExitRefused {
		t.Fatal("an agent rolled the binaries back")
	}
	os.Remove(filepath.Join(dir, "laib.prev"))
	if rc := cmdSelf(context.Background(), env, []string{"rollback"}); rc == cli.ExitOK {
		t.Fatal("rollback without a previous binary must refuse")
	}
}

// Without the route a held program goes out under the box's own address,
// past the gate (ADR 0042): the firewall counts as missing, and loading it
// brings the route too.
func TestWithoutTheRouteTheFirewallIsMissing(t *testing.T) {
	env, _, calls := fwBox(t, true, true)
	noRoute(t)
	if got := apply.FirewallState(context.Background(), env.Paths); got != "geladen" {
		t.Fatalf("nobody is behind the gate, so no route is missing: %q", got)
	}
	os.WriteFile(apply.FirewallFile(env.Paths), []byte("table inet laib { "+render.ReachNet+" }\n"), 0o644)
	if got := apply.FirewallState(context.Background(), env.Paths); got != "fehlt" {
		t.Fatalf("no route: %q", got)
	}
	if loaded, err := apply.EnsureFirewall(context.Background(), env.Paths); err != nil || !loaded {
		t.Fatalf("not loaded: %v %v", loaded, err)
	}
	all := strings.Join(*calls, "\n")
	if !strings.Contains(all, "sudo ip route replace local 198.18.0.0/16 dev lo") || !strings.Contains(all, "sudo nft -f ") {
		t.Errorf("the ruleset and the route:\n%s", all)
	}
}

// What nft keeps in the set becomes one finding per service, with its ports.
func TestAPortAServiceDoesNotNameIsAFinding(t *testing.T) {
	_, st, _ := fwBox(t, true, true)
	who := st.Services["whoami"]
	addr := render.ReachAddrs(st)["whoami"]
	sysd.Run = func(_ context.Context, name string, args ...string) (string, error) {
		return `{"nftables": [{"metainfo": {}}, {"set": {"name": "asked", "elem": [{"concat": ["` + addr + `", 8123]}, {"concat": ["` + addr + `", 3890]}, {"concat": ["198.18.255.1", 1]}]}}]}`, nil
	}
	who.Contract.Reaches = []int{}
	for how, sev := range map[string]string{"noch erlaubt": "gelb", "abgewiesen": "rot"} {
		st.Box.Laib.Enforce = map[string][]string{"rot": {"whoami"}}[sev]
		f := diag.ReachFindings(st, apply.Asked(context.Background(), st))
		if len(f) != 1 || f[0].Service != "whoami" || f[0].Severity != sev || !strings.Contains(f[0].Detail, how+"): 3890, 8123") {
			t.Errorf("%s: %+v", how, f)
		}
	}
}

// noRoute: `ip route show` finds nothing.
func noRoute(t *testing.T) {
	t.Helper()
	shim := sysd.Run
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		if name == "ip" {
			return "", nil
		}
		return shim(ctx, name, args...)
	}
}
