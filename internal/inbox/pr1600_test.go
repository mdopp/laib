package inbox

import (
	"context"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/state"
)

// #1600: on Fedora CoreOS /mnt is a link to /var/mnt, so the box's home
// (/mnt/data/laib) is reached through a symlink; a registry with its own
// templates/ on main, and one whose path: is the clone's templates link.
func TestThePullRequestsTemplateIsFoundBehindASymlinkedHome(t *testing.T) {
	real := t.TempDir()
	link := filepath.Join(t.TempDir(), "mnt")
	if err := os.Symlink(real, link); err != nil {
		t.Fatal(err)
	}
	origin := filepath.Join(real, "origin")
	os.MkdirAll(filepath.Join(origin, "templates", "alt"), 0o755)
	os.MkdirAll(filepath.Join(origin, "vorlagen", "alt"), 0o755)
	gitT(t, origin, "init", "-q", "-b", "main")
	os.WriteFile(filepath.Join(origin, "templates", "alt", "laib.yml"), []byte("name: alt\n"), 0o644)
	os.WriteFile(filepath.Join(origin, "vorlagen", "alt", "laib.yml"), []byte("name: alt\n"), 0o644)
	gitT(t, origin, "add", "-A")
	gitT(t, origin, "commit", "-q", "-m", "init")
	gitT(t, origin, "switch", "-q", "-c", "feat")
	for _, sub := range []string{"templates", "vorlagen"} {
		os.MkdirAll(filepath.Join(origin, sub, "neu"), 0o755)
		os.WriteFile(filepath.Join(origin, sub, "neu", "laib.yml"), []byte("name: neu\n# "+sub+"\n"), 0o644)
	}
	gitT(t, origin, "add", "-A")
	gitT(t, origin, "commit", "-q", "-m", "neu")
	gitT(t, origin, "update-ref", "refs/pull/3/head", gitT(t, origin, "rev-parse", "HEAD"))
	gitT(t, origin, "switch", "-q", "main")
	for _, name := range []string{"laib-apps", "laib"} {
		if out, err := exec.Command("git", "clone", "-q", "--depth", "1", "file://"+origin, filepath.Join(link, "registries", name)).CombinedOutput(); err != nil {
			t.Fatalf("%s", out)
		}
	}
	laib := filepath.Join(link, "registries", "laib")
	os.RemoveAll(filepath.Join(laib, "templates"))
	if err := os.Symlink("vorlagen", filepath.Join(laib, "templates")); err != nil { // as Sync writes a path: (#906)
		t.Fatal(err)
	}
	env := &cli.Env{Paths: boxfs.Paths{Home: link}}
	st := &state.State{Box: state.Box{Registries: []state.Registry{
		{Name: "laib-apps", URL: "https://github.com/mdopp/laib-apps"},
		{Name: "laib", URL: "https://github.com/mdopp/laib", Path: "vorlagen"},
	}}}
	for reg, want := range map[string]string{"laib-apps": "# templates", "laib": "# vorlagen"} {
		e := &proposal.Edit{Add: &proposal.AddService{Name: "neu"}}
		var waits []string
		_, _, cleanup, err := fromPR(context.Background(), env, st, reg+"#3", "neu", e, &waits)
		if err != nil {
			t.Fatalf("%s: %v", reg, err)
		}
		b, err := fs.ReadFile(e.Add.Template, "laib.yml")
		cleanup()
		if err != nil || !strings.Contains(string(b), want) {
			t.Fatalf("%s: the pull request's template, not main's: %q %v", reg, b, err)
		}
	}
}
