package proposal

import (
	"context"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"testing/fstest"
)

// Owner 2027-01-02: two cards of the box's own sync went red because another
// card had brought the same template update, with a value beside it. The
// change is there already: that is done, not a conflict to propose again.
// Ablauf L-13
func TestAnUpdateSomeoneElseBroughtIsDone(t *testing.T) {
	ctx := context.Background()
	repo, inbox := goldenRepo(t)
	tpl := fstest.MapFS{
		"laib.yml":           {Data: []byte("name: echo\ntemplate: {registry: builtin, name: echo, version: 2}\nroutes: []\nsecrets: []\ndata: []\n")},
		"values.example.yml": {Data: []byte("IMAGE: docker.io/echo:1\nNEW: \"\"\n")},
		"echo.container":     {Data: []byte("[Container]\nImage=${IMAGE}\nEnvironment=NEW=${NEW}\n")},
	}
	dst := filepath.Join(repo, "services", "echo")
	os.MkdirAll(dst, 0o755)
	os.WriteFile(filepath.Join(dst, "laib.yml"), []byte("name: echo\ntemplate: {registry: builtin, name: echo, version: 1}\nroutes: []\nsecrets: []\ndata: []\n"), 0o644)
	os.WriteFile(filepath.Join(dst, "echo.container"), []byte("[Container]\nImage=${IMAGE}\n"), 0o644)
	os.WriteFile(filepath.Join(dst, "values.yml"), []byte("IMAGE: docker.io/echo:2\n"), 0o644)
	git(ctx, repo, "add", "-A")
	git(ctx, repo, "commit", "-q", "-m", "echo, installed")
	edit := Edit{Update: &UpdateService{Name: "echo", From: "echo", Template: tpl}}
	up, err := CreateFromEdit(ctx, repo, inbox, "laib", "template update echo", edit, nil)
	if err != nil {
		t.Fatal(err)
	}
	// the other card: the same files, and NEW switched on
	if _, err := git(ctx, repo, "merge", "-q", up.Branch); err != nil {
		t.Fatal(err)
	}
	v, _ := os.ReadFile(filepath.Join(dst, "values.yml"))
	os.WriteFile(filepath.Join(dst, "values.yml"), []byte(strings.Replace(string(v), `NEW: ""`, "NEW: an", 1)), 0o644)
	git(ctx, repo, "add", "-A")
	git(ctx, repo, "commit", "-q", "--amend", "-m", "the other card")
	git(ctx, repo, "reset", "-q", "--soft", "HEAD~1") // one commit of its own, as a patch is
	git(ctx, repo, "commit", "-q", "-m", "the other card")

	before, _ := git(ctx, repo, "rev-parse", "main")
	err = ApproveChecked(ctx, repo, inbox, up, "human:core", nil, &Recompute{Template: func(string) (fs.FS, error) { return tpl, nil }})
	after, _ := git(ctx, repo, "rev-parse", "main")
	if !errors.Is(err, ErrDone) || before != after {
		t.Fatalf("%v, main moved: %v", err, before != after)
	}
	if got, _ := Get(inbox, up.ID); got.Status != "stale" || !strings.Contains(got.StaleReason, "das steht schon so") {
		t.Fatalf("%s: %q", got.Status, got.StaleReason)
	}
}
