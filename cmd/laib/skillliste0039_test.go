package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/skill"
)

type listedSkill struct {
	Name        string
	Kind        string
	Source      string
	Hand        string
	Status      string
	Body        string
	TriggerText string `json:"trigger_text"`
	LastRun     *struct {
		At     time.Time
		Result string
	} `json:"last_run"`
	NextRun *time.Time `json:"next_run"`
}

// ADR 0039 §6, the contract Homes' Skills area builds on: laib skill list,
// asked by Homes' hand, gives every Pflicht with its kind, source, hand,
// body, time in words, last run (the Operator's /ready) and next run; then
// every guide skill of the Werkstatt Laib ships (grundsatz, read only) and
// the Werkstatt's knowledge (wissen, read only, from its data path). Asked
// by the Operator (ops) it stays the Pflichten alone, and /ready is not
// asked for its own runs.
func TestSkillListIsHomesContract(t *testing.T) {
	env, dataDir := testBox(t)
	wissen := filepath.Join(dataDir, "werkstatt", "wissen")
	os.MkdirAll(wissen, 0o755)
	os.WriteFile(filepath.Join(wissen, "WISSEN.md"), []byte("# Wissen der Werkstatt\n\n- Der Besitzer will Optionen, nicht Fragen.\n"), 0o644)
	svc := filepath.Join(env.Paths.State, "services", "werkstatt")
	os.MkdirAll(svc, 0o755)
	os.WriteFile(filepath.Join(svc, "laib.yml"), []byte("name: werkstatt\ndata:\n  - path: ${DATA_DIR}/werkstatt/wissen\n"), 0o644)
	os.WriteFile(filepath.Join(svc, "werkstatt.container"), []byte("[Container]\nImage=ghcr.io/mdopp/werkstatt:latest\n"), 0o644)
	asked := 0
	real := mcp.Runs
	t.Cleanup(func() { mcp.Runs = real })
	// its last Saturday run before now: a fixed date went overdue a week later, and the next run was now (2026-12-14)
	now := time.Now()
	ran := time.Date(now.Year(), now.Month(), now.Day(), 10, 0, 3, 0, time.Local).AddDate(0, 0, -((int(now.Weekday()) + 1) % 7))
	if ran.After(now) {
		ran = ran.AddDate(0, 0, -7)
	}
	mcp.Runs = func() map[string]skill.Run {
		asked++
		return map[string]skill.Run{"aktualisierung": {At: ran, Result: "green"}}
	}

	env.Actor = "homes"
	var got []listedSkill
	if err := json.Unmarshal([]byte(runJSON(t, env, mcp.Skill, "list")), &got); err != nil {
		t.Fatal(err)
	}
	by := map[string]listedSkill{}
	for _, s := range got {
		by[s.Name] = s
	}
	a := by["aktualisierung"]
	if a.Kind != "pflicht" || a.Source != "laib" || a.Hand != "pflicht-vorschlagen" || !strings.Contains(a.Body, "Patch-Versionen") || a.TriggerText != "samstags 10:00" {
		t.Errorf("aktualisierung as Homes reads it: %+v", a)
	}
	if a.LastRun == nil || !a.LastRun.At.Equal(ran) || a.LastRun.Result != "green" || a.NextRun == nil || a.NextRun.Weekday() != time.Saturday {
		t.Errorf("aktualisierung's runs: last %+v next %v", a.LastRun, a.NextRun)
	}
	guides, _ := filepath.Glob("../../werkstatt/guide/skills/*/SKILL.md")
	if len(guides) == 0 {
		t.Fatal("no guide skill in werkstatt/guide/skills")
	}
	for _, f := range guides {
		g := by[filepath.Base(filepath.Dir(f))]
		if g.Kind != "grundsatz" || g.Source != "laib" || g.Status != "read" || g.Body == "" || g.Hand != "" || g.NextRun != nil {
			t.Errorf("guide skill %s: %+v", f, g)
		}
	}
	w := by["wissen"]
	if w.Kind != "wissen" || w.Source != "box" || w.Status != "read" || !strings.Contains(w.Body, "Optionen, nicht Fragen") {
		t.Errorf("the Werkstatt's knowledge: %+v", w)
	}
	for _, s := range got {
		if s.Kind == "" || s.Source != "laib" && s.Source != "box" {
			t.Errorf("%s: kind %q source %q", s.Name, s.Kind, s.Source)
		}
	}

	env.Actor = "ops"
	asked = 0
	var op []listedSkill
	json.Unmarshal([]byte(runJSON(t, env, mcp.Skill, "list")), &op)
	if asked != 0 || slices.ContainsFunc(op, func(s listedSkill) bool { return s.Kind != "pflicht" || s.LastRun != nil }) {
		t.Errorf("the Operator's list carries more than its Pflichten (asked /ready %d times): %+v", asked, op)
	}
}

// The knowledge is read inside its folder: a WISSEN.md that points out of
// it is not followed, and a box without a Werkstatt lists no knowledge.
func TestTheKnowledgeIsReadInsideItsFolder(t *testing.T) {
	env, dataDir := testBox(t)
	wissen := filepath.Join(dataDir, "werkstatt", "wissen")
	os.MkdirAll(wissen, 0o755)
	outside := filepath.Join(dataDir, "geheim.txt")
	os.WriteFile(outside, []byte("nicht für Homes"), 0o644)
	os.Symlink(outside, filepath.Join(wissen, "WISSEN.md"))
	env.Actor = "homes"
	list := func() string { return runJSON(t, env, mcp.Skill, "list") }
	if strings.Contains(list(), `"kind":"wissen"`) {
		t.Fatal("no Werkstatt on the box, and a knowledge entry is listed")
	}
	svc := filepath.Join(env.Paths.State, "services", "werkstatt")
	os.MkdirAll(svc, 0o755)
	os.WriteFile(filepath.Join(svc, "laib.yml"), []byte("name: werkstatt\ndata:\n  - path: ${DATA_DIR}/werkstatt/wissen\n"), 0o644)
	os.WriteFile(filepath.Join(svc, "werkstatt.container"), []byte("[Container]\nImage=ghcr.io/mdopp/werkstatt:latest\n"), 0o644)
	if out := list(); strings.Contains(out, "nicht für Homes") {
		t.Errorf("the knowledge followed a link out of its folder: %s", out)
	}
}

// Homes' hand may list the skills (and only list): the default policy gives
// it the verb, and enable or pause stay a human's.
func TestHomesHandListsTheSkills(t *testing.T) {
	st := defaultPolicy(t)
	if !policy.MayVerb(st.Policy, "homes", "skill") {
		t.Fatal("the default policy's homes hand may not call skill")
	}
	env, _ := testBox(t)
	env.Actor = "homes"
	if code := mcp.Skill(t.Context(), env, []string{"pause", "vorfall"}); code == 0 || mustState(t, env).Policy.Skills["vorfall"] == "paused" {
		t.Error("homes paused a skill")
	}
}
