package envelope

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

func privateEnv(t *testing.T) (*cli.Env, *state.State, *state.Service, *[]string) {
	t.Helper()
	home := t.TempDir()
	env := &cli.Env{Actor: "ops", Out: io.Discard, ErrOut: io.Discard}
	env.Paths.Home, env.Paths.State, env.Paths.Journal = home, filepath.Join(home, "state"), filepath.Join(home, "journal")
	if err := os.CopyFS(env.Paths.State, os.DirFS("../../testdata/golden/basic/state")); err != nil {
		t.Fatal(err)
	}
	laib := filepath.Join(env.Paths.State, "services/whoami/laib.yml")
	b, _ := os.ReadFile(laib)
	os.WriteFile(laib, append([]byte("private: approval\n"), b...), 0o644)
	os.WriteFile(filepath.Join(env.Paths.State, "services/whoami/whoami-check.service"), []byte("[Service]\nType=oneshot\nExecStart=/bin/true\n"), 0o644)
	ctx := context.Background()
	for _, a := range [][]string{{"init", "-q", "-b", "main"}, {"add", "-A"}, {"-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"}} {
		if out, err := sysd.Run(ctx, "git", append([]string{"-C", env.Paths.State}, a...)...); err != nil {
			t.Fatal(out)
		}
	}
	st, err := cli.LoadState(env)
	if err != nil {
		t.Fatal(err)
	}
	var calls []string
	run := sysd.Run
	t.Cleanup(func() { sysd.Run = run })
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		if name == "git" {
			return run(ctx, name, args...)
		}
		calls = append(calls, name+" "+strings.Join(args, " "))
		return "out", nil
	}
	return env, st, st.Services["whoami"], &calls
}

func as(env *cli.Env, actor string) *cli.Env {
	e := *env
	e.Actor = actor
	return &e
}

// One Einblick is one card, for one hand and service, for an hour after a
// human's yes; who may not propose gets none.
func TestAnEinblickIsOneHandsForAnHour(t *testing.T) {
	env, st, svc, _ := privateEnv(t)
	ask := func(actor string) int { return gate(context.Background(), as(env, actor), st, svc, "look", "cat /x") }
	cards := func() []*proposal.Proposal {
		all, _ := proposal.List(cli.InboxDir(env), false)
		return all
	}
	if ask("human:test") != cli.ExitOK || gate(context.Background(), env, st, svc, "write", "/x") != cli.ExitOK || len(cards()) != 0 {
		t.Fatal("a human looks in and a write stays in the envelope, both without a card")
	}
	if ask("resident") != cli.ExitRefused || len(cards()) != 0 {
		t.Fatal("a hand that may not propose is refused, without a card")
	}
	for range 2 {
		if ask("ops") != cli.ExitRefused {
			t.Fatal("ops looks in without a yes")
		}
	}
	all := cards()
	if len(all) != 1 || len(all[0].Files) != 1 || !strings.HasPrefix(all[0].Files[0], "einblicke/") || !strings.HasSuffix(all[0].Files[0], "-ops-whoami.md") {
		t.Fatalf("want one card for ops and whoami: %+v", all)
	}
	if !strings.Contains(all[0].Does, "eine Stunde lang") {
		t.Errorf("the card has no headline: %q", all[0].Does)
	}
	if _, open := grants(env, svc, "einblicke"); open != all[0].ID {
		t.Fatalf("the card that waits: %d, want %d", open, all[0].ID)
	}
	p := all[0]
	for name, c := range map[string]struct {
		status, by string
		ago        time.Duration
		want       bool
	}{
		"a human's yes":       {"approved", "human:test", time.Minute, true},
		"almost an hour ago":  {"approved", "human:test", GrantFor - time.Minute, true},
		"more than an hour":   {"approved", "human:test", GrantFor + time.Minute, false},
		"an agent's yes":      {"approved", "claude", time.Minute, false},
		"a human's no":        {"rejected", "human:test", time.Minute, false},
		"still to be decided": {"open", "human:test", time.Minute, false},
	} {
		p.Status, p.DecidedBy, p.Decided = c.status, c.by, time.Now().Add(-c.ago)
		if err := proposal.Save(cli.InboxDir(env), p); err != nil {
			t.Fatal(err)
		}
		if got, _ := grants(env, svc, "einblicke"); got > 0 != c.want {
			t.Errorf("%s: %v, want %v", name, got, c.want)
		}
		if got, _ := grants(as(env, "claude"), svc, "einblicke"); got > 0 {
			t.Errorf("%s: ops' card opens the service for claude", name)
		}
		if got, _ := grants(env, &state.Service{Name: "auth"}, "einblicke"); got > 0 {
			t.Errorf("%s: whoami's card opens auth", name)
		}
	}
}

// A hand over its budget gets one card; a human's yes gives it the same
// number again for an hour, another card twice that; the Operator gets none.
func TestOverTheBudgetACardAsksForMore(t *testing.T) {
	env, st, svc, _ := privateEnv(t)
	st.Policy.Envelope = state.Envelope{Budget: 2, Snapshot: "optional"}
	e := as(env, "claude")
	var said bytes.Buffer
	e.ErrOut = &said
	try := func(on *cli.Env) int { return envelope(context.Background(), on, st, svc, "restart", "restart") }
	did := func(n int) {
		for range n {
			cli.Record(e, st, journal.Entry{Actor: "claude", Verb: "restart", Service: svc.Name, Result: "green"})
		}
	}
	cards := func() (more []*proposal.Proposal) {
		all, _ := proposal.List(cli.InboxDir(env), false)
		for _, p := range all {
			if strings.HasPrefix(p.Files[0], "versuche/") {
				more = append(more, p)
			}
		}
		return more
	}
	did(2)
	if try(as(env, "ops")) != cli.ExitRefused || len(cards()) != 0 {
		t.Fatal("the Operator asks for more tries")
	}
	broken := as(e, "claude")
	broken.Paths.State = t.TempDir() // no repo: no card can be filed
	if try(broken) != cli.ExitRefused || len(cards()) != 0 || !strings.Contains(said.String(), "laib escalate") {
		t.Fatalf("no card, and no other way named: %s", said.String())
	}
	for range 2 {
		said.Reset()
		if try(e) != cli.ExitRefused || !strings.Contains(said.String(), "wartet auf Freigabe #") {
			t.Fatalf("over the budget without a yes, or no card named: %s", said.String())
		}
	}
	c := cards()
	if len(c) != 1 || !strings.Contains(c[0].Does, "2 Eingriffe mehr") || !strings.Contains(said.String(), fmt.Sprintf("Freigabe #%d", c[0].ID)) {
		t.Fatalf("want one card, named: %+v %s", c, said.String())
	}
	if one, text := proposal.Undoing(c[0]); one || !strings.Contains(text, "von selbst") {
		t.Errorf("the card says of its end: %q", text)
	}
	yes := func(p *proposal.Proposal, ago time.Duration) {
		p.Status, p.DecidedBy, p.Decided = "approved", "human:test", time.Now().Add(-ago)
		if err := proposal.Save(cli.InboxDir(env), p); err != nil {
			t.Fatal(err)
		}
	}
	yes(c[0], time.Minute)
	if try(e) != cli.ExitOK {
		t.Fatalf("a human's yes gives no more: %s", said.String())
	}
	did(2)
	if try(e) != cli.ExitRefused || len(cards()) != 2 {
		t.Fatal("the yes counts once; the next needs a card of its own")
	}
	yes(cards()[1], GrantFor+time.Minute)
	if try(e) != cli.ExitRefused {
		t.Fatal("a yes of more than an hour ago still counts")
	}
}

// What of a unit's journal is asked for, by who reads it.
func TestTheJournalOfAPrivateContainerIsAskedWithoutItsOwnLines(t *testing.T) {
	env, _, svc, calls := privateEnv(t)
	for _, c := range []struct {
		actor, unit string
		svc         *state.Service
		whole       bool
	}{
		{"ops", "whoami.service", svc, false},
		{"human:test", "whoami.service", svc, true},
		{"ops", "whoami-check.service", svc, true},            // Laib's own beside it
		{"ops", "laib.service", nil, true},                    // Laib itself
		{"ops", "x.service", &state.Service{Name: "x"}, true}, // not private
		{"claude", "whoami.service", svc, false},
	} {
		*calls = nil
		text := Journal(context.Background(), as(env, c.actor), c.svc, c.unit, "-n", "7")
		want := "journalctl --user -u " + c.unit + " --no-pager -o short-iso -n 7"
		if !c.whole {
			want += " -t systemd -t podman"
		}
		if !slices.Equal(*calls, []string{want}) {
			t.Errorf("%s, %s: %q, want %q", c.actor, c.unit, *calls, want)
		}
		if said := strings.Contains(text, "\n"+Withheld) || strings.HasPrefix(strings.TrimPrefix(text, "out"), Withheld+"whoami ist privat"); said == c.whole {
			t.Errorf("%s, %s: %q", c.actor, c.unit, text)
		}
	}
}

// exec and look go in by one way: look takes a reading command and no
// shell, exec the envelope; a red command is exit 2 for both.
func TestLookReadsAndExecIsBudgeted(t *testing.T) {
	env, _, _, calls := privateEnv(t)
	h := as(env, "human:test")
	var out bytes.Buffer
	h.Out = &out
	ctx := context.Background()
	for _, c := range []struct {
		name string
		run  func(context.Context, *cli.Env, []string) int
		cmd  []string
		want int
	}{
		{"look reads", Look, []string{"cat", "/x"}, cli.ExitOK},
		{"look changes nothing", Look, []string{"rm", "/x"}, cli.ExitRefused},
		{"look runs no shell", Look, []string{"cat", "/x;id"}, cli.ExitRefused},
		{"exec changes", Exec, []string{"rm", "/x;y"}, cli.ExitOK},
	} {
		*calls = nil
		out.Reset()
		if got := c.run(ctx, h, append([]string{"whoami", "--"}, c.cmd...)); got != c.want {
			t.Errorf("%s: exit %d, want %d", c.name, got, c.want)
		}
		if ran := slices.ContainsFunc(*calls, func(l string) bool { return strings.HasPrefix(l, "podman exec ") }); ran != (c.want == cli.ExitOK) {
			t.Errorf("%s: ran %v: %q", c.name, ran, *calls)
		}
	}
	es, _ := journal.Read(env.Paths.Journal, time.Now().Add(-time.Hour))
	var verbs []string
	for _, e := range es {
		if e.Verb == "look" || e.Verb == "exec" {
			verbs = append(verbs, e.Verb)
			if e.Detail != "0,0 KB Ausgabe" {
				t.Errorf("the journal keeps what came out of a private service: %q", e.Detail)
			}
		}
	}
	if !slices.Equal(verbs, []string{"look", "exec"}) {
		t.Errorf("on record: %v", verbs)
	}
}

// exec spends the budget and a red one reaches the webhook; looking is
// neither counted nor stopped, and its red stays in the journal.
func TestOnlyExecSpendsTheBudgetAndRingsTheBell(t *testing.T) {
	env, _, _, _ := privateEnv(t)
	rang := make(chan string, 99)
	hook := httptest.NewServer(http.HandlerFunc(func(_ http.ResponseWriter, r *http.Request) {
		b, _ := io.ReadAll(r.Body)
		rang <- string(b)
	}))
	defer hook.Close()
	box := filepath.Join(env.Paths.State, "box.yml")
	b, _ := os.ReadFile(box)
	os.WriteFile(box, bytes.Replace(b, []byte("http://127.0.0.1:8787/api/laib-events"), []byte(hook.URL), 1), 0o644)
	answer := sysd.Run
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		if name == "podman" && args[0] == "exec" {
			return "", errors.New("exit status 1")
		}
		return answer(ctx, name, args...)
	}
	h, args := as(env, "human:test"), []string{"whoami", "--", "cat", "/x"}
	if got := Look(context.Background(), h, args); got != cli.ExitRed {
		t.Fatalf("a red look: exit %d", got)
	}
	if got := Exec(context.Background(), h, args); got != cli.ExitRed {
		t.Fatalf("a red exec: exit %d", got)
	}
	select {
	case e := <-rang:
		if !strings.Contains(e, "exec") {
			t.Errorf("the webhook got %s", e)
		}
	case <-time.After(5 * time.Second):
		t.Error("a red exec did not reach the webhook")
	}
	n := 0
	for ; n < 99 && Exec(context.Background(), h, args) != cli.ExitRefused; n++ {
	}
	if n == 99 {
		t.Fatal("the budget never ended")
	}
	if got := Look(context.Background(), h, args); got != cli.ExitRed {
		t.Errorf("looking stops with the budget: exit %d", got)
	}
	time.Sleep(50 * time.Millisecond)
	for len(rang) > 0 {
		if e := <-rang; strings.Contains(e, `"look"`) {
			t.Errorf("a red look rang: %s", e)
		}
	}
	if got := Exec(context.Background(), as(env, "ops"), args); got != cli.ExitRefused {
		t.Errorf("ops without an Einblick: exit %d", got)
	}
}
