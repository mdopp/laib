package haushalt

import (
	"cmp"
	"context"
	"encoding/base64"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"
)

// Karte is one card of laib auftrag (ADR 0038, the contract of stage 1):
// a card of the Auftragsbrett, a Box-Aufgabe or an open proposal.
type Karte struct {
	ID           string    `json:"id"`
	Titel        string    `json:"titel"`
	Stand        string    `json:"stand"` // bereit | laeuft | rueckfrage | pruefung | fertig | blockiert | archiviert
	Art          string    `json:"art"`   // auftrag | box-aufgabe | freigabe
	Arbeiter     *string   `json:"arbeiter"`
	Aktualisiert string    `json:"aktualisiert"`
	Kontext      *Kontext  `json:"kontext"`
	Link         *string   `json:"link"`
	Verlauf      []Eintrag `json:"verlauf,omitempty"`
}

// Kontext is how full the card's context is, as its last worker reported it.
type Kontext struct {
	Benutzt      int     `json:"benutzt"`
	Fenster      int     `json:"fenster"`
	VerdichtetUm *string `json:"verdichtet_um"`
}

// Eintrag is one line of a card's thread; Anhang one file on the card.
type Eintrag struct {
	Von      string   `json:"von"` // du | arbeiter | bote | laib
	Name     string   `json:"name"`
	Zeit     string   `json:"zeit"`
	Text     string   `json:"text"`
	Anhaenge []Anhang `json:"anhaenge"`
	Wahl     []string `json:"wahl"`
}

type Anhang struct {
	ID      string `json:"id"`
	Name    string `json:"name"`
	Typ     string `json:"typ"`
	Groesse int64  `json:"groesse"`
}

// hermes' JSON (hermes_cli/kanban_output.py, v0.22.2): a task, a run, an
// attachment; times are Unix seconds.
type kTask struct {
	ID               string  `json:"id"`
	Title            string  `json:"title"`
	Body             string  `json:"body"`
	Status           string  `json:"status"`
	LastFailureError string  `json:"last_failure_error"`
	Assignee         *string `json:"assignee"`
	CreatedAt        int64   `json:"created_at"`
	StartedAt        int64   `json:"started_at"`
	CompletedAt      int64   `json:"completed_at"`
}

type kRun struct {
	ID       int                        `json:"id"`
	Profile  string                     `json:"profile"`
	Summary  string                     `json:"summary"`
	EndedAt  int64                      `json:"ended_at"`
	Metadata map[string]json.RawMessage `json:"metadata"`
}

type kAnhang struct {
	ID          int    `json:"id"`
	Filename    string `json:"filename"`
	ContentType string `json:"content_type"`
	Size        int64  `json:"size"`
	UploadedBy  string `json:"uploaded_by"`
	StoredPath  string `json:"stored_path"`
	CreatedAt   int64  `json:"created_at"`
}

var (
	auftragID  = regexp.MustCompile(`^[A-Za-z0-9_-]{1,64}$`)
	anhangTyp  = regexp.MustCompile(`^[a-z]+/[A-Za-z0-9.+-]{1,100}$`)
	attachedID = regexp.MustCompile(`\(attachment (\d+),`)
	// effekt: what a lane means for the house (ADR 0038 §4)
	effekt = map[string]string{
		"qwen":   "Qwen 4 arbeitet jetzt daran, auf der Box: es belegt die Grafikkarte, die Sprache antwortet solange langsamer.",
		"claude": "Claude arbeitet jetzt daran: die Aufgabe verlässt das Haus und geht über das Abo an Anthropic.",
	}
)

const auftragUsage = "laib auftrag liste | zeige --id <id> | anhang --id <id> --anhang <nr> | neu --titel <t> [--text <t>] | schreibe --id <id> --text <t> | antworte --id <id> --wahl <t> | haenge-an --id <id> --name <n> --typ <mime> (base64 auf stdin) | arbeiter --id <id> --auf qwen|claude"

// cmdAuftrag: `laib auftrag …` (ADR 0038): the Auftragsbrett for Homes'
// app and the Werkstatt. The board is Hermes Kanban's folder; the kernel's
// part runs `hermes kanban` on it in a helper container of the Bote's
// image, here only checked, called and worded. Every answer is JSON, every
// refusal {"fehler": "<Satz mit dem nächsten Schritt>"}. Homes, claude and
// humans call it; Homes checks that its person is an admin.
func cmdAuftrag(ctx context.Context, env *Env, args []string) int {
	if hand, _, _ := strings.Cut(env.Actor, ":"); !slices.Contains([]string{"homes", "claude", "human"}, hand) {
		return env.fehler("Das Auftragsbrett ist für Homes, die Werkstatt (claude) und Menschen an Laibs Shell, nicht für die Hand " + hand + ".")
	}
	a := map[string]string{}
	fs := flag.NewFlagSet("auftrag", flag.ContinueOnError)
	fs.SetOutput(io.Discard)
	for _, k := range []string{"id", "anhang", "titel", "text", "wahl", "name", "typ", "auf"} {
		fs.Func(k, "", func(v string) error { a[k] = v; return nil })
	}
	if len(args) == 0 || fs.Parse(args[1:]) != nil || fs.NArg() > 0 {
		return env.fehler("So nicht: " + auftragUsage)
	}
	act, id := args[0], a["id"]
	if act != "liste" && act != "neu" && !auftragID.MatchString(id) {
		return env.fehler("Welcher Auftrag? --id fehlt oder ist keine Nummer vom Brett; lade die Liste neu.")
	}
	switch act {
	case "liste":
		return auftragListe(ctx, env)
	case "zeige":
		return auftragZeige(ctx, env, id)
	case "anhang":
		return auftragAnhang(ctx, env, id, a["anhang"])
	case "neu":
		return auftragNeu(ctx, env, a["titel"], a["text"])
	case "schreibe", "antworte":
		return auftragSchreibe(ctx, env, id, cmp.Or(a["text"], a["wahl"]))
	case "haenge-an":
		return auftragHaengeAn(ctx, env, id, a["name"], a["typ"])
	case "arbeiter":
		return auftragArbeiter(ctx, env, id, a["auf"])
	}
	return env.fehler("So nicht: " + auftragUsage)
}

func (e *Env) fehler(satz string) int {
	e.emit(map[string]string{"fehler": satz})
	return exitRefused
}

// brettFehler: the board said no. Its own words are English and raw: they
// go to the journal, the person gets a sentence.
type brettFehler struct{ satz, roh string }

func (b *brettFehler) Error() string { return b.satz }

func (e *Env) brettFailed(err error) int {
	if b, ok := err.(*brettFehler); ok && b.roh != "" {
		e.journalAs("red", "auftragsbrett", "hermes kanban", b.roh)
	}
	return e.fehler(err.Error())
}

// kanban runs `hermes kanban --board haus <argv>` through the kernel's
// part, the file's bytes beside it for attach; it answers stdout.
func (e *Env) kanban(ctx context.Context, datei []byte, argv ...string) (string, error) {
	in, _ := json.Marshal(map[string]any{"argv": argv, "datei": datei})
	var r struct {
		Code   int    `json:"code"`
		Aus    string `json:"aus"`
		Fehler string `json:"fehler"`
	}
	if err := e.Laib.Kern(ctx, e.Auftrag, "laib_auftrag_kern", string(in), &r); err != nil {
		return "", &brettFehler{satz: strings.TrimSpace(strings.TrimPrefix(err.Error(), "laib:"))}
	}
	switch {
	case r.Code == 0:
		return r.Aus, nil
	case strings.Contains(r.Fehler, "no such task") || strings.Contains(r.Fehler, "unknown id"):
		return "", &brettFehler{"Diesen Auftrag gibt es auf dem Brett nicht (mehr): lade die Liste neu.", r.Fehler}
	case strings.Contains(r.Fehler, "too large") || strings.Contains(r.Fehler, "TooLarge"):
		return "", &brettFehler{"Die Datei ist zu groß: höchstens 25 MB je Anhang.", r.Fehler}
	}
	return "", &brettFehler{"Das Auftragsbrett hat das nicht angenommen: versuch es gleich noch einmal; bleibt es, steht der Grund in laib journal.", strings.TrimSpace(r.Aus + " " + r.Fehler)}
}

// kanbanJSON is kanban with --json, decoded from the answer's first JSON
// line: the image's start may print a line of its own before it.
func (e *Env) kanbanJSON(ctx context.Context, out any, argv ...string) error {
	aus, err := e.kanban(ctx, nil, append(argv, "--json")...)
	if err != nil {
		return err
	}
	for i := 0; i < len(aus); i++ {
		if (aus[i] == '[' || aus[i] == '{') && (i == 0 || aus[i-1] == '\n') {
			if json.NewDecoder(strings.NewReader(aus[i:])).Decode(out) == nil {
				return nil
			}
		}
	}
	return &brettFehler{"Das Auftragsbrett hat unverständlich geantwortet: versuch es gleich noch einmal; bleibt es, steht der Grund in laib journal.", aus}
}

func iso(t int64) string {
	if t <= 0 {
		return ""
	}
	return time.Unix(t, 0).UTC().Format(time.RFC3339)
}

// stand is a hermes status in the contract's words; a block the dispatcher
// set after failures is blockiert, a worker's block a question to you.
func stand(t kTask) string {
	switch t.Status {
	case "running":
		return "laeuft"
	case "blocked":
		if t.LastFailureError != "" {
			return "blockiert"
		}
		return "rueckfrage"
	case "review":
		return "pruefung"
	case "done":
		return "fertig"
	case "archived":
		return "archiviert"
	}
	return "bereit" // triage, todo, scheduled, ready
}

func karte(t kTask) Karte {
	k := Karte{ID: t.ID, Titel: t.Title, Stand: stand(t), Art: "auftrag", Aktualisiert: iso(max(t.CreatedAt, t.StartedAt, t.CompletedAt))}
	if t.Assignee != nil && (*t.Assignee == "qwen" || *t.Assignee == "claude") {
		k.Arbeiter = t.Assignee
	}
	return k
}

// auftragListe: the board's cards, today's Box-Aufgaben and the open
// proposals, newest first; the last two link to Laib, where they are decided.
func auftragListe(ctx context.Context, env *Env) int {
	var tasks []kTask
	if err := env.kanbanJSON(ctx, &tasks, "list"); err != nil {
		return env.brettFailed(err)
	}
	var auf struct {
		Aufgaben []Aufgabe `json:"aufgaben"`
	}
	var offen []struct {
		ID      int       `json:"id"`
		Reason  string    `json:"reason"`
		Created time.Time `json:"created"`
		Card    struct {
			Summary string `json:"summary"`
		} `json:"card"`
	}
	if err := env.Laib.Read(ctx, env.Ceiling, "laib_aufgabe", &auf, "list"); err != nil {
		return env.fehler("Die Box-Aufgaben sind gerade nicht zu lesen: versuch es gleich noch einmal.")
	}
	if err := env.Laib.Read(ctx, env.Ceiling, "laib_inbox", &offen); err != nil {
		return env.fehler("Die Inbox ist gerade nicht zu lesen: versuch es gleich noch einmal.")
	}
	karten := []Karte{}
	for _, t := range tasks {
		karten = append(karten, karte(t))
	}
	today := time.Now().Format(time.DateOnly)
	for _, a := range auf.Aufgaben {
		if a.open() && (a.Erinnern == "" || a.Erinnern <= today) {
			link := env.LaibURL + "/#aufgaben"
			karten = append(karten, Karte{ID: fmt.Sprintf("aufgabe-%d", a.ID), Titel: a.Titel, Stand: "rueckfrage", Art: "box-aufgabe", Aktualisiert: a.Seit + "T00:00:00Z", Link: &link})
		}
	}
	for _, p := range offen {
		link := fmt.Sprintf("%s/inbox#%d", env.LaibURL, p.ID)
		karten = append(karten, Karte{ID: fmt.Sprintf("freigabe-%d", p.ID), Titel: cmp.Or(p.Card.Summary, p.Reason), Stand: "rueckfrage", Art: "freigabe", Aktualisiert: p.Created.UTC().Format(time.RFC3339), Link: &link})
	}
	slices.SortStableFunc(karten, func(a, b Karte) int { return strings.Compare(b.Aktualisiert, a.Aktualisiert) })
	return env.emit(map[string]any{"karten": karten})
}

// wer is who wrote a line: the owner (du; the CLI's own default user), the
// Bote, Laib or a worker by its lane.
func wer(author string) (string, string) {
	switch author {
	case "du", "user", "":
		return "du", "Du"
	case "bote", "laib":
		return author, strings.ToUpper(author[:1]) + author[1:]
	case "qwen":
		return "arbeiter", "Qwen 4"
	case "claude":
		return "arbeiter", "Claude"
	}
	return "arbeiter", author
}

// auftragZeige: one card with its thread — the wish, the comments, the
// workers' summaries and the files, oldest first; a question's choices on
// the worker's last line, the context gauge from the last run that said it.
func auftragZeige(ctx context.Context, env *Env, id string) int {
	var show struct {
		Task     kTask `json:"task"`
		Comments []struct {
			Author    string `json:"author"`
			Body      string `json:"body"`
			CreatedAt int64  `json:"created_at"`
		} `json:"comments"`
		Runs []kRun `json:"runs"`
	}
	var files []kAnhang
	if err := env.kanbanJSON(ctx, &show, "show", id); err != nil {
		return env.brettFailed(err)
	}
	if err := env.kanbanJSON(ctx, &files, "attachments", id); err != nil {
		return env.brettFailed(err)
	}
	k := karte(show.Task)
	v := []Eintrag{{Von: "du", Name: "Du", Zeit: iso(show.Task.CreatedAt), Text: show.Task.Body, Anhaenge: []Anhang{}}}
	for _, c := range show.Comments {
		von, name := wer(c.Author)
		v = append(v, Eintrag{Von: von, Name: name, Zeit: iso(c.CreatedAt), Text: c.Body, Anhaenge: []Anhang{}})
	}
	var wahl []string
	ergebnis := ""
	slices.SortFunc(show.Runs, func(a, b kRun) int { return a.ID - b.ID })
	for _, r := range show.Runs {
		if r.Summary != "" {
			_, name := wer(r.Profile)
			v = append(v, Eintrag{Von: "arbeiter", Name: name, Zeit: iso(r.EndedAt), Text: r.Summary, Anhaenge: []Anhang{}})
		}
		if raw, ok := r.Metadata["kontext"]; ok {
			json.Unmarshal(raw, &k.Kontext)
		}
		wahl, ergebnis = nil, ""
		json.Unmarshal(r.Metadata["wahl"], &wahl)
		json.Unmarshal(r.Metadata["ergebnis"], &ergebnis)
	}
	if k.Stand == "rueckfrage" && ergebnis == "gescheitert" || k.Stand == "blockiert" && ergebnis == "frage" { // the worker's own word (the Claude lane, #1349)
		k.Stand = map[string]string{"gescheitert": "blockiert", "frage": "rueckfrage"}[ergebnis]
	}
	for _, f := range files {
		von, name := wer(f.UploadedBy)
		v = append(v, Eintrag{Von: von, Name: name, Zeit: iso(f.CreatedAt), Anhaenge: []Anhang{{ID: strconv.Itoa(f.ID), Name: f.Filename, Typ: f.ContentType, Groesse: f.Size}}})
	}
	slices.SortStableFunc(v, func(a, b Eintrag) int { return strings.Compare(a.Zeit, b.Zeit) })
	for i := len(v) - 1; k.Stand == "rueckfrage" && len(wahl) > 0 && i >= 0; i-- {
		if v[i].Von == "arbeiter" {
			v[i].Wahl = wahl
			break
		}
	}
	k.Verlauf = v
	return env.emit(k)
}

// auftragAnhang: one file of the card, its bytes base64.
func auftragAnhang(ctx context.Context, env *Env, id, nr string) int {
	var files []kAnhang
	if err := env.kanbanJSON(ctx, &files, "attachments", id); err != nil {
		return env.brettFailed(err)
	}
	i := slices.IndexFunc(files, func(f kAnhang) bool { return strconv.Itoa(f.ID) == nr })
	if i < 0 {
		return env.fehler("Diesen Anhang hat der Auftrag nicht: öffne den Auftrag neu.")
	}
	aus, err := env.kanban(ctx, nil, "cat", files[i].StoredPath)
	if err != nil {
		return env.brettFailed(err)
	}
	f := files[i]
	return env.emit(map[string]any{"id": nr, "name": f.Filename, "typ": f.ContentType, "groesse": f.Size, "daten": strings.TrimSpace(aus)})
}

// auftragNeu files a card from the caller, for Qwen on the box first (ADR 0038 §3).
func auftragNeu(ctx context.Context, env *Env, titel, text string) int {
	titel = strings.Join(strings.Fields(titel), " ")
	if titel == "" || len([]rune(titel)) > 200 || len(text) > 20000 {
		return env.fehler("Ein Auftrag braucht einen Titel (höchstens 200 Zeichen) und höchstens 20.000 Zeichen Text.")
	}
	var t kTask
	if err := env.kanbanJSON(ctx, &t, "create", "--body="+text, "--assignee=qwen", "--created-by=du", "--", titel); err != nil {
		return env.brettFailed(err)
	}
	env.journal("auftragsbrett", "neu", "Auftrag "+t.ID+" angelegt")
	return env.emit(map[string]string{"id": t.ID})
}

// auftragSchreibe: a line from you on the card; a card that asked is
// unblocked, so its worker takes it up again.
func auftragSchreibe(ctx context.Context, env *Env, id, text string) int {
	if strings.TrimSpace(text) == "" || len(text) > 20000 {
		return env.fehler("Schreib etwas (höchstens 20.000 Zeichen).")
	}
	var show struct {
		Task kTask `json:"task"`
	}
	if err := env.kanbanJSON(ctx, &show, "show", id); err != nil {
		return env.brettFailed(err)
	}
	if _, err := env.kanban(ctx, nil, "comment", id, "--author=du", "--", text); err != nil {
		return env.brettFailed(err)
	}
	weiter := show.Task.Status == "blocked"
	if weiter {
		if _, err := env.kanban(ctx, nil, "unblock", id); err != nil {
			return env.brettFailed(err)
		}
	}
	return env.emit(map[string]any{"id": id, "geweckt": weiter})
}

// auftragHaengeAn: a file on the card, its bytes base64 on stdin; at most 25 MB, Hermes' own cap.
func auftragHaengeAn(ctx context.Context, env *Env, id, name, typ string) int {
	daten, err := base64.StdEncoding.DecodeString(strings.TrimSpace(env.Stdin))
	switch {
	case name == "" || len(name) > 200 || strings.ContainsAny(name, "/\\\x00\n"):
		return env.fehler("Der Anhang braucht einen Namen ohne / (höchstens 200 Zeichen).")
	case !anhangTyp.MatchString(typ):
		return env.fehler("Der Anhang braucht seinen Typ, z. B. image/png oder application/pdf.")
	case err != nil || len(daten) == 0:
		return env.fehler("Die Datei kam nicht an (base64 auf stdin): schick sie noch einmal.")
	case len(daten) > 25<<20:
		return env.fehler("Die Datei ist zu groß: höchstens 25 MB je Anhang.")
	}
	aus, err := env.kanban(ctx, daten, "attach", id, "/anhang/datei", "--name="+name, "--content-type="+typ, "--author=du")
	if err != nil {
		return env.brettFailed(err)
	}
	m := attachedID.FindStringSubmatch(aus)
	return env.emit(map[string]any{"id": append(m, "", "")[1], "name": name, "typ": typ, "groesse": len(daten)})
}

// auftragArbeiter hands the card to the other lane, a running one released
// first (reassign --reclaim), and says what that means for the house.
func auftragArbeiter(ctx context.Context, env *Env, id, auf string) int {
	if effekt[auf] == "" {
		return env.fehler("Wer soll daran arbeiten? --auf qwen (Qwen 4 auf der Box) oder claude (Claude Code).")
	}
	if _, err := env.kanban(ctx, nil, "reassign", id, auf, "--reclaim", "--reason=umgehängt von "+env.Actor); err != nil {
		return env.brettFailed(err)
	}
	env.journal("auftragsbrett", "arbeiter", "Auftrag "+id+" an "+auf)
	return env.emit(map[string]string{"id": id, "arbeiter": auf, "message": effekt[auf]})
}
