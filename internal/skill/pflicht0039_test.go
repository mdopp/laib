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
	if !strings.Contains(extra, "allowed-tools") {
		extra += "allowed-tools: laib_note laib_propose\n"
	}
	return "---\nname: " + name + "\ndescription: Eine Pflicht zum Prüfen.\nmetadata:\n  wer: laib\n  trigger: \"" + trigger + "\"\n" + extra + "---\nTu das.\n"
}

// ADR 0039: a Pflicht is a folder with a SKILL.md; the kernel reads its name
// metadata.trigger and allowed-tools, the body is the prompt, and
// everything else it refuses with the reason.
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
		"leer/SKILL.md":        {Data: []byte("---\nname: leer\ndescription: x\nmetadata: {wer: laib, trigger: takt}\nallowed-tools: laib_note\n---\n")},
		"ohnenotiz/SKILL.md":   {Data: []byte(md("ohnenotiz", "takt", "allowed-tools: laib_propose\n"))},
		"keintool/SKILL.md":    {Data: []byte("---\nname: keintool\ndescription: x\nmetadata: {wer: laib, trigger: takt}\n---\nTu das.\n")},
		"freigabe/SKILL.md":    {Data: []byte(md("freigabe", "takt", "allowed-tools: laib_note laib_approve\n"))},
		"fremdtool/SKILL.md":   {Data: []byte(md("fremdtool", "takt", "allowed-tools: laib_note Bash\n"))},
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
		"ohnenotiz": "braucht laib_note", "keintool": "braucht laib_note", "freigabe": "laib_approve gehört nicht", "fremdtool": "Bash gehört nicht",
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

// ADR 0039: allowed-tools narrows, never grants. A Pflicht is granted
// allowed-tools ∩ the hand's verbs, as a skill.yml's tools were: a verb the
// hand lacks stays denied, a verb the file does not name is never granted
// though the hand has it, and one outside the Vocabulary refuses the file.
func TestAllowedToolsNarrowAndNeverGrant(t *testing.T) {
	builtin := fstest.MapFS{
		"gierig/SKILL.md": {Data: []byte(md("gierig", "0 10 * * 6", "allowed-tools: laib_note laib_propose laib_restart laib_exec\n"))},
		"schmal/SKILL.md": {Data: []byte(md("schmal", "0 10 * * 6", "allowed-tools: laib_note\n"))},
	}
	reach := func(v string) string {
		if slices.Contains([]string{"restart", "exec", "write", "apply"}, v) {
			return "Stufe über der Decke"
		}
		return ""
	}
	sks := Grant(Load(builtin, t.TempDir()), nil, func(string) string { return "ops" }, func(_, v string) string { return reach(v) })
	g, n := Find(sks, "gierig"), Find(sks, "schmal")
	if !slices.Equal(g.Granted, []string{"note", "propose"}) || g.Denied["restart"] == "" || g.Denied["exec"] == "" {
		t.Errorf("a verb the hand lacks was granted: %v, denied %v", g.Granted, g.Denied)
	}
	if !slices.Equal(n.Granted, []string{"note"}) {
		t.Errorf("the hand's propose reached a Pflicht that does not name it: %v", n.Granted)
	}
}

// Every built-in Pflicht parses, and aktualisierung, the pilot, runs on
// Saturdays at 10:00 as before (it was weekly "Sa 10:00").
func TestTheBuiltinPflichtenParse(t *testing.T) {
	sks := Load(os.DirFS("../../skills"), t.TempDir())
	a := Find(sks, "aktualisierung")
	if a == nil || a.Format != "pflicht" || a.Refused != "" || a.Trigger.Pflicht != "0 10 * * 6" || a.Run != "run.py" ||
		!slices.Equal(a.Tools, []string{"updates", "propose", "note", "inbox", "diag"}) {
		t.Fatalf("aktualisierung: %+v", a)
	}
}
