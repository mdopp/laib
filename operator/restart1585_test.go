package operator

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
)

// #1585, the box on 2026-12-14 11:11 UTC: the Werkstatt went red on a parity
// finding („skill: versprochen, aber nicht da“), which offers no restart. The
// first aid only read logs; then the model of vorfall restarted the Werkstatt,
// which could not help, and escalated two minutes later. The owner: restart
// only when the finding is one a restart can fix; never on parity,
// configuration, login or permission — there escalate once with the reason.
const redParitaet = `{"severity":"rot","probe":"status","service":"werkstatt","detail":"Fähigkeiten der Claude-Spur (eigener Container, Hand arbeiter): 1 nicht wie versprochen (Exit 1: skill: versprochen, aber nicht da)"}`

// redWhoami is diag's answer for a service whose health is red: it offers the restart, as diag does.
const redWhoami = `[{"severity":"rot","probe":"health","service":"whoami","detail":"health red","repair":["restart","whoami"]}]`

// modelSaying is a model that answers with script, one reply per request, and
// keeps every request it got: what the runner told it.
func modelSaying(t *testing.T, script []Message) (*httptest.Server, *[]string) {
	t.Helper()
	var mu sync.Mutex
	var seen []string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		defer mu.Unlock()
		switch r.URL.Path {
		case "/api/model-lease":
			w.Write([]byte(household))
		case "/v1/models":
			w.Write([]byte(loaded))
		case "/v1/chat/completions":
			b, _ := io.ReadAll(r.Body)
			seen = append(seen, string(b))
			m := script[min(len(seen)-1, len(script)-1)]
			json.NewEncoder(w).Encode(map[string]any{"choices": []map[string]any{{"message": m}}})
		default:
			http.NotFound(w, r)
		}
	}))
	t.Cleanup(srv.Close)
	return srv, &seen
}

// Ablauf L-194
func TestTheModelRestartsOnlyWhatAFindingSaysARestartFixes(t *testing.T) {
	llm, seen := modelSaying(t, []Message{
		{Role: "assistant", ToolCalls: []ToolCall{tcall("1", "laib_restart", `{"service":"werkstatt"}`)}},
		{Role: "assistant", ToolCalls: []ToolCall{tcall("2", "laib_escalate", `{"service":"werkstatt","summary":"Parität: skill kommt erst mit Laib 2.82.0; ein Neustart hilft nicht."}`)}},
		{Role: "assistant", ToolCalls: []ToolCall{tcall("3", "laib_note", `{"kind":"incident","text":"Die Werkstatt ist rot, weil ein versprochenes Werkzeug erst mit Laib 2.82.0 kommt. Eskaliert."}`)}},
		{Role: "assistant", Content: "fertig"},
	})
	mcp, calls := fakeMCP(t, map[string]string{"laib_diag": "[" + redParitaet + "]", "laib_logs": "{}"})
	op := &Operator{Skills: "../skills", MCP: &MCP{URL: mcp.URL, Token: "tok"}, LLM: &LLM{URL: llm.URL + "/v1", Model: "qwen"}, Home: t.TempDir()}
	tr := Trigger{Kind: "event", Service: "werkstatt", Detail: "werkstatt: status " + "Fähigkeiten der Claude-Spur …", Opened: true}
	s, err := op.Run(context.Background(), skillFor(t, tr, ""), tr)
	if err != nil {
		t.Fatal(err)
	}
	if n := countPrefix(*calls, "laib_restart"); n != 0 {
		t.Fatalf("a parity finding restarted the Werkstatt (%d×): %v", n, *calls)
	}
	all := strings.Join(*seen, "\n")
	if !strings.Contains(all, "kein Neustart von werkstatt") || !strings.Contains(all, "eskaliere einmal mit diesem Grund") {
		t.Fatalf("the model was not told why its restart did not run: %s", all)
	}
	if n := countPrefix(*calls, "laib_escalate"); n != 1 || s.Outcome != "escalated" {
		t.Fatalf("not escalated once with the reason: %d %+v %v", n, s, *calls)
	}

	// a finding that offers the restart (a unit failed): the model's restart runs
	llm2, _ := modelSaying(t, []Message{
		{Role: "assistant", ToolCalls: []ToolCall{tcall("1", "laib_restart", `{"service":"bote"}`)}},
		{Role: "assistant", ToolCalls: []ToolCall{tcall("2", "laib_note", `{"kind":"incident","text":"Der Bote lief nicht und ist neu gestartet."}`)}},
		{Role: "assistant", Content: "fertig"},
	})
	mcp2, calls2 := fakeMCP(t, map[string]string{"laib_diag": "[" + redBote + "]", "laib_logs": boteLogs, "laib_restart": "grün: bote"})
	op2 := &Operator{Skills: "../skills", MCP: &MCP{URL: mcp2.URL, Token: "tok"}, LLM: &LLM{URL: llm2.URL + "/v1", Model: "qwen"}, Home: t.TempDir()}
	tr2 := Trigger{Kind: "event", Service: "bote", Detail: "bote: apply rot"} // a red the kernel posted: no restart in the trigger, diag offers it
	if _, err := op2.Run(context.Background(), skillFor(t, tr2, ""), tr2); err != nil {
		t.Fatal(err)
	}
	if n := countPrefix(*calls2, "laib_restart"); n != 1 {
		t.Fatalf("a restart its finding offers did not run: %v", *calls2)
	}
}
