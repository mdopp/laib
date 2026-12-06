package main

import (
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/pages"
	"github.com/mdopp/laib/internal/policy"
)

// #798: the admin page keeps what approving, keys and repair need. /net
// and /bote/link left it (`laib net` and the Bote's README keep them),
// family-card and adopt left the verb table; the morning report, which
// left for Homes, is back beside it (#1236: Laib stands without Homes).
// Ablauf L-41
func TestTheAdminPageKeepsOnlyApproveKeysAndRepair(t *testing.T) {
	c := newCbox(t)
	journal.Append(c.env.Paths.Journal, journal.Entry{T: time.Date(2026, 10, 27, 6, 30, 0, 0, time.Local), Actor: "ops", Verb: "note", Reason: "report", Result: "info", Detail: "Alles ruhig."})
	mux := pages.Routes(c.env, func(h http.HandlerFunc) http.HandlerFunc { return h })
	get := func(path string) (int, string) {
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, httptest.NewRequest("GET", path, nil))
		return w.Code, w.Body.String()
	}
	for _, gone := range []string{"/net", "/bote/link"} {
		if _, pattern := mux.Handler(httptest.NewRequest("GET", gone, nil)); pattern != "/" {
			t.Errorf("%s is still a route (%s)", gone, pattern)
		}
		if code, _ := get(gone); code != http.StatusNotFound {
			t.Errorf("%s answers %d, want 404", gone, code)
		}
	}
	for _, kept := range []string{"/", "/inbox", "/journal", "/schluessel"} {
		if code, _ := get(kept); code != http.StatusOK {
			t.Errorf("%s answers %d, want 200", kept, code)
		}
	}
	_, status := get("/")
	for _, w := range []string{`href="/net"`, "/bote/link"} {
		if strings.Contains(status, w) {
			t.Errorf("the Status page still holds %q", w)
		}
	}
	for _, w := range []string{"Morgenbericht", "Vom 27.10.2026 06:30", "Alles ruhig."} { // back on Laib's page too: Laib stands without Homes (#1236)
		if !strings.Contains(status, w) {
			t.Errorf("the Status page lacks the morning report's %q", w)
		}
	}
	for _, v := range mcp.Verbs {
		if v.Name == "adopt" || v.Name == "family-card" {
			t.Errorf("the verb table still has %s", v.Name)
		}
	}
	if policy.KnownVerbs["adopt"] {
		t.Error("adopt is still a verb an agent or policy.yml may name")
	}
}

// #798, #469: the steps /bote/link printed live on in the Bote's README,
// so nothing is lost: signal-cli runs as its own daemon without a QR
// endpoint, and the number is registered (a spare landline by voice call,
// no second SIM) or linked to a phone, with the daemon stopped.
func TestTheBoteReadmeTellsHowToGiveTheBoteItsNumber(t *testing.T) {
	b, err := os.ReadFile("../../templates/bote/README.md")
	if err != nil {
		t.Fatal(err)
	}
	doc := string(b)
	for _, w := range []string{"systemctl --user stop bote-signal", "--entrypoint /usr/bin/signal-cli-native", "${DATA_DIR}/bote/signal:/home/.local/share/signal-cli:z",
		"register --voice --captcha", "verify <code>", "setPin <PIN>", "link -n Bote", "podman unshare chown -R 1000:1000 ${DATA_DIR}/bote/signal", "systemctl --user start bote-signal"} {
		if !strings.Contains(doc, w) {
			t.Errorf("the Bote README lacks %q", w)
		}
	}
	if strings.Contains(doc, "Bote verbinden") {
		t.Error("the Bote README still points at the Box page's Bote verbinden")
	}
}
