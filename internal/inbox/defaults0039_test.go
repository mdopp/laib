package inbox

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/sysd"
)

// ADR 0039 §3: a shipped Pflicht's own tool that its hand lacks is proposed
// to that hand — the one policy.yml binds it to, or ops — once, beside the
// defaults; a verb the defaults already add to a hand is not added twice.
func TestTheUpdateRunGrantsAPflichtsToolToItsOwnHand(t *testing.T) {
	real, verbs := sysd.Run, mcp.Verbs
	t.Cleanup(func() { mcp.Verbs = verbs })
	mcp.Verbs = nil // the verb table is cmd/laib's; the rows this test needs
	for _, v := range []string{"status", "diag", "journal", "inbox", "note", "wish", "backup"} {
		mcp.Verbs = append(mcp.Verbs, cli.Verb{Name: v, Tier: map[bool]string{true: "propose", false: "read"}[v == "note" || v == "wish" || v == "backup"], MCP: true})
	}
	env, _, _ := chainBox(t)
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		if name == "git" {
			return real(ctx, name, args...)
		}
		return "", os.ErrNotExist
	}
	pol := "tiers: [read, propose, apply, destroy]\nhands:\n" +
		"  ops: {ceiling: apply, verbs: [status, diag, logs, inspect, planned, look, read, journal, context, inbox, plan, apply, updates, note, escalate, propose, wish, aufgabe, repair, wahl, restart, state]}\n" +
		"  eng: {ceiling: propose, verbs: [note]}\n" +
		"  pflicht-lesen: {ceiling: propose, verbs: [status, diag, inbox, note]}\n" +
		"  human: {ceiling: destroy}\nskillHands:\n  nutzung: eng\n  morgenbericht: pflicht-lesen\n"
	os.WriteFile(filepath.Join(env.Paths.State, "policy.yml"), []byte(pol), 0o644)
	gitT(t, env.Paths.State, "init", "-q", "-b", "main")
	gitT(t, env.Paths.State, "add", "-A")
	gitT(t, env.Paths.State, "commit", "-q", "-m", "init")
	st, err := cli.LoadState(env)
	if err != nil {
		t.Fatal(err)
	}
	env.Actor = "laib"
	p, err := ProposeDefaults(context.Background(), env, st)
	if err != nil || p == nil {
		t.Fatalf("no proposal: %v", err)
	}
	for _, want := range []string{"eng +wish (Fähigkeit nutzung)", "ops +backup (Fähigkeit sicherung)", "pflicht-lesen +journal"} {
		if !strings.Contains(p.Reason, want) {
			t.Errorf("the reason lacks %q: %s", want, p.Reason)
		}
	}
	if strings.Contains(p.Reason, "Fähigkeit morgenbericht") {
		t.Errorf("journal for pflicht-lesen came twice, as a default and as morgenbericht's: %s", p.Reason)
	}
	diff := proposal.Diff(context.Background(), env.Paths.State, p)
	if !strings.Contains(diff, "+  eng: {ceiling: propose, verbs: [note, wish]}") || !strings.Contains(diff, "+  pflicht-lesen: {ceiling: propose, verbs: [status, diag, inbox, note, journal]}\n") {
		t.Errorf("the diff:\n%s", diff)
	}
	if again, _ := ProposeDefaults(context.Background(), env, st); again != nil {
		t.Errorf("asked again while #%d is open: #%d", p.ID, again.ID)
	}
}
