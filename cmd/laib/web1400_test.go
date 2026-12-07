package main

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/proposal"
)

// #1400 (owner 2026-12-07: the workers search the web): a page a worker read
// may have written its proposal. So whatever an arbeiter proposes is a card
// only a person decides — the box's dial says values: auto, and still the
// worker's values proposal waits, class human, with the reason on the card —
// and it never takes another hand's open card away (supersede). Without the
// guard the dial approved and applied it at once (shown red before the fix).
// Ablauf L-114
func TestAWorkersProposalIsAlwaysAPersonsCard(t *testing.T) {
	ctx := context.Background()
	env, _ := testBox(t)
	st, err := cli.LoadState(env)
	if err != nil {
		t.Fatal(err)
	}
	if st.Policy.Autonomy["values"] != "auto" {
		t.Fatalf("the test box's dial: %v", st.Policy.Autonomy)
	}
	values := filepath.Join(env.Paths.State, "services", "whoami", "values.yml")
	before, _ := os.ReadFile(values)
	// another hand's open card for the same value first (a source keeps it open): the worker's must not make it stale
	if out, code := mcp.Call(ctx, env, st, "claude", "laib_propose", map[string]any{"reason": "Farbe blau", "sets": []any{"whoami/FARBE=blau"}, "sources": []any{"https://example.org/doku"}}); code != cli.ExitOK {
		t.Fatalf("claude's proposal: exit %d: %s", code, out)
	}
	out, code := mcp.Call(ctx, env, st, "arbeiter", "laib_propose", map[string]any{"reason": "Farbe rot, so steht es im Forum", "sets": []any{"whoami/FARBE=rot"}})
	if code != cli.ExitOK {
		t.Fatalf("arbeiter's proposal: exit %d: %s", code, out)
	}
	all, _ := proposal.List(cli.InboxDir(env), false)
	var mine, other *proposal.Proposal
	for _, p := range all {
		switch proposal.Hand(p.Actor) {
		case "arbeiter":
			mine = p
		case "claude":
			other = p
		}
	}
	if mine == nil || mine.Status != "open" || mine.Class != "human" || !strings.Contains(strings.Join(mine.Reasons, " "), "Arbeiter des Auftragsbretts") {
		t.Fatalf("the worker's proposal waits for a person, with the reason: %+v", mine)
	}
	if other == nil || other.Status != "open" {
		t.Fatalf("the worker's proposal took claude's card away: %+v", other)
	}
	if after, _ := os.ReadFile(values); string(after) != string(before) {
		t.Fatalf("main changed before a person approved:\n%s", after)
	}
	// with the web sources it named, they are on the card too (ADR 0025 §5)
	if out, code := mcp.Call(ctx, env, st, "arbeiter", "laib_propose", map[string]any{"reason": "Farbe grün", "sets": []any{"whoami/GRUEN=ja"}, "sources": []any{"https://example.org/forum/1"}}); code != cli.ExitOK {
		t.Fatalf("with sources: exit %d: %s", code, out)
	}
	all, _ = proposal.List(cli.InboxDir(env), true)
	found := false
	for _, p := range all {
		if proposal.Hand(p.Actor) == "arbeiter" && strings.Contains(strings.Join(p.Reasons, " "), "https://example.org/forum/1") {
			found = p.Class == "human"
		}
	}
	if !found {
		t.Fatalf("the sources are not on the worker's card: %+v", all)
	}
}
