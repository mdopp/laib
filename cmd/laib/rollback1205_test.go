package main

import (
	"bytes"
	"context"
	"fmt"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/pages"
	"github.com/mdopp/laib/internal/proposal"
)

// proposeImage files a card that changes service name's IMAGE from old to img.
func proposeImage(t *testing.T, env *cliEnv, name, old, img string) *proposal.Proposal {
	t.Helper()
	path := "services/" + name + "/values.yml"
	patch := fmt.Sprintf("diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -1 +1 @@\n-IMAGE: %s\n+IMAGE: %s\n", path, path, path, path, old, img)
	p, err := proposal.CreateFromEdit(context.Background(), env.Paths.State, cli.InboxDir(env), "arbeiter", "neues Image für "+name, proposal.Edit{Patch: patch}, nil)
	if err != nil {
		t.Fatal(err)
	}
	return p
}

func approveNow(t *testing.T, env *cliEnv, id int) {
	t.Helper()
	if code := inbox.Approve(context.Background(), &cliEnv{Paths: env.Paths, Actor: "human:test", Out: &bytes.Buffer{}, ErrOut: &bytes.Buffer{}}, []string{fmt.Sprint(id)}); code != cli.ExitOK {
		t.Fatalf("approve #%d: exit %d", id, code)
	}
	until(t, "carried", settled(env, id))
}

// twoOnOneFile: #a adds w1, #b changes w1's values.yml after it — the
// field case of 2026-12-05 (#740, then #742 on the same file).
func twoOnOneFile(t *testing.T) (env *cliEnv, a, b *proposal.Proposal) {
	env, _ = testBox(t)
	a = proposeService(t, env, "w1")
	approveNow(t, env, a.ID)
	b = proposeImage(t, env, "w1", "docker.io/traefik/whoami:v1.10", "docker.io/traefik/whoami:v1.11")
	approveNow(t, env, b.ID)
	return env, a, b
}

// owner 2026-12-05 („Und zurücknehmen muss funktionieren!“): a card whose
// revert conflicts with a later card fails with no git words, names the
// later card and leaves the box as it is; the Inbox offers to take both
// back; Ja takes both back, and the state is what it was before the first.
// Ablauf L-12
func TestARollbackThatConflictsOffersToTakeTheLaterCardBackToo(t *testing.T) {
	env, a, b := twoOnOneFile(t)
	head := func() string { return stateGit(env, "rev-parse", "HEAD") }
	before := head()
	var errOut bytes.Buffer
	if code := inbox.Rollback(context.Background(), &cliEnv{Paths: env.Paths, Actor: "human:test", Out: &bytes.Buffer{}, ErrOut: &errOut}, []string{fmt.Sprint("#", a.ID)}); code == cli.ExitOK {
		t.Fatal("a conflicting rollback went through alone")
	}
	want := fmt.Sprintf("#%d lässt sich nicht allein zurücknehmen, weil #%d dieselbe Datei danach geändert hat", a.ID, b.ID)
	if !strings.Contains(errOut.String(), want) || strings.Contains(errOut.String(), "hint") || strings.Contains(errOut.String(), "git") {
		t.Fatalf("the conflict is not said in plain words:\n%s", errOut.String())
	}
	if head() != before {
		t.Fatal("a failed rollback changed the state")
	}
	if p, _ := proposal.Get(cli.InboxDir(env), a.ID); !slices.Equal(p.Spaeter, []int{b.ID}) || p.Outcome == "rolled-back" {
		t.Fatalf("the card does not keep the later card for its offer: %+v", p)
	}

	do := inboxMux(env)
	page := do("GET", "/inbox", nil)
	c := cardOf(page, a.ID)
	offer := fmt.Sprintf("Zurück auf den Stand vor #%d? Das nimmt auch #%d zurück.", a.ID, b.ID)
	if !strings.Contains(c, want) || !strings.Contains(c, offer) || !strings.Contains(c, ">Nein<") || !strings.Contains(c, "Ja, alle zurücknehmen") || strings.Contains(c, ">Zurücknehmen<") {
		t.Fatalf("the card does not offer both:\n%s", c)
	}
	plainEnough(t, "/inbox", page)

	do("POST", fmt.Sprintf("/inbox/%d/rollback", a.ID), url.Values{"sicher": {"ja"}, "mit": {fmt.Sprint(b.ID)}})
	until(t, "both taken back", func() bool {
		pa, _ := proposal.Get(cli.InboxDir(env), a.ID)
		pb, _ := proposal.Get(cli.InboxDir(env), b.ID)
		return pa.Outcome == "rolled-back" && pb.Outcome == "rolled-back" && pages.DecisionState(a.ID) == ""
	})
	if _, err := os.Stat(filepath.Join(env.Paths.State, "services", "w1")); err == nil {
		t.Fatal("w1 is still in the state: not the state before the first card")
	}
	pa, _ := proposal.Get(cli.InboxDir(env), a.ID)
	if diff := stateGit(env, "diff", "--stat", pa.Merge+"^1", "HEAD", "--", "services"); diff != "" {
		t.Fatalf("the services differ from before #%d:\n%s", a.ID, diff)
	}
	if c := cardOf(do("GET", "/inbox", nil), a.ID); strings.Contains(c, offer) {
		t.Fatalf("the offer stays after both went back:\n%s", c)
	}
}

// The other way round: a card nothing changed after goes back in one step.
// Ablauf L-12
func TestARollbackWithoutConflictStaysOneStep(t *testing.T) {
	env, a, b := twoOnOneFile(t)
	if code := inbox.Rollback(context.Background(), &cliEnv{Paths: env.Paths, Actor: "human:test", Out: &bytes.Buffer{}, ErrOut: &bytes.Buffer{}}, []string{fmt.Sprint("#", b.ID)}); code != cli.ExitOK {
		t.Fatalf("the newest card does not go back alone: exit %d", code)
	}
	if p, _ := proposal.Get(cli.InboxDir(env), a.ID); p.Outcome == "rolled-back" {
		t.Fatal("the earlier card went back with it")
	}
	if v, _ := os.ReadFile(filepath.Join(env.Paths.State, "services", "w1", "values.yml")); !strings.Contains(string(v), "whoami:v1.10") {
		t.Fatalf("values.yml is not as before #%d: %s", b.ID, v)
	}
}

func stateGit(env *cliEnv, args ...string) string {
	out, _ := exec.Command("git", append([]string{"-C", env.Paths.State}, args...)...).CombinedOutput()
	return strings.TrimSpace(string(out))
}

// owner 2026-12-05 (a tap meant for the next card hit „Zurücknehmen“ on
// #740): one tap on „Zurücknehmen“ takes nothing back — on the card it
// asks in place („Wirklich zurücknehmen?“, Nein before Ja), and a POST
// without the confirmation, a page without script, gets the question as a
// page of its own; only „Ja, zurücknehmen“ takes back.
// Ablauf L-12
func TestOneTapOnZuruecknehmenTakesNothingBack(t *testing.T) {
	env, _ := testBox(t)
	p := proposeService(t, env, "w1")
	approveNow(t, env, p.ID)
	do := inboxMux(env)
	c := cardOf(do("GET", "/inbox", nil), p.ID)
	first := strings.Index(c, ">Zurücknehmen</button>")
	if first < 0 || !strings.Contains(c, "Wirklich zurücknehmen?") || !strings.Contains(c, "return false\">Zurücknehmen") || strings.Contains(c[:first], "sicher") {
		t.Fatalf("Zurücknehmen does not ask first:\n%s", c)
	}
	if n, j := strings.Index(c, ">Nein<"), strings.Index(c, "name=sicher value=ja>Ja, zurücknehmen<"); n < first || j < n {
		t.Fatalf("not Zurücknehmen, then Nein, then Ja:\n%s", c)
	}
	body := do("POST", fmt.Sprintf("/inbox/%d/rollback", p.ID), nil)
	if !strings.Contains(body, fmt.Sprintf("#%d wirklich zurücknehmen?", p.ID)) || !strings.Contains(body, "name=sicher value=ja") {
		t.Fatalf("a tap without the confirmation does not ask:\n%s", body)
	}
	if q, _ := proposal.Get(cli.InboxDir(env), p.ID); q.Outcome == "rolled-back" || pages.DecisionState(p.ID) != "" {
		t.Fatal("one tap took it back")
	}
	if _, err := os.Stat(filepath.Join(env.Paths.State, "services", "w1")); err != nil {
		t.Fatal("one tap took w1 out of the state")
	}
	do("POST", fmt.Sprintf("/inbox/%d/rollback", p.ID), url.Values{"sicher": {"ja"}})
	until(t, "taken back", func() bool {
		q, _ := proposal.Get(cli.InboxDir(env), p.ID)
		return q.Outcome == "rolled-back" && pages.DecisionState(p.ID) == ""
	})
}

// Approving one card moves no other button (owner 2026-12-05): the tap is
// sent without loading the page (L-4), a swapped card keeps at least the
// height it had, and a button that moved anyway takes no tap for 600 ms.
// The browser's layout is measured by hand (`laib-app look`, the PR);
// this holds the pieces the page needs for it.
// Ablauf L-4
func TestTheInboxHoldsItsButtonsInPlace(t *testing.T) {
	env, _ := testBox(t)
	proposeService(t, env, "w1")
	page := inboxMux(env)("GET", "/inbox", nil)
	for _, w := range []string{
		`redirect:"manual"`,                   // the decision is sent without leaving the page
		`style.minHeight=getComputedStyle(o)`, // a swapped card keeps the old one's height
		`b._t>Date.now()-600`,                 // a moved button ignores a tap for 600 ms
		`if(y.get(b)!==v)b._t=Date.now()`,     // … a button whose place changed
		`return laibTap(this,d,b,'wird angewendet …')`,
	} {
		if !strings.Contains(page, w) {
			t.Errorf("the Inbox lacks %q", w)
		}
	}
	if strings.Contains(page, " data-run>") {
		t.Fatal("fixture: nothing should run")
	}
}
