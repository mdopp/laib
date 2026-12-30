package main

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/apply"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/proposal"
)

// removeBox: personBox with whoami shipping a zugang.py and anna in box.yml people.
func removeBox(t *testing.T) (*cliEnv, *[][]string) {
	t.Helper()
	env, calls := personBox(t, `{"user":"anna","email":"anna@box.test","name":"Anna Muster"}`)
	os.WriteFile(filepath.Join(env.Paths.State, "services", "whoami", "zugang.py"), []byte("# ends the sign-ins\n"), 0o644)
	box := filepath.Join(env.Paths.State, "box.yml")
	b, _ := os.ReadFile(box)
	os.WriteFile(box, append(b, "\npeople:\n  anna: [\"signal:+4900000001\"]\n  ben: [\"signal:+4900000002\"]\n"...), 0o644)
	if err := proposal.CommitDirty(context.Background(), env.Paths.State, "human:test"); err != nil {
		t.Fatal(err)
	}
	return env, calls
}

// owner 2026-12-29, „Entfernen sollte dann auch über Homes laufen“: Homes
// only asks; one card waits, however often it asks, and nothing ran yet.
// The approve ends the account, then the services' sign-ins, and the Bote
// forgets the number.
// Ablauf L-226
func TestHomesAsksToEndAnAccessAndTheApprovalEndsIt(t *testing.T) {
	env, calls := removeBox(t)
	ctx := context.Background()
	st, err := cli.LoadState(env)
	if err != nil {
		t.Fatal(err)
	}
	for range 2 {
		if out, code := mcp.Call(ctx, env, st, "homes", "laib_person_remove", map[string]any{"user": "anna"}); code != cli.ExitOK || !strings.Contains(out, "Freigabe") {
			t.Fatalf("exit %d: %s", code, out)
		}
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	if len(open) != 1 || len(*calls) != 0 {
		t.Fatalf("%d open cards, %d calls of the tool before the approve; want one and none", len(open), len(*calls))
	}
	p := open[0]
	if p.Class != "human" {
		t.Errorf("class %q: an agent could approve it", p.Class)
	}
	c := proposal.Card(p, "box.test")
	if !strings.Contains(c.Details, "Dein Ja gilt genau für: laib person_remove_kern anna") || !strings.Contains(c.Summary, "Zugang von anna wird beendet") || c.Undoable || strings.Contains(c.Summary+strings.Join(c.Impact, " ")+c.Reversible, "+49") {
		t.Errorf("the card: %q, undoable %v, %q", c.Summary, c.Undoable, c.Reversible)
	}
	homes := *env
	homes.Actor = "homes"
	if code := inbox.Decide(ctx, &homes, []string{"1"}, true); code == cli.ExitOK {
		t.Error("the hand homes approved its own wish")
	}
	if code := inbox.Decide(ctx, env, []string{"1"}, true); code != cli.ExitOK {
		t.Fatalf("approve: exit %d", code)
	}
	var ran []string
	for _, call := range *calls {
		ran = append(ran, filepath.Base(call[1])+" "+strings.Join(call[2:], " "))
	}
	if !slices.Equal(ran, []string{"person.py remove anna", "zugang.py anna anna@box.test Anna Muster"}) {
		t.Errorf("ran %q", ran)
	}
	if st, err = cli.LoadState(env); err != nil || len(st.Box.People["anna"]) != 0 || len(st.Box.People["ben"]) == 0 {
		t.Errorf("people after it: %v %v", st.Box.People, err)
	}
}

// laib#1766: the tool refuses (the last admin): the account stays, and so does the Signal number.
// Ablauf L-226
func TestARefusedEndKeepsTheSignalNumber(t *testing.T) {
	env, _ := removeBox(t)
	apply.RunHook = func(context.Context, apply.HookSpec) (string, error) {
		return `{"error": "anna ist der letzte Admin: erst jemand anderen zum Admin machen."}`, errors.New("exit 3")
	}
	ctx := context.Background()
	st, _ := cli.LoadState(env)
	mcp.Call(ctx, env, st, "homes", "laib_person_remove", map[string]any{"user": "anna"})
	if code := inbox.Decide(ctx, env, []string{"1"}, true); code == cli.ExitOK {
		t.Error("a refused end reported as done")
	}
	if p, _ := proposal.Get(cli.InboxDir(env), 1); !strings.Contains(p.Because, "letzte Admin") {
		t.Errorf("the card says %q", p.Because)
	}
	if st, err := cli.LoadState(env); err != nil || len(st.Box.People["anna"]) == 0 {
		t.Errorf("the number is gone: %v %v", st.Box.People, err)
	}
}

// A service that does not answer is named: somebody may still be signed in.
// Ablauf L-226
func TestAnAccessStillOpenSomewhereIsSaid(t *testing.T) {
	env, _ := removeBox(t)
	real := apply.RunHook
	apply.RunHook = func(ctx context.Context, h apply.HookSpec) (string, error) {
		if strings.HasSuffix(h.Command[1], "zugang.py") {
			return `{"error": "nein"}`, errors.New("exit 3")
		}
		return real(ctx, h)
	}
	t.Cleanup(func() { apply.RunHook = real })
	var errs strings.Builder
	env.ErrOut = &errs
	if code := cmdPersonRemoveKern(context.Background(), env, []string{"anna"}); code == cli.ExitOK || !strings.Contains(errs.String(), "noch angemeldet bei") {
		t.Errorf("exit %d: %s", code, errs.String())
	}
	if out, code := mcp.Call(context.Background(), env, nil, "homes", "laib_person_remove_kern", map[string]any{"user": "anna"}); code == cli.ExitOK {
		t.Errorf("a hand ran the kernel part itself: %s", out)
	}
}
