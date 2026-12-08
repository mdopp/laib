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
	ran := time.Date(2026, 12, 5, 10, 0, 3, 0, time.UTC)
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
	var guides []string
	all, _ := filepath.Glob("../../skills/*/SKILL.md")
	for _, f := range all {
		if b, _ := os.ReadFile(f); strings.Contains(string(b), "\n  wer: lesen\n") {
			guides = append(guides, f)
		}
	}
	if len(guides) == 0 {
		t.Fatal("no Grundsatz (wer: lesen) in skills/")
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

// ADR 0039, Addendum 3: with a Werkstatt on the box, laib skill list carries
// its Pflichten (wer werkstatt) with their lane as hand — the shipped
// Modellausschau and a box skill of the state repo's skills/ — each last run
// from werkstatt-routinen's memory in dev's home and the next after it; a
// box without a Werkstatt lists none, and the Operator's list never.
// Ablauf L-163
func TestSkillListCarriesTheWerkstattsPflichten(t *testing.T) {
	env, dataDir := testBox(t)
	env.Actor = "homes"
	list := func() map[string]listedSkill {
		var got []listedSkill
		if err := json.Unmarshal([]byte(runJSON(t, env, mcp.Skill, "list")), &got); err != nil {
			t.Fatal(err)
		}
		by := map[string]listedSkill{}
		for _, s := range got {
			by[s.Name] = s
		}
		return by
	}
	if _, ok := list()["modellausschau"]; ok {
		t.Fatal("no Werkstatt on the box, and its Pflicht is listed")
	}
	svc := filepath.Join(env.Paths.State, "services", "werkstatt")
	os.MkdirAll(svc, 0o755)
	os.WriteFile(filepath.Join(svc, "laib.yml"), []byte("name: werkstatt\ndata:\n  - path: ${DATA_DIR}/werkstatt/home\n"), 0o644)
	os.WriteFile(filepath.Join(svc, "werkstatt.container"), []byte("[Container]\nImage=ghcr.io/mdopp/werkstatt:latest\n"), 0o644)
	garten := filepath.Join(env.Paths.State, "skills", "garten")
	os.MkdirAll(garten, 0o755)
	os.WriteFile(filepath.Join(garten, "SKILL.md"), []byte("---\nname: garten\ndescription: Schau in den Garten\nmetadata:\n  wer: werkstatt\n  trigger: \"0 10 * * 6\"\n  lane: qwen\n---\nSchau in den Garten.\n"), 0o644)

	m := list()["modellausschau"]
	if m.Kind != "pflicht" || m.Source != "laib" || m.Hand != "claude" || m.Status != "active" || m.TriggerText != "montags 07:00" || m.LastRun != nil || m.NextRun == nil || m.NextRun.Weekday() != time.Monday {
		t.Errorf("modellausschau before werkstatt-routinen ran: %+v", m)
	}
	ran := time.Now().Add(-time.Hour).Truncate(time.Second)
	mem := filepath.Join(dataDir, "werkstatt", "home", ".local", "state", "werkstatt")
	os.MkdirAll(mem, 0o755)
	b, _ := json.Marshal(map[string]time.Time{"modellausschau": ran})
	os.WriteFile(filepath.Join(mem, "routinen.json"), b, 0o644)
	by := list()
	m = by["modellausschau"]
	if m.LastRun == nil || !m.LastRun.At.Equal(ran) || m.NextRun == nil || !m.NextRun.After(ran) || m.NextRun.Weekday() != time.Monday {
		t.Errorf("modellausschau's runs: last %+v next %v", m.LastRun, m.NextRun)
	}
	if g := by["garten"]; g.Kind != "pflicht" || g.Source != "box" || g.Hand != "qwen" || g.TriggerText != "samstags 10:00" {
		t.Errorf("the box's Werkstatt Pflicht: %+v", g)
	}

	env.Actor = "ops"
	if out := runJSON(t, env, mcp.Skill, "list"); strings.Contains(out, "modellausschau") || strings.Contains(out, "garten") || strings.Contains(out, "schreib-fuer-menschen") {
		t.Error("the Operator's list carries a skill it does not run")
	}
}
