package inbox

import (
	"context"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

func gitT(t *testing.T, dir string, args ...string) string {
	t.Helper()
	out, err := exec.Command("git", append([]string{"-C", dir, "-c", "user.name=t", "-c", "user.email=t@t"}, args...)...).CombinedOutput()
	if err != nil {
		t.Fatalf("git %v: %s", args, out)
	}
	return strings.TrimSpace(string(out))
}

// prRegistry: a box with the registry laib-apps whose clone's origin has
// pull request 7 bringing sites/spiel at its head.
func prRegistry(t *testing.T) (*cli.Env, *state.State, string) {
	t.Helper()
	home := t.TempDir()
	origin := filepath.Join(home, "origin")
	os.MkdirAll(origin, 0o755)
	gitT(t, origin, "init", "-q", "-b", "main")
	os.WriteFile(filepath.Join(origin, "README.md"), []byte("x\n"), 0o644)
	gitT(t, origin, "add", "-A")
	gitT(t, origin, "commit", "-q", "-m", "init")
	gitT(t, origin, "switch", "-q", "-c", "feat")
	os.MkdirAll(filepath.Join(origin, "sites", "spiel"), 0o755)
	os.WriteFile(filepath.Join(origin, "sites", "spiel", "laib.yml"), []byte("name: spiel\nkind: site\n"), 0o644)
	gitT(t, origin, "add", "-A")
	gitT(t, origin, "commit", "-q", "-m", "spiel")
	head := gitT(t, origin, "rev-parse", "HEAD")
	gitT(t, origin, "update-ref", "refs/pull/7/head", head)
	gitT(t, origin, "switch", "-q", "main")
	if out, err := exec.Command("git", "clone", "-q", "--depth", "1", "file://"+origin, filepath.Join(home, "registries", "laib-apps")).CombinedOutput(); err != nil {
		t.Fatalf("%s", out)
	}
	st := &state.State{Box: state.Box{Registries: []state.Registry{{Name: "laib-apps", URL: "https://github.com/mdopp/laib-apps.git"}, {Name: "gitea", URL: "https://git.example/x/y"}}}}
	return &cli.Env{Paths: boxfs.Paths{Home: home}}, st, head
}

func TestCutPRTakesTheFlagAndItsValueOut(t *testing.T) {
	if args, pr := cutFlag([]string{"--add", "spiel", "--pr", "laib-apps#7", "Grund"}, "--pr"); pr != "laib-apps#7" || !slices.Equal(args, []string{"--add", "spiel", "Grund"}) {
		t.Fatalf("%v %q", args, pr)
	}
	for _, in := range [][]string{{"--add", "spiel", "Grund"}, {"Grund", "--pr"}} {
		if args, pr := cutFlag(in, "--pr"); pr != "" || !slices.Equal(args, in) {
			t.Fatalf("%v: %v %q", in, args, pr)
		}
	}
}

func TestPRRepoNamesTheRegistrysCloneAndRepo(t *testing.T) {
	env, st, _ := prRegistry(t)
	dir, repo, ref, num, err := prRepo(env, st, "laib-apps#7")
	if err != nil || dir != filepath.Join(env.Paths.Home, "registries", "laib-apps") || repo != "mdopp/laib-apps" || ref != "main" || num != "7" {
		t.Fatalf("%q %q %q %q %v", dir, repo, ref, num, err)
	}
	st.Box.Registries[0].Ref = "stabil"
	if _, _, ref, _, _ := prRepo(env, st, "laib-apps#7"); ref != "stabil" {
		t.Fatalf("ref %q", ref)
	}
	for pr, want := range map[string]string{"laib-apps": "<registry>#<nummer>", "laib-apps#0": "<registry>#<nummer>", "x#7": "keine Registry", "gitea#7": "nicht auf github.com"} {
		if _, _, _, _, err := prRepo(env, st, pr); err == nil || !strings.Contains(err.Error(), want) {
			t.Errorf("%s: %v", pr, err)
		}
	}
	st.Box.Registries = append(st.Box.Registries, state.Registry{Name: "neu", URL: "https://github.com/mdopp/neu"})
	if _, _, _, _, err := prRepo(env, st, "neu#1"); err == nil || !strings.Contains(err.Error(), "laib template sync") {
		t.Errorf("a registry not fetched yet: %v", err)
	}
}

func TestFromPRTakesTheHeadsTemplateAndWaitsForTheKey(t *testing.T) {
	env, st, head := prRegistry(t)
	ctx := context.Background()
	if _, _, c, err := fromPR(ctx, env, st, "", "spiel", &proposal.Edit{}, nil); err != nil || c == nil {
		t.Fatalf("no --pr: %v", err)
	}
	if _, _, _, err := fromPR(ctx, env, st, "laib-apps#7", "spiel", &proposal.Edit{}, nil); err == nil {
		t.Fatal("--pr without --add")
	}
	if tpl, err := addTemplate(env, "spiel", "laib-apps#7"); tpl != nil || err != nil {
		t.Fatalf("with --pr the registry is not asked: %v", err)
	}
	if _, err := addTemplate(env, "keinevorlage", ""); err == nil {
		t.Fatal("without --pr a missing template is an error")
	}
	e := &proposal.Edit{Add: &proposal.AddService{Name: "spiel"}}
	var waits []string
	got, link, cleanup, err := fromPR(ctx, env, st, "laib-apps#7", "spiel", e, &waits)
	if err != nil || got != head || link != "https://github.com/mdopp/laib-apps/pull/7" || !slices.Equal(waits, []string{"schluessel:" + render.PRKey}) {
		t.Fatalf("%q %q %v %v", got, link, waits, err)
	}
	if b, err := fs.ReadFile(e.Add.Template, "laib.yml"); err != nil || !strings.Contains(string(b), "kind: site") {
		t.Fatalf("the head's template: %s %v", b, err)
	}
	cleanup()
	if _, err := fs.ReadFile(e.Add.Template, "laib.yml"); err == nil {
		t.Fatal("the checkout stays after cleanup")
	}
	if _, _, _, err := fromPR(ctx, env, st, "laib-apps#7", "anderes", e, &waits); err == nil || !strings.Contains(err.Error(), "keine Vorlage anderes") {
		t.Fatalf("a pull request without the template: %v", err)
	}
	if _, _, _, err := fromPR(ctx, env, st, "laib-apps#8", "spiel", e, &waits); err == nil || !strings.Contains(err.Error(), "nicht geholt") {
		t.Fatalf("a pull request that is not there: %v", err)
	}
}

func TestMarkPRMakesTheCardTheOwnersAlone(t *testing.T) {
	p := &proposal.Proposal{Class: "new-service"}
	markPR(p, "", "h", "l")
	if p.PR != "" || p.Class != "new-service" || len(p.Facts)+len(p.Reasons) != 0 {
		t.Fatalf("no pull request, no change: %+v", p)
	}
	markPR(p, "laib-apps#7", "abc", "https://github.com/mdopp/laib-apps/pull/7")
	if p.PR != "laib-apps#7" || p.PRHead != "abc" || p.Class != "human" || !strings.Contains(p.Facts[0], "pull/7") || !strings.Contains(p.Reasons[0], "pull/7") {
		t.Fatalf("%+v", p)
	}
}

func TestDecidePRCarriesTheDecisionToTheDoor(t *testing.T) {
	env, st, _ := prRegistry(t)
	type call struct {
		repo, num, head, title, why string
		close                       bool
	}
	var calls []call
	var answer error
	was := PullRequest
	t.Cleanup(func() { PullRequest = was })
	PullRequest = func(_ context.Context, _ *cli.Env, repo, num, head, title string, close bool, why string) error {
		calls = append(calls, call{repo, num, head, title, why, close})
		return answer
	}
	var fetched []string
	real := sysd.Run
	t.Cleanup(func() { sysd.Run = real })
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		fetched = append(fetched, strings.Join(args, " "))
		return real(ctx, name, args...)
	}
	p := &proposal.Proposal{ID: 12, Reason: "Spiel", PR: "laib-apps#7", PRHead: "abc"}
	if err := decidePR(context.Background(), env, st, p, true, ""); err != nil {
		t.Fatal(err)
	}
	if c := calls[0]; c.close || c.repo != "mdopp/laib-apps" || c.num != "7" || c.head != "abc" || c.title != "Spiel (#7)" {
		t.Fatalf("merge: %+v", c)
	}
	if !slices.ContainsFunc(fetched, func(f string) bool { return strings.HasSuffix(f, "fetch -q --depth 1 origin main") }) ||
		!slices.ContainsFunc(fetched, func(f string) bool { return strings.HasSuffix(f, "reset -q --hard FETCH_HEAD") }) {
		t.Fatalf("the clone is not brought to main: %v", fetched)
	}
	fetched = nil
	if err := decidePR(context.Background(), env, st, p, false, ""); err != nil || !calls[1].close || calls[1].why != "ohne Grund (Karte #12)" || len(fetched) != 0 {
		t.Fatalf("close: %+v %v %v", calls[1], err, fetched)
	}
	decidePR(context.Background(), env, st, p, false, "zu bunt")
	if calls[2].why != "zu bunt (Karte #12)" {
		t.Fatalf("the reason: %q", calls[2].why)
	}
	answer = os.ErrPermission
	if err := decidePR(context.Background(), env, st, p, true, ""); err != os.ErrPermission || len(fetched) != 0 {
		t.Fatalf("a refused merge: %v, fetched %v", err, fetched)
	}
	p.PR = "x#1"
	if err := decidePR(context.Background(), env, st, p, true, ""); err == nil || len(calls) != 4 {
		t.Fatalf("an unknown registry reaches the door: %v %d", err, len(calls))
	}
}

func TestCutPRFirstInTheArguments(t *testing.T) {
	if args, pr := cutFlag([]string{"--pr", "laib-apps#7", "--add", "spiel"}, "--pr"); pr != "laib-apps#7" || !slices.Equal(args, []string{"--add", "spiel"}) {
		t.Fatalf("%v %q", args, pr)
	}
}

// Ablauf L-103: a decision on a card with a pull request goes to the door
// before anything else; a refused merge keeps the card open, and a card
// without one never reaches GitHub.
func TestDecideCarriesAPullRequestsCardToTheDoorFirst(t *testing.T) {
	ctx := context.Background()
	env, _, out := chainBox(t)
	box := filepath.Join(env.Paths.State, "box.yml")
	b, _ := os.ReadFile(box)
	os.WriteFile(box, append(b, []byte("registries:\n  - name: laib-apps\n    url: https://github.com/mdopp/laib-apps\n")...), 0o644)
	os.MkdirAll(filepath.Join(env.Paths.Home, "registries", "laib-apps", ".git"), 0o755)
	var closes, merges int
	was := PullRequest
	t.Cleanup(func() { PullRequest = was })
	PullRequest = func(_ context.Context, _ *cli.Env, _, _, _, _ string, close bool, _ string) error {
		if close {
			closes++
			return nil
		}
		merges++
		return os.ErrPermission
	}
	card := func(id int, pr string) *proposal.Proposal {
		p := update(id, "claude", "")
		p.Class, p.PR, p.PRHead = "human", pr, "abc"
		return save(t, env, p)
	}
	card(1, "")
	card(2, "laib-apps#7")
	card(3, "laib-apps#8")
	if code := Decide(ctx, env, []string{"#1"}, false); code != cli.ExitOK || closes != 0 {
		t.Fatalf("a card without a pull request: %d, %d closes", code, closes)
	}
	if code := Decide(ctx, env, []string{"#2", "zu", "bunt"}, false); code != cli.ExitOK || closes != 1 || strings.Contains(out.String(), "bleibt offen") {
		t.Fatalf("a no closes the pull request: %d, %d closes", code, closes)
	}
	if code := Decide(ctx, env, []string{"#3"}, true); code != cli.ExitRefused || merges != 1 || !strings.Contains(out.String(), "permission") {
		t.Fatalf("a refused merge: %d, %d merges, %s", code, merges, out.String())
	}
	if got, _ := proposal.Get(cli.InboxDir(env), 3); got.Status != "open" {
		t.Fatalf("the card is %s after a refused merge", got.Status)
	}
	PullRequest = func(context.Context, *cli.Env, string, string, string, string, bool, string) error {
		return os.ErrClosed
	}
	if code := Decide(ctx, env, []string{"#3", "nein"}, false); code != cli.ExitOK || !strings.Contains(out.String(), "bleibt offen") {
		t.Fatalf("a pull request GitHub did not close is said: %d %s", code, out.String())
	}
}

// Propose's --add reads the template its own argument names, from a
// registry or from the pull request's head, and a refusal names it.
func TestProposeAddNamesItsTemplate(t *testing.T) {
	real := sysd.Run
	env, _, out := chainBox(t)
	sysd.Run = real // the pull request's head comes with the real git
	reg, _, _ := prRegistry(t)
	if err := os.Rename(filepath.Join(reg.Paths.Home, "registries"), filepath.Join(env.Paths.Home, "registries")); err != nil {
		t.Fatal(err)
	}
	f, err := os.OpenFile(filepath.Join(env.Paths.State, "box.yml"), os.O_APPEND|os.O_WRONLY, 0)
	if err != nil {
		t.Fatal(err)
	}
	f.WriteString("registries:\n  - name: laib-apps\n    url: https://github.com/mdopp/laib-apps.git\n")
	f.Close()
	for _, c := range []struct {
		args []string
		want string
	}{
		{[]string{"Grund", "--add"}, "--add wants a template name"},
		{[]string{"--add", "keinevorlage", "Grund"}, `no template "keinevorlage"`},
		{[]string{"--add", "nichtda", "--pr", "laib-apps#7", "Grund"}, "Pull Request laib-apps#7 bringt keine Vorlage nichtda"},
	} {
		out.Reset()
		if code := Propose(context.Background(), env, c.args); code == cli.ExitOK || !strings.Contains(out.String(), c.want) {
			t.Errorf("%v: %d %s", c.args, code, out)
		}
	}
}
