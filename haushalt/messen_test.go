package haushalt

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

// fakeHomes is Homes' /intern/messen with its real answers (homes
// internal/messen/intern.go): POST → 201 {id, beschreibung, an}, 400/404/429
// {grund}; GET /{id}?warten= → the request as it stands, here final after
// `nach` reads.
type fakeHomes struct {
	mu       sync.Mutex
	posted   []map[string]any
	auth     []string
	postCode int
	grund    string
	status   string // what the request ends as
	ergebnis string
	nach     int
	reads    int
}

func (f *fakeHomes) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.auth = append(f.auth, r.Header.Get("Authorization"))
	if r.Method == http.MethodPost && r.URL.Path == "/intern/messen" {
		var b map[string]any
		json.NewDecoder(r.Body).Decode(&b)
		f.posted = append(f.posted, b)
		if f.postCode != 0 {
			w.WriteHeader(f.postCode)
			json.NewEncoder(w).Encode(map[string]string{"grund": f.grund})
			return
		}
		w.WriteHeader(http.StatusCreated)
		json.NewEncoder(w).Encode(map[string]string{"id": "7", "beschreibung": "Wie geht es dem Drucker ipp://drucker.local/ipp/print?", "an": "michael"})
		return
	}
	if r.URL.Path != "/intern/messen/7" || r.URL.Query().Get("warten") == "" {
		w.WriteHeader(404)
		return
	}
	f.reads++
	st, erg := "wartet", "null"
	if f.reads >= f.nach {
		st, erg = f.status, f.ergebnis
	}
	w.Write([]byte(`{"id":"7","status":"` + st + `","geraet":"Pixel 9","beschreibung":"Wie geht es dem Drucker ipp://drucker.local/ipp/print?","ergebnis":` + erg + `}`))
}

func messenEnv(t *testing.T, actor string, f *fakeHomes) (*Env, *bytes.Buffer, *bytes.Buffer, *bytes.Buffer) {
	t.Helper()
	var out, errb, jr bytes.Buffer
	env := &Env{Call: Call{Actor: actor, JSON: true}, Out: &out, Err: &errb, Journal: &jr}
	if f != nil {
		srv := httptest.NewServer(f)
		t.Cleanup(srv.Close)
		env.Homes = Homes{URL: srv.URL, Token: "messen-geheim"}
	}
	was := messWarten
	messWarten = time.Second
	t.Cleanup(func() { messWarten = was })
	return env, &out, &errb, &jr
}

// Ablauf L-88 (homes ADR 0006): the Werkstatt asks a person's phone, the
// person says yes there, the phone measures, and laib messen answers the
// result. The journal has the request and the one-line outcome, never
// the body; Homes gets the bearer and the caller as von.
func TestMessenAsksThePhoneAndAnswersItsResult(t *testing.T) {
	f := &fakeHomes{status: "gemessen", nach: 2,
		ergebnis: `{"ok":true,"zusammenfassung":"bereit, Schwarz 40 %","ms":80,"daten":{"zustand":"idle","koerper":"<html>geheim</html>"}}`}
	env, out, errb, jr := messenEnv(t, "claude:werkstatt", f)
	code := Run(context.Background(), env, []string{"messen", "michael", "ipp", "ipp://drucker.local/ipp/print", "--zeit", "2m"})
	if code != exitOK {
		t.Fatalf("exit %d: %s %s", code, out, errb)
	}
	var got struct {
		ID, Status, Geraet, Message string
		Ergebnis                    map[string]any
	}
	json.Unmarshal(out.Bytes(), &got)
	if got.ID != "7" || got.Status != "gemessen" || got.Message != "Gemessen von Pixel 9: bereit, Schwarz 40 %" || got.Ergebnis["ms"] != 80.0 {
		t.Errorf("answer: %+v", got)
	}
	p := f.posted[0]
	if p["an"] != "michael" || p["art"] != "ipp" || p["ziel"] != "ipp://drucker.local/ipp/print" || p["von"] != "claude:werkstatt" || p["sekunden"] != 120.0 {
		t.Errorf("filed: %v", p)
	}
	for _, a := range f.auth {
		if a != "Bearer messen-geheim" {
			t.Errorf("Homes was called with %q", a)
		}
	}
	j := jr.String()
	if !strings.Contains(j, "Messung #7 an michael") || !strings.Contains(j, "Messung #7: gemessen") || strings.Contains(j, "geheim") {
		t.Errorf("journal:\n%s", j)
	}
}

// §5: a no on the phone, or nobody in time, is said and is no exit 0.
func TestMessenSaysANoAndNoAnswer(t *testing.T) {
	for status, says := range map[string]string{"abgelehnt": "michael hat auf dem Telefon abgelehnt", "abgelaufen": "Niemand hat auf dem Telefon geantwortet"} {
		env, out, _, jr := messenEnv(t, "human:michael", &fakeHomes{status: status, ergebnis: "null", nach: 1})
		env.JSON = false
		if code := Run(context.Background(), env, []string{"messen", "michael", "netinfo"}); code != 1 || !strings.Contains(out.String(), says) {
			t.Errorf("%s: exit %d %q", status, code, out)
		}
		if !strings.Contains(jr.String(), `"result":"red"`) {
			t.Errorf("%s: journal %s", status, jr)
		}
	}
}

// §4: only claude and humans ask; every other hand is refused before Homes hears anything.
func TestMessenOnlyForTheWerkstattAndHumans(t *testing.T) {
	for _, actor := range []string{"homes", "homes:anna", "bote:signal", "ops", "pi", "resident", "haushalt"} {
		f := &fakeHomes{status: "gemessen"}
		env, _, errb, _ := messenEnv(t, actor, f)
		if code := Run(context.Background(), env, []string{"messen", "anna", "netinfo"}); code != exitRefused || !strings.Contains(errb.String(), "nur die Werkstatt") || len(f.posted) != 0 {
			t.Errorf("%s: exit %d %s, Homes asked %d times", actor, code, errb, len(f.posted))
		}
	}
}

// §2, §3: a kind off the list, a list, range or wildcard, a missing or a
// stray target, a bad port or time never reach Homes; Homes' own refusal
// (a rule, nobody, the 31st) is passed on in its words.
func TestMessenRefusesWhatIsNoMeasurement(t *testing.T) {
	for _, args := range [][]string{
		{"anna", "portscan", "drucker.local"}, {"anna", "tcp", "192.168.1.1,192.168.1.2", "--port", "80"}, {"anna", "ping", "*.local"},
		{"anna", "tcp", "drucker.local", "--port", "1-1024"}, {"anna", "tcp", "drucker.local", "--port", "0"}, {"anna", "dns"},
		{"anna", "netinfo", "example.org"}, {"anna", "ping", "x", "--zeit", "1h"}, {"anna", "ping", "x", "--alle"}, {"anna; rm", "ping", "x"},
	} {
		f := &fakeHomes{}
		env, _, _, _ := messenEnv(t, "claude", f)
		if code := Run(context.Background(), env, append([]string{"messen"}, args...)); code == exitOK || len(f.posted) != 0 {
			t.Errorf("%v: exit %d, Homes asked %d times", args, code, len(f.posted))
		}
	}
	for code, grund := range map[int]string{400: "127.0.0.1 ist keine Adresse, die man misst", 404: "ben hat kein gekoppeltes Telefon mit der Homes-App", 429: "Höchstens 30 Messungen in 10 Minuten je Telefon"} {
		env, _, errb, jr := messenEnv(t, "claude", &fakeHomes{postCode: code, grund: grund})
		if c := Run(context.Background(), env, []string{"messen", "ben", "ping", "drucker.local"}); c != exitRefused || !strings.Contains(errb.String(), grund) || jr.Len() != 0 {
			t.Errorf("Homes %d: exit %d %q, journal %q", code, c, errb, jr)
		}
	}
	env, out, _, _ := messenEnv(t, "claude", nil)
	if code := Run(context.Background(), env, []string{"messen", "anna", "netinfo"}); code != 1 || !strings.Contains(out.String(), "kein Homes") {
		t.Errorf("without Homes: %d %s", code, out)
	}
}
