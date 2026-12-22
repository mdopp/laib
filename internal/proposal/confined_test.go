package proposal

import (
	"context"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"testing/fstest"

	"gopkg.in/yaml.v3"
)

// A proposal writes only plain files of its own worktree, whichever way it
// asks: a refused one leaves no file, no card and no branch, and main and
// everything beside it stay as they were.
func TestAProposalWritesOnlyInItsWorktree(t *testing.T) {
	ctx := context.Background()
	repo, inbox := goldenRepo(t)
	outside := t.TempDir()
	victim := filepath.Join(outside, "victim.yml")
	if err := os.WriteFile(victim, []byte("a: 1\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	// one link the owner has on main: a proposal does not write through it
	if err := os.Symlink(victim, filepath.Join(repo, "link.yml")); err != nil {
		t.Fatal(err)
	}
	if err := CommitDirty(ctx, repo, "human:test"); err != nil {
		t.Fatal(err)
	}
	up := strings.Repeat("../", 20)
	val := &yaml.Node{Kind: yaml.ScalarNode, Value: "2"}
	tpl := fstest.MapFS{"laib.yml": {Data: []byte("name: neu\n")}, "neu.container": {Data: []byte("[Container]\nImage=x\n")}}
	link := func(mode, target string) string {
		return "diff --git a/neu.yml b/neu.yml\nnew file mode " + mode + "\n--- /dev/null\n+++ b/neu.yml\n@@ -0,0 +1 @@\n+" + target + "\n\\ No newline at end of file\n"
	}
	const only, plain, name = "only files of the state repo", "plain files only", "no service name"
	for what, c := range map[string]struct {
		edit Edit
		want string
	}{
		"set up":             {Edit{Set: map[string]string{up + victim + ":a": "2"}}, only},
		"set up, new file":   {Edit{Set: map[string]string{up + filepath.Join(outside, "neu.yml") + ":a": "2"}}, only},
		"set back into main": {Edit{Set: map[string]string{up + filepath.Join(repo, "policy.yml") + ":a": "2"}}, only},
		"set through a link": {Edit{Set: map[string]string{"link.yml:a": "2"}}, only},
		"set git's file":     {Edit{Set: map[string]string{".git:gitdir": outside}}, only},
		"path up":            {Edit{At: map[string]*yaml.Node{up + victim + ":a": val}}, only},
		"path git's file":    {Edit{At: map[string]*yaml.Node{"services/../.git:gitdir": val}}, only},
		"skill file":         {Edit{Files: map[string][]byte{"skills/../.git": []byte("x")}}, only},
		"add up":             {Edit{Add: &AddService{Name: up + filepath.Join(outside, "neu"), Template: tpl}}, name},
		"add beside":         {Edit{Add: &AddService{Name: "../neu", Template: tpl}}, name},
		"patch up":           {Edit{Patch: strings.ReplaceAll(link("100644", "x"), "neu.yml", "../neu.yml")}, "patch does not apply"},
		"patch git's":        {Edit{Patch: strings.ReplaceAll(link("100644", "x"), "neu.yml", ".git/neu")}, "patch does not apply"},
		"patch a link":       {Edit{Patch: link("120000", victim)}, plain},
		"patch a link, set":  {Edit{Patch: link("120000", victim), Set: map[string]string{"neu.yml:a": "2"}}, plain},
		"patch a submodule":  {Edit{Patch: strings.Replace(link("160000", "Subproject commit "+strings.Repeat("a", 40)), "\\ No newline at end of file\n", "", 1)}, plain},
	} {
		t.Run(what, func(t *testing.T) {
			before := files(t, repo)
			if _, err := CreateFromEdit(ctx, repo, inbox, "arbeiter", "x", c.edit, nil); err == nil || !strings.Contains(err.Error(), c.want) {
				t.Errorf("err %v, want %q", err, c.want)
			}
			if b, _ := os.ReadFile(victim); string(b) != "a: 1\n" {
				t.Errorf("a file outside changed: %q", b)
			}
			if es, _ := os.ReadDir(outside); len(es) != 1 {
				t.Errorf("new files outside: %v", es)
			}
			if after := files(t, repo); after != before {
				t.Errorf("main changed:\n%s\nwas\n%s", after, before)
			}
			if all, _ := List(inbox, false); len(all) != 0 {
				t.Errorf("a card for a refused proposal: %+v", all[0])
			}
			if out, _ := git(ctx, repo, "branch", "--list", "proposal/*"); out != "" {
				t.Errorf("a branch for a refused proposal: %s", out)
			}
		})
	}
}

// files is every file under dir with its text, Git's own aside.
func files(t *testing.T, dir string) string {
	t.Helper()
	var b strings.Builder
	err := filepath.WalkDir(dir, func(p string, d fs.DirEntry, err error) error {
		if err != nil || d.IsDir() {
			if d != nil && d.Name() == ".git" {
				return filepath.SkipDir
			}
			return err
		}
		text, _ := os.ReadFile(p)
		b.WriteString(p + "\n" + string(text))
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	return b.String()
}

// An update writes the service's own folder only, though its name is a
// folder's: a link in the state repo leads it nowhere.
func TestAnUpdateDoesNotWriteThroughALink(t *testing.T) {
	ctx := context.Background()
	repo, inbox := goldenRepo(t)
	outside := t.TempDir()
	os.WriteFile(filepath.Join(outside, "laib.yml"), []byte("name: fremd\n"), 0o644)
	if err := os.Symlink(outside, filepath.Join(repo, "services", "fremd")); err != nil {
		t.Fatal(err)
	}
	if err := CommitDirty(ctx, repo, "human:test"); err != nil {
		t.Fatal(err)
	}
	tpl := fstest.MapFS{"laib.yml": {Data: []byte("name: neu\n")}}
	if _, err := CreateFromEdit(ctx, repo, inbox, "claude", "x", Edit{Update: &UpdateService{Name: "fremd", Template: tpl}}, nil); err == nil || !strings.Contains(err.Error(), "only files of the state repo") {
		t.Errorf("err %v", err)
	}
	if b, _ := os.ReadFile(filepath.Join(outside, "laib.yml")); string(b) != "name: fremd\n" {
		t.Errorf("written through the link: %q", b)
	}
}

// A step that fails refuses the whole proposal, whichever step it is.
func TestAStepThatFailsRefusesTheProposal(t *testing.T) {
	ctx := context.Background()
	repo, inbox := goldenRepo(t)
	contract := []byte("name: whoami\ntemplate: {registry: builtin, name: whoami, version: 1}\n")
	for what, c := range map[string]struct {
		edit Edit
		want string
	}{
		"a grant to no hand":           {Edit{Grant: []Grant{{Hand: "niemand", Items: []string{"status"}}}}, "niemand"},
		"a new service's value":        {Edit{Add: &AddService{Name: "neu", Template: fstest.MapFS{"laib.yml": {Data: contract}, "values.example.yml": {Data: []byte("A: x\n")}}, Values: map[string]string{"A.B": "y"}}}, "ist kein Block"},
		"an update's value of 2 lines": {Edit{Update: &UpdateService{Name: "whoami", Template: fstest.MapFS{"laib.yml": {Data: contract}, "values.example.yml": {Data: []byte("NEU: |\n  a\n")}}}}, "NEU is not one line"},
	} {
		if _, err := CreateFromEdit(ctx, repo, inbox, "claude", "x", c.edit, nil); err == nil || !strings.Contains(err.Error(), c.want) {
			t.Errorf("%s: %v, want %q", what, err, c.want)
		}
	}
}
