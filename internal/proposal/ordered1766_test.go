package proposal

import (
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

// What an approval runs is the last line of each file laib wrote for it, and
// the card names it in its details; a hand's own file, or one that is not
// there, makes no proposal.
func TestWhatAnApprovalRunsIsReadFromLaibsOwnFiles(t *testing.T) {
	wt := t.TempDir()
	for _, dir := range []string{"repairs", "einblicke"} {
		if err := os.MkdirAll(filepath.Join(wt, dir), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	os.WriteFile(filepath.Join(wt, "repairs", "x.md"), []byte("# whoami\n\nlaib restart whoami\n"), 0o644)
	os.WriteFile(filepath.Join(wt, "einblicke", "y.md"), []byte("# ein Blick\n\nlaib einblick look whoami /\n"), 0o644)
	files := []string{"box.yml", "repairs/x.md", "einblicke/y.md"}
	runs, err := ordered(wt, files, true)
	if want := []string{"laib restart whoami", "laib einblick look whoami /"}; err != nil || !slices.Equal(runs, want) {
		t.Fatalf("runs %q %v, want %q", runs, err, want)
	}
	if c := Card(&Proposal{Files: files[1:], Runs: runs}, "box.test"); !strings.Contains(c.Details, "Dein Ja gilt genau für: laib restart whoami; Dein Ja gilt genau für: laib einblick look whoami /") {
		t.Errorf("details %q", c.Details)
	}
	if runs, err := ordered(wt, files, false); err == nil || runs != nil {
		t.Errorf("a hand's own file: %q %v", runs, err)
	}
	if runs, err := ordered(wt, []string{"versuche/weg.md"}, true); err == nil || runs != nil {
		t.Errorf("a file that is not there: %q %v", runs, err)
	}
	if runs, err := ordered(wt, []string{"box.yml", "services/repairs/x.md"}, false); err != nil || runs != nil {
		t.Errorf("an ordinary change: %q %v", runs, err)
	}
}
