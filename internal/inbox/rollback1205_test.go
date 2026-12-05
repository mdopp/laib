package inbox

import (
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/sysd"
)

// cardsOnOneLine is a state repo where cards #1, #2 and #3 each set the same
// line of whoami's values.yml, one after the other, as approve merges;
// other: a commit that is not a card sets it once more after them.
func cardsOnOneLine(t *testing.T, other bool) (*cli.Env, string) {
	t.Helper()
	real := sysd.Run // before chainBox puts its stub in
	env, _, _ := chainBox(t)
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		if name == "git" {
			return real(ctx, name, args...)
		}
		return "", os.ErrNotExist
	}
	env.Paths.Lock = filepath.Join(env.Paths.Home, "apply.lock")
	git := func(args ...string) string {
		t.Helper()
		out, err := exec.Command("git", append([]string{"-C", env.Paths.State, "-c", "user.name=t", "-c", "user.email=t@t"}, args...)...).CombinedOutput()
		if err != nil {
			t.Fatalf("git %v: %v %s", args, err, out)
		}
		return strings.TrimSpace(string(out))
	}
	values := filepath.Join(env.Paths.State, "services", "whoami", "values.yml")
	orig, _ := os.ReadFile(values)
	git("init", "-q", "-b", "main")
	git("add", "-A")
	git("commit", "-q", "-m", "init")
	for id := 1; id <= 3; id++ {
		git("checkout", "-q", "-b", fmt.Sprintf("proposal/%d", id))
		os.WriteFile(values, append(slices.Clone(orig), fmt.Sprintf("LINE: %d\n", id)...), 0o644)
		git("commit", "-qam", fmt.Sprintf("card %d", id))
		git("checkout", "-q", "main")
		git("merge", "-q", "--no-ff", "-m", fmt.Sprintf("approve #%d by human:test: r", id), fmt.Sprintf("proposal/%d", id))
		save(t, env, &proposal.Proposal{ID: id, Status: "approved", Outcome: "applied", Tier: "apply", Branch: fmt.Sprintf("proposal/%d", id)})
	}
	if other {
		os.WriteFile(values, append(slices.Clone(orig), "LINE: 9\n"...), 0o644)
		git("commit", "-qam", "von Hand")
	}
	return env, string(orig)
}

func head(t *testing.T, env *cli.Env) string {
	out, _ := gitAs(context.Background(), env, "rev-parse", "HEAD")
	return out
}

// owner 2026-12-05: a card's rollback that conflicts with later cards names
// them, newest first, in plain words, and leaves the state as it was; git's
// own words only in the journal.
func TestARevertThatConflictsNamesTheLaterCardsNewestFirst(t *testing.T) {
	env, _ := cardsOnOneLine(t, false)
	st, _ := cli.LoadState(env)
	before := head(t, env)
	_, err := RevertProposal(context.Background(), env, st, 1, "", false)
	var s *Spaeter
	if !errors.As(err, &s) || !slices.Equal(s.Later, []int{3, 2}) {
		t.Fatalf("want the later cards 3, 2: %v", err)
	}
	if want := "#1 lässt sich nicht allein zurücknehmen, weil #3 und #2 dieselbe Datei danach geändert haben"; err.Error() != want {
		t.Fatalf("got %q, want %q", err, want)
	}
	if head(t, env) != before {
		t.Fatal("a conflicting revert changed main")
	}
	if st, _ := gitAs(context.Background(), env, "status", "--porcelain"); st != "" {
		t.Fatalf("the worktree is not clean after the conflict: %s", st)
	}
	es, _ := journal.Read(env.Paths.Journal, time.Time{})
	if len(es) != 1 || es[0].Result != "red" || !strings.HasPrefix(es[0].Detail, "#1: ") {
		t.Fatalf("git's words are not in the journal: %+v", es)
	}

	// one later card agreed, a newer one still in the way: it says both
	_, err = RevertProposal(context.Background(), env, st, 1, "", false, 2)
	if !errors.As(err, &s) || !slices.Equal(s.Later, []int{3, 2}) || !strings.Contains(err.Error(), "#3 und #2") {
		t.Fatalf("an agreed card and a new one: %v", err)
	}
}

// Ja: all of them back, newest first, in one commit, each card rolled back,
// the file as before the first; one card alone says „hat“.
func TestARevertWithItsLaterCardsTakesAllBackInOneCommit(t *testing.T) {
	env, orig := cardsOnOneLine(t, false)
	st, _ := cli.LoadState(env)
	_, err := RevertProposal(context.Background(), env, st, 2, "", false)
	if err == nil || err.Error() != "#2 lässt sich nicht allein zurücknehmen, weil #3 dieselbe Datei danach geändert hat" {
		t.Fatalf("one later card: %v", err)
	}
	before := head(t, env)
	subject, err := RevertProposal(context.Background(), env, st, 1, "", false, 3, 2)
	if err != nil {
		t.Fatal(err)
	}
	if subject != "#1 zurückgenommen, mit #3, mit #2" {
		t.Fatalf("subject %q", subject)
	}
	if n, _ := gitAs(context.Background(), env, "rev-list", "--count", before+"..HEAD"); n != "1" {
		t.Fatalf("%s commits, want one", n)
	}
	if msg, _ := gitAs(context.Background(), env, "log", "-1", "--format=%B"); msg != "rollback #3\nrollback #2\nrollback #1" {
		t.Fatalf("commit message %q", msg)
	}
	if b, _ := os.ReadFile(filepath.Join(env.Paths.State, "services", "whoami", "values.yml")); string(b) != orig {
		t.Fatalf("values.yml is not as before #1:\n%s", b)
	}
	for _, id := range []int{1, 2, 3} {
		if p, _ := proposal.Get(cli.InboxDir(env), id); p.Outcome != "rolled-back" || p.Spaeter != nil || p.Settled.IsZero() {
			t.Fatalf("#%d: %+v", id, p)
		}
	}
}

// A later change that is no card: nothing to offer, the file named, the state as it was.
func TestARevertThatConflictsWithAChangeByHandNamesTheFile(t *testing.T) {
	env, _ := cardsOnOneLine(t, true)
	st, _ := cli.LoadState(env)
	before := head(t, env)
	_, err := RevertProposal(context.Background(), env, st, 3, "", false)
	var s *Spaeter
	if errors.As(err, &s) || err == nil || err.Error() != "#3 lässt sich nicht zurücknehmen: services/whoami/values.yml wurde danach noch einmal geändert, nicht von einer Karte. Die Box bleibt, wie sie ist" {
		t.Fatalf("got %v", err)
	}
	if head(t, env) != before {
		t.Fatal("main changed")
	}
	if _, err := RevertProposal(context.Background(), env, st, 7, "", false); err == nil || !strings.Contains(err.Error(), "keine Freigabe von #7") {
		t.Fatalf("a card never approved: %v", err)
	}
	if _, err := RevertProposal(context.Background(), env, st, 1, "", false, 7); err == nil || !strings.Contains(err.Error(), "keine Freigabe von #7") || head(t, env) != before {
		t.Fatalf("an agreed card never approved: %v", err)
	}
}

// laib rollback #1 keeps the later cards on the card for the Inbox's offer; the
// agreed ones may come in any order; a word that is no number is refused.
func TestRollbackKeepsTheLaterCardsForTheOffer(t *testing.T) {
	env, _ := cardsOnOneLine(t, false)
	if code := Rollback(context.Background(), env, []string{"#1"}); code == cli.ExitOK {
		t.Fatal("a conflicting rollback went through")
	}
	if p, _ := proposal.Get(cli.InboxDir(env), 1); !slices.Equal(p.Spaeter, []int{3, 2}) || p.Outcome != "applied" {
		t.Fatalf("the card does not keep 3, 2: %+v", p)
	}
	if p, _ := proposal.Get(cli.InboxDir(env), 2); p.Spaeter != nil {
		t.Fatalf("a later card got an offer: %+v", p)
	}
	if code := Rollback(context.Background(), env, []string{"#1", "x"}); code == cli.ExitOK {
		t.Fatal("a later card that is no number")
	}
	before := head(t, env)
	Rollback(context.Background(), env, []string{"#1", "#2", "#3"}) // ascending: Rollback sorts newest first
	if n, _ := gitAs(context.Background(), env, "rev-list", "--count", before+"..HEAD"); n == "0" {
		t.Fatal("the agreed rollback did not commit: the cards were not taken newest first")
	}
	if p, _ := proposal.Get(cli.InboxDir(env), 1); p.Outcome != "rolled-back" {
		t.Fatalf("#1: %+v", p)
	}
}

// By commit: a conflict says which file in plain words (git's only in the
// journal) and changes nothing; a bare rollback takes back the newest change.
func TestRollbackByCommitSaysAConflictInPlainWords(t *testing.T) {
	env, _ := cardsOnOneLine(t, false)
	var out strings.Builder
	env.ErrOut = &out
	sha, _ := gitAs(context.Background(), env, "log", "--format=%H", "--grep=^approve #2 by ", "-n", "1")
	before := head(t, env)
	if code := Rollback(context.Background(), env, []string{sha}); code == cli.ExitOK || head(t, env) != before {
		t.Fatalf("a conflicting revert by commit went through: %d", code)
	}
	if !strings.Contains(out.String(), "lässt sich nicht allein zurücknehmen: services/whoami/values.yml wurde danach noch einmal geändert. Die Box bleibt, wie sie ist") || strings.Contains(out.String(), "hint") {
		t.Fatalf("not in plain words: %s", out.String())
	}
	es, _ := journal.Read(env.Paths.Journal, time.Time{})
	if !slices.ContainsFunc(es, func(e journal.Entry) bool { return e.Result == "red" && strings.Contains(e.Detail, "approve #2") }) {
		t.Fatalf("git's words are not in the journal: %+v", es)
	}
	Rollback(context.Background(), env, nil)
	if msg, _ := gitAs(context.Background(), env, "log", "-1", "--format=%s"); !strings.HasPrefix(msg, "Revert \"approve #3") {
		t.Fatalf("a bare rollback did not take back the newest change: %s", msg)
	}
}

// A bare rollback skips a commit that only ticked a Box-Aufgabe off and
// reverts a plain commit without -m (#667).
func TestABareRollbackTakesBackTheNewestRealChange(t *testing.T) {
	env, _ := cardsOnOneLine(t, true)
	os.WriteFile(filepath.Join(env.Paths.State, "aufgaben.yml"), []byte("[]\n"), 0o644)
	gitAs(context.Background(), env, "add", "aufgaben.yml")
	gitAs(context.Background(), env, "commit", "-qm", "aufgabe erledigt")
	Rollback(context.Background(), env, nil)
	if msg, _ := gitAs(context.Background(), env, "log", "-1", "--format=%s"); msg != `Revert "von Hand"` {
		t.Fatalf("a bare rollback did not take back the change by hand: %q", msg)
	}
}
