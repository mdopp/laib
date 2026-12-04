package haushalt

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"slices"
	"strings"
	"testing"
	"time"
)

// fakeHermes is `hermes kanban --board haus` as v0.22.2 answers
// (hermes_cli/kanban.py, kanban_output.py), behind the kernel's part: one
// board in memory, the commands laib auftrag uses, their JSON and their
// errors. Its answers start with a line the image's start prints, as the
// helper container's stdout may.
type fakeHermes struct {
	tasks    map[string]map[string]any
	comments map[string][]map[string]any
	runs     map[string][]map[string]any
	files    map[string][]map[string]any
	calls    [][]string
	daten    [][]byte
	auftrag  []string
	refuse   string // the kernel part's refusal, e.g. no board yet
	aufgaben string
	inbox    string
	reads    []string
}

func newFakeHermes() *fakeHermes {
	q, c := "qwen", "claude"
	return &fakeHermes{
		tasks: map[string]map[string]any{
			"t_a1": {"id": "t_a1", "title": "Weltraumspiel", "body": "Erstelle ein Weltraumspiel.", "assignee": q, "status": "blocked", "created_at": 1796371200, "started_at": 1796371300, "completed_at": nil, "last_failure_error": nil},
			"t_b2": {"id": "t_b2", "title": "Rezepte", "body": "", "assignee": c, "status": "running", "created_at": 1796374800, "started_at": 1796374900, "completed_at": nil, "last_failure_error": nil},
			"t_c3": {"id": "t_c3", "title": "Kaputt", "body": "", "assignee": "default", "status": "blocked", "created_at": 1796236000, "started_at": nil, "completed_at": nil, "last_failure_error": "spawn failed 3x"},
		},
		comments: map[string][]map[string]any{"t_a1": {
			{"author": "qwen", "body": "Soll das Spiel einen Highscore haben?", "created_at": 1796371500},
		}},
		runs: map[string][]map[string]any{"t_a1": {
			{"id": 1, "profile": "qwen", "status": "done", "outcome": "blocked", "summary": "Erster Entwurf steht.", "ended_at": 1796371400, "metadata": map[string]any{"kontext": map[string]any{"benutzt": 41000, "fenster": 131072, "verdichtet_um": nil}}},
			{"id": 2, "profile": "qwen", "status": "done", "outcome": "blocked", "summary": "", "ended_at": 1796371500, "metadata": map[string]any{"kontext": map[string]any{"benutzt": 52000, "fenster": 131072, "verdichtet_um": "2026-12-04T08:05:00Z"}, "wahl": []string{"Ja, mit Highscore", "Nein"}}},
		}},
		files: map[string][]map[string]any{"t_a1": {
			{"id": 7, "filename": "skizze.png", "content_type": "image/png", "size": 4, "uploaded_by": "du", "stored_path": "/auftragsbrett/kanban/boards/haus/attachments/t_a1/skizze.png", "created_at": 1796371450},
		}},
		aufgaben: `{"id": 3, "titel": "Strato-Eintrag für apps anlegen", "seit": "2026-12-03", "von": "laib", "fuer": "admins"},
			{"id": 4, "titel": "Später", "seit": "2026-12-01", "von": "laib", "fuer": "admins", "erinnern": "2999-01-01"},
			{"id": 5, "titel": "Erledigt", "seit": "2026-12-01", "von": "laib", "fuer": "admins", "erledigt": {"am": "2026-12-02", "von": "human:michael"}}`,
		inbox: `{"id": 41, "reason": "neues Image", "created": "2026-12-04T10:00:00Z", "status": "open", "card": {"summary": "Jellyfin wird aktualisiert"}}`,
	}
}

func (f *fakeHermes) Propose(context.Context, string, ...string) (int, string, error) {
	return 0, "", errors.New("unexpected propose")
}

func (f *fakeHermes) Aufgabe(context.Context, string, ...string) (int, error) {
	return 0, errors.New("unexpected aufgabe add")
}

func (f *fakeHermes) Read(_ context.Context, _, tool string, out any, args ...string) error {
	f.reads = append(f.reads, tool+" "+strings.Join(args, " "))
	text := map[string]string{"laib_aufgabe": `{"aufgaben": [` + f.aufgaben + `]}`, "laib_inbox": "[" + f.inbox + "]"}[tool]
	return json.Unmarshal([]byte(text), out)
}

func (f *fakeHermes) Kern(_ context.Context, auftrag, tool, stdin string, out any, args ...string) error {
	var in struct {
		Argv  []string `json:"argv"`
		Datei []byte   `json:"datei"`
	}
	if tool != "laib_auftrag_kern" || len(args) > 0 || json.Unmarshal([]byte(stdin), &in) != nil {
		return fmt.Errorf("unexpected kernel part %s %v %q", tool, args, stdin)
	}
	f.calls, f.auftrag, f.daten = append(f.calls, in.Argv), append(f.auftrag, auftrag), append(f.daten, in.Datei)
	if f.refuse != "" {
		return errors.New("laib: " + f.refuse)
	}
	aus, fehler, code := f.run(in.Argv)
	if code == 0 && in.Argv[0] != "cat" { // the kernel part keeps only cat's last line
		aus = "[stage2] hermes ready\n" + aus
	}
	b, _ := json.Marshal(map[string]any{"code": code, "aus": aus, "fehler": fehler})
	return json.Unmarshal(b, out)
}

func js(v any) string { b, _ := json.MarshalIndent(v, "", "  "); return string(b) + "\n" }

// run is one command; unknown ids answer as hermes does, on stderr with exit 1.
func (f *fakeHermes) run(argv []string) (string, string, int) {
	if argv[0] == "cat" {
		return base64.StdEncoding.EncodeToString([]byte("\x89PNG")) + "\n", "", 0
	}
	if argv[0] == "list" {
		var all []map[string]any
		for _, id := range []string{"t_a1", "t_b2", "t_c3"} {
			all = append(all, f.tasks[id])
		}
		return js(all), "", 0
	}
	if argv[0] == "create" {
		id := "t_n9"
		f.tasks[id] = map[string]any{"id": id, "title": argv[len(argv)-2], "status": "ready", "created_at": time.Now().Unix()}
		return js(f.tasks[id]), "", 0
	}
	t := f.tasks[argv[1]]
	if t == nil {
		return "", "no such task: " + argv[1], 1
	}
	switch argv[0] {
	case "show":
		return js(map[string]any{"task": t, "comments": f.comments[argv[1]], "runs": f.runs[argv[1]], "events": []any{}, "parents": []any{}, "children": []any{}}), "", 0
	case "attachments":
		return js(append([]map[string]any{}, f.files[argv[1]]...)), "", 0 // none: [], as hermes prints it
	case "comment":
		return "Comment added to " + argv[1] + "\n", "", 0
	case "unblock":
		if t["status"] != "blocked" {
			return "", "cannot unblock " + argv[1] + " (not blocked/scheduled?)", 1
		}
		t["status"] = "ready"
		return "Unblocked " + argv[1] + "\n", "", 0
	case "attach":
		return "Attached x to " + argv[1] + " (attachment 8, 4 bytes)\n", "", 0
	case "reassign":
		t["assignee"] = argv[2]
		return "Reassigned " + argv[1] + " to " + argv[2] + " (claim reclaimed)\n", "", 0
	}
	return "", "unknown command", 2
}

func runAuftrag(t *testing.T, f *fakeHermes, actor, stdin string, args ...string) (map[string]any, int, string) {
	t.Helper()
	var out, errb, jr bytes.Buffer
	env := &Env{Call: Call{JSON: true, Actor: actor, Ceiling: "propose", Auftrag: "A", LaibURL: "https://laib.e2e.home", Stdin: stdin}, Laib: f, Out: &out, Err: &errb, Journal: &jr}
	code := Run(context.Background(), env, append([]string{"auftrag"}, args...))
	if errb.Len() > 0 {
		t.Errorf("laib auftrag wrote to stderr, which breaks Homes' JSON: %s", errb.String())
	}
	var m map[string]any
	if err := json.Unmarshal(out.Bytes(), &m); err != nil {
		t.Fatalf("not JSON: %q", out.String())
	}
	return m, code, jr.String()
}

// Ablauf L-91: the list holds the board's cards in the contract's words,
// today's Box-Aufgaben and the open proposals, those two linked to Laib.
func TestAuftragListeMergesTheBoardTheTasksAndTheInbox(t *testing.T) {
	f := newFakeHermes()
	m, code, _ := runAuftrag(t, f, "homes", "", "liste")
	if code != exitOK {
		t.Fatalf("%d %v", code, m)
	}
	karten := map[string]map[string]any{}
	for _, k := range m["karten"].([]any) {
		karten[k.(map[string]any)["id"].(string)] = k.(map[string]any)
	}
	want := map[string]string{"t_a1": "rueckfrage auftrag qwen", "t_b2": "laeuft auftrag claude", "t_c3": "blockiert auftrag <nil>",
		"aufgabe-3": "rueckfrage box-aufgabe <nil>", "freigabe-41": "rueckfrage freigabe <nil>"}
	for id, w := range want {
		k := karten[id]
		if got := fmt.Sprintf("%v %v %v", k["stand"], k["art"], k["arbeiter"]); got != w {
			t.Errorf("%s: %s, want %s", id, got, w)
		}
	}
	if len(karten) != len(want) {
		t.Errorf("a deferred or done Box-Aufgabe is listed: %v", karten)
	}
	if karten["freigabe-41"]["link"] != "https://laib.e2e.home/inbox#41" || karten["freigabe-41"]["titel"] != "Jellyfin wird aktualisiert" || karten["aufgabe-3"]["link"] != "https://laib.e2e.home/#aufgaben" {
		t.Errorf("the Inbox's links: %v %v", karten["freigabe-41"], karten["aufgabe-3"])
	}
	if karten["t_a1"]["link"] != nil || karten["t_a1"]["aktualisiert"] != "2026-12-04T08:01:40Z" {
		t.Errorf("a card: %v", karten["t_a1"])
	}
	if first := m["karten"].([]any)[0].(map[string]any)["id"]; first != "freigabe-41" {
		t.Errorf("newest first: %v", first)
	}
	if !slices.Equal(f.calls[0], []string{"list", "--json"}) || f.auftrag[0] != "A" {
		t.Errorf("the board was asked %v on %v", f.calls, f.auftrag)
	}
	if !slices.Equal(f.reads, []string{"laib_aufgabe list", "laib_inbox "}) {
		t.Errorf("laib was read %v", f.reads)
	}
	for _, s := range []string{"approve", "reject", "freigeben"} {
		if strings.Contains(strings.ToLower(js(m)), s) {
			t.Errorf("the list offers a decision (%s): decisions stay in the Inbox", s)
		}
	}
}

// Ablauf L-91: a card's thread — the wish, the worker's lines and files,
// oldest first; a question's choices on its last line; the context gauge.
func TestAuftragZeigeIsTheThread(t *testing.T) {
	f := newFakeHermes()
	m, code, _ := runAuftrag(t, f, "homes", "", "zeige", "--id", "t_a1")
	if code != exitOK {
		t.Fatalf("%d %v", code, m)
	}
	v := m["verlauf"].([]any)
	var lines []string
	for _, e := range v {
		e := e.(map[string]any)
		lines = append(lines, fmt.Sprintf("%v|%v|%v|%v|%d|%v", e["von"], e["name"], e["zeit"], e["text"], len(e["anhaenge"].([]any)), e["wahl"]))
	}
	want := []string{
		"du|Du|2026-12-04T08:00:00Z|Erstelle ein Weltraumspiel.|0|<nil>",
		"arbeiter|Qwen 4|2026-12-04T08:03:20Z|Erster Entwurf steht.|0|<nil>",
		"du|Du|2026-12-04T08:04:10Z||1|<nil>",
		"arbeiter|Qwen 4|2026-12-04T08:05:00Z|Soll das Spiel einen Highscore haben?|0|[Ja, mit Highscore Nein]",
	}
	if strings.Join(lines, "\n") != strings.Join(want, "\n") {
		t.Errorf("the thread:\n%s\nwant\n%s", strings.Join(lines, "\n"), strings.Join(want, "\n"))
	}
	if a := v[2].(map[string]any)["anhaenge"].([]any)[0].(map[string]any); a["id"] != "7" || a["name"] != "skizze.png" || a["typ"] != "image/png" || a["groesse"] != 4.0 {
		t.Errorf("the file: %v", a)
	}
	if k := m["kontext"].(map[string]any); k["benutzt"] != 52000.0 || k["fenster"] != 131072.0 || k["verdichtet_um"] != "2026-12-04T08:05:00Z" {
		t.Errorf("the gauge is the last run's: %v", k)
	}
	if m["stand"] != "rueckfrage" || m["arbeiter"] != "qwen" || m["titel"] != "Weltraumspiel" {
		t.Errorf("the card: %v", m)
	}
}

// The Claude lane says on its run whether a block is a question or a
// failure (metadata.ergebnis, laib#1349); the block kind alternates.
func TestAuftragZeigeTakesTheWorkersErgebnis(t *testing.T) {
	f := newFakeHermes()
	f.tasks["t_b2"]["status"] = "blocked"
	f.runs["t_b2"] = []map[string]any{{"id": 3, "profile": "claude", "summary": "", "ended_at": 1796374500, "metadata": map[string]any{"ergebnis": "gescheitert"}}}
	if m, _, _ := runAuftrag(t, f, "homes", "", "zeige", "--id", "t_b2"); m["stand"] != "blockiert" {
		t.Errorf("a failed run: %v", m)
	}
	f.runs["t_b2"][0]["metadata"] = map[string]any{"ergebnis": "frage", "wahl": []string{"A", "B"}}
	f.comments["t_b2"] = []map[string]any{{"author": "claude", "body": "A oder B?", "created_at": 1796380000}}
	m, _, _ := runAuftrag(t, f, "homes", "", "zeige", "--id", "t_b2")
	if v := m["verlauf"].([]any); m["stand"] != "rueckfrage" || fmt.Sprint(v[len(v)-1].(map[string]any)["wahl"]) != "[A B]" {
		t.Errorf("a question: %v", m)
	}
}

// Ablauf L-91: a line from you goes on the card; a question goes on with it.
func TestAuftragSchreibeWakesOnlyAQuestion(t *testing.T) {
	f := newFakeHermes()
	m, code, _ := runAuftrag(t, f, "homes", "", "antworte", "--id", "t_a1", "--wahl", "-Ja, mit Highscore")
	if code != exitOK || m["geweckt"] != true {
		t.Fatalf("%d %v", code, m)
	}
	if !slices.Equal(f.calls[1], []string{"comment", "t_a1", "--author=du", "--", "-Ja, mit Highscore"}) || !slices.Equal(f.calls[2], []string{"unblock", "t_a1"}) {
		t.Errorf("the board was asked %v", f.calls)
	}
	f = newFakeHermes()
	m, code, _ = runAuftrag(t, f, "claude", "", "schreibe", "--id", "t_b2", "--text", "Bitte auch vegetarisch.")
	if code != exitOK || m["geweckt"] != false || len(f.calls) != 2 {
		t.Errorf("a running card is not unblocked: %d %v %v", code, m, f.calls)
	}
}

func TestAuftragNeuIsForQwenFirst(t *testing.T) {
	f := newFakeHermes()
	m, code, jr := runAuftrag(t, f, "homes", "", "neu", "--titel", "  --Ein   Weltraumspiel ", "--text", "-mit Sternen")
	if code != exitOK || m["id"] != "t_n9" {
		t.Fatalf("%d %v", code, m)
	}
	if !slices.Equal(f.calls[0], []string{"create", "--body=-mit Sternen", "--assignee=qwen", "--created-by=du", "--", "--Ein Weltraumspiel", "--json"}) {
		t.Errorf("created as %v", f.calls[0])
	}
	if !strings.Contains(jr, "Auftrag t_n9 angelegt") || strings.Contains(jr, "Sternen") {
		t.Errorf("the journal keeps that, not what: %s", jr)
	}
	if m, code, _ := runAuftrag(t, f, "homes", "", "neu", "--text", "ohne Titel"); code != exitRefused || m["fehler"] == nil {
		t.Errorf("without a title: %d %v", code, m)
	}
}

func TestAuftragHaengeAnAndAnhang(t *testing.T) {
	f := newFakeHermes()
	png := base64.StdEncoding.EncodeToString([]byte("\x89PNG"))
	m, code, _ := runAuftrag(t, f, "homes", png+"\n", "haenge-an", "--id", "t_a1", "--name", "skizze.png", "--typ", "image/png")
	if code != exitOK || m["id"] != "8" || m["groesse"] != 4.0 {
		t.Fatalf("%d %v", code, m)
	}
	if !slices.Equal(f.calls[0], []string{"attach", "t_a1", "/anhang/datei", "--name=skizze.png", "--content-type=image/png", "--author=du"}) || string(f.daten[0]) != "\x89PNG" {
		t.Errorf("attached as %v with %q", f.calls[0], f.daten[0])
	}
	for _, bad := range [][]string{{"--name", "../x", "--typ", "image/png"}, {"--name", "x.png", "--typ", "png"}} {
		if m, code, _ := runAuftrag(t, f, "homes", png, append([]string{"haenge-an", "--id", "t_a1"}, bad...)...); code != exitRefused || m["fehler"] == nil {
			t.Errorf("%v: %d %v", bad, code, m)
		}
	}
	if m, code, _ := runAuftrag(t, f, "homes", base64.StdEncoding.EncodeToString(make([]byte, 25<<20+1)), "haenge-an", "--id", "t_a1", "--name", "x", "--typ", "image/png"); code != exitRefused || !strings.Contains(m["fehler"].(string), "25 MB") {
		t.Errorf("over 25 MB: %d %v", code, m)
	}
	f = newFakeHermes()
	m, code, _ = runAuftrag(t, f, "homes", "", "anhang", "--id", "t_a1", "--anhang", "7")
	if code != exitOK || m["daten"] != png || m["name"] != "skizze.png" {
		t.Fatalf("%d %v", code, m)
	}
	if !slices.Equal(f.calls[1], []string{"cat", "/auftragsbrett/kanban/boards/haus/attachments/t_a1/skizze.png"}) {
		t.Errorf("read as %v", f.calls)
	}
	if m, code, _ := runAuftrag(t, f, "homes", "", "anhang", "--id", "t_a1", "--anhang", "99"); code != exitRefused || m["fehler"] == nil {
		t.Errorf("an unknown file: %d %v", code, m)
	}
}

// Ablauf L-91: the lane switches, and the answer says what it means.
func TestAuftragArbeiterSaysTheEffect(t *testing.T) {
	f := newFakeHermes()
	m, code, jr := runAuftrag(t, f, "homes", "", "arbeiter", "--id", "t_a1", "--auf", "claude")
	if code != exitOK || m["arbeiter"] != "claude" || !strings.Contains(m["message"].(string), "verlässt das Haus") {
		t.Fatalf("%d %v", code, m)
	}
	if c := f.calls[0]; !slices.Equal(c[:4], []string{"reassign", "t_a1", "claude", "--reclaim"}) || !strings.Contains(jr, "t_a1 an claude") {
		t.Errorf("%v %s", c, jr)
	}
	m, _, _ = runAuftrag(t, f, "homes", "", "arbeiter", "--id", "t_a1", "--auf", "qwen")
	if !strings.Contains(m["message"].(string), "Grafikkarte") {
		t.Errorf("qwen: %v", m)
	}
	if m, code, _ := runAuftrag(t, f, "homes", "", "arbeiter", "--id", "t_a1", "--auf", "gpt"); code != exitRefused || m["fehler"] == nil || len(f.calls) != 2 {
		t.Errorf("another lane: %d %v", code, m)
	}
}

// Every refusal is {"fehler": a German sentence with the next step}, never hermes' own words.
func TestAuftragRefusesInWords(t *testing.T) {
	f := newFakeHermes()
	for _, c := range []struct {
		actor string
		args  []string
		want  string
	}{
		{"bote", []string{"liste"}, "nicht für die Hand bote"},
		{"pi", []string{"liste"}, "nicht für die Hand pi"},
		{"homes", []string{"zeige", "--id", "t_zz"}, "gibt es auf dem Brett nicht (mehr): lade die Liste neu"},
		{"homes", []string{"zeige", "--id", "t;rm"}, "lade die Liste neu"},
		{"homes", []string{"zeige"}, "--id fehlt"},
		{"homes", []string{"loeschen", "--id", "t_a1"}, "So nicht"},
		{"homes", []string{"liste", "--alle"}, "So nicht"},
	} {
		m, code, jr := runAuftrag(t, f, c.actor, "", c.args...)
		if s, _ := m["fehler"].(string); code != exitRefused || !strings.Contains(s, c.want) || strings.Contains(s, "no such task") {
			t.Errorf("%s %v: %d %v", c.actor, c.args, code, m)
		} else if c.want[0] == 'g' && !strings.Contains(jr, "no such task: t_zz") {
			t.Errorf("the raw answer belongs in the journal: %q", jr)
		}
	}
	f.refuse = "Das Auftragsbrett ist noch nicht eingerichtet (/mnt/data/auftragsbrett fehlt): die Werkstatt legt es an (ADR 0038)."
	if m, code, _ := runAuftrag(t, f, "human:michael", "", "liste"); code != exitRefused || m["fehler"] != f.refuse {
		t.Errorf("the kernel part's sentence is the answer: %d %v", code, m)
	}
}
