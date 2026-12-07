package proposal

import (
	"context"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

// ADR 0039 §7: a box skill's folder enters as whole files, only under
// skills/, on the proposal's branch; main is untouched; a path outside
// skills/ or out of the repo is refused before any card.
func TestWholeFilesAreWrittenOnlyUnderSkills(t *testing.T) {
	ctx := context.Background()
	repo, inbox := goldenRepo(t)
	md := []byte("---\nname: gartenblick\n---\nSieh nach.\n")
	p, err := CreateFromEdit(ctx, repo, inbox, "arbeiter", "Gartenblick", Edit{Files: map[string][]byte{"skills/gartenblick/SKILL.md": md}}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if !slices.Equal(p.Files, []string{"skills/gartenblick/SKILL.md"}) {
		t.Errorf("files %v class %s", p.Files, p.Class)
	}
	if b, _ := git(ctx, repo, "show", p.Branch+":skills/gartenblick/SKILL.md"); b != strings.TrimSpace(string(md)) {
		t.Errorf("the branch holds %q", b)
	}
	if _, err := os.Stat(filepath.Join(repo, "skills", "gartenblick")); err == nil {
		t.Error("main has the file")
	}
	if p.Intent != nil {
		t.Errorf("whole files are recomputed: %+v", p.Intent)
	}
	// a file the worktree cannot write: a folder of that name on main
	os.MkdirAll(filepath.Join(repo, "skills", "ordner"), 0o755)
	os.WriteFile(filepath.Join(repo, "skills", "ordner", "x"), md, 0o644)
	git(ctx, repo, "add", "-A")
	git(ctx, repo, "commit", "-q", "-m", "a folder")
	if _, err := CreateFromEdit(ctx, repo, inbox, "arbeiter", "x", Edit{Files: map[string][]byte{"skills/ordner": md}}, nil); err == nil || !strings.Contains(err.Error(), "is a directory") {
		t.Errorf("a file over a folder: %v", err)
	}
	for _, f := range []string{"policy.yml", "../skills/x/SKILL.md", "/etc/passwd", "services/x/values.yml"} {
		if _, err := CreateFromEdit(ctx, repo, inbox, "arbeiter", "x", Edit{Files: map[string][]byte{f: md}}, nil); err == nil || !strings.Contains(err.Error(), "only under skills/") {
			t.Errorf("%s: %v", f, err)
		}
	}
}
