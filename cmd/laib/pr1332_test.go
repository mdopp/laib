package main

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/secrets"
)

// prGitHub is GitHub's REST API for one pull request: its head, whether
// it is merged, and every call with its body.
type prGitHub struct {
	mu     sync.Mutex
	head   string
	merged bool
	calls  []string
}

func (g *prGitHub) serve(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		g.mu.Lock()
		defer g.mu.Unlock()
		var body map[string]string
		json.NewDecoder(r.Body).Decode(&body)
		b, _ := json.Marshal(body)
		g.calls = append(g.calls, r.Method+" "+r.URL.Path+" "+string(b))
		if r.Header.Get("Authorization") != "Bearer ghbot" {
			w.WriteHeader(401)
			return
		}
		switch r.Method + " " + r.URL.Path {
		case "GET /repos/mdopp/laib-apps/pulls/7":
			json.NewEncoder(w).Encode(map[string]any{"state": "open", "merged": g.merged, "head": map[string]any{"sha": g.head}})
		case "PUT /repos/mdopp/laib-apps/pulls/7/merge":
			if body["sha"] != g.head {
				w.WriteHeader(409)
				return
			}
			g.merged = true
			json.NewEncoder(w).Encode(map[string]any{"merged": true})
		case "POST /repos/mdopp/laib-apps/issues/7/comments":
			w.WriteHeader(201)
		case "PATCH /repos/mdopp/laib-apps/pulls/7":
			w.WriteHeader(200)
		default:
			w.WriteHeader(404)
		}
	}))
	t.Cleanup(srv.Close)
	// laib-haushalt's own environment, as its unit gets it: the kernel holds no GitHub client (#797)
	t.Setenv("GITHUB_API_URL", srv.URL)
	t.Setenv("PR_BOT_TOKEN", "ghbot")
}

func git1332(t *testing.T, dir string, args ...string) string {
	t.Helper()
	out, err := exec.Command("git", append([]string{"-C", dir, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main"}, args...)...).CombinedOutput()
	if err != nil {
		t.Fatalf("git %v: %s", args, out)
	}
	return strings.TrimSpace(string(out))
}

// prBox: a box with the registry laib-apps (on GitHub by its URL, its clone's
// origin a local repo) whose pull request 7 brings the page spiel.
func prBox(t *testing.T) (*cliEnv, *prGitHub) {
	env, _ := testBox(t)
	box := filepath.Join(env.Paths.State, "box.yml")
	b, _ := os.ReadFile(box)
	os.WriteFile(box, append(b, []byte("registries:\n  - name: laib-apps\n    url: https://github.com/mdopp/laib-apps\n")...), 0o644)
	if err := proposal.CommitDirty(context.Background(), env.Paths.State, "human:test"); err != nil {
		t.Fatal(err)
	}
	origin := filepath.Join(t.TempDir(), "origin")
	os.MkdirAll(origin, 0o755)
	git1332(t, origin, "init", "-q")
	os.WriteFile(filepath.Join(origin, "README.md"), []byte("apps\n"), 0o644)
	git1332(t, origin, "add", "-A")
	git1332(t, origin, "commit", "-q", "-m", "init")
	git1332(t, origin, "switch", "-q", "-c", "feat/spiel")
	site := filepath.Join(origin, "sites", "spiel")
	os.MkdirAll(site, 0o755)
	os.WriteFile(filepath.Join(site, "laib.yml"), []byte("name: spiel\nkind: site\ntemplate: {registry: laib-apps, name: spiel, version: 1}\nprovides: [spiel]\nroutes:\n  - path: spiel\n    exposure: internal\n    auth: none\n"), 0o644)
	os.WriteFile(filepath.Join(site, "index.html"), []byte("<!doctype html><title>Weltraum</title>\n"), 0o644)
	git1332(t, origin, "add", "-A")
	git1332(t, origin, "commit", "-q", "-m", "feat(spiel): a game")
	head := git1332(t, origin, "rev-parse", "HEAD")
	git1332(t, origin, "update-ref", "refs/pull/7/head", head)
	git1332(t, origin, "switch", "-q", "main")
	clone := filepath.Join(env.Paths.Home, "registries", "laib-apps")
	if out, err := exec.Command("git", "clone", "-q", "--depth", "1", "file://"+origin, clone).CombinedOutput(); err != nil {
		t.Fatalf("clone: %s", out)
	}
	g := &prGitHub{head: head}
	g.serve(t)
	withHaushalt(t, env)
	return env, g
}

func setBotKey(t *testing.T, env *cliEnv) {
	t.Helper()
	sec, _ := secrets.Load(env.Paths.Secrets, env.Paths.Key)
	secrets.EnsureKey(env.Paths.Key)
	sec[render.PRKey] = "ghbot"
	if err := secrets.Save(env.Paths.Secrets, env.Paths.Key, sec); err != nil {
		t.Fatal(err)
	}
}

func asActor(env *cliEnv, actor string) *cliEnv {
	e := *env
	e.Actor = actor
	return &e
}

// laib-app ship files its card as `laib propose --add <name> --pr <registry>#<n>` over the CLI and MCP, where
// every verb is guarded (#590): --pr must be a flag propose takes, or the card is never filed (field bug
// 2026-12-08: „unknown flag --pr, nothing ran“). Ablauf L-103.
func TestProposeTakesThePullRequestFlagThroughItsGuard(t *testing.T) {
	env, _ := prBox(t)
	rc, out, _ := runVerb(t, asActor(env, "claude:werkstatt"), verb(t, "propose"), "--add", "spiel", "--pr", "laib-apps#7", "Ein Weltraumspiel")
	if rc != cli.ExitOK || strings.Contains(out, "unknown flag") {
		t.Fatalf("propose --pr through the guard: rc %d, %q", rc, out)
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	if len(open) == 0 || open[len(open)-1].PR != "laib-apps#7" {
		t.Fatalf("no card for the pull request: %+v", open)
	}
}

// Ablauf L-103: one wish, one card. The Werkstatt's card for a new page
// names its pull request and is the owner's alone; it waits for the bot's
// key; the owner's approve merges exactly the head the card shows, then
// the page installs; a pull request changed since is refused, nothing merged.
func TestApprovingANewPagesCardMergesItsPullRequest(t *testing.T) {
	t.Setenv("TMPDIR", t.TempDir()) // the checkout's folder is looked for below, not another run's
	ctx := context.Background()
	env, gh := prBox(t)
	claude := asActor(env, "claude:werkstatt")
	if code := inbox.Propose(ctx, claude, []string{"--add", "spiel", "--pr", "laib-apps#7", "Ein Weltraumspiel für die Kinder"}); code != cli.ExitOK {
		t.Fatalf("propose --pr: exit %d", code)
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	p := open[len(open)-1]
	if p.PR != "laib-apps#7" || p.PRHead != gh.head || p.Class != "human" || !slices.Contains(p.WartetAuf, "schluessel:"+render.PRKey) {
		t.Fatalf("the card: %+v", p)
	}
	if !slices.ContainsFunc(p.Facts, func(f string) bool { return strings.Contains(f, "https://github.com/mdopp/laib-apps/pull/7") }) {
		t.Fatalf("the card does not name its pull request: %v", p.Facts)
	}
	if out := git1332(t, env.Paths.State, "show", p.Branch+":services/spiel/index.html"); !strings.Contains(out, "Weltraum") {
		t.Fatalf("the card's page is not the pull request's: %s", out)
	}
	if wt, _ := filepath.Glob(filepath.Join(os.TempDir(), "laib-pr*")); len(wt) > 0 {
		for _, w := range wt {
			if _, err := os.Stat(filepath.Join(w, "sites")); err == nil {
				t.Fatalf("the pull request's checkout stayed: %s", w)
			}
		}
	}

	// an agent never merges, whatever its ceiling
	if code := inbox.Decide(ctx, asActor(env, "ops"), []string{"#" + itoa(p.ID)}, true); code == cli.ExitOK {
		t.Fatal("ops approved a card that merges code")
	}
	// without the bot's key the approve is held, nothing merges
	if code := inbox.Decide(ctx, env, []string{itoa(p.ID)}, true); code != cli.ExitOK {
		t.Fatalf("held approve: exit %d", code)
	}
	if q, _ := proposal.Get(cli.InboxDir(env), p.ID); q.Status != "open" || q.Freigabe != "human:test" || len(gh.calls) != 0 {
		t.Fatalf("without the key: %+v, GitHub %v", q, gh.calls)
	}
	// the key comes: the held approve merges the card's head, then the state takes the page
	setBotKey(t, env)
	inbox.Release(ctx, env)
	q, _ := proposal.Get(cli.InboxDir(env), p.ID)
	if q.Status != "approved" || !gh.merged {
		t.Fatalf("after the key: %s, merged %v, GitHub %v", q.Status, gh.merged, gh.calls)
	}
	if !slices.ContainsFunc(gh.calls, func(c string) bool {
		return strings.HasPrefix(c, "PUT /repos/mdopp/laib-apps/pulls/7/merge") && strings.Contains(c, `"sha":"`+gh.head+`"`)
	}) {
		t.Fatalf("not merged at the card's head: %v", gh.calls)
	}
	if _, err := os.Stat(filepath.Join(env.Paths.State, "services", "spiel", "index.html")); err != nil {
		t.Fatalf("the page is not in the state: %v", err)
	}
}

func TestAPullRequestChangedSinceItsCardIsNotMerged(t *testing.T) {
	ctx := context.Background()
	env, gh := prBox(t)
	setBotKey(t, env)
	if code := inbox.Propose(ctx, asActor(env, "claude:werkstatt"), []string{"--add", "spiel", "--pr", "laib-apps#7", "Spiel"}); code != cli.ExitOK {
		t.Fatalf("propose: exit %d", code)
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	p := open[len(open)-1]
	gh.head = "0000000000000000000000000000000000000001" // pushed to after the card
	var errs strings.Builder
	e := asActor(env, "human:test")
	e.ErrOut = &errs
	if code := inbox.Decide(ctx, e, []string{itoa(p.ID)}, true); code == cli.ExitOK {
		t.Fatal("a changed pull request was approved")
	}
	if gh.merged || !strings.Contains(errs.String(), "hat sich seit dieser Karte geändert") {
		t.Fatalf("merged %v, said %q", gh.merged, errs.String())
	}
	if q, _ := proposal.Get(cli.InboxDir(env), p.ID); q.Status != "open" {
		t.Fatalf("the card is %s, want open", q.Status)
	}
}

// Ablauf L-103: a no closes the pull request with the owner's reason.
func TestRejectingANewPagesCardClosesItsPullRequest(t *testing.T) {
	ctx := context.Background()
	env, gh := prBox(t)
	setBotKey(t, env)
	if code := inbox.Propose(ctx, asActor(env, "claude:werkstatt"), []string{"--add", "spiel", "--pr", "laib-apps#7", "Spiel"}); code != cli.ExitOK {
		t.Fatalf("propose: exit %d", code)
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	if code := inbox.Decide(ctx, env, []string{itoa(open[len(open)-1].ID), "zu", "bunt"}, false); code != cli.ExitOK {
		t.Fatalf("reject: exit %d", code)
	}
	if !slices.ContainsFunc(gh.calls, func(c string) bool { return strings.Contains(c, "issues/7/comments") && strings.Contains(c, "zu bunt") }) ||
		!slices.ContainsFunc(gh.calls, func(c string) bool {
			return strings.HasPrefix(c, `PATCH /repos/mdopp/laib-apps/pulls/7 {"state":"closed"}`)
		}) || gh.merged {
		t.Fatalf("GitHub: %v", gh.calls)
	}
}
