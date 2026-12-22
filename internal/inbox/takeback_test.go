package inbox

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/proposal"
)

// What a hand may take back, by commit and by card: nothing a person
// decides, but for an image that ran before; a person and laib anything.
func TestWhatAHandMayTakeBack(t *testing.T) {
	ctx := context.Background()
	env, _, _, _ := wahlBox(t)
	change := func(file, old, new string) string {
		t.Helper()
		p := filepath.Join(env.Paths.State, file)
		b, _ := os.ReadFile(p)
		if !strings.Contains(string(b), old) {
			t.Fatalf("%s has no %q", file, old)
		}
		os.WriteFile(p, []byte(strings.Replace(string(b), old, new, 1)), 0o644)
		if err := proposal.CommitDirty(ctx, env.Paths.State, "human:test"); err != nil {
			t.Fatal(err)
		}
		sha, err := gitAs(ctx, env, "rev-parse", "HEAD")
		if err != nil {
			t.Fatal(err)
		}
		return sha
	}
	const values = "services/whoami/values.yml"
	free := change(values, "PUBLIC_URL:", "GRUSS: moin\nPUBLIC_URL:")
	image := change(values, "whoami:v1.10", "whoami:v1.11")
	other := change(values, "PUBLIC_URL:", "ADRESSE: https://x\nPUBLIC_URL:")
	os.MkdirAll(cli.InboxDir(env), 0o755)
	for i, sha := range []string{free, other} {
		if err := proposal.Save(cli.InboxDir(env), &proposal.Proposal{ID: i + 1, Status: "approved", Merge: sha}); err != nil {
			t.Fatal(err)
		}
	}
	for _, c := range []struct {
		hand string
		args []string
		want string // "" allowed
	}{
		{"claude", []string{free}, ""}, {"claude", []string{image}, ""}, {"claude", []string{"#1"}, ""},
		{"claude", []string{other}, "das nimmt nur ein Mensch zurück, in der Inbox an seiner Karte oder an der Shell: ändert die Einstellung ADRESSE von whoami"},
		{"claude", []string{"#2"}, "die Einstellung ADRESSE"}, {"claude", []string{"#1", "#2"}, "die Einstellung ADRESSE"},
		{"claude", []string{"#9"}, "proposal 9"}, {"claude", []string{"0123456789"}, "worktree"}, {"claude", []string{"2"}, "worktree"},
		{"human:test", []string{other}, ""}, {"human:test", []string{"#2"}, ""}, {"laib", []string{other}, ""},
	} {
		err := mayTakeBack(ctx, &cli.Env{Actor: c.hand, Paths: env.Paths}, c.args)
		if (err == nil) != (c.want == "") || err != nil && !strings.Contains(err.Error(), c.want) {
			t.Errorf("%s %v: %v, want %q", c.hand, c.args, err, c.want)
		}
	}
	if out, _ := gitAs(ctx, env, "worktree", "list"); strings.Count(out, "\n") > 0 {
		t.Errorf("checkouts left:\n%s", out)
	}
}
