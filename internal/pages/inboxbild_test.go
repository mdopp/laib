package pages

import (
	"net/http/httptest"
	"os"
	"path/filepath"
	"regexp"
	"testing"

	"github.com/mdopp/laib/internal/cli"
)

// The Inbox page with one card of each common kind, as a golden file: the
// walk through every page looks at it (Ablauf L-223; owner 2026-12-28:
// „berücksichtigst du die Inbox von Laib bei der Kontrolle der Designs?“).
// UPDATE_GOLDEN=1 rewrites it.
func TestTheInboxHasAPicture(t *testing.T) {
	env := fixture856(t)
	dir := cli.InboxDir(env)
	if err := os.RemoveAll(dir); err != nil {
		t.Fatal(err)
	}
	os.MkdirAll(dir, 0o755)
	for name, p := range map[string]string{
		"21.json": `{"id":21,"actor":"claude","reason":"Podcasts findest du dann über ihren Namen. Ohne Freigabe bleibt es beim Einfügen von Links.","tier":"apply","status":"open","created":"2026-12-28T09:30:30Z","files":["services/whoami/values.yml"],"class":"human","kind":"values","changes":[{"op":"~","service":"whoami","key":"WHOAMI_IMAGE","old":"x:latest@sha256:1","new":"x:latest@sha256:2","oldVersion":"2026.12.28-a3f3e28","newVersion":"2026.12.28-fa35b6b"}]}`,
		"22.json": `{"id":22,"actor":"ops","reason":"Wunsch an die Werkstatt: die Woche im Protokoll ansehen","tier":"apply","status":"open","created":"2026-12-28T09:31:30Z","files":["wishes/protokoll.md"],"class":"human","kind":"tree"}`,
		"11.json": `{"id":11,"actor":"claude","reason":"whoami bekommt mehr Speicher","tier":"apply","status":"approved","created":"2026-12-20T09:30:30Z","decided":"2026-12-20T09:32:01Z","decidedBy":"human:owner","files":["services/whoami/values.yml"],"class":"values","kind":"values","outcome":"applied","settled":"2026-12-20T09:33:03Z"}`,
	} {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(p), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	w := httptest.NewRecorder()
	Inbox(env)(w, httptest.NewRequest("GET", "/inbox", nil))
	got := w.Body.String()
	for _, id := range []string{"21", "22", "11"} {
		if !regexp.MustCompile(`#` + id + `\b`).MatchString(got) {
			t.Errorf("card %s is not on the page", id)
		}
	}
	golden := "testdata/inbox.html"
	if os.Getenv("UPDATE_GOLDEN") != "" {
		os.WriteFile(golden, []byte(got), 0o644)
	}
	if want, err := os.ReadFile(golden); err != nil || string(want) != got {
		t.Errorf("the Inbox differs from %s (UPDATE_GOLDEN=1 rewrites it)", golden)
	}
}
