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
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

// defaultsBox: a git state whose ops has a verb list without backup, eng
// bound to nutzung and pflicht-lesen to morgenbericht; git is real, and the
// verb table holds the rows this needs (it is cmd/laib's).
func defaultsBox(t *testing.T) (*cli.Env, *state.State) {
	t.Helper()
	real, verbs := sysd.Run, mcp.Verbs
	t.Cleanup(func() { mcp.Verbs = verbs })
	mcp.Verbs = nil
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
	return env, st
}

// ADR 0039 §3: a shipped Pflicht's own tool that its hand lacks is proposed
// to that hand — the one policy.yml binds it to, or ops — once, beside the
// defaults; a verb the defaults already add to a hand is not added twice;
// open or rejected, the same card is not asked again.
func TestTheUpdateRunGrantsAPflichtsToolToItsOwnHand(t *testing.T) {
	env, st := defaultsBox(t)
	ctx := context.Background()
	p, err := ProposeDefaults(ctx, env, st)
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
	if p.Class != "human" || !strings.Contains(strings.Join(p.Reasons, "\n"), "policy.yml") {
		t.Errorf("the card was not judged: class %s, reasons %v", p.Class, p.Reasons)
	}
	diff := proposal.Diff(ctx, env.Paths.State, p)
	if !strings.Contains(diff, "+  eng: {ceiling: propose, verbs: [note, wish]}") || !strings.Contains(diff, "+  pflicht-lesen: {ceiling: propose, verbs: [status, diag, inbox, note, journal]}\n") {
		t.Errorf("the diff:\n%s", diff)
	}
	if again, err := ProposeDefaults(ctx, env, st); again != nil || err != nil {
		t.Errorf("asked again while #%d is open: %v %v", p.ID, again, err)
	}
	if err := proposal.Reject(ctx, env.Paths.State, cli.InboxDir(env), p, "human:test", "nein"); err != nil {
		t.Fatal(err)
	}
	if again, err := ProposeDefaults(ctx, env, st); again != nil || err != nil {
		t.Errorf("asked again after the owner said no: %v %v", again, err)
	}
}

// A grant to a Pflicht's tool filed by hand with diag's command (#932) is
// not asked a second time on the update run's card.
func TestTheUpdateRunSkipsAToolAlreadyAskedByHand(t *testing.T) {
	env, st := defaultsBox(t)
	ctx := context.Background()
	if _, err := proposal.CreateFromEdit(ctx, env.Paths.State, cli.InboxDir(env), "human:test", "Fähigkeit nutzung braucht wish", proposal.Edit{Grant: []proposal.Grant{{Hand: "eng", Items: []string{"wish"}}}}, nil); err != nil {
		t.Fatal(err)
	}
	p, err := ProposeDefaults(ctx, env, st)
	if err != nil || p == nil {
		t.Fatalf("no proposal: %v", err)
	}
	if strings.Contains(p.Reason, "Fähigkeit nutzung") || !strings.Contains(p.Reason, "ops +backup (Fähigkeit sicherung)") {
		t.Errorf("reason: %s", p.Reason)
	}
}
