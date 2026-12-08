package main

import (
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/state"
	"gopkg.in/yaml.v3"
)

// ADR 0039 §3: each built-in Pflicht runs under the narrowest hand the
// policy Laib ships binds it to, and moving it there changes nothing it may
// do: its grant under its hand is its grant under ops, as before the
// binding. Narrowest: a Pflicht whose tools pflicht-lesen covers runs there,
// else pflicht-vorschlagen, else ops; and each of the two hands holds no verb
// that none of its Pflichten names.
func TestEachPflichtRunsUnderTheNarrowestHand(t *testing.T) {
	var def state.Policy
	if err := yaml.Unmarshal([]byte(state.DefaultPolicy), &def); err != nil {
		t.Fatal(err)
	}
	if err := policy.Validate(def); err != nil {
		t.Fatal(err)
	}
	env := &cliEnv{Paths: boxfs.Paths{State: t.TempDir()}}
	bound := mcp.SkillsFor(env, &state.State{Policy: def}, "ops")
	unbound := def
	unbound.SkillHands = nil
	before := mcp.SkillsFor(env, &state.State{Policy: unbound}, "ops")
	used := map[string][]string{}
	for i, sk := range bound {
		if sk.Status != "active" {
			t.Fatalf("%s is %s: %s", sk.Name, sk.Status, sk.Refused)
		}
		if def.SkillHands[sk.Name] == "" || sk.Hand != def.SkillHands[sk.Name] {
			t.Errorf("%s: not bound in the default policy (hand %q)", sk.Name, sk.Hand)
		}
		if before[i].Hand != "ops" || !slices.Equal(sk.Granted, before[i].Granted) {
			t.Errorf("%s: its grant under %s %v is not its grant under ops %v", sk.Name, sk.Hand, sk.Granted, before[i].Granted)
		}
		tools := append(slices.Clone(sk.Tools), sk.More...)
		want := "ops"
		for _, h := range []string{"pflicht-lesen", "pflicht-vorschlagen"} {
			if !slices.ContainsFunc(tools, func(v string) bool { return !slices.Contains(def.Hands[h].Verbs, v) }) {
				want = h
				break
			}
		}
		if sk.Hand != want {
			t.Errorf("%s runs under %s, the narrowest hand covering %v is %s", sk.Name, sk.Hand, tools, want)
		}
		used[sk.Hand] = append(used[sk.Hand], tools...)
	}
	for _, h := range []string{"pflicht-lesen", "pflicht-vorschlagen"} {
		if hand := def.Hands[h]; hand.Ceiling != "propose" {
			t.Errorf("%s: ceiling %s, a Pflicht's hand without restart or apply stays at propose", h, hand.Ceiling)
		}
		for _, v := range def.Hands[h].Verbs {
			if !slices.Contains(used[h], v) {
				t.Errorf("%s holds %s, which none of its Pflichten names", h, v)
			}
		}
	}
	if def.SkillHands["vorfall"] != "ops" {
		t.Errorf("vorfall restarts and applies its own proposal: it stays under ops, got %q", def.SkillHands["vorfall"])
	}
}

// The binding bites (ADR 0039 §3): the same file is granted propose under
// ops and refused it under pflicht-lesen, which lacks it; the refusal names
// the hand, and diag's fix grants it to that hand, not to ops.
func TestTheBoundHandNarrowsASkill(t *testing.T) {
	dir := t.TempDir()
	os.MkdirAll(filepath.Join(dir, "skills", "eigen"), 0o755)
	md := "---\nname: eigen\ndescription: Liest und schlägt vor.\nmetadata:\n  wer: laib\n  trigger: \"0 9 * * 1\"\nallowed-tools: laib_status laib_propose laib_note\n---\nLies und schlag vor.\n"
	if err := os.WriteFile(filepath.Join(dir, "skills", "eigen", "SKILL.md"), []byte(md), 0o644); err != nil {
		t.Fatal(err)
	}
	env := &cliEnv{Paths: boxfs.Paths{State: dir}}
	p := state.Policy{Hands: map[string]state.Hand{
		"ops":           {Ceiling: "apply"},
		"pflicht-lesen": {Ceiling: "propose", Verbs: []string{"status", "note"}},
	}}
	free := mcp.SkillsFor(env, &state.State{Policy: p}, "ops")
	if sk := findSkill(free, "eigen"); sk == nil || sk.Hand != "ops" || !slices.Contains(sk.Granted, "propose") {
		t.Fatalf("control: unbound, eigen runs under ops with propose: %+v", sk)
	}
	p.SkillHands = map[string]string{"eigen": "pflicht-lesen"}
	sk := findSkill(mcp.SkillsFor(env, &state.State{Policy: p}, "ops"), "eigen")
	if sk.Hand != "pflicht-lesen" || slices.Contains(sk.Granted, "propose") || !strings.Contains(sk.Denied["propose"], "pflicht-lesen") {
		t.Fatalf("bound to pflicht-lesen, eigen still proposes: hand %s, granted %v, denied %v", sk.Hand, sk.Granted, sk.Denied)
	}
	if why := mcp.SkillGate(env, &state.State{Policy: p}, "ops", "eigen", "propose"); !strings.Contains(why, "pflicht-lesen") {
		t.Errorf("the kernel's gate let eigen propose under pflicht-lesen: %q", why)
	}
	// the caller's hand narrows too: a skill bound to a wider hand than the caller's gets the caller's reach
	p.Hands["ops"] = state.Hand{Ceiling: "apply", Verbs: []string{"status", "note"}}
	p.Hands["breit"] = state.Hand{Ceiling: "propose"}
	p.SkillHands["eigen"] = "breit"
	if sk := findSkill(mcp.SkillsFor(env, &state.State{Policy: p}, "ops"), "eigen"); slices.Contains(sk.Granted, "propose") {
		t.Errorf("a binding widened the caller's reach: %v", sk.Granted)
	}
}

// A binding names a hand that exists and is not a human's.
func TestASkillIsBoundOnlyToAHandThatExists(t *testing.T) {
	for _, h := range []string{"gibtsnicht", "human"} {
		p := state.Policy{Hands: map[string]state.Hand{"ops": {Ceiling: "apply"}, "human": {Ceiling: "destroy"}}, SkillHands: map[string]string{"x": h}}
		if err := policy.Validate(p); err == nil || !strings.Contains(err.Error(), "skillHands.x") {
			t.Errorf("skillHands x: %s loads: %v", h, err)
		}
	}
}
