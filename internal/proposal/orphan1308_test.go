package proposal

import (
	"context"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/sysd"
)

var newer = Edit{Set: map[string]string{"services/whoami/values.yml:IMAGE": "docker.io/traefik/whoami:v1.11"}}

func branches(t *testing.T, repo string) string {
	t.Helper()
	out, _ := git(context.Background(), repo, "branch", "--list", "proposal/*")
	return strings.TrimSpace(out)
}

// #1308: a propose cut off after its branch, before its entry, blocked every
// later one ("a branch named 'proposal/663' already exists").
func TestOrphanBranchIsReplaced(t *testing.T) {
	repo, inbox := goldenRepo(t)
	bg := context.Background()
	stale := filepath.Join(t.TempDir(), "laib-proposal")
	if _, err := git(bg, repo, "worktree", "add", "-q", "-b", "proposal/1", stale, "main"); err != nil {
		t.Fatal(err)
	}
	os.WriteFile(filepath.Join(stale, "box.yml"), []byte("domain: orphan\n"), 0o644)
	git(bg, stale, "commit", "-qam", "half a proposal")
	os.RemoveAll(stale) // the folder went, its registration stayed
	ctx, cancel := context.WithCancel(bg)
	cancel() // the MCP client gone: the steps run to their end all the same
	p, err := CreateFromEdit(ctx, repo, inbox, "claude", "newer image", newer, nil)
	if err != nil {
		t.Fatal(err)
	}
	if d := Diff(bg, repo, p); p.ID != 1 || !strings.Contains(d, "+IMAGE: docker.io/traefik/whoami:v1.11") || strings.Contains(d, "orphan") {
		t.Fatalf("#%d:\n%s", p.ID, d)
	}
	if _, err := Get(inbox, 1); err != nil {
		t.Fatal(err)
	}
	days, _ := filepath.Glob(filepath.Join(filepath.Dir(inbox), "journal", "*.jsonl"))
	if len(days) != 1 {
		t.Fatal("no journal line")
	}
	if b, _ := os.ReadFile(days[0]); !strings.Contains(string(b), "verwaister Vorschlagszweig proposal/1 entfernt") {
		t.Fatal(string(b))
	}
}

// A branch whose entry is written while this propose looks (another propose
// finishing) keeps its number; so does one still checked out by a propose at
// work. This one takes the next number free.
func TestTakenBranchTakesTheNextNumber(t *testing.T) {
	repo, inbox := goldenRepo(t)
	bg := context.Background()
	git(bg, repo, "branch", "proposal/1", "main")
	live := filepath.Join(t.TempDir(), "live")
	if _, err := git(bg, repo, "worktree", "add", "-q", "-b", "proposal/2", live, "main"); err != nil {
		t.Fatal(err)
	}
	run := sysd.Run
	t.Cleanup(func() { sysd.Run = run })
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		if slices.Contains(args, "refs/heads/proposal/1") {
			Save(inbox, &Proposal{ID: 1, Actor: "ops", Branch: "proposal/1", Status: "open"})
		}
		if name == "systemctl" {
			return "", nil
		}
		return run(ctx, name, args...)
	}
	p, err := CreateFromEdit(bg, repo, inbox, "claude", "newer image", newer, nil)
	if err != nil {
		t.Fatal(err)
	}
	if p.ID != 3 || p.Branch != "proposal/3" {
		t.Fatalf("%+v", p)
	}
	if b := branches(t, repo); !strings.Contains(b, "proposal/1") || !strings.Contains(b, "proposal/2") {
		t.Fatal("a taken branch went: " + b)
	}
}

// A failure after the branch was cut leaves no branch and no worktree behind.
func TestFailureAfterTheBranchLeavesNothing(t *testing.T) {
	repo, inbox := goldenRepo(t)
	bg := context.Background()
	os.MkdirAll(filepath.Join(inbox, "1.json.tmp"), 0o755) // the entry cannot be written
	if _, err := CreateFromEdit(bg, repo, inbox, "claude", "newer image", newer, nil); err == nil {
		t.Fatal("no entry, yet no error")
	}
	if b := branches(t, repo); b != "" {
		t.Fatal("branch left behind: " + b)
	}
	if wts, _ := git(bg, repo, "worktree", "list"); strings.Count(wts, "\n") != 0 {
		t.Fatal("worktree left behind: " + wts)
	}
	// the tree path too: back on main, the edit uncommitted as it was
	os.WriteFile(filepath.Join(repo, "box.yml"), []byte("domain: y\n"), 0o644)
	if _, err := Create(bg, repo, inbox, "human:mdopp", "rename", nil); err == nil {
		t.Fatal("no entry, yet no error")
	}
	if b := branches(t, repo); b != "" {
		t.Fatal("branch left behind: " + b)
	}
	head, _ := git(bg, repo, "symbolic-ref", "--short", "HEAD")
	st, _ := git(bg, repo, "status", "--porcelain")
	if b, _ := os.ReadFile(filepath.Join(repo, "box.yml")); head != "main" || string(b) != "domain: y\n" || !strings.Contains(st, "box.yml") {
		t.Fatalf("on %s, status %q, box.yml %q", head, st, b)
	}
}
