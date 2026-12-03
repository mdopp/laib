package updater

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

// ADR 0037 §9, field bug 2026-12-03, as GitHub had it that morning: meross_lan's
// issue #760 named Home Assistant 2026.12 a week before the release (its beta),
// and v6.0.3, released the night before, says it fixes #760. The installed
// 6.0.2 is the floor; a beta is no fix; a newer release that names neither the
// version nor an issue is none either. Ablauf L-85
func TestAnExtensionsFixIsTheReleaseThatNamesTheVersion(t *testing.T) {
	var queries []string
	releases := []map[string]any{
		{"tag_name": "v6.1.0-beta.1", "prerelease": true, "body": "fixes #760", "html_url": "https://github.com/krahabb/meross_lan/releases/tag/v6.1.0-beta.1"},
		{"tag_name": "v6.0.3", "body": "# fixes\r\n- fixed a critical compatibility issue with HA core 2026.12 where entities (massively) fail to load (#760)", "html_url": "https://github.com/krahabb/meross_lan/releases/tag/v6.0.3"},
		{"tag_name": "v6.0.2", "body": "older"},
		{"tag_name": "v6.0.1", "body": "2026.12 mentioned below the installed one"},
	}
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/search/issues":
			queries = append(queries, r.URL.Query().Get("q"))
			json.NewEncoder(w).Encode(map[string]any{"total_count": 2, "items": []map[string]any{{"number": 760, "html_url": "https://github.com/krahabb/meross_lan/issues/760"}, {"number": 764, "html_url": "https://github.com/krahabb/meross_lan/issues/764"}}})
		case "/repos/krahabb/meross_lan/releases":
			json.NewEncoder(w).Encode(releases)
		default:
			w.WriteHeader(404)
		}
	}))
	t.Cleanup(srv.Close)
	gh, now := GitHub{API: srv.URL}, time.Date(2026, 12, 3, 5, 30, 0, 0, time.UTC)
	n, links, fix, url, note := gh.Extension(context.Background(), "krahabb/meross_lan", "6.0.2", "2026.12.0", now)
	if n != 2 || len(links) != 2 || fix != "v6.0.3" || url != "https://github.com/krahabb/meross_lan/releases/tag/v6.0.3" || note == "" {
		t.Fatalf("the fix: %d %v %q %q %q", n, links, fix, url, note)
	}
	if queries[0] != `repo:krahabb/meross_lan is:issue "2026.12" created:>=2026-09-04` {
		t.Fatalf("the search: %q", queries)
	}
	releases[1]["body"] = "more MQTT robustness"
	if _, _, fix, _, _ := gh.Extension(context.Background(), "krahabb/meross_lan", "6.0.2", "2026.12.0", now); fix != "" {
		t.Fatalf("a release that names neither is no fix: %q", fix)
	}
	if n, _, _, _, _ := gh.Extension(context.Background(), "../evil", "1", "2026.12.0", now); n != 0 || len(queries) != 2 {
		t.Fatal("a bad repository asked GitHub")
	}
}
