package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/pages"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/token"
)

// ADR 0039 §6, „Probe“: what a trial proposes — over MCP with the session's
// header X-Laib-Probe or the argument probe — is filed as a Probe: shown in
// the Inbox and in laib inbox's JSON, never approved: not over MCP, not by a
// tap on the page, not by „Alle freigeben“, not by the dial (values: auto in
// the default policy). Ablauf L-120
func TestAProbeIsShownEverywhereAndApprovedNowhere(t *testing.T) {
	env, _ := testBox(t)
	store, _ := token.Load(cli.TokenPath(env))
	ops, _, _ := store.Mint("ops", 0, "test")
	claude, _, _ := store.Mint("claude", 0, "test")
	srv := httptest.NewServer(mcp.Handler(env))
	t.Cleanup(srv.Close)
	call := func(tok string, probeHeader bool, tool string, args map[string]any) (string, bool) {
		t.Helper()
		body, _ := json.Marshal(map[string]any{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": map[string]any{"name": tool, "arguments": args}})
		req, _ := http.NewRequest("POST", srv.URL, bytes.NewReader(body))
		req.Header.Set("Authorization", "Bearer "+tok)
		if probeHeader {
			req.Header.Set("X-Laib-Probe", "1")
		}
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		var r struct {
			Result struct {
				Content []struct{ Text string } `json:"content"`
				IsError bool                    `json:"isError"`
			} `json:"result"`
		}
		json.NewDecoder(resp.Body).Decode(&r)
		if len(r.Result.Content) == 0 {
			return "", r.Result.IsError
		}
		return r.Result.Content[0].Text, r.Result.IsError
	}
	open := func() map[int]*proposal.Proposal {
		ps, _ := proposal.List(cli.InboxDir(env), true)
		out := map[int]*proposal.Proposal{}
		for _, p := range ps {
			out[p.ID] = p
		}
		return out
	}

	// the session's header marks it, though the worker never said so
	if text, isErr := call(ops, true, "laib_propose", map[string]any{"reason": "ausprobiert", "service": "whoami", "key": "GRUSS", "value": "moin"}); isErr {
		t.Fatalf("propose with X-Laib-Probe: %s", text)
	}
	// the argument marks it too
	if text, isErr := call(ops, false, "laib_propose", map[string]any{"reason": "auch ausprobiert", "service": "whoami", "key": "ABSCHIED", "value": "tschuess", "probe": true}); isErr {
		t.Fatalf("propose with probe: true: %s", text)
	}
	real := proposeService(t, env, "w1") // a real card beside them, for „Alle freigeben“
	ps := open()
	var probes []int
	for id, p := range ps {
		if p.Probe {
			probes = append(probes, id)
		}
	}
	if len(probes) != 2 || ps[real.ID] == nil || ps[real.ID].Probe {
		t.Fatalf("want two open probes (the dial left them, values: auto) and the real one: %v", ps)
	}

	// laib inbox's JSON carries the mark, for Homes
	if text, _ := call(claude, false, "laib_inbox", map[string]any{}); strings.Count(text, `"probe": true`)+strings.Count(text, `"probe":true`) != 2 {
		t.Errorf("laib inbox does not say probe twice:\n%s", text)
	}
	// over MCP: refused in words
	for _, id := range probes {
		if text, isErr := call(claude, false, "laib_approve", map[string]any{"args": fmt.Sprint(id)}); !isErr || !strings.Contains(text, "Probe") {
			t.Errorf("MCP approve of probe #%d: %v %q", id, isErr, text)
		}
	}

	// on the page: the card says it, has no Freigeben; „Alle freigeben“ leaves it out; a POST changes nothing
	do := inboxMux(env)
	body := do("GET", "/inbox", nil)
	if !strings.Contains(body, "Probe</strong> aus einem Ausprobieren — ändert nichts, kann nicht freigegeben werden") {
		t.Errorf("the Inbox does not show the probe as one:\n%s", body)
	}
	for _, id := range probes {
		if strings.Contains(body, fmt.Sprintf("/inbox/%d/approve", id)) {
			t.Errorf("probe #%d has a Freigeben button", id)
		}
		if !strings.Contains(body, fmt.Sprintf("/inbox/%d/reject", id)) {
			t.Errorf("probe #%d cannot be rejected", id)
		}
	}
	confirm := do("GET", "/inbox/alle", nil)
	if strings.Count(confirm, "name=id") != 1 || !strings.Contains(confirm, fmt.Sprintf("value=%d", real.ID)) && !strings.Contains(confirm, fmt.Sprintf(`value="%d"`, real.ID)) {
		t.Errorf("„Alle freigeben“ covers more than the real card:\n%s", confirm)
	}
	do("POST", fmt.Sprintf("/inbox/%d/approve", probes[0]), nil)
	until(t, "the page's decision done", func() bool { return pages.DecisionState(probes[0]) == "" })
	if p := open()[probes[0]]; p == nil || p.Status != "open" || !p.Probe {
		t.Fatalf("a tap on the page approved probe #%d: %+v", probes[0], p)
	}
}
