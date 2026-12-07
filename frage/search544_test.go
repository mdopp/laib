package frage

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

// #544: the Operator reads the web through Frage's SearXNG — the hits
// alone, no model in between, in the language it asks for.
func TestSearchAnswersTheHitsWithoutTheModel(t *testing.T) {
	var lang string
	searx := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		lang = r.URL.Query().Get("language")
		json.NewEncoder(w).Encode(map[string]any{"results": []Hit{{Title: "Release 10.10.7", URL: "https://github.com/jellyfin/jellyfin/releases", Content: "Fixes a crash"}}})
	}))
	defer searx.Close()
	// a model that answers would be a summary: this one fails every call
	model := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { http.Error(w, "no model here", 500) }))
	defer model.Close()
	srv := httptest.NewServer(Handler(Config{SearxURL: searx.URL, ModelURL: model.URL + "/v1"}))
	defer srv.Close()
	resp, err := http.Get(srv.URL + "/search?q=jellyfin+crash&lang=all")
	if err != nil {
		t.Fatal(err)
	}
	var hits []Hit
	json.NewDecoder(resp.Body).Decode(&hits)
	if resp.StatusCode != 200 || len(hits) != 1 || hits[0].URL != "https://github.com/jellyfin/jellyfin/releases" || lang != "all" {
		t.Fatalf("%d %+v lang %q", resp.StatusCode, hits, lang)
	}
	searx.Close() // SearXNG away: an error, never an empty success
	if resp, _ := http.Get(srv.URL + "/search?q=x"); resp.StatusCode != http.StatusBadGateway {
		t.Fatalf("searx down: %d", resp.StatusCode)
	}
}

// The Werkstatt's workers search through Frage as if it were SearXNG (Hermes' backend searxng
// reads {"results": [{title, url, content}]} from <SEARXNG_URL>/search?format=json): the same hits,
// every language unless asked, never the model, and an error when SearXNG is away.
func TestSearxngSearchAnswersSearxngsShape(t *testing.T) {
	var lang, format string
	searx := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		lang, format = r.URL.Query().Get("language"), r.URL.Query().Get("format")
		json.NewEncoder(w).Encode(map[string]any{"results": []Hit{{Title: "podman quadlet", URL: "https://docs.podman.io/quadlet", Content: "Quadlet units"}}})
	}))
	defer searx.Close()
	model := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { http.Error(w, "no model here", 500) }))
	defer model.Close()
	srv := httptest.NewServer(Handler(Config{SearxURL: searx.URL, ModelURL: model.URL + "/v1", Language: "de"}))
	defer srv.Close()
	resp, err := http.Get(srv.URL + "/searxng/search?q=quadlet&format=json&pageno=1")
	if err != nil {
		t.Fatal(err)
	}
	var out struct {
		Query   string           `json:"query"`
		Results []map[string]any `json:"results"`
	}
	json.NewDecoder(resp.Body).Decode(&out)
	if resp.StatusCode != 200 || out.Query != "quadlet" || len(out.Results) != 1 || out.Results[0]["url"] != "https://docs.podman.io/quadlet" ||
		out.Results[0]["title"] != "podman quadlet" || out.Results[0]["content"] != "Quadlet units" || lang != "all" || format != "json" {
		t.Fatalf("%d %+v lang %q format %q", resp.StatusCode, out, lang, format)
	}
	if resp, _ := http.Get(srv.URL + "/searxng/search?q=x&language=de"); resp.StatusCode != 200 || lang != "de" {
		t.Fatalf("asked language: %d %q", resp.StatusCode, lang)
	}
	searx.Close()
	if resp, _ := http.Get(srv.URL + "/searxng/search?q=x"); resp.StatusCode != http.StatusBadGateway {
		t.Fatalf("searx down: %d", resp.StatusCode)
	}
}
