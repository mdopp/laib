package main

import (
	"context"
	"strconv"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/proposal"
)

// #1489 (owner, 2026-12-07: „Sorge dafür dass sie das Werkzeug hat!“): a
// worker of the Auftragsbrett may propose a diag finding's repair, because
// the repair runs only once a human approves it (#441) — the effect gate is
// the Inbox, not the hand. A worker's proposal is always a person's (#1400):
// not the dial, not another hand's approval.
func TestAWorkersRepairWaitsForAHuman(t *testing.T) {
	ctx := context.Background()
	env, _ := testBox(t)
	calls := failedWhoami(t)
	st, _ := cli.LoadState(env)
	out, code := mcp.Call(ctx, env, st, "arbeiter", "laib_repair", map[string]any{"probe": "unit", "service": "whoami"})
	if code != cli.ExitOK {
		t.Fatalf("the worker's repair proposal: exit %d: %s", code, out)
	}
	if restartedWhoami(calls()) {
		t.Fatal("the worker's repair ran on the proposal alone")
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	if len(open) != 1 || open[0].Class != "human" || !strings.Contains(open[0].Reason, "laib restart whoami") {
		t.Fatalf("want one open proposal for a human naming the command it runs: %+v", open)
	}
	if proposal.Hand(open[0].Actor) != "arbeiter" {
		t.Fatalf("the proposal names %q, want the worker's hand", open[0].Actor)
	}
	id := strconv.Itoa(open[0].ID)
	for _, hand := range []string{"arbeiter", "ops", "claude"} {
		if out, code := mcp.Call(ctx, env, st, hand, "laib_approve", map[string]any{"args": id}); code == cli.ExitOK {
			t.Fatalf("%s approved a worker's repair: %s", hand, out)
		}
	}
	if restartedWhoami(calls()) {
		t.Fatal("the repair ran without a human")
	}
	if code := inbox.Decide(ctx, &cliEnv{Paths: env.Paths, Actor: "human:test"}, []string{id}, true); code != cli.ExitOK {
		t.Fatalf("the human's approval: exit %d", code)
	}
	if !restartedWhoami(calls()) {
		t.Fatalf("approved by a human, but whoami was not restarted: %v", calls())
	}
}

// The verbs a worker gained stop at proposals: what changes the box at once
// stays refused (#1402), whatever #1489 added.
func TestAWorkerStillCannotRestartItself(t *testing.T) {
	ctx := context.Background()
	env, _ := testBox(t)
	calls := failedWhoami(t)
	st, _ := cli.LoadState(env)
	for _, verb := range []string{"restart", "start", "apply", "exec", "approve"} {
		if out, code := mcp.Call(ctx, env, st, "arbeiter", "laib_"+verb, map[string]any{"args": "whoami"}); code != cli.ExitRefused && code != cli.ExitUsage {
			t.Errorf("arbeiter calling laib_%s: exit %d (%s), want refused", verb, code, out)
		}
	}
	if restartedWhoami(calls()) {
		t.Fatal("a worker restarted a service")
	}
}
