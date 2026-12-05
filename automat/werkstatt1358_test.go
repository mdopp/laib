package automat

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"regexp"
	"strings"
	"testing"
)

// fakeNotify is bote-notify: POST /mitteilung with its bearer, answering
// status (200 with the channel signal); it keeps what it was sent.
func fakeNotify(t *testing.T, status int) (*httptest.Server, *[]map[string]string) {
	var got []map[string]string
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/mitteilung" || r.Header.Get("Authorization") != "Bearer k-notify" {
			w.WriteHeader(401)
			return
		}
		var b map[string]string
		json.NewDecoder(r.Body).Decode(&b)
		got = append(got, b)
		w.WriteHeader(status)
		json.NewEncoder(w).Encode(map[string]string{"kanal": "signal"})
	}))
	t.Cleanup(s.Close)
	return s, &got
}

// Ablauf L-63, laib#1358 (homes ADR 0004 §3): the Werkstatt calls the Automat itself, on
// its bearer port. On the Bote's path switching happens at once, as before;
// on the Werkstatt's every change waits, its code goes to box.yml
// notify.person through bote-notify and never into the answer, and only
// that code confirms it.
func TestTheWerkstattsPathSendsTheCodeToTheOwnerNotTheAgent(t *testing.T) {
	ha, store := fakeHA(t)
	defer ha.Close()
	var switched []string
	inner := ha.Config.Handler
	ha.Config.Handler = http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if strings.HasPrefix(r.URL.Path, "/api/services/automation/") {
			switched = append(switched, r.URL.Path)
		}
		inner.ServeHTTP(w, r)
	})
	bote := Server(Config{HAURL: ha.URL, Token: "tok"}, "test").Handler()
	if out, isErr := text(call(t, bote, "tools/call", map[string]any{"name": "automation_schalten", "arguments": map[string]any{"id": "flur_aus", "an": false}})); isErr || len(switched) != 1 || codeIn(out) != "" {
		t.Fatalf("the Bote's switch is at once, without a code, as before: %q %v", out, switched)
	}
	notify, sent := fakeNotify(t, 200)
	h := Server(Config{HAURL: ha.URL, Token: "tok", Data: t.TempDir(), Werkstatt: true, Notify: Notify{URL: notify.URL, Token: "k-notify", Person: "martin"}}, "test").Handler()
	draft := func(tool string, args map[string]any) (string, string) {
		t.Helper()
		before := len(*sent)
		out, isErr := text(call(t, h, "tools/call", map[string]any{"name": tool, "arguments": args}))
		if isErr || len(*sent) != before+1 {
			t.Fatalf("%s: no code sent: %q %v", tool, out, isErr)
		}
		m := (*sent)[len(*sent)-1]
		code := regexp.MustCompile(`Code (\d{4}) für die Werkstatt`).FindStringSubmatch(m["text"])
		if m["an"] != "martin" || code == nil || strings.Contains(out, code[1]) || !strings.Contains(out, "auf Signal geschickt") {
			t.Fatalf("%s: the code went to %q (%q), the agent got %q", tool, m["an"], m["text"], out)
		}
		return out, code[1]
	}
	txt, code := draft("automation_schalten", map[string]any{"id": "flur_aus", "an": true})
	if len(switched) != 1 || !strings.Contains(txt, "einschalten") {
		t.Fatalf("switched before its code: %q %v", txt, switched)
	}
	if out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": code}})); isErr || len(switched) != 2 || switched[1] != "/api/services/automation/turn_on" {
		t.Fatalf("confirmed switch: %q %v", out, switched)
	}
	y := "alias: Flur Licht aus\ntriggers:\n  - trigger: time\n    at: \"23:00:00\"\nactions:\n  - action: light.turn_off\n"
	_, code = draft("automation_schreiben", map[string]any{"yaml": y})
	text(call(t, h, "tools/call", map[string]any{"name": "automation_verwerfen", "arguments": map[string]any{"code": code}}))
	if out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": code}})); !isErr || store["flur_licht_aus"] != nil {
		t.Fatalf("a dropped draft still ran: %q %v", out, store)
	}
	_, code = draft("automation_schreiben", map[string]any{"yaml": y})
	if out, isErr := text(call(t, bote, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": code}})); !isErr || store["flur_licht_aus"] != nil {
		t.Fatalf("the Bote's path confirmed a Werkstatt code: %q", out)
	}
}

// Three wrong codes in a row drop every draft on the Werkstatt's path: four
// digits are not guessed one after the other.
func TestThreeWrongCodesDropEveryWerkstattDraft(t *testing.T) {
	ha, store := fakeHA(t)
	defer ha.Close()
	notify, sent := fakeNotify(t, 200)
	h := Server(Config{HAURL: ha.URL, Token: "tok", Data: t.TempDir(), Werkstatt: true, Notify: Notify{URL: notify.URL, Token: "k-notify", Person: "martin"}}, "test").Handler()
	y := "alias: Flur Licht aus\ntriggers:\n  - trigger: time\n    at: \"23:00:00\"\nactions:\n  - action: light.turn_off\n"
	if _, isErr := text(call(t, h, "tools/call", map[string]any{"name": "automation_schreiben", "arguments": map[string]any{"yaml": y}})); isErr || len(*sent) != 1 {
		t.Fatal("no draft")
	}
	code := regexp.MustCompile(`\d{4}`).FindString((*sent)[0]["text"])
	var last string
	for i := 0; i < 3; i++ {
		wrong := map[bool]string{true: "0000", false: "0001"}[code != "0000"]
		last, _ = text(call(t, h, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": wrong}}))
	}
	if !strings.Contains(last, "Drei falsche Codes hintereinander") {
		t.Errorf("the third wrong code: %q", last)
	}
	if out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": code}})); !isErr || store["flur_licht_aus"] != nil {
		t.Fatalf("the right code after three wrong ones still ran: %q", out)
	}
}

// Without a person to send the code to, or when bote-notify refuses, nothing
// is kept, and the agent hears why in one German sentence.
func TestAWerkstattDraftWhoseCodeCannotGoIsNotKept(t *testing.T) {
	ha, store := fakeHA(t)
	defer ha.Close()
	y := "alias: Flur Licht aus\ntriggers:\n  - trigger: time\n    at: \"23:00:00\"\nactions:\n  - action: light.turn_off\n"
	for _, c := range []struct {
		status int
		n      func(string) Notify
		want   string
	}{
		{200, func(u string) Notify { return Notify{URL: u, Token: "k-notify"} }, "in box.yml notify.person steht niemand"},
		{200, func(u string) Notify { return Notify{Person: "martin"} }, "in box.yml notify.person steht niemand"},
		{200, func(u string) Notify { return Notify{URL: u, Token: "falsch", Person: "martin"} }, "nimmt den Schlüssel nicht an"},
		{429, func(u string) Notify { return Notify{URL: u, Token: "k-notify", Person: "martin"} }, "zu viele Nachrichten in dieser Minute"},
		{404, func(u string) Notify { return Notify{URL: u, Token: "k-notify", Person: "martin"} }, "martin hat dort keinen Kanal"},
		{502, func(u string) Notify { return Notify{URL: u, Token: "k-notify", Person: "martin"} }, "kein Kanal hat angenommen"},
	} {
		notify, _ := fakeNotify(t, c.status)
		h := Server(Config{HAURL: ha.URL, Token: "tok", Data: t.TempDir(), Werkstatt: true, Notify: c.n(notify.URL)}, "test").Handler()
		out, isErr := text(call(t, h, "tools/call", map[string]any{"name": "automation_schreiben", "arguments": map[string]any{"yaml": y}}))
		if !isErr || !strings.HasPrefix(out, "Nichts vorgemerkt") || !strings.Contains(out, c.want) {
			t.Errorf("%d: %q, want refused with %q", c.status, out, c.want)
		}
		for _, guess := range []string{"0000", "1234"} {
			text(call(t, h, "tools/call", map[string]any{"name": "automation_bestaetigen", "arguments": map[string]any{"code": guess}}))
		}
		if store["flur_licht_aus"] != nil {
			t.Fatalf("%d: a draft whose code could not go was kept", c.status)
		}
	}
}

// The Werkstatt's port answers only its bearer: without one or with a wrong
// one nothing is called (mcpserver.Server.Token).
func TestTheWerkstattsPortRefusesWithoutItsBearer(t *testing.T) {
	ha, _ := fakeHA(t)
	defer ha.Close()
	s := Server(Config{HAURL: ha.URL, Token: "tok", Werkstatt: true}, "test")
	s.Token = "k-automat"
	for _, bearer := range []string{"", "Bearer falsch", "Bearer k-automat-x", "k-automat"} {
		req := httptest.NewRequest(http.MethodPost, "/mcp", bytes.NewReader([]byte(`{"jsonrpc":"2.0","id":1,"method":"tools/list"}`)))
		if bearer != "" {
			req.Header.Set("Authorization", bearer)
		}
		w := httptest.NewRecorder()
		s.Handler()(w, req)
		if w.Code != http.StatusUnauthorized {
			t.Errorf("%q: HTTP %d, want 401", bearer, w.Code)
		}
	}
	req := httptest.NewRequest(http.MethodPost, "/mcp", bytes.NewReader([]byte(`{"jsonrpc":"2.0","id":1,"method":"tools/list"}`)))
	req.Header.Set("Authorization", "Bearer k-automat")
	w := httptest.NewRecorder()
	s.Handler()(w, req)
	if w.Code != http.StatusOK {
		t.Errorf("its bearer: HTTP %d, want 200", w.Code)
	}
}
