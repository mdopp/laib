package main

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/token"
)

// ADR 0039: moving a skill to a SKILL.md weakens nothing. The moved
// aktualisierung, called through the kernel's MCP with the ops hand's token
// in its name (X-Laib-Skill), is refused restart, apply, exec and write —
// the kernel's per-skill narrowing to its allowed-tools, whatever the
// Operator's RULES say. The control: the same hand outside the skill is not
// stopped by the skill gate, and the skill's own tools pass it.
func TestTheMovedAktualisierungIsNarrowedInTheKernel(t *testing.T) {
	env, _ := testBox(t)
	store, _ := token.Load(cli.TokenPath(env))
	ops, _, _ := store.Mint("ops", 0, "test")
	srv := httptest.NewServer(mcp.Handler(env))
	t.Cleanup(srv.Close)
	call := func(skill, method, tool string) (string, bool) {
		t.Helper()
		params := map[string]any{}
		if tool != "" {
			params = map[string]any{"name": tool, "arguments": map[string]any{"service": "whoami"}}
		}
		body, _ := json.Marshal(map[string]any{"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
		req, _ := http.NewRequest("POST", srv.URL, bytes.NewReader(body))
		req.Header.Set("Authorization", "Bearer "+ops)
		if skill != "" {
			req.Header.Set("X-Laib-Skill", skill)
		}
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		var r struct {
			Result json.RawMessage `json:"result"`
		}
		json.NewDecoder(resp.Body).Decode(&r)
		var c struct {
			Content []struct{ Text string } `json:"content"`
			IsError bool                    `json:"isError"`
		}
		json.Unmarshal(r.Result, &c)
		if len(c.Content) == 0 {
			return string(r.Result), c.IsError
		}
		return c.Content[0].Text, c.IsError
	}
	for _, tool := range []string{"laib_restart", "laib_apply", "laib_exec", "laib_write"} {
		text, isErr := call("aktualisierung", "tools/call", tool)
		if !isErr || !strings.HasPrefix(text, "nicht ausgeführt: ") || !strings.Contains(text, "aktualisierung") {
			t.Errorf("%s in aktualisierung's name was not refused by the kernel: %v %q", tool, isErr, text)
		}
		if text, _ := call("", "tools/call", tool); strings.Contains(text, "Fähigkeit") {
			t.Errorf("control: the ops hand outside a skill met the skill gate on %s: %q", tool, text)
		}
	}
	if text, _ := call("aktualisierung", "tools/call", "laib_inbox"); strings.Contains(text, "Fähigkeit aktualisierung") {
		t.Errorf("aktualisierung's own tool was refused: %q", text)
	}
	list, _ := call("aktualisierung", "tools/list", "")
	for _, tool := range []string{"laib_restart", "laib_apply", "laib_exec", "laib_write"} {
		if strings.Contains(list, `"`+tool+`"`) {
			t.Errorf("aktualisierung's tools/list offers %s", tool)
		}
	}
	if !strings.Contains(list, `"laib_propose"`) || !strings.Contains(list, `"laib_updates"`) {
		t.Errorf("aktualisierung's tools/list lacks its own tools: %s", list)
	}
}
