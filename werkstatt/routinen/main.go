// Command werkstatt-routinen is the Werkstatt's routines (ADR 0039 §5): a
// routine is a folder with a SKILL.md in the Agent Skills form — name (the
// folder's), description (the card's title), metadata.trigger (when, a cron
// expression of five fields on the box's clock), optionally metadata.lane
// (claude or qwen, claude by default) — and its body is the card's text.
// When a routine's time has come, it lays exactly one card on the
// Auftragsbrett with an idempotency key per slot, so a pass that died
// halfway files nothing twice. No model decides: the time is the leaf
// trigger's, the same parser the kernel and the Operator use, never sooner
// than trigger.MinGap after the last run; a routine seen first waits for its
// next time.
//
// Sources: the image's own routines (-eingebaut, /opt/werkstatt/routinen)
// and the box's, routinen/<name>/SKILL.md in the state repo, read with
// laib state (a read verb); the box's override the image's of the same
// name. A box routine enters the state repo only by a proposal a human
// approves, its time named on the card (internal/review). Laib runs no
// routine and holds no client of the Auftragsbrett: this command does,
// called by the Werkstatt's own loop (entrypoint.sh, every five minutes).
// It imports nothing of laib but the leaf trigger.
package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"time"
	_ "time/tzdata" // the box's zone (TZ) without the image's tzdata

	"github.com/mdopp/laib/trigger"
	"gopkg.in/yaml.v3"
)

// Routine is one SKILL.md, read and checked.
type Routine struct {
	Name, Titel, Zeit, Lane, Text, Quelle string
	t                                     trigger.T
}

var nameRe = regexp.MustCompile(`^[a-z0-9]+(-[a-z0-9]+)*$`)

// Lanes are the Auftragsbrett's lanes a routine may name (ADR 0038 §3).
var Lanes = []string{"claude", "qwen"}

// Parse reads one routine's SKILL.md, or says in German why it is none.
func Parse(name, quelle string, b []byte) (Routine, error) {
	r := Routine{Name: name, Quelle: quelle}
	rest, ok := bytes.CutPrefix(bytes.ReplaceAll(b, []byte("\r\n"), []byte("\n")), []byte("---\n"))
	head, body, ok2 := bytes.Cut(rest, []byte("\n---\n"))
	if !ok || !ok2 {
		return r, errors.New("SKILL.md beginnt mit einem Kopf zwischen zwei Zeilen ---")
	}
	var fm struct {
		Name          string            `yaml:"name"`
		Description   string            `yaml:"description"`
		License       string            `yaml:"license"`
		Compatibility string            `yaml:"compatibility"`
		Metadata      map[string]string `yaml:"metadata"`
		AllowedTools  string            `yaml:"allowed-tools"`
	}
	dec := yaml.NewDecoder(bytes.NewReader(head))
	dec.KnownFields(true)
	if err := dec.Decode(&fm); err != nil {
		return r, fmt.Errorf("der Kopf ist nicht lesbar: %v", err)
	}
	r.Titel, r.Zeit, r.Text = strings.TrimSpace(fm.Description), strings.TrimSpace(fm.Metadata["trigger"]), strings.TrimSpace(string(body))
	r.Lane = cmpOr(strings.TrimSpace(fm.Metadata["lane"]), "claude")
	var err error
	switch {
	case fm.Name != name || !nameRe.MatchString(name) || len(name) > 64:
		return r, fmt.Errorf("name %q muss der Name des Ordners sein (%s)", fm.Name, name)
	case r.Titel == "" || r.Text == "":
		return r, errors.New("description (der Titel der Karte) und ein Text unter dem Kopf sind Pflicht")
	case !slices.Contains(Lanes, r.Lane):
		return r, fmt.Errorf("metadata.lane %q: %s", r.Lane, strings.Join(Lanes, " oder "))
	}
	if r.t, err = trigger.Parse(r.Zeit); err != nil {
		return r, err
	}
	if r.t.Takt || r.t.Ereignis != "" {
		return r, fmt.Errorf("trigger %q: eine Routine der Werkstatt läuft nach der Uhr, ein Cron-Ausdruck wie „0 10 * * 6“", r.Zeit)
	}
	return r, nil
}

func cmpOr(a, b string) string {
	if a != "" {
		return a
	}
	return b
}

// Step lays a card for every routine whose time has come since its last
// run, and records the runs in last. A routine seen first only starts its
// clock; one whose card failed keeps its last run, so the next pass tries
// the same slot again (the same idempotency key). A routine gone is
// forgotten.
func Step(now time.Time, rs []Routine, last map[string]time.Time, lay func(Routine, time.Time) (string, error)) (karten []string, fehler []string) {
	for name := range last {
		if !slices.ContainsFunc(rs, func(r Routine) bool { return r.Name == name }) {
			delete(last, name)
		}
	}
	for _, r := range rs {
		l, seen := last[r.Name]
		if !seen {
			last[r.Name] = now
			continue
		}
		if !r.t.Due(now, l, 0) {
			continue
		}
		id, err := lay(r, r.t.Next(l.In(now.Location())))
		if err != nil {
			fehler = append(fehler, r.Name+": "+err.Error())
			continue
		}
		last[r.Name] = now
		karten = append(karten, id)
	}
	return karten, fehler
}

// Key is a slot's idempotency key on the Auftragsbrett.
func Key(r Routine, slot time.Time) string {
	return "routine:" + r.Name + ":" + slot.UTC().Format("2006-01-02T15:04Z")
}

// Load reads the image's routines from dir and the box's through laib
// state (state is the command, "" without the box); the box's win.
func Load(dir string, state func(args ...string) ([]byte, error)) ([]Routine, []string) {
	by, probleme := map[string]Routine{}, []string{}
	add := func(name, quelle string, b []byte) {
		if r, err := Parse(name, quelle, b); err != nil {
			probleme = append(probleme, fmt.Sprintf("%s (%s): %v", name, quelle, err))
		} else {
			by[name] = r
		}
	}
	files, _ := filepath.Glob(filepath.Join(dir, "*", "SKILL.md"))
	for _, f := range files {
		if b, err := os.ReadFile(f); err == nil {
			add(filepath.Base(filepath.Dir(f)), "werkstatt", b)
		}
	}
	if state != nil {
		var list []string
		out, err := state()
		if err == nil {
			err = json.Unmarshal(out, &list)
		}
		if err != nil {
			probleme = append(probleme, "die Routinen der Box sind nicht lesbar (laib state): "+firstLine(err.Error()))
		}
		for _, p := range list {
			parts := strings.Split(p, "/")
			if len(parts) != 3 || parts[0] != "routinen" || parts[2] != "SKILL.md" {
				continue
			}
			var f struct {
				Content string `json:"content"`
			}
			out, err := state(p)
			if err == nil {
				err = json.Unmarshal(out, &f)
			}
			if err != nil {
				probleme = append(probleme, parts[1]+" (box): nicht lesbar: "+firstLine(err.Error()))
				continue
			}
			add(parts[1], "box", []byte(f.Content))
		}
	}
	out := make([]Routine, 0, len(by))
	for _, r := range by {
		out = append(out, r)
	}
	slices.SortFunc(out, func(a, b Routine) int { return strings.Compare(a.Name, b.Name) })
	return out, probleme
}

func firstLine(s string) string {
	s, _, _ = strings.Cut(strings.TrimSpace(s), "\n")
	return s
}

// run is a command's output, its error with the last line it wrote.
func run(env []string, name string, args ...string) ([]byte, error) {
	cmd := exec.Command(name, args...)
	cmd.Env = append(os.Environ(), env...)
	var errb bytes.Buffer
	cmd.Stderr = &errb
	out, err := cmd.Output()
	if err != nil {
		return out, fmt.Errorf("%s %s: %v %s", name, args[0], err, firstLine(errb.String()))
	}
	return out, nil
}

// Hermes lays one routine's card for its slot with the Auftragsbrett's
// command, as werkstatt-laib-pruefung does; the card's id.
func Hermes(hermes, brett string) func(Routine, time.Time) (string, error) {
	return func(r Routine, slot time.Time) (string, error) {
		out, err := run([]string{"HERMES_KANBAN_HOME=" + brett}, hermes, "kanban", "--board", "haus", "create", r.Titel, "--body", r.Text,
			"--assignee", r.Lane, "--idempotency-key", Key(r, slot), "--created-by", "werkstatt", "--json")
		var task struct {
			ID any `json:"id"`
		}
		if err == nil {
			err = json.Unmarshal(out, &task)
		}
		return fmt.Sprint(task.ID), err
	}
}

func main() {
	home, _ := os.UserHomeDir()
	dir := flag.String("eingebaut", "/opt/werkstatt/routinen", "the image's routines, <name>/SKILL.md")
	mem := flag.String("gedaechtnis", filepath.Join(home, ".local/state/werkstatt/routinen.json"), "each routine's last run")
	laib := flag.String("laib", "laib", "the laib command (laib state), empty: only the image's routines")
	hermes := flag.String("hermes", cmpOr(os.Getenv("BRETT_HERMES"), "/usr/local/bin/hermes"), "the Auftragsbrett's command")
	brett := flag.String("brett", cmpOr(os.Getenv("HERMES_KANBAN_HOME"), "/auftragsbrett"), "the Auftragsbrett")
	flag.Parse()

	var state func(...string) ([]byte, error)
	if *laib != "" {
		state = func(args ...string) ([]byte, error) { return run(nil, *laib, append([]string{"state"}, args...)...) }
	}
	rs, probleme := Load(*dir, state)
	last := map[string]time.Time{}
	if b, err := os.ReadFile(*mem); err == nil {
		json.Unmarshal(b, &last)
	}
	karten, fehler := Step(time.Now(), rs, last, Hermes(*hermes, *brett))
	b, _ := json.Marshal(last)
	os.MkdirAll(filepath.Dir(*mem), 0o755)
	if err := os.WriteFile(*mem+".tmp", b, 0o644); err == nil {
		os.Rename(*mem+".tmp", *mem)
	}
	json.NewEncoder(os.Stdout).Encode(map[string]any{"karten": karten, "probleme": probleme, "fehler": fehler})
	if len(fehler) > 0 {
		os.Exit(1)
	}
}
