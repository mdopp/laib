package proposal

import (
	"cmp"
	"context"
	"errors"
	"fmt"
	"io/fs"
	"maps"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"regexp"
	"slices"
	"strings"
	"time"

	"gopkg.in/yaml.v3"

	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

// Edit is one change an agent asks for without file access (issue #11).
type Edit struct {
	Patch  string            // unified diff against the repo root
	Set    map[string]string // "services/x/values.yml:KEY" → value (or "!secret NAME")
	Add    *AddService
	Update *UpdateService        // replace a service's template files, keep values.yml and add the new keys (#14, #215)
	Grant  []Grant               // verbs or path grants added to a hand's policy.yml line (laib propose --grant, #575)
	At     map[string]*yaml.Node // "box.yml:people.mama.signal" → its value, nil removes it (state.WithPath, #598)
	Files  map[string][]byte     // whole files under skills/, written as given: a box skill's folder (ADR 0039 §7)
	Own    bool                  // laib wrote it, no hand: only then may it bring what an approval runs or opens (ordered)
}

// UpdateService refreshes services/<name> from a newer template folder.
type UpdateService struct {
	Name     string
	From     string // the template's name, to find it again on approve (#637)
	Template fs.FS
}

// Grant adds verbs (or, Paths, path grants) to one hand (policy.Grant).
type Grant struct {
	Hand  string   `json:"hand"`
	Paths bool     `json:"paths,omitempty"`
	Items []string `json:"items"`
}

// Verdict is what the judge says about a change (internal/review).
type Verdict struct {
	Human   []string // why only a human may allow it, in plain German; empty = the dial decides
	Mints   []string // hands a newly declared secret mints a Laib token for
	Added   []string // services the change adds
	Removed []string // services the change takes off the box
	Facts   []string // plain facts for the decision card (#58): where a new service is reachable …
	// Ask and Snapshot (#528): a change to a service with data a new image
	// or setting may migrate — a person decides, not the dial (a warning),
	// and laib snapshots these services before the approved change applies.
	Ask      []string
	Snapshot []string
	Changes  []Change // what the change does to hands, rules and values, before → after, for the card (#616)
	Lines    []string // the single lines Human tells grouped by file (#661)
	// Settings: values changed that the template does not leave free; a
	// person's call unless they came with a template update
	Settings []string
}

// Judge reads the change — a checkout of main and one of the change — and
// says what only a human may allow. It may refuse the proposal outright
// (an error: nothing is kept), e.g. a token stronger than the proposer.
type Judge func(base, changed string) (Verdict, error)

// classOf is the class the dial is keyed by: human when the judge says so,
// new-service when a service is added (whatever the edit's shape), else the
// edit's shape.
func classOf(kind string, v Verdict) string {
	switch {
	case len(v.Human) > 0:
		return "human"
	case len(v.Added) > 0:
		return "new-service"
	}
	return kind
}

// Class names the shape of the edit (the proposal's Kind).
func (e Edit) Class() string {
	switch {
	case e.Add != nil:
		return "new-service"
	case e.Update != nil:
		return "template-update"
	case e.Patch != "":
		return "patch"
	case len(e.Set) > 0 || len(e.At) > 0:
		return "values"
	}
	return "tree"
}

// AddService copies a template folder into services/<name>.
type AddService struct {
	Name     string
	Template fs.FS // the template folder as a file system
	Values   map[string]string
	Person   string // a per-person template's person (#986): Name is <template>-<person>
	offset   int
}

// CreateFromEdit applies the edit in a temporary worktree on a new branch,
// validates the result with the state loader, lets the judge read it
// against main, commits and records the inbox entry with the edit's intent
// (#637). The main checkout is never touched, so a bad patch leaves nothing
// behind. The judge is injected so this package stays free of render and review.
func CreateFromEdit(ctx context.Context, repo, inbox, actor, reason string, e Edit, judge Judge) (*Proposal, error) {
	ctx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 10*time.Minute) // a client gone cancels no git step half-way (#1308)
	defer cancel()
	if err := CommitDirty(ctx, repo, actor); err != nil {
		return nil, err
	}
	id, err := claim(ctx, repo, inbox)
	if err != nil {
		return nil, err
	}
	branch := fmt.Sprintf("proposal/%d", id)
	wt, drop, err := Checkout(ctx, repo, "main", "-b", branch)
	if err != nil {
		return nil, err
	}
	fail := func(err error) (*Proposal, error) {
		drop()
		git(ctx, repo, "branch", "-q", "-D", branch)
		return nil, err
	}
	p, err := prepare(ctx, repo, wt, e, judge)
	if err == nil {
		p.Runs, err = ordered(wt, p.Files, e.Own)
	}
	if err != nil {
		return fail(err)
	}
	if e.Update != nil && !slices.ContainsFunc(p.Files, func(f string) bool { // only news (#698) or names (#785): nothing runs differently, bookkeeping on main
		dir := "services/" + e.Update.Name
		return f != dir+"/"+NewsFile && !strings.HasPrefix(f, dir+"/"+state.BaseDir+"/") && (f != dir+"/laib.yml" || !onlyNames(repo, wt, f))
	}) {
		dir := filepath.Join("services", e.Update.Name)
		for _, f := range []string{NewsFile, "laib.yml", filepath.Join(state.BaseDir, NewsFile), filepath.Join(state.BaseDir, "laib.yml")} {
			b, err := os.ReadFile(filepath.Join(wt, dir, f))
			if err == nil {
				err = os.WriteFile(filepath.Join(repo, dir, f), b, 0o644)
			}
			if err != nil && !os.IsNotExist(err) {
				return fail(err)
			}
		}
		if err := CommitPath(ctx, repo, dir, "news and names of template "+e.Update.From+" for "+e.Update.Name+", taken over (#698, #785)", actor); err != nil {
			return fail(err)
		}
		return fail(errors.New("nothing to propose: only the template's news or names, taken over"))
	}
	if e.Update != nil && !slices.ContainsFunc(p.Files, func(f string) bool { return !inert(repo, wt, "services/"+e.Update.Name+"/", f) }) {
		return fail(ErrInert) // only comments: the box keeps its copy, nothing restarts (#1239)
	}
	if _, err := git(ctx, wt, "commit", "-q", "-m", "proposal: "+reason, "--author", actor+" <"+actor+"@laib>"); err != nil {
		return fail(err)
	}
	p.ID, p.Actor, p.Reason, p.Branch, p.Tier, p.Status, p.Created = id, actor, reason, branch, "apply", "open", now()
	p.Probe = IsProbe(ctx)
	p.Intent = intentOf(repo, e)
	if err := Save(inbox, p); err != nil {
		return fail(err) // no inbox entry, no branch (#1308)
	}
	drop() // after the entry: a branch still checked out is no orphan
	return p, nil
}

// prepare applies the edit in the worktree wt, checks that the result
// loads, lets the judge read it against main (repo) and stages it: the
// proposal as the owner sees it, without its number. Approve runs the same
// steps again on the current main (#637).
func prepare(ctx context.Context, repo, wt string, e Edit, judge Judge) (*Proposal, error) {
	if e.Patch != "" {
		if err := applyPatch(ctx, wt, e.Patch); err != nil {
			return nil, err
		}
	}
	for _, g := range e.Grant {
		add := func(text []byte) ([]byte, error) { return applyGrant(text, g) }
		if err := change(wt, "policy.yml", 0o644, add); err != nil {
			return nil, err
		}
	}
	if err := writeFiles(wt, e); err != nil {
		return nil, err
	}
	if e.Add != nil {
		if err := addService(wt, e.Add); err != nil {
			return nil, err
		}
		if err := wireBox(wt, e.Add.Name); err != nil {
			return nil, err
		}
	}
	var updateWarnings, news []string
	if e.Update != nil {
		was, _ := os.ReadFile(filepath.Join(wt, "services", e.Update.Name, NewsFile))
		now, _ := fs.ReadFile(e.Update.Template, NewsFile)
		news = newsSince(was, now)
		var err error
		if updateWarnings, err = updateService(wt, e.Update); err != nil {
			return nil, err
		}
	}
	proposed, err := state.Load(wt)
	if err != nil {
		return nil, fmt.Errorf("the proposed state does not load:\n%w", err)
	}
	for i := range news {
		news[i] = strings.ReplaceAll(news[i], "${ASSISTANT}", proposed.Box.Assistant)
	}
	var verdict Verdict
	if judge != nil {
		if verdict, err = judge(repo, wt); err != nil {
			return nil, err
		}
	}
	if _, err := git(ctx, wt, "add", "-A"); err != nil {
		return nil, err
	}
	status, _ := git(ctx, wt, "status", "--porcelain")
	// only the base copies (#511): the service is as the template has it, and that alone
	// is no proposal; the base is recorded with the next real change
	onlyBase := e.Update != nil && !slices.ContainsFunc(strings.Split(strings.TrimSpace(status), "\n"), func(l string) bool {
		return !strings.Contains(l, "services/"+e.Update.Name+"/"+state.BaseDir+"/")
	})
	if strings.TrimSpace(status) == "" || onlyBase {
		return nil, errors.New("nothing to propose: the edit changes nothing")
	}
	p := judged(e.Class(), verdict, status)
	p.News, p.Snapshot = news, verdict.Snapshot
	p.Warnings = slices.Concat(ownWarnings(repo, proposed.Warnings, append(servicesOf(p), p.Adds...)), updateWarnings, verdict.Ask)
	return p, nil
}

// ordered are the commands p's approval runs, or opens the door for, as its
// files name them. Only laib writes those files: of one a hand wrote, the
// card could not say what the yes does.
func ordered(wt string, files []string, own bool) (cmds []string, err error) {
	for _, f := range files {
		if dir, _, _ := strings.Cut(strings.Trim(f, `"`), "/"); dir != "repairs" && dir != "einblicke" && dir != "versuche" {
			continue
		}
		if !own {
			return nil, fmt.Errorf("%s schreibt nur Laib selbst: eine Reparatur schlägt laib repair vor, einen Einblick erbittet laib look", f)
		}
		b, err := os.ReadFile(filepath.Join(wt, f))
		if err != nil {
			return nil, err
		}
		lines := strings.Split(strings.TrimSpace(string(b)), "\n")
		cmds = append(cmds, lines[len(lines)-1])
	}
	return cmds, nil
}

// applyGrant adds one Grant to policy.yml's text; a verb the hand has already
// is the intent done by someone else (#637), not a second entry.
func applyGrant(text []byte, g Grant) ([]byte, error) {
	var pol state.Policy
	if err := yaml.Unmarshal(text, &pol); err != nil {
		return nil, fmt.Errorf("policy.yml: %w", err)
	}
	have := pol.Hands[g.Hand].Verbs
	if g.Paths {
		have = pol.Hands[g.Hand].Paths
	}
	for _, item := range g.Items {
		if slices.Contains(have, item) {
			return nil, intentConflict(fmt.Sprintf("%s darf %s schon", g.Hand, item))
		}
	}
	return policy.Grant(text, g.Hand, g.Paths, g.Items...)
}

// ownWarnings: the state's warnings this change brings, or that name a
// service it touches (#616). A warning the box had before and that is
// about other services (a second service for one purpose elsewhere) is
// the box's, shown on the status page — not on every card, and not a
// reason to keep each later proposal from the dial.
func ownWarnings(repo string, warnings, touched []string) []string {
	before, err := state.Load(repo)
	if err != nil {
		return warnings
	}
	return slices.DeleteFunc(slices.Clone(warnings), func(w string) bool {
		return slices.Contains(before.Warnings, w) && !slices.ContainsFunc(touched, func(s string) bool { return mentions(w, s) })
	})
}

// scalar is a value as --set gives it: a string, or "!secret NAME" a tagged node.
func scalar(val string) *yaml.Node {
	if name, ok := strings.CutPrefix(val, "!secret "); ok {
		return &yaml.Node{Kind: yaml.ScalarNode, Value: name, Tag: "!secret"}
	}
	return &yaml.Node{Kind: yaml.ScalarNode, Value: val, Tag: "!!str"}
}

// setAt sets the value at a dotted path of one file as state.WithPath does
// (#598); a missing file starts empty.
func setAt(wt, file, at string, v *yaml.Node) error {
	return change(wt, file, 0o644, func(b []byte) ([]byte, error) { return state.WithPath(b, filepath.Base(file), at, v) })
}

// change is the one way a proposal writes: edit gets the file rel as the
// worktree wt has it (nil when missing) and gives its new text, nil to leave
// it. rel stays inside wt (os.Root), runs through no symlink and is not
// Git's own.
func change(wt, rel string, mode fs.FileMode, edit func([]byte) ([]byte, error)) error {
	root, err := os.OpenRoot(wt)
	if err != nil {
		return err
	}
	defer root.Close()
	at := ""
	for _, part := range strings.Split(filepath.Clean(rel), "/") {
		at = filepath.Join(at, part)
		if fi, err := root.Lstat(at); strings.EqualFold(part, ".git") || part == ".." || err == nil && fi.Mode()&fs.ModeSymlink != 0 {
			return fmt.Errorf("%s: a proposal writes only files of the state repo", rel)
		}
	}
	old, err := root.ReadFile(rel)
	if err != nil && !errors.Is(err, fs.ErrNotExist) {
		return err
	}
	b, err := edit(old)
	if err != nil || b == nil {
		return err
	}
	if err := root.MkdirAll(filepath.Dir(rel), 0o755); err != nil {
		return err
	}
	return root.WriteFile(rel, b, mode)
}

// put is change with the whole text.
func put(wt, rel string, b []byte, mode fs.FileMode) error {
	return change(wt, rel, mode, func([]byte) ([]byte, error) { return b, nil })
}

// applyPatch applies a unified diff in wt. It brings plain files only: a
// symlink or a submodule would have the loader read outside the repo.
func applyPatch(ctx context.Context, wt, patch string) error {
	if out, err := git(sysd.WithStdin(ctx, patch), wt, "apply", "--index", "--unidiff-zero", "--whitespace=nowarn", "-"); err != nil {
		return fmt.Errorf("patch does not apply: %s", out)
	}
	raw, err := git(ctx, wt, "diff", "--cached", "--raw", "--no-renames", "HEAD")
	if noFile.MatchString(raw) {
		err = errors.New("a patch brings plain files only, no symlink and no submodule")
	}
	return err
}

// noFile is a line of git diff --raw whose new mode is a symlink's or a submodule's.
var noFile = regexp.MustCompile(`(?m)^:\d+ 1[26]0000 `)

// addService copies the template files into services/<name>, writes
// values.yml from values.example.yml plus the given values, and sets the
// contract's name to the service name.
func addService(wt string, a *AddService) error {
	if !state.NameRe.MatchString(a.Name) {
		return fmt.Errorf("%q is no service name (%s)", a.Name, state.NameRe)
	}
	dst := "services/" + a.Name
	if _, err := os.Stat(filepath.Join(wt, dst)); err == nil {
		return fmt.Errorf("services/%s exists", a.Name)
	}
	entries, err := fs.ReadDir(a.Template, ".")
	if err != nil {
		return err
	}
	var tpl state.Contract
	b, _ := fs.ReadFile(a.Template, "laib.yml")
	if err := yaml.Unmarshal(b, &tpl); err != nil {
		return fmt.Errorf("the template's laib.yml: %w", err)
	}
	switch offset := 0; {
	case tpl.PerPerson != (a.Person != ""):
		return fmt.Errorf("template %s: a per-person template is added with --person, and only it (#986)", tpl.Name)
	case a.Person != "":
		// the lowest offset no other instance of the template has: its host ports
		used := map[int]bool{}
		others, _ := filepath.Glob(filepath.Join(wt, "services", "*", "laib.yml"))
		for _, f := range others {
			var c state.Contract
			if state.ReadYAML(f, &c) == nil && c.Person != "" && c.Template.Name == tpl.Template.Name {
				used[c.PortOffset] = true
			}
		}
		for used[offset] {
			offset++
		}
		a.offset = offset
	}
	for _, e := range entries {
		if e.IsDir() {
			continue
		}
		b, err := fs.ReadFile(a.Template, e.Name())
		if err != nil {
			return err
		}
		name := e.Name()
		if name == "values.example.yml" {
			name = "values.yml"
		}
		if name == "laib.yml" {
			b = ContractOf(b, a.Name, a.Person, a.offset)
		}
		base := b
		if name == "values.yml" || name == "README.md" {
			base = nil
		}
		if err := install(wt, dst, name, base, b); err != nil {
			return err
		}
	}
	for k, v := range a.Values {
		if err := setAt(wt, dst+"/values.yml", k, scalar(v)); err != nil {
			return err
		}
	}
	return nil
}

// updateService brings every template file except values.example.yml to
// services/<name>, removes unit files the new template no longer ships, and
// keeps values.yml, adding the example's new keys (newValues). The
// contract's name line follows the service name. A file the owner changed
// on the box keeps that change (#511): the box's file, the template as it
// was copied in last (state.BaseDir) and the new template are merged three ways.
// Where that cannot be told or the two change the same lines, the template
// wins and the returned warning names the file.
func updateService(wt string, u *UpdateService) ([]string, error) {
	dst := filepath.Join(wt, "services", u.Name)
	if _, err := os.Stat(filepath.Join(dst, "laib.yml")); err != nil {
		return nil, fmt.Errorf("services/%s does not exist", u.Name)
	}
	entries, err := fs.ReadDir(u.Template, ".")
	if err != nil {
		return nil, err
	}
	var was state.Contract // a person's instance stays theirs (#986)
	state.ReadYAML(filepath.Join(dst, "laib.yml"), &was)
	var noBase, conflicts []string
	shipped := map[string]bool{}
	for _, e := range entries {
		if e.IsDir() || e.Name() == "values.example.yml" || e.Name() == "README.md" {
			continue
		}
		b, err := fs.ReadFile(u.Template, e.Name())
		if err != nil {
			return nil, err
		}
		if e.Name() == "laib.yml" {
			b = ContractOf(b, u.Name, was.Person, was.PortOffset)
		}
		file := b
		cur, curErr := os.ReadFile(filepath.Join(dst, e.Name()))
		base, baseErr := os.ReadFile(filepath.Join(dst, state.BaseDir, e.Name()))
		switch {
		case curErr != nil || string(cur) == string(b) || baseErr == nil && string(cur) == string(base):
		case baseErr != nil: // a service from before #511: nothing says which lines were the owner's
			noBase = append(noBase, e.Name())
		default:
			if merged, ok := merge3(cur, base, b); ok {
				file = merged
			} else {
				conflicts = append(conflicts, e.Name())
			}
		}
		if err := install(wt, "services/"+u.Name, e.Name(), b, file); err != nil {
			return nil, err
		}
		shipped[e.Name()] = true
	}
	if ex, err := fs.ReadFile(u.Template, "values.example.yml"); err == nil {
		var c state.Contract
		var declared map[string]string // the new contract's secrets, a former name (was:) to its new one; unknown: nil, nothing goes
		if b, err := fs.ReadFile(u.Template, "laib.yml"); err == nil && yaml.Unmarshal(b, &c) == nil {
			declared = map[string]string{}
			for _, s := range c.Secrets {
				declared[s.Name], declared[s.Was] = s.Name, cmp.Or(declared[s.Was], s.Name)
			}
			delete(declared, "")
			if c.OIDC != nil {
				declared[state.OIDCSecretName(c.OIDC.ClientID)] = state.OIDCSecretName(c.OIDC.ClientID)
			}
		}
		merge := func(have []byte) ([]byte, error) { return newValues(have, ex, declared) }
		if err := change(wt, "services/"+u.Name+"/values.yml", 0o644, merge); err != nil {
			return nil, err
		}
	}
	old, _ := os.ReadDir(dst)
	for _, e := range old {
		if e.IsDir() || e.Name() == "values.yml" || e.Name() == "laib.yml" || shipped[e.Name()] {
			continue
		}
		// a unit the template dropped goes, a host unit too: the lease moved into a container (ADR 0027)
		if dropped(dst, e.Name()) {
			os.Remove(filepath.Join(dst, e.Name()))
		}
	}
	bases, _ := os.ReadDir(filepath.Join(dst, state.BaseDir))
	for _, e := range bases {
		if !shipped[e.Name()] {
			os.Remove(filepath.Join(dst, state.BaseDir, e.Name()))
		}
	}
	var warn []string
	if len(noBase) > 0 {
		warn = append(warn, fmt.Sprintf("services/%s: %s weichen von der Vorlage ab, und Laib kennt den Stand der Vorlage von vorher nicht (vor #511). Die Vorlage gilt: prüfe im Diff, ob dabei eine Änderung des Besitzers verloren geht.", u.Name, strings.Join(noBase, ", ")))
	}
	if len(conflicts) > 0 {
		warn = append(warn, fmt.Sprintf("services/%s: in %s ändern die Box und die Vorlage dieselben Zeilen. Die Vorlage gilt: prüfe im Diff, ob dabei eine Änderung des Besitzers verloren geht.", u.Name, strings.Join(conflicts, ", ")))
	}
	return warn, nil
}

// ContractOf is a template's laib.yml as the service's: its name line
// "name: <template>" is the service's, and a person's instance (#986)
// gets its person and port offset after it.
func ContractOf(b []byte, name, person string, offset int) []byte {
	lines := strings.Split(string(b), "\n")
	for i, l := range lines {
		if strings.HasPrefix(l, "name: ") {
			lines[i] = "name: " + name
			if person != "" {
				lines[i] += fmt.Sprintf("\nperson: %s\nportOffset: %d", person, offset)
			}
		}
	}
	return []byte(strings.Join(lines, "\n"))
}

// onlyNames: laib.yml in the worktree differs from main's only in its title
// or beschreibung lines, the Box page's name (#785).
func onlyNames(repo, wt, f string) bool {
	strip := func(root string) []string {
		b, _ := os.ReadFile(filepath.Join(root, f))
		return slices.DeleteFunc(strings.Split(string(b), "\n"), func(l string) bool {
			return strings.HasPrefix(l, "title:") || strings.HasPrefix(l, "beschreibung:")
		})
	}
	return slices.Equal(strip(repo), strip(wt))
}

// ErrInert: a template update that runs as before (#1239), only comments,
// blank lines, its README or its news changed. No card and no restart; the
// box keeps its copy until a change that runs differently brings them along.
var ErrInert = errors.New("nothing to propose: the template changes only comments, nothing runs differently")

// inert: the update's file f (in the service folder dir) runs as before. A
// unit (Quadlet or a host unit) without its comment and blank lines — `#`
// and `;` start one, systemd's rule — laib.yml as YAML, the news, README
// and base copies always; a hook, a script or any other file byte by byte.
func inert(repo, wt, dir, f string) bool {
	read := func(root string) []byte { b, _ := os.ReadFile(filepath.Join(root, f)); return b }
	name, _ := strings.CutPrefix(f, dir)
	switch filepath.Ext(name) {
	case ".container", ".pod", ".volume", ".network", ".kube", ".image", ".build", ".service", ".timer":
		if strings.HasPrefix(name, state.BaseDir+"/") {
			return true
		}
		code := func(b []byte) []string {
			return slices.DeleteFunc(strings.Split(strings.ReplaceAll(string(b), "\r", ""), "\n"), func(l string) bool {
				l = strings.TrimSpace(l)
				return l == "" || l[0] == '#' || l[0] == ';'
			})
		}
		return !strings.Contains(name, "/") && slices.EqualFunc(code(read(repo)), code(read(wt)), func(a, b string) bool { return strings.TrimSpace(a) == strings.TrimSpace(b) })
	}
	var a, b any
	return name == NewsFile || name == "README.md" || strings.HasPrefix(name, state.BaseDir+"/") ||
		name == "laib.yml" && yaml.Unmarshal(read(repo), &a) == nil && yaml.Unmarshal(read(wt), &b) == nil && reflect.DeepEqual(a, b)
}

// NewsFile is a template's news (#687): one German sentence per change for
// the household, newest first; # starts a comment. CI wants a new line with
// every change of a template (scripts/drift.sh).
const NewsFile = "news"

// newsSince: the entries of now that was, the box's copy, does not have.
func newsSince(was, now []byte) []string {
	have := strings.Split(string(was), "\n")
	for i := range have {
		have[i] = strings.TrimSpace(have[i])
	}
	var out []string
	for _, l := range strings.Split(string(now), "\n") {
		if l = strings.TrimSpace(l); l != "" && !strings.HasPrefix(l, "#") && !slices.Contains(have, l) {
			out = append(out, l)
		}
	}
	return out
}

// install writes a service's file and, beside it, the template it came from (base, #511; nil: none).
func install(wt, dir, name string, base, file []byte) error {
	mode := fs.FileMode(0o644)
	if isHook(name) {
		mode = 0o755
	}
	return errors.Join(put(wt, dir+"/"+state.BaseDir+"/"+name, base, 0o644), put(wt, dir+"/"+name, file, mode))
}

// merge3 merges base→theirs into cur, line by line (git merge-file); false
// when both changed the same lines.
func merge3(cur, base, theirs []byte) ([]byte, bool) {
	dir, err := os.MkdirTemp("", "laib-merge")
	if err != nil {
		return nil, false
	}
	defer os.RemoveAll(dir)
	args := []string{"merge-file", "-p"}
	for i, b := range [][]byte{cur, base, theirs} {
		args = append(args, filepath.Join(dir, []string{"box", "base", "template"}[i]))
		os.WriteFile(args[len(args)-1], b, 0o600)
	}
	out, err := exec.Command("git", args...).Output()
	return out, err == nil
}

// newValues is values.yml with each key the template's example has and
// values.yml lacks appended, as the example's line writes it (#215): a template
// update never leaves a new placeholder without a value, and what the
// operator set stays as it is, byte for byte. A key the example no longer
// has whose !secret the new contract does not declare goes (#696: the
// retired Discogs token): kept, the update would not load. So does an *IMAGE,
// or the updates follow an image nothing runs. Without declared (nil) nothing
// goes; another plain value never does. A !secret naming a
// secret's former name (was:) names the new one, or neither loads (laib#1021);
// under a key the example no longer has, it goes (archiv's old secret).
func newValues(have, example []byte, declared map[string]string) ([]byte, error) {
	var cur, ex yaml.Node
	if err := yaml.Unmarshal(have, &cur); err != nil {
		return nil, fmt.Errorf("values.yml: %w", err)
	}
	if err := yaml.Unmarshal(example, &ex); err != nil {
		return nil, fmt.Errorf("the template's values.example.yml: %w", err)
	}
	if len(ex.Content) == 0 {
		return nil, nil
	}
	known, inEx, m := map[string]bool{}, map[string]bool{}, ex.Content[0]
	for i := 0; i < len(m.Content); i += 2 {
		inEx[m.Content[i].Value] = true
	}
	stale, renamed, rows := []int(nil), false, strings.Split(string(have), "\n")
	if len(cur.Content) > 0 {
		for i := 0; i+1 < len(cur.Content[0].Content); i += 2 {
			k, v := cur.Content[0].Content[i], cur.Content[0].Content[i+1]
			known[k.Value] = true
			if to := declared[v.Value]; v.Tag == "!secret" && to != "" && to != v.Value && inEx[k.Value] {
				at := strings.Index(rows[v.Line-1], "!secret")
				rows[v.Line-1], renamed = rows[v.Line-1][:at]+strings.Replace(rows[v.Line-1][at:], v.Value, to, 1), true
			} else if !inEx[k.Value] && declared != nil && (v.Tag == "!secret" && to != v.Value || strings.HasSuffix(k.Value, "IMAGE")) {
				stale = append(stale, k.Line-1)
			}
		}
	}
	for _, i := range slices.Backward(stale) {
		rows = slices.Delete(rows, i, i+1)
	}
	have = []byte(strings.Join(rows, "\n"))
	lines := strings.Split(string(example), "\n")
	var add []byte
	for i := 0; i+1 < len(m.Content); i += 2 {
		if k, v := m.Content[i], m.Content[i+1]; !known[k.Value] {
			if v.Line != k.Line || v.Style&(yaml.LiteralStyle|yaml.FoldedStyle) != 0 {
				return nil, fmt.Errorf("the template's values.example.yml: %s is not one line", k.Value)
			}
			add = append(add, lines[k.Line-1]+"\n"...)
		}
	}
	if len(add) == 0 && len(stale) == 0 && !renamed {
		return nil, nil
	}
	if len(have) > 0 && have[len(have)-1] != '\n' && len(add) > 0 {
		have = append(have, '\n')
	}
	return append(have, add...), nil
}

// wireBox: a template that provides a platform role (proxy, sso, identity,
// dns, model) takes the role in box.yml when nobody holds it, and a
// hostNetwork template joins the carve-out list. Both are what a human
// would do by hand right after --add, and the order of the first
// installation (caddy, auth, adguard, whoami) needs them before validate.
func wireBox(wt, name string) error {
	var contract state.Contract
	var box struct {
		Roles       map[string]string `yaml:"roles"`
		HostNetwork []string          `yaml:"hostNetwork"`
	}
	err := errors.Join(state.ReadYAML(filepath.Join(wt, "services", name, "laib.yml"), &contract), state.ReadYAML(filepath.Join(wt, "box.yml"), &box))
	if err != nil {
		return err
	}
	for _, p := range contract.Provides {
		switch p {
		case "proxy", "sso", "identity", "dns", "model":
			if box.Roles[p] == "" && err == nil {
				err = setAt(wt, "box.yml", "roles."+p, &yaml.Node{Kind: yaml.ScalarNode, Value: name})
			}
		}
	}
	if err == nil && contract.HostNetwork && !slices.Contains(box.HostNetwork, name) {
		hn := &yaml.Node{Kind: yaml.SequenceNode, Style: yaml.FlowStyle}
		for _, s := range append(box.HostNetwork, name) {
			hn.Content = append(hn.Content, &yaml.Node{Kind: yaml.ScalarNode, Value: s})
		}
		err = setAt(wt, "box.yml", "hostNetwork", hn)
	}
	return err
}

// isHook: the template hooks apply runs (ADR 0004 amendment, #36). Both
// phases are executable in the state repo — only post-deploy was, and a
// pre-start copied 0644 was skipped in silence (PR #70's first VM run).
// dropped: a file an update removes from dir when the template no longer ships it:
// a unit, the post-deploy hook, a site's file (#1333), and what has a base, brought by the template.
func dropped(dir, name string) bool {
	switch filepath.Ext(name) {
	case ".container", ".pod", ".volume", ".network", ".kube", ".service", ".timer":
		return true
	}
	_, err := os.Stat(filepath.Join(dir, state.BaseDir, name))
	return err == nil || name == "post-deploy" || state.SiteFile(name)
}

func isHook(name string) bool { return name == "pre-start" || name == "post-deploy" }

// writeFiles: a box skill's folder as whole files (ADR 0039 §7), only
// under skills/; then each value of --path (#598) and --set at its place.
func writeFiles(wt string, e Edit) error {
	for f, b := range e.Files {
		if !filepath.IsLocal(f) || !strings.HasPrefix(filepath.ToSlash(f), "skills/") {
			return fmt.Errorf("%s: a proposal writes whole files only under skills/", f)
		}
		if err := put(wt, f, b, 0o644); err != nil {
			return err
		}
	}
	values := map[string]*yaml.Node{}
	maps.Copy(values, e.At)
	for key, val := range e.Set {
		values[key] = scalar(val)
	}
	for key, v := range values {
		file, at, ok := strings.Cut(key, ":")
		if !ok {
			return fmt.Errorf("--set and --path want file:key=VALUE, got %q", key)
		}
		if err := setAt(wt, file, at, v); err != nil {
			return err
		}
	}
	return nil
}
