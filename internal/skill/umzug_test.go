package skill

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// ADR 0039, Addendum 3 (no compatibility paths, owner 2026-11-28): the
// state repo's old places are rewritten once — a routine of routinen/ moves
// to skills/ as wer werkstatt, a box Pflicht without wer becomes wer laib —
// and the loader then reads them as before; a second run changes nothing.
// Ablauf L-164
func TestUmzugMovesTheBoxSkillsOnceIntoOnePlace(t *testing.T) {
	dir := t.TempDir()
	write := func(p, s string) {
		os.MkdirAll(filepath.Dir(filepath.Join(dir, p)), 0o755)
		os.WriteFile(filepath.Join(dir, p), []byte(s), 0o644)
	}
	write("routinen/garten/SKILL.md", "---\nname: garten\ndescription: Garten\nmetadata:\n  trigger: \"0 10 * * 6\"\n  lane: qwen\n---\nSchau in den Garten.\n")
	write("skills/eigen/SKILL.md", "---\nname: eigen\ndescription: Eigen\nmetadata: {trigger: takt}\nallowed-tools: laib_note\n---\nTu das.\n")
	write("skills/ohnemeta/SKILL.md", "---\nname: ohnemeta\ndescription: Ohne\nallowed-tools: laib_note\n---\nLies.\n")
	write("skills/schon/SKILL.md", "---\nname: schon\ndescription: Schon\nmetadata:\n  wer: lesen\n---\nLies.\n")
	done, err := Umzug(dir)
	if err != nil || len(done) != 3 {
		t.Fatalf("%v: %q", err, done)
	}
	if _, err := os.Stat(filepath.Join(dir, "routinen")); !os.IsNotExist(err) {
		t.Errorf("routinen/ is still there: %v", err)
	}
	sks := Load(os.DirFS(t.TempDir()), dir)
	for name, wer := range map[string]string{"garten": "werkstatt", "eigen": "laib", "ohnemeta": "laib", "schon": "lesen"} {
		if s := Find(sks, name); s == nil || s.Wer != wer {
			t.Errorf("%s: want wer %s, got %+v", name, wer, s)
		}
	}
	if g := Find(sks, "garten"); g.Hand != "qwen" || g.Trigger.Pflicht != "0 10 * * 6" || g.Status != "active" || !strings.Contains(g.Body, "Garten") {
		t.Errorf("the moved routine: %+v", g)
	}
	if again, err := Umzug(dir); err != nil || len(again) != 0 {
		t.Errorf("a second run: %v %q", err, again)
	}
}
