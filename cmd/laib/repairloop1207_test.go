package main

import (
	"context"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/proposal"
)

// 2026-12-07: the Operator filed „laib restart werkstatt“ for the same
// finding twelve times (#764…#776), each approved, none helped. One card per
// finding while it is open; a repair approved within proposal.Window that
// left the finding is not filed again (laib escalate is the next step); an
// effective one, or one older than the window, may be filed anew.
// Ablauf L-152
func TestARepairThatDidNotHelpIsNotFiledAgain(t *testing.T) {
	ctx := context.Background()
	repair := func(env *cli.Env) (string, int) {
		st, _ := cli.LoadState(env)
		return mcp.Call(ctx, env, st, "ops", "laib_repair", map[string]any{"probe": "unit", "service": "whoami"})
	}
	for _, c := range []struct {
		name    string
		mark    func(p *proposal.Proposal)
		refused bool
		cards   int
	}{
		{"still open", func(p *proposal.Proposal) {}, false, 1},
		{"approved, no effect yet", func(p *proposal.Proposal) { p.Status, p.Decided = "approved", time.Now().Add(-10*time.Minute) }, true, 1},
		{"approved, no effect", func(p *proposal.Proposal) {
			p.Status, p.Decided, p.Outcome = "approved", time.Now().Add(-90*time.Minute), "no-effect"
		}, true, 1},
		{"approved and effective", func(p *proposal.Proposal) {
			p.Status, p.Decided, p.Outcome = "approved", time.Now().Add(-10*time.Minute), "effective"
		}, false, 2},
		{"approved before the window", func(p *proposal.Proposal) {
			p.Status, p.Decided, p.Outcome = "approved", time.Now().Add(-proposal.Window-time.Minute), "no-effect"
		}, false, 2},
		{"rejected", func(p *proposal.Proposal) { p.Status, p.Decided = "rejected", time.Now() }, false, 2},
	} {
		t.Run(c.name, func(t *testing.T) {
			env, _ := testBox(t)
			failedWhoami(t)
			if out, code := repair(env); code != cli.ExitOK {
				t.Fatalf("first repair: exit %d: %s", code, out)
			}
			p, err := proposal.Get(cli.InboxDir(env), 1)
			if err != nil {
				t.Fatal(err)
			}
			c.mark(p)
			if err := proposal.Save(cli.InboxDir(env), p); err != nil {
				t.Fatal(err)
			}
			out, code := repair(env)
			if refused := code != cli.ExitOK; refused != c.refused {
				t.Fatalf("second repair: exit %d (refused %v, want %v): %s", code, refused, c.refused, out)
			}
			if c.refused && (!strings.Contains(out, "#1") || !strings.Contains(out, "laib escalate")) {
				t.Errorf("the refusal names the card that ran and the next step: %s", out)
			}
			if all, _ := proposal.List(cli.InboxDir(env), false); len(all) != c.cards {
				t.Fatalf("%d cards, want %d", len(all), c.cards)
			}
		})
	}
}
