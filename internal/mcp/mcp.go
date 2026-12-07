package mcp

import (
	"bytes"
	"cmp"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"slices"
	"strings"
	"sync"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/token"
)

// MCP over streamable HTTP, JSON-RPC 2.0, stdlib only. The tool list is the
// verb table filtered by the hand's ceiling (docs/INTERFACE.md); a call runs
// the verb in-process with --json, writing to its own buffers. Read verbs
// share Mu; anything that changes the box takes it alone (#289), on top
// of the apply lock the mutating verbs hold.
var Mu sync.RWMutex

// DoorHands are the hands of programs behind the verb door, with the
// ceiling their calls back run under whatever they send (ADR 0027):
// laib-haushalt proposes, and the dial applies nothing it proposes.
var DoorHands = map[string]string{"haushalt": "propose"}

type ceilingKey struct{}

type skillKey struct{}

// InSkill marks ctx as a call in a skill's name (X-Laib-Skill); SkillOf
// reads it: a wish says which skill filed it (#978).
func InSkill(ctx context.Context, skill string) context.Context {
	return context.WithValue(ctx, skillKey{}, skill)
}

func SkillOf(ctx context.Context) string { s, _ := ctx.Value(skillKey{}).(string); return s }

type rpcRequest struct {
	ID     json.RawMessage `json:"id"`
	Method string          `json:"method"`
	Params json.RawMessage `json:"params"`
}

type rpcError struct {
	Code    int    `json:"code"`
	Message string `json:"message"`
}

func rpcReply(w http.ResponseWriter, id json.RawMessage, result any, rerr *rpcError) {
	w.Header().Set("Content-Type", "application/json")
	msg := map[string]any{"jsonrpc": "2.0", "id": id}
	if rerr != nil {
		msg["error"] = rerr
	} else {
		msg["result"] = result
	}
	json.NewEncoder(w).Encode(msg)
}

// MaxBody fits envelope.MaxWrite (8 MiB, a test holds it) JSON-escaped, six bytes a byte (#1238).
const MaxBody = 6*8<<20 + 1<<20

// Handler authenticates the bearer, then dispatches; a body over MaxBody is answered, not reset.
func Handler(env *cli.Env) http.HandlerFunc {
	h := handler(env)
	return func(w http.ResponseWriter, r *http.Request) {
		if body, _ := io.ReadAll(io.LimitReader(r.Body, MaxBody+1)); len(body) <= MaxBody {
			r.Body = io.NopCloser(bytes.NewReader(body))
			h(w, r)
			return
		}
		io.Copy(io.Discard, io.LimitReader(r.Body, 4*MaxBody))
		rpcReply(w, nil, nil, &rpcError{-32600, fmt.Sprintf("Anfrage zu groß: höchstens %d MiB", MaxBody>>20)})
	}
}

func handler(env *cli.Env) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			http.Error(w, "POST only", http.StatusMethodNotAllowed)
			return
		}
		bearer := strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer ")
		store, err := token.Load(cli.TokenPath(env))
		if err != nil {
			http.Error(w, err.Error(), http.StatusInternalServerError)
			return
		}
		rec, ok := store.Lookup(bearer, time.Now())
		if bearer == "" || !ok {
			w.Header().Set("WWW-Authenticate", "Bearer")
			http.Error(w, "unauthorized", http.StatusUnauthorized)
			return
		}
		st, err := cli.LoadState(env)
		if err != nil {
			http.Error(w, "state: "+err.Error(), http.StatusServiceUnavailable)
			return
		}
		body, _ := io.ReadAll(r.Body) // bounded by Handler's readBody
		var req rpcRequest
		if err := json.Unmarshal(body, &req); err != nil {
			rpcReply(w, nil, nil, &rpcError{-32700, "parse error"})
			return
		}
		hand, ctx := doorCaller(env, r, rec.Hand)
		// a call in a skill's name (ADR 0023): only the skill's granted tools
		inSkill := r.Header.Get("X-Laib-Skill")
		ctx = InSkill(ctx, inSkill)
		if r.Header.Get("X-Laib-Probe") != "" { // a trial's session (ADR 0039 §6): every proposal it makes is a Probe
			ctx = proposal.WithProbe(ctx)
		}
		switch req.Method {
		case "initialize":
			rpcReply(w, req.ID, map[string]any{
				"protocolVersion": "2025-03-26",
				"capabilities":    map[string]any{"tools": map[string]any{}},
				"serverInfo":      map[string]any{"name": "laib", "version": cli.Version},
				"instructions":    "Laib is the control plane of this box. Your hand is " + hand + " (ceiling " + st.Policy.Hands[hand].Ceiling + "). Run laib_context first. Changes below your ceiling become proposals a human approves.",
			}, nil)
		case "notifications/initialized", "ping":
			rpcReply(w, req.ID, map[string]any{}, nil)
		case "tools/list":
			tools := Tools(st, hand)
			if inSkill != "" {
				tools = SkillTools(env, st, hand, inSkill, tools)
			}
			rpcReply(w, req.ID, map[string]any{"tools": tools}, nil)
		case "tools/call":
			var p struct {
				Name string         `json:"name"`
				Args map[string]any `json:"arguments"`
			}
			json.Unmarshal(req.Params, &p)
			if inSkill != "" {
				if why := SkillGate(env, st, hand, inSkill, strings.TrimPrefix(p.Name, "laib_")); why != "" {
					rpcReply(w, req.ID, map[string]any{"content": []map[string]string{{"type": "text", "text": "nicht ausgeführt: " + why}}, "isError": true}, nil)
					return
				}
			}
			out, code := Call(ctx, env, st, hand, p.Name, p.Args)
			rpcReply(w, req.ID, map[string]any{"content": []map[string]string{{"type": "text", "text": out}}, "isError": code != cli.ExitOK}, nil)
		default:
			rpcReply(w, req.ID, nil, &rpcError{-32601, "method not found: " + req.Method})
		}
	}
}

// doorCaller: a call back from behind the verb door (ADR 0026, 0027) runs
// under its ceiling: the header can only lower it, a door hand is held to
// its own; on the door's Auftrag (#1234) it is the caller's, for that verb's
// kernel part only.
func doorCaller(env *cli.Env, r *http.Request, hand string) (string, context.Context) {
	ctx, ceiling := r.Context(), r.Header.Get("X-Laib-Ceiling")
	if ceiling != "" && policy.Index(ceiling) < 0 {
		ceiling = "read"
	}
	if a, ok := readAuftrag(env, r.Header.Get("X-Laib-Auftrag"), time.Now()); ok && DoorHands[hand] != "" {
		hand, ceiling, ctx = proposal.Hand(a.actor), "", context.WithValue(ctx, auftragKey{}, a)
	}
	if c, ok := DoorHands[hand]; ok && (ceiling == "" || policy.Index(ceiling) > policy.Index(c)) {
		ceiling = c
	}
	return hand, context.WithValue(ctx, ceilingKey{}, ceiling)
}

// Tools derives the tool list from the verb table.
func Tools(st *state.State, hand string) []map[string]any {
	var tools []map[string]any
	for _, v := range Verbs {
		if !v.MCP || v.Behind != "" || !v.For(hand) || !policy.Allowed(st.Policy, hand, v.Tier) || !policy.MayVerb(st.Policy, hand, v.Name) {
			continue
		}
		tools = append(tools, map[string]any{
			"name":        "laib_" + v.Name,
			"description": v.Help + " (tier " + v.Tier + ")",
			"inputSchema": mcpSchema(st, v.Name),
		})
	}
	return tools
}

func InputSchema(verb string) map[string]any {
	props := map[string]any{
		"args": map[string]any{"type": "string", "description": "arguments exactly as on the command line, e.g. \"media --since 2h\" or \"\\\"reason text\\\"\""},
	}
	if verb == "write" {
		props["stdin"] = map[string]any{"type": "string", "description": "the file content"}
	}
	if verb == "propose" {
		props["args"] = map[string]any{"type": "string", "description": "the reason in quotes, plus --set services/<svc>/values.yml:KEY=VALUE (repeatable), --path box.yml:a.b.c=VALUE, --add <template> [--name <svc>] [KEY=VALUE…], or --patch together with the patch property"}
		props["patch"] = map[string]any{"type": "string", "description": "a unified diff against the state repo root (paths like services/x/values.yml); applied in a worktree, validated, refused if the state does not load"}
	}
	return map[string]any{"type": "object", "properties": props}
}

// readActions are the actions of a writing verb that only read (#1030):
// Homes' list of Box-Aufgaben waited for every running call. skill list
// ("" is list too) is Homes' Skills tab: behind a running laib diag it
// waited 3.5 s instead of 0.14 s, and every read after it waited with it
// (owner 2026-12-07: „Skills … dauert fast 10 Sekunden“).
var readActions = map[string][]string{"aufgabe_kern": {"list"}, "skill": {"list", ""}}

// Call runs one verb as the hand, capturing stdout.
func Call(ctx context.Context, env *cli.Env, st *state.State, hand, name string, args map[string]any) (string, int) {
	verbName := strings.TrimPrefix(name, "laib_")
	var v *cli.Verb
	for i := range Verbs {
		if Verbs[i].Name == verbName {
			v = &Verbs[i]
		}
	}
	if v == nil || !v.MCP {
		return "unknown tool " + name, cli.ExitUsage
	}
	// a door verb's kernel part runs on its Auftrag only, which the kernel signed
	// once it let the caller in: the caller's checks were the door verb's (#1234)
	a, _ := ctx.Value(auftragKey{}).(auftrag)
	if v.Behind != a.verb {
		return fmt.Sprintf("%s läuft nur im Auftrag der Tür, aus laib-haushalt: dort nur der Kern-Teil seines Verbs (#1234)", verbName), cli.ExitRefused
	}
	if a.verb == "" && !v.For(hand) {
		return fmt.Sprintf("%s ist nur für %s, nicht für die Hand %s", verbName, strings.Join(v.Hands, ", "), hand), cli.ExitRefused
	}
	if a.verb == "" && !policy.Allowed(st.Policy, hand, v.Tier) {
		return fmt.Sprintf("%s may not %s (tier %s); propose instead", hand, verbName, v.Tier), cli.ExitRefused
	}
	if a.verb == "" && !policy.MayVerb(st.Policy, hand, verbName) {
		return fmt.Sprintf("%s may not %s: policy.yml limits it to %s", hand, verbName, strings.Join(st.Policy.Hands[hand].Verbs, ", ")), cli.ExitRefused
	}
	ceiling, _ := ctx.Value(ceilingKey{}).(string)
	if ceiling != "" && policy.Index(v.Tier) > policy.Index(ceiling) {
		return fmt.Sprintf("%s ist Stufe %s; ein Programm hinter der Tür darf höchstens %s", verbName, v.Tier, ceiling), cli.ExitRefused
	}
	callArgs, stdin, err := Argv(st, verbName, args)
	if err != nil {
		return "ungültige Argumente für " + name + ": " + err.Error() + " — nicht ausgeführt", cli.ExitUsage
	}
	// reads run side by side; a verb that changes something runs alone (#289),
	// and so does a verb's writing action while its reading ones run side by
	// side (#1030); a verb behind the door takes nothing: its call back does
	// (ADR 0027)
	action, _ := args["action"].(string)
	if s, _ := args["args"].(string); action == "" {
		action = append(SplitArgs(s), "")[0]
	}
	switch {
	case v.Door:
	case v.Tier == "read" && verbName != "skill" && verbName != "template" && verbName != "session",
		slices.Contains(readActions[verbName], action):
		Mu.RLock()
		defer Mu.RUnlock()
	default:
		Mu.Lock()
		defer Mu.Unlock()
	}
	// the verb writes to its own buffers (#43, #289): neither the process's
	// stdout nor its stderr is ever swapped, so nothing another goroutine
	// prints can land in a reply
	var buf, errBuf bytes.Buffer
	callEnv := &cli.Env{Paths: env.Paths, JSON: true, Actor: cmp.Or(a.actor, hand), MCP: true, Out: &buf, ErrOut: &errBuf, Ceiling: ceiling}
	if stdin != "" {
		callEnv.In = strings.NewReader(stdin)
	}
	code := v.Run(ctx, callEnv, callArgs)
	out := buf.String()
	if e := strings.TrimSpace(errBuf.String()); e != "" {
		if out != "" {
			out += "\n"
		}
		out += e
	}
	return out, code
}

// Hold takes Mu alone, as Call does for a verb that changes something, in
// a verb whose call goes only in part through the door (wish, #1051): Call
// takes nothing for it, since laib-haushalt's call back would wait for the
// lock its caller holds; the kernel's own forms take it here. Outside an
// MCP call it takes nothing, as Call.
func Hold(env *cli.Env) func() {
	if !env.MCP {
		return func() {}
	}
	Mu.Lock()
	return Mu.Unlock
}

// SplitArgs splits a command-line string, honouring double quotes.
func SplitArgs(s string) []string {
	var out []string
	var cur strings.Builder
	inQuote := false
	has := false
	for _, c := range s {
		switch {
		case c == '"':
			inQuote = !inQuote
			has = true
		case c == ' ' && !inQuote:
			if has {
				out = append(out, cur.String())
				cur.Reset()
				has = false
			}
		default:
			cur.WriteRune(c)
			has = true
		}
	}
	if has {
		out = append(out, cur.String())
	}
	return out
}
