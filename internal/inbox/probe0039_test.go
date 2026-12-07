package inbox

import (
	"bytes"
	"context"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/proposal"
)

// ADR 0039 §6: a trial's proposal is a Probe — filed and shown, never
// approved or applied: not by a human, not by the dial, and it replaces no
// real proposal. A no ends it. Ablauf L-120
func TestAProbeIsFiledButNeverApproved(t *testing.T) {
	ctx := context.Background()
	env, st, _, _ := wahlBox(t)
	var said bytes.Buffer
	env.Out = &said
	set := "services/whoami/values.yml:GRUSS=moin"
	if code := Propose(ctx, env, []string{"--set", set, "--probe", "zum Ausprobieren"}); code != cli.ExitOK {
		t.Fatalf("propose --probe: %d", code)
	}
	p := get(t, env, 1)
	// it is an ordinary card in all but the mark: its change, its answer, its journal line
	if len(p.Changes) != 1 || p.Changes[0].Key != "GRUSS" || !strings.Contains(said.String(), "Vorschlag #1 angelegt") || !strings.Contains(said.String(), "Braucht Freigabe") {
		t.Fatalf("the probe's card: %+v, said %q", p.Changes, said.String())
	}
	es, _ := journal.Read(env.Paths.Journal, time.Time{})
	if len(es) == 0 || es[len(es)-1].Verb != "propose" || !strings.HasSuffix(es[len(es)-1].Detail, "(values)") {
		t.Fatalf("the journal line: %+v", es)
	}
	// a flag without its value is refused, nothing filed
	if code := Propose(ctx, env, []string{"grund", "--probe", "--wartet"}); code == cli.ExitOK {
		t.Fatal("--wartet without a value was taken")
	}
	if !p.Probe || p.Status != "open" {
		t.Fatalf("the probe: probe %v, status %s; want an open Probe the dial left alone", p.Probe, p.Status)
	}
	if !policy.Auto(st.Policy, p.Class) { // the premise: without the mark the dial would have applied it
		t.Fatalf("class %s is not auto in the golden policy: the test proves nothing", p.Class)
	}
	// a second probe of the same key replaces nothing: a probe supersedes no proposal
	if code := Propose(ctx, env, []string{"--set", "services/whoami/values.yml:GRUSS=servus", "--probe", "noch eine Probe"}); code != cli.ExitOK {
		t.Fatal("a second probe")
	}
	if q := get(t, env, 1); q.Status != "open" {
		t.Fatalf("a probe superseded another: %s", q.Status)
	}

	// a human's approve is refused in words, and nothing merges
	human := as(env, "human:mdopp")
	if code := Decide(ctx, human, []string{"#1"}, true); code != cli.ExitRefused {
		t.Fatalf("approving a probe: %d, want refused", code)
	}
	if q := get(t, env, 1); q.Status != "open" || !q.Decided.IsZero() {
		t.Fatalf("after the refused approve: %+v", q)
	}
	// the deepest gate holds for every caller (AutoApprove, a choice's way)
	if err := proposal.ApproveChecked(ctx, env.Paths.State, cli.InboxDir(env), p, "laib", stateLoads, nil); err != proposal.ErrProbe {
		t.Fatalf("ApproveChecked on a probe: %v", err)
	}
	if code := AutoApprove(ctx, env, get(t, env, 1)); code == cli.ExitOK {
		t.Fatal("AutoApprove applied a probe")
	}
	// a no ends it
	if code := Decide(ctx, human, []string{"#1", "nur", "probiert"}, false); code != cli.ExitOK {
		t.Fatalf("rejecting a probe: %d", code)
	}
	if q := get(t, env, 1); q.Status != "rejected" {
		t.Fatalf("after the no: %s", q.Status)
	}
}

// The trial's session carries the mark, so a worker cannot forget it:
// every proposal made under WithProbe is a Probe, without the flag.
func TestAProbeSessionMarksEveryProposal(t *testing.T) {
	env, _, _, _ := wahlBox(t)
	ctx := proposal.WithProbe(context.Background())
	if !proposal.IsProbe(ctx) || proposal.IsProbe(context.Background()) {
		t.Fatal("WithProbe/IsProbe")
	}
	if code := Propose(ctx, env, []string{"--set", "services/whoami/values.yml:GRUSS=moin", "aus einer Probe-Sitzung"}); code != cli.ExitOK {
		t.Fatal("propose")
	}
	if p := get(t, env, 1); !p.Probe || p.Status != "open" {
		t.Fatalf("probe %v status %s", p.Probe, p.Status)
	}
}
