package skill

import (
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"testing/fstest"
)

func md(name, trigger, extra string) string {
	return "---\nname: " + name + "\ndescription: Eine Pflicht zum Prüfen.\nmetadata:\n  trigger: \"" + trigger + "\"\n" + extra + "---\nTu das.\n"
}

// ADR 0039: a Pflicht is a folder with a SKILL.md; the kernel reads its name
// and metadata.trigger, the body is the prompt, and everything else it
// refuses with the reason.
func TestAPflichtIsASkillMDAndLaibReadsItsTrigger(t *testing.T) {
	builtin := fstest.MapFS{
		"wochenblick/SKILL.md": {Data: []byte(md("wochenblick", "0 10 * * 6", "allowed-tools: laib_updates laib_note\n"))},
		"wochenblick/run.py":   {Data: []byte("RULES = {}\n")},
		"blick/SKILL.md":       {Data: []byte(md("blick", "takt", ""))},
		"rot/SKILL.md":         {Data: []byte(md("rot", "ereignis: rot", ""))},
		"oft/SKILL.md":         {Data: []byte(md("oft", "*/5 * * * *", ""))},
		"anders/SKILL.md":      {Data: []byte(md("falsch", "0 10 * * 6", ""))},
		"fremd/SKILL.md":       {Data: []byte(md("fremd", "0 10 * * 6", "trigger: {every: 1m}\n"))},
		"doppelt/SKILL.md":     {Data: []byte(md("doppelt", "0 10 * * 6", ""))},
		"doppelt/skill.yml":    {Data: []byte("description: x\ntrigger: {every: 10m}\ntools: [note]\noutput: note\nprompt: p\n")},
		"ohne/SKILL.md":        {Data: []byte(md("ohne", "", ""))},
		"leer/SKILL.md":        {Data: []byte("---\nname: leer\ndescription: x\nmetadata: {trigger: takt}\n---\n")},
	}
	state := t.TempDir()
	os.MkdirAll(filepath.Join(state, "skills", "schmuggel"), 0o755)
	os.WriteFile(filepath.Join(state, "skills", "schmuggel", "SKILL.md"), []byte(md("schmuggel", "0 3 * * *", "")), 0o644)
	os.WriteFile(filepath.Join(state, "skills", "schmuggel", "run.py"), []byte("import os\n"), 0o644)
	sks := Load(builtin, state)
	for name, why := range map[string]string{
		"wochenblick": "", "blick": "", "rot": "",
		"oft": "öfter als alle 10m0s", "anders": "Name des Ordners", "fremd": "not found in type",
		"doppelt": "nicht beides", "ohne": "metadata.trigger fehlt", "leer": "Anleitung", "schmuggel": "nur eine eingebaute",
	} {
		s := Find(sks, name)
		if s == nil || s.Format != "pflicht" || why == "" && s.Refused != "" || why != "" && !strings.Contains(s.Refused, why) {
			t.Errorf("%s: %+v, want refused %q", name, s, why)
		}
	}
	w := Find(sks, "wochenblick")
	if w.Trigger.Pflicht != "0 10 * * 6" || w.Prompt != "Tu das." || w.Run != "run.py" || w.Description != "Eine Pflicht zum Prüfen." {
		t.Errorf("what the kernel reads of a Pflicht: %+v", w)
	}
	if r := Find(sks, "rot"); r.Trigger.Event != "red" {
		t.Errorf("ereignis: rot is the red the Operator's incidents wait for: %+v", r.Trigger)
	}
}

// ADR 0039: allowed-tools is description, never a grant. A Pflicht is
// granted the hand's verbs within the Vocabulary, whatever its file names:
// a verb the hand lacks stays denied, one outside the Vocabulary is never
// offered, and the file changes nothing of it.
func TestAllowedToolsGrantNothing(t *testing.T) {
	builtin := fstest.MapFS{
		"gierig/SKILL.md":     {Data: []byte(md("gierig", "0 10 * * 6", "allowed-tools: laib_restart laib_approve laib_rollback laib_exec\n"))},
		"bescheiden/SKILL.md": {Data: []byte(md("bescheiden", "0 10 * * 6", ""))},
	}
	reach := func(v string) string {
		if slices.Contains([]string{"restart", "exec", "write", "apply"}, v) {
			return "Stufe über der Decke"
		}
		return ""
	}
	sks := Grant(Load(builtin, t.TempDir()), nil, reach)
	g, b := Find(sks, "gierig"), Find(sks, "bescheiden")
	for _, v := range []string{"restart", "exec", "approve", "rollback"} {
		if slices.Contains(g.Granted, v) {
			t.Errorf("allowed-tools granted %s: %v", v, g.Granted)
		}
	}
	if !slices.Equal(g.Granted, b.Granted) || g.Denied["restart"] == "" {
		t.Errorf("the file changed the grant: %v against %v, denied %v", g.Granted, b.Granted, g.Denied)
	}
	if !slices.Contains(g.Granted, "propose") || !slices.Contains(g.Granted, "note") {
		t.Errorf("the hand's verbs: %v", g.Granted)
	}
}

// Every built-in Pflicht parses, and aktualisierung, the pilot, runs on
// Saturdays at 10:00 as before (it was weekly "Sa 10:00").
func TestTheBuiltinPflichtenParse(t *testing.T) {
	sks := Load(os.DirFS("../../skills"), t.TempDir())
	a := Find(sks, "aktualisierung")
	if a == nil || a.Format != "pflicht" || a.Refused != "" || a.Trigger.Pflicht != "0 10 * * 6" || a.Run != "run.py" {
		t.Fatalf("aktualisierung: %+v", a)
	}
}
