package main

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/diag"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/sysd"
)

// #441 (owner, 2026-10-19: "Das Interface ist jetzt der Chat"): a diag
// finding whose fix is one laib verb can become an inbox proposal —
// "Reparieren". A chat hand or the Operator proposes it, a human approves it,
// and only then does laib run the verb, as the human who approved. Nothing
// runs on the proposal alone; a proposal file that names anything but the
// repairs laib offers is refused at approval.

// failedWhoami makes whoami's unit failed until something restarts it, and
// records every systemctl call.
func failedWhoami(t *testing.T) (calls func() []string) {
	t.Helper()
	var mu sync.Mutex
	var log []string
	restarted := false
	prev := sysd.Run
	t.Cleanup(func() { sysd.Run = prev })
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		if name == "systemctl" {
			mu.Lock()
			log = append(log, strings.Join(args, " "))
			if slices.Contains(args, "restart") && slices.Contains(args, "whoami.service") {
				restarted = true
			}
			r := restarted
			mu.Unlock()
			if slices.Contains(args, "is-active") && slices.Contains(args, "whoami.service") && !r {
				return "failed", nil
			}
		}
		return prev(ctx, name, args...)
	}
	return func() []string { mu.Lock(); defer mu.Unlock(); return slices.Clone(log) }
}

func restartedWhoami(calls []string) bool {
	return slices.ContainsFunc(calls, func(c string) bool { return strings.Contains(c, "restart") && strings.Contains(c, "whoami.service") })
}

func TestADiagFindingCarriesItsRepair(t *testing.T) {
	env, _ := testBox(t)
	failedWhoami(t)
	st, _ := cli.LoadState(env)
	for _, f := range diag.Probes(context.Background(), env, st, "whoami") {
		if f.Probe == "unit" {
			if !slices.Equal(f.Repair, []string{"restart", "whoami"}) {
				t.Fatalf("a failed unit's repair is a restart of its service, got %q", f.Repair)
			}
			b, _ := json.Marshal(f)
			if !strings.Contains(string(b), `"repair":["restart","whoami"]`) {
				t.Fatalf("diag --json does not carry the repair: %s", b)
			}
			return
		}
	}
	t.Fatal("no unit finding for the failed whoami")
}

// Ablauf L-39
func TestARepairIsProposedByTheOperatorAndRunsOnlyAfterAHumanApproves(t *testing.T) {
	ctx := context.Background()
	env, _ := testBox(t)
	calls := failedWhoami(t)
	st, _ := cli.LoadState(env)
	out, code := mcp.Call(ctx, env, st, "ops", "laib_repair", map[string]any{"probe": "unit", "service": "whoami"})
	if code != cli.ExitOK {
		t.Fatalf("the Operator's repair proposal: exit %d: %s", code, out)
	}
	if restartedWhoami(calls()) {
		t.Fatal("the repair ran on the proposal alone")
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	if len(open) != 1 || open[0].Class != "human" || !strings.HasPrefix(open[0].Files[0], "repairs/") || !strings.Contains(open[0].Reason, "laib restart whoami") {
		t.Fatalf("want one open proposal for a human that names the command it runs: %+v", open)
	}
	id := strconv.Itoa(open[0].ID)
	if out, code := mcp.Call(ctx, env, st, "ops", "laib_approve", map[string]any{"args": id}); code != cli.ExitRefused {
		t.Fatalf("an agent approved a repair: exit %d: %s", code, out)
	}
	if restartedWhoami(calls()) {
		t.Fatal("the repair ran after a refused approval")
	}
	if code := inbox.Decide(ctx, &cliEnv{Paths: env.Paths, Actor: "human:test"}, []string{id}, true); code != cli.ExitOK {
		t.Fatalf("the human's approval: exit %d", code)
	}
	if !restartedWhoami(calls()) {
		t.Fatalf("approved, but whoami was not restarted: %v", calls())
	}
	es, _ := journal.Read(env.Paths.Journal, time.Time{})
	if !slices.ContainsFunc(es, func(e journal.Entry) bool {
		return e.Verb == "restart" && e.Actor == "human:test" && e.Service == "whoami"
	}) {
		t.Fatalf("the restart must run as the human who approved: %+v", es)
	}
	if p, _ := proposal.Get(cli.InboxDir(env), open[0].ID); p.Status != "approved" {
		t.Fatalf("status %q, want approved", p.Status)
	}
}

// Only laib writes what an approval runs or opens: of a file a hand wrote,
// alone or beside an ordinary change, the card could not say what the yes does.
// Ablauf L-230
func TestNoHandWritesWhatAnApprovalRuns(t *testing.T) {
	ctx := context.Background()
	env, _ := testBox(t)
	st, _ := cli.LoadState(env)
	file := func(name, cmd string) string {
		return "--- /dev/null\n+++ b/" + name + "\n@@ -0,0 +1,3 @@\n+# Aufräumen\n+\n+" + cmd + "\n"
	}
	for _, patch := range []string{
		file("repairs/x.md", "laib person_remove_kern anna"),
		file("repairs/x.md", "laib restart whoami"),
		file("repairs/ü.md", "laib restart whoami"),
		file("einblicke/x-ops-whoami.md", "laib einblick look whoami /"),
		file("versuche/x-ops-whoami.md", "laib exec whoami"),
		file("skills/neu/notiz.md", "nichts") + file("repairs/x.md", "laib restart whoami"),
	} {
		for _, hand := range []string{"ops", "claude", "human:test"} {
			if out, code := mcp.Call(ctx, env, st, hand, "laib_propose", map[string]any{"args": `"Protokolle aufräumen"`, "patch": patch}); code == cli.ExitOK {
				t.Errorf("%s filed it: %s\n%s", hand, out, patch)
			}
		}
	}
	if ps, _ := proposal.List(cli.InboxDir(env), false); len(ps) != 0 {
		t.Fatalf("a card came of it: %+v", ps[0])
	}
}

// A file the card did not name does not run, and the journal says so.
// Ablauf L-230
func TestOnlyWhatTheCardShowedRuns(t *testing.T) {
	ctx := context.Background()
	env, _ := testBox(t)
	calls := failedWhoami(t)
	st, _ := cli.LoadState(env)
	os.MkdirAll(filepath.Join(env.Paths.State, "repairs"), 0o755)
	os.WriteFile(filepath.Join(env.Paths.State, "repairs", "x.md"), []byte("# Aufräumen\n\nlaib restart whoami\n"), 0o644)
	p := &proposal.Proposal{ID: 7, Files: []string{"repairs/x.md"}}
	if code := inbox.RunRepairs(ctx, env, st, p); code == cli.ExitOK || restartedWhoami(calls()) {
		t.Fatalf("exit %d: it ran unseen", code)
	}
	es, _ := journal.Read(env.Paths.Journal, time.Time{})
	if !slices.ContainsFunc(es, func(e journal.Entry) bool {
		return e.Verb == "repair" && e.Result == "red" && strings.Contains(e.Detail, "laib restart whoami")
	}) {
		t.Fatalf("the journal must say which command was refused: %+v", es)
	}
}

func TestAFindingWithoutARepairIsNoProposal(t *testing.T) {
	ctx := context.Background()
	env, _ := testBox(t)
	st, _ := cli.LoadState(env)
	out, code := mcp.Call(ctx, env, st, "ops", "laib_repair", map[string]any{"probe": "unit", "service": "whoami"})
	if code == cli.ExitOK || !strings.Contains(out, "keine Reparatur") {
		t.Fatalf("whoami runs: there is nothing to repair, want a refusal that says so: exit %d: %s", code, out)
	}
	if ps, _ := proposal.List(cli.InboxDir(env), false); len(ps) != 0 {
		t.Fatalf("a proposal without a finding: %+v", ps)
	}
}
