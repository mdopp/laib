package main

import (
	"context"
	"io"
	"slices"
	"strconv"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/token"
)

// #1402 (owner 2026-12-06, „wer ins Netz schaut, kann höchstens
// vorschlagen“): the Auftragsbrett's workers reach Laib as the hand
// arbeiter. It is supplied by Load to a policy.yml that has none (fixed in
// code, as haushalt and lease), and its tools/list holds no verb that
// changes anything except propose: no apply, write, exec, restart, approve,
// no session (which would hand it a claude token).
// Ablauf L-104
func TestTheWorkersHandReadsAndProposesNothingElse(t *testing.T) {
	env, _ := testBox(t) // laib init's policy.yml: no arbeiter line
	st, err := cli.LoadState(env)
	if err != nil {
		t.Fatal(err)
	}
	h, ok := st.Policy.Hands["arbeiter"]
	if !ok || h.Ceiling != "propose" {
		t.Fatalf("a policy.yml without the hand gets %+v (supplied %v), want ceiling propose", h, ok)
	}
	tiers := map[string]string{}
	for _, v := range mcp.Verbs {
		tiers[v.Name] = v.Tier
	}
	var names []string
	for _, tl := range mcp.Tools(st, "arbeiter") {
		name := strings.TrimPrefix(tl["name"].(string), "laib_")
		names = append(names, name)
		if tiers[name] != "read" && name != "propose" && name != "repair" {
			t.Errorf("arbeiter's tools/list holds laib_%s (tier %s): only reading verbs, propose and repair (#1489)", name, tiers[name])
		}
	}
	for _, want := range []string{"propose", "status", "context", "net", "inbox"} {
		if !slices.Contains(names, want) {
			t.Errorf("arbeiter cannot %s: %v", want, names)
		}
	}
	ctx := context.Background()
	for _, verb := range []string{"apply", "write", "exec", "restart", "start", "stop", "rollback", "approve", "reject", "restore", "converge",
		"person_invite", "calendar", "pause", "resume", "session", "note", "escalate", "wish", "ignore", "backup", "messen"} {
		if out, code := mcp.Call(ctx, env, st, "arbeiter", "laib_"+verb, map[string]any{"args": "werkstatt"}); code != cli.ExitRefused && code != cli.ExitUsage {
			t.Errorf("arbeiter calling laib_%s: exit %d (%s), want refused", verb, code, out)
		}
	}
}

// What a worker proposes waits for the owner like any proposal, and a
// template may mint an arbeiter token from a proposer of its own ceiling
// (#34): the werkstatt template's LAIB_ARBEITER_TOKEN is no token stronger
// than the template update that brings it.
// Ablauf L-104
func TestAWorkersProposalWaitsAndItsTokenIsMintedOnApprove(t *testing.T) {
	ctx := context.Background()
	env, _ := testBox(t)
	st, err := cli.LoadState(env)
	if err != nil {
		t.Fatal(err)
	}
	patch := "diff --git a/services/whoami/laib.yml b/services/whoami/laib.yml\n--- a/services/whoami/laib.yml\n+++ b/services/whoami/laib.yml\n@@ -3 +3,2 @@\n   - name: WHOAMI_TOKEN\n+  - {name: WHOAMI_ARBEITER, external: true, mint: arbeiter}\n"
	out, code := mcp.Call(ctx, env, st, "arbeiter", "laib_propose", map[string]any{"args": `"whoami liest die Box"`, "patch": patch})
	if code != cli.ExitOK {
		t.Fatalf("arbeiter's proposal: exit %d: %s", code, out)
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	if len(open) != 1 || open[0].Class != "human" || !slices.Contains(open[0].Mints, "arbeiter") {
		t.Fatalf("a proposal minting a token waits for a person: %+v", open)
	}
	store, _ := token.Load(cli.TokenPath(env))
	if slices.ContainsFunc(store.List(), func(r token.Record) bool { return r.Hand == "arbeiter" }) {
		t.Fatal("a token was minted before the owner approved")
	}
	if code := inbox.Approve(ctx, &cliEnv{Paths: env.Paths, Actor: "human:test", Out: io.Discard, ErrOut: io.Discard}, []string{strconv.Itoa(open[0].ID)}); code != cli.ExitOK {
		t.Fatalf("approve: exit %d", code)
	}
	store, _ = token.Load(cli.TokenPath(env))
	if !slices.ContainsFunc(store.List(), func(r token.Record) bool { return r.Hand == "arbeiter" }) {
		t.Fatalf("the approved apply minted no arbeiter token: %+v", store.List())
	}
}
