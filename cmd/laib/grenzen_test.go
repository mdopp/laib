package main

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/backup"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/pages"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/sysd"
)

// Every page of Laib's takes a tap only from Laib's own pages, not from
// another name of the box (whose requests carry the same login), and shows
// itself in no other page's frame.
func TestATapComesOnlyFromLaibsOwnPages(t *testing.T) {
	env, _ := testBox(t)
	if code := inbox.Propose(context.Background(), &cliEnv{Paths: env.Paths, Actor: "human:test", Out: io.Discard}, []string{"--set", "box.yml:lanIp=10.0.0.3", "Adresse"}); code != cli.ExitOK {
		t.Fatalf("propose: %d", code)
	}
	reached := 0
	viaCaddy := true
	mux := pages.Routes(env, func(*http.Request) bool { reached++; return viaCaddy })
	ask := func(method, path string, header ...string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(method, "https://laib.box.test"+path, nil)
		for i := 0; i+1 < len(header); i += 2 {
			r.Header.Set(header[i], header[i+1])
		}
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, r)
		return w
	}
	for pattern, kind := range routeKinds {
		method, path, ok := strings.Cut(pattern, " ")
		if !ok {
			method, path = "GET", pattern
		}
		path = strings.NewReplacer("{id}", "1", "{decision}", "approve", "{service}", "whoami", "{tat}", "erledigt").Replace(path)
		if strings.HasPrefix(kind, "machine") || strings.HasPrefix(kind, "redirect") {
			continue
		}
		if kind == "tap" {
			for _, from := range [][]string{{"Sec-Fetch-Site", "same-site"}, {"Sec-Fetch-Site", "cross-site"}, {"Origin", "https://spiel.box.test"}} {
				if w := ask("POST", path, from...); w.Code != http.StatusForbidden {
					t.Errorf("POST %s with %v: %d, want 403", path, from, w.Code)
				}
			}
			continue
		}
		before := reached
		w := ask(method, path)
		if csp := w.Header().Get("Content-Security-Policy"); reached == before || csp != "frame-ancestors 'none'" {
			t.Errorf("%s: behind the guard %v, Content-Security-Policy %q", pattern, reached > before, csp)
		}
	}
	viaCaddy = false
	for _, path := range []string{"/", "/inbox", "/journal"} {
		if w := ask("GET", path); w.Code != http.StatusForbidden {
			t.Errorf("%s past Caddy: %d, want 403", path, w.Code)
		}
	}
	viaCaddy = true
	if p, _ := proposal.Get(cli.InboxDir(env), 1); p.Status != "open" || pages.DecisionState(1) != "" {
		t.Errorf("decided from another page: %s %q", p.Status, pages.DecisionState(1))
	}
	if w := ask("POST", "/inbox/1/reject", "Sec-Fetch-Site", "same-origin"); w.Code != http.StatusSeeOther {
		t.Errorf("the page's own tap: %d", w.Code)
	}
	settle(t, env, 1)
}

// settle waits for a tap's work, detached from its request.
func settle(t *testing.T, env *cliEnv, id int) {
	t.Helper()
	for range 200 {
		if pages.DecisionState(id) == "" {
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatalf("#%d is still on its way", id)
}

// A hand takes back what it could have changed, no more: the owner's word
// in policy.yml or a setting that is not free goes back by a person only.
func TestAHandTakesBackOnlyWhatItMayDecide(t *testing.T) {
	ctx := context.Background()
	env, _ := testBox(t)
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
		sha, err := sysd.Run(ctx, "git", "-C", env.Paths.State, "rev-parse", "HEAD")
		if err != nil {
			t.Fatal(err)
		}
		return strings.TrimSpace(sha)
	}
	head := func() string {
		s, _ := sysd.Run(ctx, "git", "-C", env.Paths.State, "rev-parse", "HEAD")
		return strings.TrimSpace(s)
	}
	const values = "services/whoami/values.yml"
	other := change(values, "TOKEN:", "ADRESSE: https://x.box.test\nTOKEN:")
	policy := change("policy.yml", "values: auto ", "values: proposal ")
	image := change(values, "whoami:v1.10", "whoami:v1.11")
	free := change(values, "TOKEN:", "GREETING: moin\nTOKEN:")
	st, err := cli.LoadState(env)
	if err != nil {
		t.Fatal(err)
	}
	for _, c := range []struct {
		what, sha string
		refused   bool
	}{{"policy.yml", policy, true}, {"a setting that is not free", other, true}, {"no such commit", "abcdef1234", true}, {"a free setting", free, false}, {"an image", image, false}} {
		before := head()
		out, code := mcp.Call(ctx, env, st, "claude", "laib_rollback", map[string]any{"args": c.sha})
		if refused := head() == before; refused != c.refused || refused == (code == cli.ExitOK) {
			t.Errorf("%s: exit %d, main moved %v: %s", c.what, code, !refused, out)
		}
	}
	// the same by its card, and for a card that is not there
	if code := inbox.Propose(ctx, &cliEnv{Paths: env.Paths, Actor: "human:other", Out: io.Discard}, []string{"--set", values + ":ADRESSE=https://y.box.test", "andere Adresse"}); code != cli.ExitOK {
		t.Fatalf("propose: %d", code)
	}
	human := &cliEnv{Paths: env.Paths, Actor: "human:test", Out: io.Discard, ErrOut: io.Discard}
	if code := inbox.Approve(ctx, human, []string{"1"}); code != cli.ExitOK {
		t.Fatalf("approve: %d", code)
	}
	before := head()
	for _, card := range []string{"#1", "#7"} {
		if out, code := mcp.Call(ctx, env, st, "claude", "laib_rollback", map[string]any{"args": card}); code == cli.ExitOK || head() != before {
			t.Errorf("claude took %s back: %d %s", card, code, out)
		}
	}
	if code := inbox.Rollback(ctx, human, []string{"#1"}); code != cli.ExitOK || head() == before {
		t.Errorf("a person takes the card back: %d", code)
	}
}

// The whole box goes back by a person's hand only.
func TestRestoreBoxIsAPersonsStep(t *testing.T) {
	env, _, calls := envBox(t)
	*calls = nil
	for _, hand := range []string{"claude", "ops", "laib"} {
		out := &strings.Builder{}
		if code := backup.Restore(context.Background(), &cliEnv{Actor: hand, Paths: env.Paths, Out: out, ErrOut: out}, []string{"--box", "latest"}); code != cli.ExitRefused {
			t.Errorf("%s: exit %d %s", hand, code, out)
		}
	}
	for _, c := range *calls {
		if strings.HasPrefix(c, "restic restore") || strings.HasPrefix(c, "restic snapshots") {
			t.Errorf("ran %s", c)
		}
	}
}
