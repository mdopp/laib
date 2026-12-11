package main

import (
	"context"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/aufgaben"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/diag"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/secrets"
)

// #1548 (owner, 2026-12-11): `laib secret rotate` was the box shell's
// alone, so Laib's tasks asked the owner to type it. A hand proposes it
// now (`laib propose --rotate`); the card says what restarts and what a
// person carries to devices; a human's approval makes the new value, as
// that human, and nobody — the proposer least — sees it.

const oldToken1548 = "whoami-token-before-1548"

// rotateBox is testBox with WHOAMI_TOKEN set, and devices: true on it when asked.
func rotateBox(t *testing.T, devices bool) *cliEnv {
	t.Helper()
	env, _ := testBox(t)
	if devices {
		f := filepath.Join(env.Paths.State, "services", "whoami", "laib.yml")
		os.WriteFile(f, []byte("name: whoami\nsecrets:\n  - name: WHOAMI_TOKEN\n    devices: true\n    login: {user: whoami, note: \"Port 1883: die Türschlösser melden sich damit an\"}\n"), 0o644)
		if err := proposal.CommitDirty(context.Background(), env.Paths.State, "human:test"); err != nil {
			t.Fatal(err)
		}
	}
	secrets.EnsureKey(env.Paths.Key)
	sec, _ := secrets.Load(env.Paths.Secrets, env.Paths.Key)
	sec["WHOAMI_TOKEN"] = oldToken1548
	if err := secrets.Save(env.Paths.Secrets, env.Paths.Key, sec); err != nil {
		t.Fatal(err)
	}
	return env
}

func token1548(t *testing.T, env *cliEnv) string {
	t.Helper()
	sec, _ := secrets.Load(env.Paths.Secrets, env.Paths.Key)
	return sec["WHOAMI_TOKEN"]
}

// proposeRotation files claude's rotation card and returns it.
func proposeRotation(t *testing.T, env *cliEnv) *proposal.Proposal {
	t.Helper()
	out, code := mcp.Call(context.Background(), env, mustState(t, env), "claude", "laib_propose", map[string]any{"reason": "Das Passwort stammt vom Umzug", "rotate": "whoami/WHOAMI_TOKEN"})
	if code != cli.ExitOK {
		t.Fatalf("claude's rotation proposal: exit %d: %s", code, out)
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	if len(open) != 1 {
		t.Fatalf("want one card, got %d", len(open))
	}
	return open[0]
}

// Ablauf L-166
func TestARotationIsProposedAndRunsOnlyAfterAHumanApproves(t *testing.T) {
	ctx := context.Background()
	env := rotateBox(t, false)
	p := proposeRotation(t, env)
	if token1548(t, env) != oldToken1548 {
		t.Fatal("the secret changed on the proposal alone")
	}
	card := strings.Join(append([]string{p.Reason, p.Does, p.Undo}, p.Facts...), " | ")
	if p.Class != "human" || !strings.HasPrefix(p.Files[0], "repairs/") || !strings.Contains(p.Does, "WHOAMI_TOKEN") || !strings.Contains(card, "Danach starten neu: ") || !strings.Contains(card, "niemand bekommt ihn zu sehen") {
		t.Fatalf("the card says what changes and what restarts, for a human: %+v", p)
	}
	id := strconv.Itoa(p.ID)
	for _, hand := range []string{"claude", "ops"} {
		if out, code := mcp.Call(ctx, env, mustState(t, env), hand, "laib_approve", map[string]any{"args": id}); code == cli.ExitOK {
			t.Fatalf("%s approved a rotation: %s", hand, out)
		}
	}
	if token1548(t, env) != oldToken1548 {
		t.Fatal("the secret changed without a human")
	}
	if code := inbox.Decide(ctx, &cliEnv{Paths: env.Paths, Actor: "human:test"}, []string{id}, true); code != cli.ExitOK {
		t.Fatalf("the human's approval: exit %d", code)
	}
	now := token1548(t, env)
	if now == oldToken1548 || now == "" {
		t.Fatal("approved, but the secret is the same")
	}
	got, _ := proposal.Get(cli.InboxDir(env), p.ID)
	inboxFiles, _ := filepath.Glob(filepath.Join(cli.InboxDir(env), "*"))
	for _, f := range inboxFiles {
		if b, _ := os.ReadFile(f); strings.Contains(string(b), now) {
			t.Fatalf("the new value in the inbox: %s", f)
		}
	}
	noValueAnywhere(t, &rbox{env: env}, got.Because, now, oldToken1548)
	if tasks, _ := aufgaben.Load(env.Paths.State); len(tasks) != 0 {
		t.Fatalf("no device holds it, yet a task: %+v", tasks)
	}
}

func TestARotationOfASecretLaibDoesNotMakeIsRefused(t *testing.T) {
	env := rotateBox(t, false)
	f := filepath.Join(env.Paths.State, "services", "whoami", "laib.yml")
	for _, decl := range []string{"    external: true\n", "    dataBound: true\n"} {
		os.WriteFile(f, []byte("name: whoami\nsecrets:\n  - name: WHOAMI_TOKEN\n"+decl), 0o644)
		proposal.CommitDirty(context.Background(), env.Paths.State, "human:test")
		for _, arg := range []string{"whoami/WHOAMI_TOKEN", "NOPE", "auth/WHOAMI_TOKEN"} {
			if out, code := mcp.Call(context.Background(), env, mustState(t, env), "claude", "laib_propose", map[string]any{"reason": "x", "rotate": arg}); code == cli.ExitOK {
				t.Fatalf("%s with %q: a card: %s", arg, strings.TrimSpace(decl), out)
			}
		}
	}
	if open, _ := proposal.List(cli.InboxDir(env), true); len(open) != 0 {
		t.Fatalf("refused, yet a card: %+v", open)
	}
	st := mustState(t, env)
	if inbox.Repairable(st, []string{"secret", "rotate", "WHOAMI_TOKEN"}) {
		t.Fatal("a hand-made repair file rotates a data-bound secret")
	}
}

// Ablauf L-167
func TestARotatedDeviceSecretLeavesATaskUntilAPersonTicksItOff(t *testing.T) {
	ctx := context.Background()
	env := rotateBox(t, true)
	p := proposeRotation(t, env)
	card := strings.Join(p.Facts, " ")
	if !strings.Contains(card, "Türschlösser") || !strings.Contains(card, "Box-Aufgabe") || !strings.Contains(p.Undo, "laib repair secret whoami") {
		t.Fatalf("the card says which devices need the new value, and that a task stays open: %+v", p)
	}
	if code := inbox.Decide(ctx, &cliEnv{Paths: env.Paths, Actor: "human:test"}, []string{strconv.Itoa(p.ID)}, true); code != cli.ExitOK {
		t.Fatalf("the human's approval: exit %d", code)
	}
	tasks, _ := aufgaben.Load(env.Paths.State)
	i := slices.IndexFunc(tasks, func(a aufgaben.Aufgabe) bool { return a.Open() && a.FertigWenn == "secret whoami" })
	if i < 0 || !strings.Contains(tasks[i].Warum, "Türschlösser") || strings.Contains(tasks[i].Warum, token1548(t, env)) {
		t.Fatalf("want one open task for the devices, without the value: %+v", tasks)
	}
	finding := func() bool {
		return slices.ContainsFunc(diag.Probes(ctx, env, mustState(t, env), "whoami"), func(f diag.Finding) bool { return f.Probe == "secret" && f.Service == "whoami" })
	}
	if !finding() {
		t.Fatal("rotated and not yet carried to the devices: no finding")
	}
	aufgaben.Update(ctx, env.Paths.State, "human:test", func(l []aufgaben.Aufgabe) ([]aufgaben.Aufgabe, string, error) {
		return l, "erledigt", aufgaben.Done(l, tasks[i].ID, "human:test", "", time.Now())
	})
	if finding() {
		t.Fatal("the person ticked the task off, the finding stays")
	}
	// a second rotation reuses an open task, never a second one
	p2 := proposeRotation(t, env)
	inbox.Decide(ctx, &cliEnv{Paths: env.Paths, Actor: "human:test"}, []string{strconv.Itoa(p2.ID)}, true)
	open := 0
	tasks, _ = aufgaben.Load(env.Paths.State)
	for _, a := range tasks {
		if a.Open() && a.FertigWenn == "secret whoami" {
			open++
		}
	}
	if open != 1 || !finding() {
		t.Fatalf("after the second rotation: %d open tasks, finding %v", open, finding())
	}
}
