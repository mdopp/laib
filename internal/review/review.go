// Package review reads a change to the state repo the way a careful admin
// would before saying yes (#34): what it touches, in plain German, and
// whether only a human may allow it. It compares two checkouts — main and
// the change — by their files, their contracts and what they render to, and
// it lets through only what it knows to be harmless. Anything it does not
// know, and any state that does not load, goes to a human with a reason.
package review

import (
	"bytes"
	"cmp"
	"crypto/sha256"
	"fmt"
	"io/fs"
	"maps"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"sort"
	"strings"

	"gopkg.in/yaml.v3"

	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/skill"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/skills"
)

// Result is what a change does that the autonomy dial alone may not decide.
type Result struct {
	Human   []string // why only a human may allow the change, in plain German; empty = the dial decides
	Mints   []string // hands a newly declared secret mints a Laib token for
	Added   []string // services the change adds
	Removed []string // services the change takes off the box
	Facts   []string // plain facts for the decision card (#58): where a new service is reachable …
	// Ask and Snapshot (#528): a change to a service with data a new image
	// or setting may migrate — a person decides, not the dial (a warning),
	// and laib snapshots these services before the approved change applies.
	Ask      []string
	Snapshot []string
	// Changes: what the change does to the hands, the rules and the
	// services' values, before → after — the card's words (#616)
	Changes []proposal.Change
	// Lines: the single lines Human tells grouped by file (#661), for the
	// card's technical details
	Lines []string
	// Settings: values changed that the template does not leave free; a
	// person's call unless they came with a template update
	Settings []string

	domain   string      // the box's domain, for the facts
	unjudged [][2]string // file, line: a line of a unit or script Laib cannot judge
}

type file struct {
	hash string
	exec bool // the executable bit, the only mode Git tracks (a checkout may be 0600, a worktree 0644)
	link bool
}

// tree lists every file under dir (not .git), keyed by its relative path.
func tree(dir string) (map[string]file, error) {
	out := map[string]file{}
	err := filepath.WalkDir(dir, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		rel, _ := filepath.Rel(dir, p)
		if rel == ".git" { // a directory in a repo, a pointer file in a worktree
			if d.IsDir() {
				return filepath.SkipDir
			}
			return nil
		}
		if d.IsDir() {
			return nil
		}
		info, err := os.Lstat(p)
		if err != nil {
			return err
		}
		f := file{exec: info.Mode()&0o111 != 0}
		if info.Mode()&os.ModeSymlink != 0 {
			f.link = true
			target, _ := os.Readlink(p)
			f.hash = "link:" + target
		} else {
			b, err := os.ReadFile(p)
			if err != nil {
				return err
			}
			f.hash = fmt.Sprintf("%x", sha256.Sum256(b))
		}
		out[filepath.ToSlash(rel)] = f
		return nil
	})
	return out, err
}

// data marks a change to a service with data (#528): "Zurücknehmen" with
// laib rollback brings the image back, the data before it come from the
// snapshot laib takes first (laib restore <Snapshot> <Dienst>).
func (r *Result) data(svc, why string) {
	if !slices.Contains(r.Snapshot, svc) {
		r.Ask = append(r.Ask, why+": vorher sichert Laib "+svc+"; Zurücknehmen mit laib rollback, die Daten von vorher mit laib restore")
		r.Snapshot = append(r.Snapshot, svc)
	}
}

// NewImage begins every reason and warning newImage gives, and no other:
// a proposal with only these may apply itself as a routine (ADR 0037).
const NewImage = "ein neues Image für "

// newImage: every new image is a person's tap (ADR 0034, the owner's
// choice c) unless laib lets it apply itself as a routine (ADR 0037); one
// with data (no AutoUpdate=registry) is snapshotted first.
func (r *Result) newImage(svc, old, img string, auto bool) {
	r.Human = append(r.Human, fmt.Sprintf(NewImage+"%s (%s → %s): neue Software nur auf deinen Tipp (ADR 0034)", svc, old, img))
	if !auto {
		r.data(svc, fmt.Sprintf(NewImage+"%s (%s → %s), dessen Daten es migrieren kann", svc, old, img))
	}
}

// knownUnit says whether a file in a service folder is one Laib renders.
func knownUnit(name string) bool {
	switch filepath.Ext(name) {
	case ".container", ".pod", ".volume", ".network":
		return true
	}
	return false
}

var boxKeyReason = map[string]string{
	"roles":       "ändert die Rollen der Box (box.yml roles)",
	"hostNetwork": "ändert, welche Dienste im Netz der Box laufen (box.yml hostNetwork)",
	"laib":        "ändert Laibs eigene Seite (box.yml laib)",
	"backup":      "ändert die Sicherung (box.yml backup)",
	"tls":         "ändert die Zertifikate (box.yml tls)",
	"dns":         "ändert den DNS-Anbieter (box.yml dns)",
	"model":       "ändert das Modell (box.yml model)",
	"operator":    "ändert den Operator (box.yml operator)",
	"zuhause":     "ändert die Adresse des Haushalts (box.yml zuhause)",
	"people":      "ändert, wer im Haushalt wie erreicht wird und dem Boten schreiben darf (box.yml people)",
}

// Dirs compares a checkout of main (base) with a checkout of the change.
// The reasons come weightiest first, a file's lines Laib cannot judge as
// one reason with their count (#661).
func Dirs(base, changed string) Result {
	r := dirs(base, changed)
	r.group()
	slices.SortStableFunc(r.Human, func(a, b string) int { return weight(a) - weight(b) })
	return r
}

// boxlessSays: the folders whose one file changes nothing on the box, what
// approving it does.
var boxlessSays = map[string]string{
	"repairs":   "eine Reparatur (%s): nach der Freigabe führt Laib den darin genannten Befehl aus",
	"einblicke": "ein Einblick in private Daten (%s): nach der Freigabe darf der genannte Agent eine Stunde lang hineinsehen (ADR 0032)",
	"wishes":    "ein Wunsch an die Werkstatt (%s): nach der Freigabe wird daraus ein Ticket",
	"lessons":   "eine Lehre für den Operator (%s): steht danach im Kontext jeder seiner Sitzungen (#544)",
}

// skillReason: a skill for the Operator is a human's (ADR 0023); a
// Pflicht's time is a box change (ADR 0039), so the card names it — a new
// Pflicht's, a changed one's before and after; a change of its text alone
// says so.
// A Werkstatt routine (routinen/<name>/SKILL.md, ADR 0039 §5) is said the
// same way: its time lays a card on the Auftragsbrett.
var agentFolders = map[string]bool{"skills": true, "routinen": true}

func skillReason(p, base, changed string, existed bool) string {
	parts := strings.Split(p, "/")
	routine := parts[0] == "routinen"
	switch {
	case !routine && len(parts) == 4 && parts[2] == ".laib": // the shipped version a box skill overrides (ADR 0039 §7)
		return fmt.Sprintf("hält fest, welche Fassung der Pflicht %s Laib mitbringt; die eigene Fassung der Box bleibt, bis du sie änderst (ADR 0039 §7)", parts[1])
	case routine && (len(parts) != 3 || parts[2] != skill.PflichtFile):
		return fmt.Sprintf("ändert eine Datei bei den Routinen der Werkstatt, die keine Routine ist (%s): eine Routine ist routinen/<name>/SKILL.md (ADR 0039)", p)
	case len(parts) != 3 || parts[2] != skill.PflichtFile:
		return fmt.Sprintf("gibt dem Operator eine Fähigkeit oder ändert eine (%s): was er tun darf, entscheidet ein Mensch (ADR 0023)", p)
	}
	name, what, to := parts[1], "Pflicht", "dem Operator"
	if routine {
		what, to = "Routine", "der Werkstatt"
	}
	b, _ := os.ReadFile(filepath.Join(base, p))
	a, _ := os.ReadFile(filepath.Join(changed, p))
	was, wt, _ := skill.HeadOf(b)
	is, it, ok := skill.HeadOf(a)
	over := ""
	if _, err := fs.Stat(skills.FS, name); err == nil && !existed && !routine {
		over = "; sie ersetzt die Pflicht gleichen Namens, die Laib mitbringt, mit ihrem Skript (ADR 0039 §7)"
	}
	switch {
	case !ok:
		return fmt.Sprintf("ändert die %s %s so, dass ihr Kopf (Zeit, Werkzeuge) nicht mehr lesbar ist: so läuft sie nicht (ADR 0039)", what, name)
	case !existed:
		return fmt.Sprintf("gibt %s die %s %s, Zeit „%s“, Werkzeuge „%s“: wann sie läuft und was sie tun darf, entscheidet ein Mensch (ADR 0039)%s", to, what, name, is, it, over)
	case wt != it: // what it may do (#1442), before its time
		return fmt.Sprintf("ändert, was die %s %s tun darf: Werkzeuge „%s“ → „%s“, Zeit „%s“ → „%s“ (ADR 0039)", what, name, wt, it, was, is)
	case was != is:
		return fmt.Sprintf("ändert die Zeit der %s %s: „%s“ → „%s“ (ADR 0039)", what, name, was, is)
	}
	return fmt.Sprintf("ändert den Text der %s %s, nicht ihre Zeit und nicht ihre Werkzeuge (ADR 0039)", what, name)
}

func dirs(base, changed string) Result {
	var r Result
	say := func(format string, a ...any) { r.Human = append(r.Human, fmt.Sprintf(format, a...)) }

	before, err := tree(base)
	if err != nil {
		say("der bisherige Zustand ist nicht lesbar: %v", err)
		return r
	}
	after, err := tree(changed)
	if err != nil {
		say("die Änderung ist nicht lesbar: %v", err)
		return r
	}

	// --- files: what may be touched at all
	for _, p := range keyUnion(before, after) {
		b, inBase := before[p]
		a, inAfter := after[p]
		if inBase && inAfter && a.hash == b.hash && a.exec == b.exec {
			continue
		}
		if inAfter && a.link {
			say("%s ist ein Verweis (Symlink) und zeigt woandershin", p)
			continue
		}
		if !inAfter { // deleted: a whole service is judged below, a single file is reversible
			continue
		}
		parts := strings.Split(p, "/")
		switch {
		case len(parts) == 1:
			switch p {
			case "policy.yml":
				say("ändert die Freigaberegeln (policy.yml)")
			case "secrets.age":
				say("ändert die verschlüsselten Geheimnisse (secrets.age)")
			case "ignore.yml":
				say("ändert, was Laib nicht überwacht (ignore.yml)")
			case "box.yml":
				for _, k := range changedBoxKeys(filepath.Join(base, p), filepath.Join(changed, p)) {
					if reason, ok := boxKeyReason[k]; ok {
						say("%s", reason)
					} else {
						say("ändert box.yml (%s)", k)
					}
				}
			default:
				say("ändert eine Datei außerhalb der Dienste: %s", p)
			}
		case parts[0] == "services" && len(parts) == 3:
			svc, name := parts[1], parts[2]
			switch {
			case name == "post-deploy":
				say("führt ein Skript direkt auf der Box aus (services/%s/post-deploy)", svc)
			case strings.HasSuffix(name, ".service") || strings.HasSuffix(name, ".timer"):
				say("%s läuft direkt auf der Box, nicht im Container (Host-Unit)", p)
			case a.exec:
				say("%s ist ausführbar", p)
			case name == "laib.yml", name == "values.yml", name == "README.md", name == proposal.NewsFile, knownUnit(name):
				// judged by content below; the news is words for the card (#687)
			default:
				say("ändert eine Datei, die Laib nicht kennt: %s", p)
			}
		case parts[0] == "services" && len(parts) == 4 && parts[2] == state.BaseDir && !a.exec:
			// the template as copied in (#511): only the next update's merge reads it
		case len(parts) == 2 && boxlessSays[parts[0]] != "":
			say(boxlessSays[parts[0]], p)
		case p == "host/image":
			say("das Betriebssystem der Box (%s): nach der Freigabe wird das Image bereitgestellt, der Neustart kommt im Update-Fenster (#368)", p)
		case agentFolders[parts[0]]:
			say("%s", skillReason(p, base, changed, inBase))
		default:
			say("ändert eine Datei, die Laib nicht kennt: %s", p)
		}
	}

	// --- the states: everything below needs both to load
	bst, err := state.Load(base)
	if err != nil {
		say("der bisherige Zustand lädt nicht: %v", err)
		return r
	}
	ast, err := state.Load(changed)
	if err == nil {
		r.domain = ast.Box.Domain
	}
	if err != nil {
		say("%s", loadReason(err))
		return r
	}
	for _, name := range bst.ServiceNames() {
		if _, ok := ast.Services[name]; !ok {
			say("entfernt den Dienst %s", name)
			r.removed(name, bst, ast)
		}
	}
	r.Changes = policyChanges(bst.Policy, ast.Policy)
	r.Human = append(r.Human, bindings(bst.Policy, ast.Policy)...)
	mints := map[string]bool{}
	for _, name := range ast.ServiceNames() {
		a := ast.Services[name]
		b, existed := bst.Services[name]
		if !existed {
			r.Added = append(r.Added, name)
		}
		var bc state.Contract
		if existed {
			bc = b.Contract
		}
		r.contract(name, bc, a.Contract, existed, mints)
		r.values(name, ast, b, a, existed)
		touched := existed && !maps.Equal(b.Values, a.Values)
		if existed {
			r.foreignData(name, bc.Data, a.Contract.Data, ast)
			changes := valueChanges(name, b.Values, a.Values)
			r.Changes = append(r.Changes, changes...)
			r.settings(bc, a, b, changes)
			r.entries(name, a.Contract)
		}
		if touched && slices.ContainsFunc(a.Contract.Data, func(d state.DataPath) bool { return d.Quiesce }) {
			r.data(name, "ändert die Werte (ein Image, eine Einstellung) von "+name+", einem Dienst mit Datenbank")
		}
	}
	for h := range mints {
		r.Mints = append(r.Mints, h)
	}
	sort.Strings(r.Mints)
	sort.Strings(r.Added)

	// --- what it renders to: the units systemd will run
	bout, err := render.Render(bst, nil)
	if err != nil {
		say("der bisherige Zustand rendert nicht: %v", err)
		return r
	}
	aout, err := render.Render(ast, nil)
	if err != nil {
		say("die Änderung rendert nicht: %v", err)
		return r
	}
	before2 := len(r.Human)
	for key, text := range aout {
		if !strings.HasPrefix(key, "quadlet/") || strings.HasSuffix(key, ".laib") { // values and hook hashes are judged above, not as a unit
			continue
		}
		svc := strings.Split(key, "/")[1]
		added, removed := diffUnits(parseUnit(bout[key]), parseUnit(text))
		_, existedUnit := bout[key]
		r.units(svc, key, ast, added, removed, existedUnit, !slices.Contains(r.Added, svc), strings.Contains(text, "\nAutoUpdate=registry"))
	}
	// rendered platform files (Caddy, Authelia, AdGuard, nftables, host units)
	// that changed without a reason above: not understood, so a human
	if len(r.Human)+len(r.unjudged) == before2 {
		for key, text := range aout {
			if slices.Contains([]string{"quadlet", "status"}, strings.SplitN(key, "/", 2)[0]) { // status/: the LAN page, its titles and names judged above (#1043)
				continue
			}
			if bout[key] != text {
				say("ändert %s, ohne dass Laib den Grund erkennt", key)
			}
		}
	}
	return r
}

// bindings: each skill the change binds to a hand, or to another one (ADR
// 0039 §3, §7), with what that hand may do; a hand above propose is said
// so, and its card is one the owner frees on its own (class human, never
// one of „Alle freigeben“).
func bindings(b, a state.Policy) []string {
	var out []string
	for _, name := range slices.Sorted(maps.Keys(a.SkillHands)) {
		h := a.SkillHands[name]
		if b.SkillHands[name] == h {
			continue
		}
		line := fmt.Sprintf("lässt die Pflicht %s unter der Hand %s laufen (Decke %s)", name, h, a.Hands[h].Ceiling)
		if policy.Index(a.Hands[h].Ceiling) > policy.Index("propose") {
			line += ": sie darf mehr als vorschlagen, etwa neu starten oder anwenden — gib diese Karte einzeln frei"
		}
		out = append(out, line)
	}
	return out
}

// policyChanges: what policy.yml grants before and after (#616), hand by
// hand — ceiling, verbs, path grants, and what a hand keeps when its verbs
// change — then the dial's rules.
func policyChanges(b, a state.Policy) []proposal.Change {
	var out []proposal.Change
	for _, name := range keyUnion(b.Hands, a.Hands) {
		bh, had := b.Hands[name]
		ah, has := a.Hands[name]
		switch {
		case !has:
			out = append(out, proposal.Change{Op: "-", Hand: name, Key: "ceiling", Old: bh.Ceiling})
			continue
		case !had:
			out = append(out, proposal.Change{Op: "+", Hand: name, Key: "ceiling", New: ah.Ceiling})
		case bh.Ceiling != ah.Ceiling:
			out = append(out, proposal.Change{Op: "~", Hand: name, Key: "ceiling", Old: bh.Ceiling, New: ah.Ceiling})
		}
		if had && (len(bh.Verbs) == 0) != (len(ah.Verbs) == 0) { // a verb list appears or goes: all up to the ceiling ↔ a list
			out = append(out, proposal.Change{Op: "~", Hand: name, Key: "verbs", Old: strings.Join(bh.Verbs, " "), New: strings.Join(ah.Verbs, " ")})
			continue
		}
		var diff, kept []proposal.Change
		for _, v := range ah.Verbs {
			if !slices.Contains(bh.Verbs, v) {
				diff = append(diff, proposal.Change{Op: "+", Hand: name, Verb: v})
			} else {
				kept = append(kept, proposal.Change{Op: "=", Hand: name, Verb: v})
			}
		}
		for _, v := range ah.Paths {
			if !slices.Contains(bh.Paths, v) {
				diff = append(diff, proposal.Change{Op: "+", Hand: name, Path: v})
			}
		}
		for _, v := range bh.Verbs {
			if !slices.Contains(ah.Verbs, v) {
				diff = append(diff, proposal.Change{Op: "-", Hand: name, Verb: v})
			}
		}
		for _, v := range bh.Paths {
			if !slices.Contains(ah.Paths, v) {
				diff = append(diff, proposal.Change{Op: "-", Hand: name, Path: v})
			}
		}
		if len(diff) > 0 && had {
			diff = append(diff, kept...)
		}
		out = append(out, diff...)
	}
	for _, k := range keyUnion(b.Autonomy, a.Autonomy) {
		if b.Autonomy[k] != a.Autonomy[k] {
			out = append(out, proposal.Change{Op: "~", Key: "autonomy." + k, Old: b.Autonomy[k], New: a.Autonomy[k]})
		}
	}
	for _, k := range keyUnion(b.Approvals, a.Approvals) {
		if b.Approvals[k] != a.Approvals[k] {
			out = append(out, proposal.Change{Op: "~", Key: "approvals." + k, Old: b.Approvals[k].By, New: a.Approvals[k].By})
		}
	}
	return out
}

// valueChanges: a service's values before and after (#616); a secret by its name.
func valueChanges(svc string, b, a map[string]state.Value) []proposal.Change {
	show := func(v state.Value) string {
		if v.Secret != "" {
			return "!secret " + v.Secret
		}
		return v.Literal
	}
	var out []proposal.Change
	for _, k := range keyUnion(b, a) {
		bv, had := b[k]
		av, has := a[k]
		switch {
		case !has:
			out = append(out, proposal.Change{Op: "-", Service: svc, Key: k, Old: show(bv)})
		case !had || bv != av:
			out = append(out, proposal.Change{Op: "~", Service: svc, Key: k, Old: show(bv), New: show(av)})
		}
	}
	return out
}

// settings: a value the template does not leave free, or not in plain
// text, is a person's call; what a new image is, the units say. A free one
// is judged here, so the units are compared as if it had not changed.
func (r *Result) settings(c state.Contract, a, b *state.Service, changes []proposal.Change) {
	for _, v := range changes {
		switch {
		case slices.Contains(c.Free, v.Key) && a.Values[v.Key].Secret == "" && state.Plain.MatchString(v.New):
			a.Values[v.Key] = b.Values[v.Key]
		case !strings.HasSuffix(v.Key, "IMAGE"):
			r.Settings = append(r.Settings, fmt.Sprintf("ändert die Einstellung %s von %s", v.Key, v.Service))
		}
	}
	if !slices.Equal(c.Free, a.Contract.Free) {
		r.Human = append(r.Human, "ändert, welche Einstellungen von "+a.Name+" ohne dich gehen")
	}
}

// entries: an entry of the box's that changed (ADR 0041) is a person's
// card, said as what it is: Modell „Qwen 5 27B (Test)“ kommt dazu.
func (r *Result) entries(svc string, c state.Contract) {
	for i, v := range r.Changes {
		prefix, e, obj := c.Entry(v.Key, v.New)
		if v.Service != svc || prefix == "" {
			continue
		}
		_, _, old := c.Entry(v.Key, v.Old)
		how := map[bool]string{true: "dazu", false: "anders"}[old == nil]
		if obj == nil {
			obj, how = old, "weg"
		}
		how = cmp.Or(e.Says[how], map[string]string{"dazu": "kommt dazu", "anders": "ändert sich", "weg": "entfällt"}[how])
		label, _ := obj[e.Label].(string)
		r.Changes[i].Says = fmt.Sprintf("%s „%s“ %s", e.Word, label, how)
		r.Human = append(r.Human, fmt.Sprintf("%s: %s, nur auf deinen Tipp (ADR 0041)", svc, r.Changes[i].Says))
		if e.Note != "" && !slices.Contains(r.Facts, e.Note) {
			r.Facts = append(r.Facts, e.Note)
		}
	}
}

// removed records a service the change takes off the box, and what becomes of
// its data: on the disk always (laib never deletes them), in the backup while
// box.yml backup.keep names them.
func (r *Result) removed(name string, bst, ast *state.State) {
	r.Removed = append(r.Removed, name)
	paths := state.SnapshotPaths(bst, bst.Services[name])
	if len(paths) == 0 {
		return
	}
	kept := render.BackupPaths(ast, "", "")
	gesichert := !slices.ContainsFunc(paths, func(p string) bool { return !slices.Contains(kept, p) })
	r.Facts = append(r.Facts, "Die Daten von "+proposal.Named(name)+" bleiben auf der Platte"+
		map[bool]string{true: " und werden weiter gesichert.", false: ", werden aber nicht mehr gesichert."}[gesichert])
}

// loadReason turns a loader error into the plain reason a human reads. The
// loader refuses some of the very things a human must see (a foreign secret,
// hostNetwork without Network=host); the reason names them before the error.
func loadReason(err error) string {
	msg := err.Error()
	if _, after, ok := strings.Cut(msg, "undeclared secret "); ok {
		name := strings.Fields(after)[0]
		return fmt.Sprintf("nutzt das Geheimnis %s, das dem Dienst nicht gehört (%s)", name, msg)
	}
	if strings.Contains(msg, "hostNetwork") {
		return fmt.Sprintf("läuft im Netz der Box (hostNetwork) — und die Änderung lädt nicht: %s", msg)
	}
	return "die Änderung lädt nicht: " + msg
}

// changedBoxKeys lists the top-level keys of box.yml whose value differs.
func changedBoxKeys(basePath, changedPath string) []string {
	load := func(p string) map[string]any {
		m := map[string]any{}
		b, _ := os.ReadFile(p)
		yaml.Unmarshal(b, &m)
		return m
	}
	b, a := load(basePath), load(changedPath)
	var out []string
	for _, k := range keyUnion(b, a) {
		bb, _ := yaml.Marshal(b[k])
		ab, _ := yaml.Marshal(a[k])
		if !bytes.Equal(bb, ab) {
			out = append(out, k)
		}
	}
	if len(out) == 0 {
		out = append(out, "(unverändert im Inhalt, anders geschrieben)")
	}
	return out
}

// foreignData (#666): a running service that gains a folder of another
// service reaches that service's data, as a host folder would; the shared
// tree file-share/data is everyone's by design (ADR 0017).
func (r *Result) foreignData(svc string, before, after []state.DataPath, st *state.State) {
	for _, d := range after {
		owner, _, _ := strings.Cut(strings.TrimPrefix(d.Path, "${DATA_DIR}/"), "/")
		if _, other := st.Services[owner]; !other || owner == svc || strings.HasPrefix(d.Path, "${DATA_DIR}/file-share/data/") ||
			slices.ContainsFunc(before, func(b state.DataPath) bool { return b.Path == d.Path }) {
			continue
		}
		r.Human = append(r.Human, fmt.Sprintf("Zugriff auf einen Ordner von %s aus %s (%s)", owner, svc, d.Path))
	}
}

// publicChange: paths of a home-only name the internet reaches without a
// login (laib#1133), new ones a human's like a public route.
func publicChange(old, rt state.Route) []string {
	if len(rt.PublicPaths) == 0 || slices.Equal(old.PublicPaths, rt.PublicPaths) {
		return nil
	}
	return []string{fmt.Sprintf("macht auf %s Pfade aus dem Internet erreichbar, ohne Anmeldung: %s", rt.Host, strings.Join(rt.PublicPaths, ", "))}
}

// outsideChange: a route's outside: (laib#1131) changed, either way the
// family's login from outside the LAN: a human's.
func outsideChange(old, rt state.Route) []string {
	if rt.Outside == old.Outside {
		return nil
	}
	return []string{fmt.Sprintf("ändert die Anmeldung von außerhalb des Heimnetzes für %s (%s → %s)", rt.Host, cmp.Or(old.Outside, old.Auth), cmp.Or(rt.Outside, rt.Auth))}
}

// lanBypassChange: paths that go past the login from the LAN (homes ADR 0007), new or changed.
func lanBypassChange(old, rt state.Route) []string {
	if len(rt.LanBypass) == 0 || strings.Join(rt.LanBypass, ",") == strings.Join(old.LanBypass, ",") {
		return nil
	}
	return []string{fmt.Sprintf("%s bekommt Pfade ohne Anmeldung, nur im WLAN zu Hause: %s", label(rt), strings.Join(rt.LanBypass, ", "))}
}

func authRank(a string) int {
	switch a {
	case "none":
		return 0
	case "one_factor":
		return 1
	case "two_factor":
		return 2
	}
	return 1
}

// label names a route in a sentence: its host, or sites.host and its path (#1330).
func label(rt state.Route) string {
	if rt.Path != "" {
		return rt.Host + "/" + rt.Path + "/"
	}
	return rt.Host
}

// address is a route's full name: host.<domain>, or with the path (#1330).
func address(rt state.Route, domain string) string {
	if rt.Path != "" {
		return rt.Host + "." + domain + "/" + rt.Path + "/"
	}
	return rt.Host + "." + domain
}

// ports: a port opened to the LAN, or to named devices with their port
// redirected to it (laib#1593), is a human's decision.
func (r *Result) ports(svc string, b, a state.Contract) {
	bports := map[int]state.Port{}
	for _, p := range b.Ports {
		bports[p.Port] = p
	}
	for _, p := range a.Ports {
		old := bports[p.Port]
		if p.LAN && !old.LAN {
			r.Human = append(r.Human, fmt.Sprintf("öffnet Port %d von %s ins Heimnetz", p.Port, svc))
		}
		if p.Devices != "" && (old.Devices != p.Devices || old.From != p.From) {
			r.Human = append(r.Human, fmt.Sprintf("öffnet Port %d von %s für die Geräte aus %s%s", p.Port, svc, p.Devices,
				strings.TrimSuffix(fmt.Sprintf(" und leitet deren Port %d dorthin", p.From), " und leitet deren Port 0 dorthin")))
		}
	}
}

// contract judges a service's laib.yml against its previous one.
func (r *Result) contract(svc string, b, a state.Contract, existed bool, mints map[string]bool) {
	say := func(format string, x ...any) { r.Human = append(r.Human, fmt.Sprintf(format, x...)) }
	// routes by host
	broutes := map[string]state.Route{}
	for _, rt := range b.Routes {
		broutes[label(rt)] = rt
	}
	seen := map[string]bool{}
	for _, rt := range a.Routes {
		seen[label(rt)] = true
		old, had := broutes[label(rt)]
		r.Human = append(r.Human, publicChange(old, rt)...)
		r.Human = append(r.Human, lanBypassChange(old, rt)...)
		if !had {
			if existed {
				say("veröffentlicht eine neue Adresse für %s: %s", svc, label(rt))
			}
			where := "nur im Heimnetz erreichbar"
			if rt.Exposure == "public" {
				where = "aus dem Internet erreichbar"
			}
			login := ""
			if rt.Auth == "none" {
				login = ", mit eigener Anmeldung"
			}
			r.Facts = append(r.Facts, fmt.Sprintf("%s ist unter %s %s%s", svc, address(rt, r.domain), where, login))
			if rt.Exposure == "public" {
				say("macht %s aus dem Internet erreichbar (%s)", svc, label(rt))
			}
			if rt.Auth == "none" {
				say("%s ist ohne Anmeldung erreichbar (%s)", svc, label(rt))
			}
			if len(rt.Bypass) > 0 {
				say("%s hat Pfade ohne Anmeldung: %s", label(rt), strings.Join(rt.Bypass, ", "))
			}
			if rt.Caddy != "" {
				say("%s bringt eigene Caddy-Konfiguration mit", label(rt))
			}
			continue
		}
		if old.Exposure != "public" && rt.Exposure == "public" {
			say("macht %s aus dem Internet erreichbar (%s)", svc, label(rt))
		}
		if authRank(rt.Auth) < authRank(old.Auth) {
			say("schwächt die Anmeldung für %s (%s → %s)", label(rt), old.Auth, rt.Auth)
		}
		r.Human = append(r.Human, outsideChange(old, rt)...)
		if old.Group != rt.Group {
			say("ändert, wer sich bei %s anmelden darf (%q → %q)", label(rt), old.Group, rt.Group)
		}
		if strings.Join(rt.Bypass, ",") != strings.Join(old.Bypass, ",") && len(rt.Bypass) > 0 {
			say("%s bekommt Pfade ohne Anmeldung: %s", label(rt), strings.Join(rt.Bypass, ", "))
		}
		if old.Caddy != rt.Caddy {
			say("ändert die Caddy-Konfiguration von %s von Hand", label(rt))
		}
		if old.Port != rt.Port {
			say("ändert, wohin %s verbindet (Port %d → %d)", label(rt), old.Port, rt.Port)
		}
	}
	for host := range broutes {
		if !seen[host] {
			say("entfernt die Adresse %s von %s", host, svc)
		}
	}
	// secrets
	bsec := map[string]state.Secret{}
	for _, s := range b.Secrets {
		bsec[s.Name] = s
	}
	for _, s := range a.Secrets {
		old, had := bsec[s.Name]
		if had && reflect.DeepEqual(old, s) { // by value: owner and login are pointers (#782)
			continue
		}
		if s.Was != "" && !had { // laib#1021: a renamed service takes its old secret's value
			say("übernimmt das Geheimnis %s als %s (%s)", s.Was, s.Name, svc)
		}
		if s.Mint != "" {
			mints[s.Mint] = true
			say("legt einen Laib-Schlüssel für die Hand %s an (%s in %s)", s.Mint, s.Name, svc)
		} else if s.External {
			say("erwartet ein Geheimnis von außen (%s in %s)", s.Name, svc)
		}
	}
	// oidc
	if fmt.Sprint(b.OIDC) != fmt.Sprint(a.OIDC) && (b.OIDC != nil || a.OIDC != nil) {
		say("ändert die Anmeldung über OIDC für %s", svc)
	}
	// data: removed from the state or from the backup
	bdata := map[string]*bool{}
	for _, d := range b.Data {
		bdata[d.Path] = d.Backup
	}
	for _, d := range a.Data {
		old, had := bdata[d.Path]
		if d.Was != "" && !had { // laib#1021: apply moves the old place's data here
			say("übernimmt die Daten aus %s nach %s (%s)", d.Was, d.Path, svc)
		}
		wasBacked := !had || old == nil || *old
		if existed && had && wasBacked && d.Backup != nil && !*d.Backup {
			say("nimmt %s von %s aus der Sicherung", d.Path, svc)
		}
		delete(bdata, d.Path)
	}
	for p := range bdata {
		say("entfernt den Datenpfad %s von %s (nicht mehr gesichert)", p, svc)
	}
	r.ports(svc, b, a)
	if !b.HostNetwork && a.HostNetwork {
		say("%s läuft im Netz der Box (hostNetwork)", svc)
	}
	if !b.GPU && a.GPU {
		say("%s nimmt die GPU", svc)
	}
	if existed && strings.Join(b.Provides, ",") != strings.Join(a.Provides, ",") {
		say("ändert, wofür %s zuständig ist (provides)", svc)
	}
}

// values: a `!secret` the service does not own is a human's call.
func (r *Result) values(svc string, ast *state.State, b, a *state.Service, existed bool) {
	owned := map[string]bool{}
	for _, s := range a.Contract.Secrets {
		owned[s.Name] = true
	}
	if a.Contract.OIDC != nil {
		owned[state.OIDCSecretName(a.Contract.OIDC.ClientID)] = true
	}
	if ast.Box.Model.KeySecret != "" {
		owned[ast.Box.Model.KeySecret] = true
	}
	for k, v := range a.Values {
		if v.Secret == "" || owned[v.Secret] {
			continue
		}
		if existed {
			if old, ok := b.Values[k]; ok && old.Secret == v.Secret {
				continue // was there before: not this change's doing
			}
		}
		r.Human = append(r.Human, fmt.Sprintf("%s nutzt das Geheimnis %s, das ihm nicht gehört (values.yml %s)", svc, v.Secret, k))
	}
}

var restrictive = map[string]bool{"ReadOnly": true, "DropCapability": true, "NoNewPrivileges": true, "ReadOnlyTmpfs": true, "SecurityLabelNested": true}

// harmless keys per section: added or changed values stay with the dial
var harmless = map[string]map[string]bool{
	"Unit":    set("Description", "After", "Before", "Wants", "Requires", "Requisite", "BindsTo", "PartOf", "Documentation", "StartLimitIntervalSec", "StartLimitBurst", "ConditionPathExists"),
	"Install": set("WantedBy", "RequiredBy", "Also", "Alias"),
	"Service": set("Restart", "RestartSec", "TimeoutStartSec", "TimeoutStopSec", "TimeoutSec", "KillMode", "KillSignal", "StandardOutput", "StandardError", "SyslogIdentifier", "Type", "Delegate", "OOMScoreAdjust"),
	"Container": set("Environment", "Label", "AutoUpdate", "Notify", "Timezone", "WorkingDir", "HealthInterval", "HealthRetries", "HealthStartPeriod", "HealthTimeout", "HealthOnFailure", "HealthStartupInterval", "HealthStartupRetries", "HealthStartupSuccess", "HealthStartupTimeout", "HealthMaxLogCount", "HealthMaxLogSize",
		"Pull", "StopTimeout", "StopSignal", "Tmpfs", "ContainerName", "HostName", "IP", "IP6", "DNS", "DNSOption", "DNSSearch", "Retry", "RetryTime", "ReloadSignal", "RunInit", "ShmSize", "PidsLimit", "Pod", "Memory", "ExposeHostPort"),
	"Pod":     set("PodName", "Label", "DNS", "DNSOption", "DNSSearch", "AddHost", "HostName", "IP", "IP6", "ShmSize", "ServiceName"),
	"Volume":  set("Label", "VolumeName", "User", "Group", "Copy", "Type"),
	"Network": set("Label", "NetworkName", "Subnet", "Gateway", "IPRange", "Internal", "IPv6", "DisableDNS", "DNS"),
}

func set(keys ...string) map[string]bool {
	m := map[string]bool{}
	for _, k := range keys {
		m[k] = true
	}
	return m
}

var commandKeys = set("ExecStart", "ExecStartPre", "ExecStartPost", "ExecStop", "ExecStopPost", "ExecReload", "ExecCondition")

// commandInside: what runs in the container; a running service's changes by a person's yes.
var commandInside = set("Exec", "Entrypoint", "HealthCmd", "HealthStartupCmd", "ReloadCmd")

// ownMatter: a secret of the service's own, or what a new service runs (its card names its image).
func ownMatter(svc string, e entry, running bool) bool {
	return e.Key == "Secret" && strings.HasPrefix(e.Value, "laib."+svc+".") || commandInside[e.Key] && !running
}

var privilegeKeys = set("PodmanArgs", "GlobalArgs", "AddCapability", "AddDevice", "SecurityLabelDisable", "SecurityLabelType", "SecurityLabelLevel", "SecurityLabelFileType", "SeccompProfile", "UserNS", "Sysctl", "Mask", "Unmask", "Ulimit", "CgroupsMode", "User", "Group", "GIDMap", "UIDMap", "SubGIDMap", "SubUIDMap", "Rootfs", "EnvironmentHost", "EnvironmentFile", "ContainersConfModule", "Module", "Driver", "Device", "Options", "Yaml", "KubeDownForce")

// units judges the entries added to and removed from one rendered unit.
// auto: the unit carries AutoUpdate=registry, no data a new image migrates (#528).
func (r *Result) units(svc, key string, st *state.State, added, removed []entry, existedUnit, existedService, auto bool) {
	say := func(format string, x ...any) { r.Human = append(r.Human, fmt.Sprintf(format, x...)) }
	unit := strings.TrimPrefix(key, "quadlet/")
	var dataDirs []string
	if s, ok := st.Services[svc]; ok {
		for _, d := range s.Contract.Data {
			dataDirs = append(dataDirs, strings.ReplaceAll(d.Path, "${DATA_DIR}", st.Box.DataDir))
		}
	}
	oldImage := ""
	for _, e := range removed {
		if e.Key == "Image" {
			oldImage = e.Value
		}
		if restrictive[e.Key] {
			say("nimmt eine Einschränkung weg: %s=%s in %s", e.Key, e.Value, unit)
		}
	}
	for _, e := range added {
		switch {
		case commandKeys[e.Key]:
			say("führt einen Befehl direkt auf der Box aus (%s in %s)", e.Key, unit)
		case e.Section == "Service", e.Section == "Unit", e.Section == "Install":
			if !harmless[e.Section][e.Key] {
				r.unjudged = append(r.unjudged, [2]string{unit, fmt.Sprintf("ändert %s=%s in %s, was Laib nicht einschätzen kann", e.Key, e.Value, unit)})
			}
		case e.Key == "Image":
			if existedUnit && imageRepo(e.Value) != imageRepo(oldImage) {
				say("startet ein anderes Programm in %s (%s statt %s)", svc, e.Value, oldImage)
			} else if existedUnit {
				r.newImage(svc, oldImage, e.Value, auto)
			} else if !existedUnit && existedService {
				say("startet ein neues Programm in %s (%s)", svc, e.Value)
			}
		case e.Key == "Volume":
			src, _, _ := strings.Cut(e.Value, ":")
			if strings.HasPrefix(src, "/") || strings.HasPrefix(src, "%") || strings.HasPrefix(src, "~") || strings.HasPrefix(src, ".") {
				inData := false
				for _, d := range dataDirs {
					if src == d || strings.HasPrefix(src, strings.TrimSuffix(d, "/")+"/") {
						inData = true
					}
				}
				if !inData {
					say("Zugriff auf den Ordner %s der Box aus %s", src, unit)
				}
			}
		case e.Key == "Mount":
			say("Zugriff auf einen Ordner der Box (Mount=%s in %s)", e.Value, unit)
		case e.Key == "PublishPort":
			if ip, port := publishHost(e.Value); !loopback(ip) {
				say("öffnet den Port %s von %s für andere Rechner (%s)", port, svc, e.Value)
			}
		case e.Key == "Network":
			if e.Value == "host" {
				say("%s läuft im Netz der Box (Network=host in %s)", svc, unit)
			} else if !strings.HasSuffix(e.Value, ".network") {
				say("ändert das Netz von %s (Network=%s)", svc, e.Value)
			}
		case privilegeKeys[e.Key]:
			say("gibt %s Sonderrechte (%s=%s in %s)", svc, e.Key, e.Value, unit)
		case restrictive[e.Key], ownMatter(svc, e, existedService):
			// a restriction added: fine
		case harmless[e.Section][e.Key]:
			// fine
		default:
			r.unjudged = append(r.unjudged, [2]string{unit, fmt.Sprintf("ändert %s=%s in %s, was Laib nicht einschätzen kann", e.Key, e.Value, unit)})
		}
	}
}

// group tells the lines Laib cannot judge as one reason per file, with
// their count (#661): a script of 107 changed lines is one reason, not 107.
// A single line stays that line. Either way it replaces the file's "nicht
// kennt", which names the same file with less. The lines go to Lines.
func (r *Result) group() {
	byFile := map[string][]string{}
	for _, u := range r.unjudged {
		byFile[u[0]] = append(byFile[u[0]], u[1])
	}
	for _, f := range slices.Sorted(maps.Keys(byFile)) {
		lines := byFile[f]
		r.Human = slices.DeleteFunc(r.Human, func(h string) bool { return h == "ändert eine Datei, die Laib nicht kennt: services/"+f })
		if len(lines) == 1 {
			r.Human = append(r.Human, lines[0])
			continue
		}
		what := "eine Datei, die"
		switch {
		case knownUnit(f):
			what = "eine Unit, die"
		case strings.HasSuffix(f, ".py"), strings.HasSuffix(f, ".sh"):
			what = "ein Skript, das"
		}
		r.Human = append(r.Human, fmt.Sprintf("ändert %d Zeilen in %s (%s Laib nicht einschätzen kann)", len(lines), f, what))
		r.Lines = append(r.Lines, lines...)
	}
}

// weight orders the reasons (#661): what matters on its own first — a
// secret from outside, a host unit, a public route or no login, a host
// folder, policy.yml — then the others, then what Laib cannot judge.
func weight(reason string) int {
	for i, marks := range [][]string{
		{"Geheimnis von außen", "Laib-Schlüssel"},
		{"(Host-Unit)", "direkt auf der Box aus"},
		{"aus dem Internet erreichbar", "ohne Anmeldung", "schwächt die Anmeldung"},
		{"Zugriff auf den Ordner", "Zugriff auf einen Ordner"},
		{"(policy.yml)"},
	} {
		if slices.ContainsFunc(marks, func(m string) bool { return strings.Contains(reason, m) }) {
			return i
		}
	}
	if strings.Contains(reason, "Laib nicht einschätzen kann") {
		return 6
	}
	return 5
}

// keyUnion lists the keys of both maps, sorted, each once.
func keyUnion[V any](a, b map[string]V) []string {
	keys := slices.AppendSeq(slices.Collect(maps.Keys(a)), maps.Keys(b))
	slices.Sort(keys)
	return slices.Compact(keys)
}
