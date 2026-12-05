package haushalt

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

// #1332: the bot's key merges only the card's head; every no of GitHub is
// a German sentence, and without the key nothing is asked.
func TestPullRequestMergesOnlyTheCardsHead(t *testing.T) {
	var merges int
	status := map[string]int{"PUT": 200}
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method == "GET" {
			json.NewEncoder(w).Encode(map[string]any{"state": "open", "head": map[string]any{"sha": "abc"}})
			return
		}
		merges++
		w.WriteHeader(status[r.Method])
		json.NewEncoder(w).Encode(map[string]any{"message": "Required status check \"test\" is failing"})
	}))
	defer srv.Close()
	run := func(bot, head string) (int, string) {
		var out, errb bytes.Buffer
		env := &Env{Call: Call{PR: &PR{Repo: "mdopp/laib-apps", Num: "7", Head: head}}, GitHub: GitHub{API: srv.URL, Bot: bot}, Out: &out, Err: &errb}
		return PullRequest(context.Background(), env), out.String() + errb.String()
	}
	if code, out := run("", "abc"); code == 0 || !strings.Contains(out, "fehlt der Schlüssel PR_BOT_TOKEN") || merges != 0 {
		t.Fatalf("no key: %d %q", code, out)
	}
	if code, out := run("k", "def"); code == 0 || !strings.Contains(out, "hat sich seit dieser Karte geändert") || merges != 0 {
		t.Fatalf("another head: %d %q, %d merges", code, out, merges)
	}
	status["PUT"] = 405
	if code, out := run("k", "abc"); code == 0 || !strings.Contains(out, "eine Prüfung ist rot") {
		t.Fatalf("checks red: %d %q", code, out)
	}
	status["PUT"] = 200
	if code, out := run("k", "abc"); code != 0 || !strings.Contains(out, "merged") {
		t.Fatalf("merge: %d %q", code, out)
	}
}
