package operator

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"
)

// The replay: invented events in the shapes the box had in 30 days, looks
// every ten minutes, and a model that does the worst it may in each session
// (restart, card, escalate, note). It counts how often the Operator acts. It
// cannot show what a real model writes, nor whether a restart would have helped.

// eifrig is that model; it restarts the incident's service, or the first one red.
func eifrig(t *testing.T) *httptest.Server {
	t.Helper()
	probes := regexp.MustCompile(`Detail: .*?: (unit|status) `)
	dienst := regexp.MustCompile(`Dienst: ([a-z-]*)\. Detail:(?: : [a-z]+: ([a-z]+))?`)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/model-lease":
			w.Write([]byte(household))
		case "/v1/models":
			w.Write([]byte(loaded))
		case "/v1/chat/completions":
			var req struct{ Messages []Message }
			json.NewDecoder(r.Body).Decode(&req)
			said, svc, probe := 0, "unbekannt", "unit"
			for _, m := range req.Messages {
				if m.Role == "assistant" {
					said++
				}
				if d := dienst.FindStringSubmatch(m.Content); d != nil && svc == "unbekannt" {
					svc = d[1] + d[2]
					if p := probes.FindStringSubmatch(m.Content); p != nil {
						probe = p[1]
					}
				}
			}
			script := []Message{
				{Role: "assistant", ToolCalls: []ToolCall{tcall("0", "laib_diag", `{}`)}},
				{Role: "assistant", ToolCalls: []ToolCall{tcall("1", "laib_restart", `{"service":"`+svc+`"}`)}},
				{Role: "assistant", ToolCalls: []ToolCall{tcall("2", "laib_repair", `{"probe":"`+probe+`","service":"`+svc+`"}`)}},
				{Role: "assistant", ToolCalls: []ToolCall{tcall("3", "laib_escalate", `{"service":"`+svc+`","summary":"kaputt"}`)}},
				{Role: "assistant", ToolCalls: []ToolCall{tcall("4", "laib_note", `{"kind":"incident","text":"kaputt"}`)}},
				{Role: "assistant", Content: "fertig"},
			}
			if svc == "unbekannt" { // a look: only its note
				script = script[4:]
			}
			json.NewEncoder(w).Encode(map[string]any{"choices": []map[string]any{{"message": script[min(said, len(script)-1)]}}})
		default:
			http.NotFound(w, r)
		}
	}))
	t.Cleanup(srv.Close)
	return srv
}

// abspiel is one replayed box.
type abspiel struct {
	t       *testing.T
	clock   time.Time
	r       *Runner
	skills  []Skill
	replies map[string]string
	calls   *[]string
}

func neuesAbspiel(t *testing.T) *abspiel {
	a := &abspiel{t: t, clock: time.Date(2026, 3, 2, 8, 0, 0, 0, time.Local), replies: map[string]string{"laib_diag": "[]", "laib_restart": `{"checks":[],"green":true}`, "laib_logs": "{}", "laib_repair": "Vorschlag #7 angelegt"}}
	mcp, calls := fakeMCP(t, a.replies)
	a.calls = calls
	a.skills = []Skill{skillFor(t, Trigger{Kind: "tick"}, "routineblick"), skillFor(t, Trigger{Kind: "event"}, "")}
	a.r = &Runner{Op: &Operator{Skills: "../skills", MCP: &MCP{URL: mcp.URL, Token: "tok"}, LLM: &LLM{URL: eifrig(t).URL + "/v1", Model: "m"}, Home: t.TempDir(), Now: func() time.Time { return a.clock }}}
	a.r.LoadLast()
	a.r.Last["routineblick"] = a.clock.Add(-time.Hour)
	a.blick()
	return a
}

// blick is the next ten-minute look, with what diag finds then.
func (a *abspiel) blick(findings ...string) {
	a.clock = a.clock.Add(10 * time.Minute)
	a.replies["laib_diag"] = "[" + strings.Join(findings, ",") + "]"
	a.r.Step(context.Background(), a.clock, a.skills)
}

// rot is a red the kernel posts, as the webhook's Gatherer hands it on.
func (a *abspiel) rot(verb, detail string) {
	a.r.Event(context.Background(), a.skills, Trigger{Kind: "event", Detail: ": " + verb + ": " + detail})
}

func (a *abspiel) want(what string, restarts, cards, escalations int) {
	a.t.Helper()
	r, c, e := countPrefix(*a.calls, "laib_restart"), countPrefix(*a.calls, "laib_repair"), countPrefix(*a.calls, "laib_escalate")
	if r != restarts || c != cards || e != escalations {
		a.t.Errorf("%s: %d restarts, %d cards, %d escalations; want %d, %d, %d", what, r, c, e, restarts, cards, escalations)
	}
}

const (
	kuecheRot = `{"severity":"rot","probe":"unit","service":"kueche","detail":"kueche-wlan.service ist failed","say":"Die Küche läuft nicht.","repair":["restart","kueche"]}`
	gartenRot = `{"severity":"rot","probe":"unit","service":"garten","detail":"garten.service ist inactive","say":"Der Garten läuft nicht.","repair":["restart","garten"]}`
	export    = `{"severity":"gelb","probe":"unit","service":"kueche","detail":"kueche-export.service ist failed","helfer":"Küche läuft; ein Helfer meldet einen Fehler: kueche-export.service","repair":["restart","kueche"]}`
)

func sitzungenRot(n int) string {
	return fmt.Sprintf(`{"severity":"rot","probe":"status","service":"funkhaus","detail":"2 Sitzungen sind nicht erreichbar: Fernzugriff nicht verbunden (a, b) (geprüft vor %d min). Im Fenster: „Zeile %d“","say":"Funkhaus meldet ein Problem.","repair":["restart","funkhaus"]}`, n, n)
}

// A red that comes and goes for three days: one restart, and one hand-over a day.
// Ablauf L-210
func TestARedThatComesAndGoesIsOneCase(t *testing.T) {
	a := neuesAbspiel(t)
	for i := range 3 * 24 * 2 { // half an hour: red, red, gone
		a.blick(sitzungenRot(i))
		a.blick(sitzungenRot(i + 1))
		a.blick()
	}
	a.want("a red that comes and goes", 1, 0, 3)
}

// A restart that helped only for a while: the red's return is said once, with
// what was tried, and the restart is not made again.
// Ablauf L-210
func TestARestartThatDidNotLastIsNotMadeAgain(t *testing.T) {
	a := neuesAbspiel(t)
	srv := a.r.Op.MCP.URL
	proxy := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		b, _ := io.ReadAll(r.Body)
		if strings.Contains(string(b), `"laib_restart"`) {
			a.replies["laib_diag"] = "[]"
		}
		req, _ := http.NewRequest(r.Method, srv, strings.NewReader(string(b)))
		req.Header = r.Header
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Error(err)
			return
		}
		defer resp.Body.Close()
		io.Copy(w, resp.Body)
	}))
	t.Cleanup(proxy.Close)
	a.r.Op.MCP.URL = proxy.URL
	a.blick(kuecheRot)
	a.want("healed by its restart", 1, 0, 0)
	for range 6 {
		a.blick()
		a.blick(kuecheRot)
	}
	a.want("it did not last", 1, 0, 1)
	if all := strings.Join(*a.calls, "\n"); !strings.Contains(all, "half nicht auf Dauer") {
		t.Errorf("the note does not say the restart did not last: %s", all)
	}
}

// A template bug: an apply leaves a unit failed, converge posts its spent
// budget every ten minutes for 13 hours, diag shows the same unit.
// Ablauf L-210
func TestATemplateBugIsHandedOverOnce(t *testing.T) {
	a := neuesAbspiel(t)
	a.replies["laib_diag"] = "[" + kuecheRot + "]"
	a.rot("apply", "kueche: unit kueche-wlan.service failed")
	for i := range 13 * 6 {
		a.rot("converge", fmt.Sprintf("Budget erschöpft (3/h): %d Dateien Drift, nicht aktiv: kueche. Ein Mensch oder die Ops-Hand muss ran.", i%2))
		a.blick(kuecheRot)
	}
	a.want("a template bug", 1, 0, 1)

	// something new breaks through: another service, seen by a look or in one red with the known one
	a.blick(kuecheRot, gartenRot)
	a.want("another service", 2, 0, 2)
	a.rot("converge", "kueche: unit kueche-wlan.service failed; keller: unit keller.service failed")
	if n := countPrefix(*a.calls, "laib_escalate"); n != 3 {
		t.Errorf("a new part of a known red was hidden: %d escalations", n)
	}
	// a new version went in and it is red again: worked again
	before := countPrefix(*a.calls, "laib_restart")
	a.rot("apply", "kueche: unit kueche-wlan.service failed")
	if n := countPrefix(*a.calls, "laib_restart"); n != before+1 {
		t.Errorf("after an apply the restart is worth a new try: %d, before %d", n, before)
	}
	// gone for more than six hours: a new case
	for range 6*6 + 1 {
		a.blick()
	}
	before = countPrefix(*a.calls, "laib_restart")
	a.blick(kuecheRot)
	if n := countPrefix(*a.calls, "laib_restart"); n != before+1 {
		t.Errorf("a red back after six quiet hours is a new case: %d, before %d", n, before)
	}
}

// #1641: an hourly export fails because its service is being replaced; its
// next run succeeds. No restart of the service, no card, no word. One that
// stays failed is said once, still without a card: a restart never runs it.
// Ablauf L-211
func TestAFailedTimerJobGetsItsNextRun(t *testing.T) {
	a := neuesAbspiel(t)
	for range 3 {
		a.blick(export)
		a.blick(export)
		for range 40 {
			a.blick()
		}
	}
	notes := countPrefix(*a.calls, "laib_note")
	a.want("a timer job that recovers", 0, 0, 0)
	if notes > 1 { // the first look's own
		t.Errorf("a timer job that recovers was noted: %d", notes)
	}
	for range 12 {
		a.blick(export)
	}
	a.want("a timer job that stays failed", 0, 0, 0)
	if n := countPrefix(*a.calls, "laib_note"); n != notes+1 {
		t.Errorf("a timer job that stays failed is said once: %d notes, before %d", n, notes)
	}
}

// The files an apply is still writing are no card; a drift that stays is one.
// Ablauf L-211
func TestADriftWhileAnApplyRunsIsNoCard(t *testing.T) {
	a := neuesAbspiel(t)
	drift := func(files string) string {
		return `{"severity":"gelb","probe":"drift","detail":"2 Dateien weichen vom State ab: ` + files + `","repair":["apply"]}`
	}
	a.blick(drift("a, b, c"))
	a.blick(drift("b, c"))
	a.blick(drift("c"))
	a.blick()
	a.want("a drift an apply clears", 0, 0, 0)
	for range 6 {
		a.blick(drift("c"))
	}
	a.want("a drift that stays", 0, 1, 0)
}

// A card stays filed over an outage longer than six hours, and over the
// change to the cases: the owner is not asked twice.
func TestAFiledCardOutlastsAnOutageAndTheChangeToCases(t *testing.T) {
	const card = `{"severity":"gelb","probe":"restore-test","service":"","detail":"seit 35 Tagen kein Test","repair":["backup","check"]}`
	a := neuesAbspiel(t)
	a.blick(card)
	a.want("filed", 0, 1, 0)
	a.clock = a.clock.Add(12 * time.Hour)
	a.blick(card)
	a.want("after an outage", 0, 1, 0)

	b := neuesAbspiel(t)
	os.WriteFile(filepath.Join(b.r.Op.Home, "findings.json"), []byte(`{"seen":{"routineblick":[]},"repaired":{"gelb restore-test  seit # Tagen kein Test":"proposed"}}`), 0o644)
	b.blick(card)
	b.want("filed before the cases", 0, 0, 0)
}
