package mcp

import (
	"cmp"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/secrets"
	"github.com/mdopp/laib/internal/skill"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/skills"
)

// The Operator's skills (ADR 0023): the kernel holds the registry and
// decides what a skill may call; the Operator runs them.

// SkillsFor is the registry as hand, the caller, sees it: a tool is
// granted when it is an MCP verb that the skill's own hand (its binding in
// policy.yml, ADR 0039 §3) and the caller's both reach. The Operator calls
// as ops, so a skill bound to a narrower hand gets that hand's reach.
func SkillsFor(env *cli.Env, st *state.State, hand string) []skill.Skill {
	one := func(h, v string) string {
		tier, exposed := "", false
		for _, x := range Verbs {
			if x.Name == v {
				tier, exposed = x.Tier, x.MCP
			}
		}
		switch {
		case !exposed:
			return "kein MCP-Werkzeug"
		case !policy.Allowed(st.Policy, h, tier):
			return fmt.Sprintf("Stufe %s über der Decke %s von %s", tier, st.Policy.Hands[h].Ceiling, h)
		case !policy.MayVerb(st.Policy, h, v):
			return "policy.yml beschränkt " + h + " auf " + strings.Join(st.Policy.Hands[h].Verbs, ", ")
		}
		return ""
	}
	handOf := func(name string) string { return policy.SkillHand(st.Policy, name) }
	var ops []skill.Skill
	for _, s := range skill.Load(skills.FS, env.Paths.State) {
		if s.Wer == "laib" {
			ops = append(ops, s)
		}
	}
	return skill.Grant(ops, st.Policy.Skills, handOf, func(h, v string) string {
		if why := one(h, v); why != "" || h == hand {
			return why
		}
		return one(hand, v)
	})
}

// SkillGate says why a call made in a skill's name (X-Laib-Skill) may not
// run, or "": an unknown, refused or paused skill runs nothing, a running
// one only its granted tools.
func SkillGate(env *cli.Env, st *state.State, hand, name, verb string) string {
	return gate(SkillsFor(env, st, hand), name, verb)
}

func gate(sks []skill.Skill, name, verb string) string {
	sk := skill.Find(sks, name)
	switch {
	case sk == nil:
		return fmt.Sprintf("die Fähigkeit %q gibt es nicht", name)
	case sk.Status == "refused":
		return "die Fähigkeit " + name + " ist verweigert: " + sk.Refused
	case sk.Status == "paused":
		return "die Fähigkeit " + name + " ruht (policy.yml skills)"
	}
	for _, g := range sk.Granted {
		if g == verb {
			return ""
		}
	}
	if why := sk.Denied[verb]; why != "" {
		return verb + " ist der Fähigkeit " + name + " nicht gewährt: " + why
	}
	return verb + " gehört nicht zur Fähigkeit " + name
}

// SkillTools narrows a tools/list to what the skill may call.
func SkillTools(env *cli.Env, st *state.State, hand, name string, tools []map[string]any) []map[string]any {
	sks := SkillsFor(env, st, hand)
	var out []map[string]any
	for _, t := range tools {
		if gate(sks, name, strings.TrimPrefix(t["name"].(string), "laib_")) == "" {
			out = append(out, t)
		}
	}
	return out
}

// Skill: `laib skill list | enable <name> | pause <name>`. Listing is
// for everyone (the Operator reads it over MCP); the switch is a human's
// and a commit to policy.yml.
func Skill(ctx context.Context, env *cli.Env, args []string) int {
	st, err := cli.LoadState(env)
	if err != nil {
		return env.Fail(err)
	}
	sks := SkillsFor(env, st, "ops")
	if len(args) == 0 || args[0] == "list" {
		if env.JSON {
			return cli.Emit(env, listed(env, st, sks))
		}
		word := map[string]string{"active": "aktiv", "paused": "ruht", "refused": "verweigert"}
		for _, s := range sks {
			fmt.Fprintf(env.W(), "%-10s %-14s %s\n", word[s.Status], s.Name, s.Description)
			fmt.Fprintf(env.W(), "           unter der Hand %s\n", s.Hand)
			if s.Refused != "" {
				fmt.Fprintf(env.W(), "           %s\n", s.Refused)
			}
			for tool, why := range s.Denied {
				fmt.Fprintf(env.W(), "           ohne %s: %s\n", tool, why)
			}
		}
		return cli.ExitOK
	}
	if len(args) != 2 || (args[0] != "enable" && args[0] != "pause") {
		return env.Fail(errors.New("usage: laib skill list | enable <name> | pause <name>"))
	}
	if proposal.Hand(env.Actor) != "human" {
		return cli.Refused(env, "only a human enables or pauses a skill")
	}
	if skill.Find(sks, args[1]) == nil {
		return env.Fail(fmt.Errorf("no skill %q (laib skill list)", args[1]))
	}
	value := map[string]string{"enable": "active", "pause": "paused"}[args[0]]
	if err := state.SetBlock(filepath.Join(env.Paths.State, "policy.yml"), "skills", args[1], value); err != nil {
		return env.Fail(err)
	}
	if err := proposal.CommitDirty(ctx, env.Paths.State, env.Actor); err != nil {
		return env.Fail(err)
	}
	journal.Append(env.Paths.Journal, journal.Entry{Actor: env.Actor, Verb: "skill", Result: "info", Detail: args[0] + " " + args[1]})
	fmt.Fprintf(env.W(), "%s: %s\n", args[1], map[string]string{"active": "aktiv", "paused": "ruht"}[value])
	return cli.ExitOK
}

// Runs is each skill's last run as the Operator reports it on /ready, nil
// when it does not answer; cmd/laib wires it (diag reads /ready).
var Runs = func() map[string]skill.Run { return nil }

// listed is laib skill list for Homes' Skills area (ADR 0039 §6): the
// Operator's Pflichten with their time in words and their last and next
// run; with a Werkstatt on the box its Pflichten (wer werkstatt), their
// last run as werkstatt-routinen keeps it; the Grundsätze (wer lesen) and
// the Werkstatt's knowledge, read only. The
// Operator (ops) reads the list every minute and needs none of that: it
// gets the Pflichten alone and /ready is not asked for its own runs.
func listed(env *cli.Env, st *state.State, sks []skill.Skill) []skill.Skill {
	if proposal.Hand(env.Actor) == "ops" {
		return sks
	}
	tick, _ := time.ParseDuration(st.Box.Operator.Tick)
	tick, reportAt := cmp.Or(tick, 10*time.Minute), cmp.Or(st.Box.Operator.ReportAt, "07:00")
	skill.Times(sks, time.Now(), tick, reportAt, Runs())
	var more []skill.Skill
	for _, s := range skill.Load(skills.FS, env.Paths.State) {
		if s.Wer == "lesen" || s.Wer == "werkstatt" && st.Services["werkstatt"] != nil {
			more = append(more, s)
		}
	}
	skill.Times(more, time.Now(), tick, reportAt, werkstattRuns(st))
	sks = append(sks, more...)
	if text := wissen(env, st); text != "" {
		sks = append(sks, skill.Wissen(text))
	}
	return sks
}

// wissen is the Werkstatt's knowledge (laib#1347), WISSEN.md in its
// declared data path …/werkstatt/wissen, the box's secrets scrubbed; ""
// when the box has no Werkstatt or no knowledge yet.
func wissen(env *cli.Env, st *state.State) string {
	b := werkstattFile(st, "wissen", "WISSEN.md")
	if len(b) == 0 {
		return ""
	}
	sec, _ := secrets.Load(env.Paths.Secrets, env.Paths.Key)
	return journal.Scrub(string(b), sec)
}

// werkstattRuns is each Werkstatt Pflicht's last run as werkstatt-routinen
// keeps it, routinen.json in dev's home (its first sight of a skill starts
// the clock there too); nil when Laib cannot read it.
func werkstattRuns(st *state.State) map[string]skill.Run {
	var last map[string]time.Time
	json.Unmarshal(werkstattFile(st, "home", ".local/state/werkstatt/routinen.json"), &last)
	runs := map[string]skill.Run{}
	for name, at := range last {
		runs[name] = skill.Run{At: at}
	}
	return runs
}

// werkstattFile is one file in the Werkstatt's declared data path named
// dir, read inside that folder as laib read reads (os.Root), at most 1 MiB;
// nil when the box has no Werkstatt or the file is not there.
func werkstattFile(st *state.State, dir, name string) []byte {
	svc := st.Services["werkstatt"]
	if svc == nil {
		return nil
	}
	for _, p := range state.DataPaths(st, svc) {
		if filepath.Base(p) != dir {
			continue
		}
		root, err := os.OpenRoot(p)
		if err != nil {
			return nil
		}
		defer root.Close()
		f, err := root.Open(name)
		if err != nil {
			return nil
		}
		defer f.Close()
		b, _ := io.ReadAll(io.LimitReader(f, 1<<20))
		return b
	}
	return nil
}
