// Package proposal is the unit of change for hands below the apply tier: a
// branch in the state repo plus an inbox entry (docs/INTERFACE.md, ADR 0001).
package proposal

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"sort"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/mdopp/laib/atomicfile"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/sysd"
)

// Proposal is one inbox entry, stored as inbox/<id>.json.
type Proposal struct {
	ID          int       `json:"id"`
	Actor       string    `json:"actor"`
	Reason      string    `json:"reason"`
	Branch      string    `json:"branch"`
	Tier        string    `json:"tier"`
	Status      string    `json:"status"` // open | approved | rejected | stale (#41: did not merge or did not validate)
	Created     time.Time `json:"created"`
	Decided     time.Time `json:"decided,omitempty"`
	DecidedBy   string    `json:"decidedBy,omitempty"`
	Files       []string  `json:"files"`
	Warnings    []string  `json:"warnings,omitempty"`    // e.g. a second service for one purpose
	Snapshot    []string  `json:"snapshot,omitempty"`    // services laib snapshots before it applies the approved change (#528)
	Class       string    `json:"class"`                 // what the dial is keyed by: values | new-service | template-update | patch | tree | human
	Kind        string    `json:"kind,omitempty"`        // the edit's shape: tree | values | new-service | template-update | patch
	Reasons     []string  `json:"reasons,omitempty"`     // why only a human may allow it (class human), plain German
	Mints       []string  `json:"mints,omitempty"`       // hands the change mints Laib tokens for
	Adds        []string  `json:"adds,omitempty"`        // services the change adds
	Removes     []string  `json:"removes,omitempty"`     // services the change takes off the box
	Facts       []string  `json:"facts,omitempty"`       // plain facts for the decision card (#58)
	Runs        []string  `json:"runs,omitempty"`        // the commands its approval runs or opens, read from its files (ordered)
	Changes     []Change  `json:"changes,omitempty"`     // what it changes, before → after, for the card's words (#616)
	Lines       []string  `json:"lines,omitempty"`       // the single lines Reasons tells grouped by file (#661)
	News        []string  `json:"news,omitempty"`        // a template update: what it brings the household, the template's news the box lacks (#687)
	StaleReason string    `json:"staleReason,omitempty"` // why it is stale: the conflict or the validation error (#41)
	Intent      *Intent   `json:"intent,omitempty"`      // the structured edit, computed again when the branch no longer merges (#637)
	Recomputed  bool      `json:"recomputed,omitempty"`  // approved as computed again on the current main (#637)
	Refiled     int       `json:"refiled,omitempty"`     // stale because the recomputed content differs; filed fresh as this one (#637)
	Karte       string    `json:"karte,omitempty"`       // one card for several (#1239): the box's template updates, "Laib 2.31.0"; decided together (Fold)
	Routine     string    `json:"routine,omitempty"`     // ADR 0037: normal | sicherheit, the Operator's word; set only when laib let it apply itself
	Anchor
	// what came of it (#544), recorded by laib, never by the proposer:
	// waiting (approved, no run has applied it yet, #609) | effective |
	// no-effect | rolled-back | rejected | later | applied
	Outcome      string    `json:"outcome,omitempty"`
	Merge        string    `json:"merge,omitempty"`        // the approve merge on main (#609)
	Batch        string    `json:"batch,omitempty"`        // the run that applied it, as the state's commit range (#609)
	RejectReason string    `json:"rejectReason,omitempty"` // the owner's short reason for a no
	Settled      time.Time `json:"settled,omitempty"`
	Step         string    `json:"step,omitempty"`    // what the run that carries it does now, for the Inbox (#686)
	Because      string    `json:"because,omitempty"` // why that run took it back, in the owner's words (#686)
	Ursache      string    `json:"ursache,omitempty"` // the Operator's reading of that run's cause, plain German (laib note --karten)
	Spaeter      []int     `json:"spaeter,omitempty"` // its „Zurücknehmen“ conflicts with these later cards (owner 2026-12-05): the Inbox offers to take them back too
	// a choice card (ADR 0036): the ways on, each a proposal of its own, and laib's pick; a red
	// run with data (#853) offers two: the snapshot back, its change on again with the data as they are
	Wahl       []Weg  `json:"wahl,omitempty"`
	Empfehlung string `json:"empfehlung,omitempty"`
	// what it waits for (#1194): vorschlag:N, version:X.Y.Z, schluessel:NAME,
	// aufgabe:N; Freigabe is who approved it while it waited (inbox.Release)
	WartetAuf []string `json:"wartetAuf,omitempty"`
	Freigabe  string   `json:"freigabe,omitempty"`
	// a new page from a pull request (#1332): <registry>#<n> and the head the
	// card shows; the approve merges exactly that head, a no closes it
	PR     string `json:"pr,omitempty"`
	PRHead string `json:"prHead,omitempty"`
	// Probe: made during a trial (ADR 0039 §6, Homes' „Ausprobieren“): shown,
	// never approved or applied — ApproveChecked refuses it, only a no ends it
	Probe bool `json:"probe,omitempty"`
}

// Weg is one way of a choice card (ADR 0036): its label, what follows from it, the proposal whose approval is the choice.
type Weg struct {
	Label     string `json:"label"`
	Folge     string `json:"folge,omitempty"`
	Vorschlag int    `json:"vorschlag"`
}

// WayOf is the choice card p is a way of (ADR 0036), not p itself, or nil.
func WayOf(all []*Proposal, p *Proposal) *Proposal {
	for _, h := range all {
		if h.ID != p.ID && slices.ContainsFunc(h.Wahl, func(w Weg) bool { return w.Vorschlag == p.ID }) {
			return h
		}
	}
	return nil
}

// Anchor is what a proposal answers (#544): the diag finding it should make
// go away ("<probe> <service>"), its evidence, how it is undone, and the
// outside sources it rests on. A source makes it class human.
type Anchor struct {
	Finding  string   `json:"finding,omitempty"`
	Evidence string   `json:"evidence,omitempty"`
	Undo     string   `json:"undo,omitempty"`
	Does     string   `json:"does,omitempty"` // a repair's: what it does, the card's headline (#746)
	Wish     string   `json:"wish,omitempty"` // a wish's text in full, the card's body (#896): the file is on the proposal's branch only
	Sources  []string `json:"sources,omitempty"`
	// an image's changelog as the box's model summarized it, by
	// "<service>/<KEY>" (ADR 0034): untrusted text, one line, capped
	Notes map[string]string `json:"notes,omitempty"`
}

// Anchored records what p answers (#544). A proposal that rests on an
// outside source is class human: what the web says, a person checks.
func (p *Proposal) Anchored(a Anchor) {
	p.Anchor = a
	if len(a.Sources) > 0 {
		p.Class = "human"
		p.Reasons = append(p.Reasons, "stützt sich auf eine Quelle aus dem Netz: "+strings.Join(a.Sources, ", "))
	}
}

// Window is how long an approved proposal's finding has to go away (#544).
const Window = 2 * time.Hour

// Later: a no that only means "not now" (#544) — free, never counted
// against the proposer.
func Later(reason string) bool {
	r := strings.ToLower(strings.Trim(strings.TrimSpace(reason), ".!"))
	return r == "nicht jetzt" || r == "später" || r == "spaeter"
}

// Settle records what came of every approved proposal not yet settled
// (#544): its finding gone from diag is effective, still there Window after
// the approval is no effect; one without a finding is applied, nothing to
// measure. present says whether diag shows a finding now. It returns the
// proposals it measured, for the journal.
func Settle(inbox string, present func(finding string) bool, now time.Time) []*Proposal {
	all, _ := List(inbox, false)
	var out []*Proposal
	for _, p := range all {
		if p.Status != "approved" || p.Outcome != "" {
			continue
		}
		switch {
		case p.Finding == "":
			p.Outcome = "applied"
		case !present(p.Finding):
			p.Outcome = "effective"
		case now.Sub(p.Decided) > Window:
			p.Outcome = "no-effect"
		default:
			continue
		}
		p.Settled = now
		if Save(inbox, p) == nil && p.Finding != "" {
			out = append(out, p)
		}
	}
	return out
}

// Waiting are the approved proposals no run has applied yet (#609), oldest first.
func Waiting(inbox string) []*Proposal {
	all, _ := List(inbox, false)
	all = slices.DeleteFunc(all, func(p *Proposal) bool { return p.Status != "approved" || p.Outcome != "waiting" })
	slices.Reverse(all)
	return all
}

// wish: a proposal that only adds a wish for the Werkstatt (#896).
func (p *Proposal) wish() bool {
	return p.Boxless() && !slices.ContainsFunc(p.Files, func(f string) bool { return !strings.HasPrefix(f, "wishes/") })
}

// Boxless: wishes, repairs, Einblicke and more tries change nothing on the box; no run carries them.
func (p *Proposal) Boxless() bool {
	return len(p.Files) > 0 && !slices.ContainsFunc(p.Files, func(f string) bool {
		return !strings.HasPrefix(f, "wishes/") && !strings.HasPrefix(f, "repairs/") && !strings.HasPrefix(f, "einblicke/") && !strings.HasPrefix(f, "versuche/")
	})
}

// LockRepo serialises what moves main (#609): an approve's merge, a
// rollback's revert, apply's commits. It is short, so it waits; it is not
// the box's apply lock, which an approve no longer takes.
func LockRepo(repo string) func() {
	f, err := os.OpenFile(repo+".lock", os.O_CREATE|os.O_RDWR, 0o644)
	if err != nil {
		return func() {} // no lock file, no repo: git itself fails next
	}
	syscall.Flock(int(f.Fd()), syscall.LOCK_EX)
	return func() { f.Close() }
}

// ErrOwnProposal: a hand never approves its own proposal (ADR 0006).
var ErrOwnProposal = errors.New("a hand cannot approve its own proposal")

// ErrDone: main holds the change already, someone else brought it: no failure.
var ErrDone = errors.New("schon erledigt, das steht schon so")

// ErrProbe: a trial's proposal is never approved (ADR 0039 §6).
var ErrProbe = errors.New("eine Probe aus einem Ausprobieren ändert nichts und kann nicht freigegeben werden; nur Ablehnen geht")

type probeKey struct{}

// WithProbe marks ctx as a trial's call (X-Laib-Probe, --probe): every
// proposal it creates is a Probe.
func WithProbe(ctx context.Context) context.Context { return context.WithValue(ctx, probeKey{}, true) }

// IsProbe says whether ctx is a trial's call.
func IsProbe(ctx context.Context) bool { b, _ := ctx.Value(probeKey{}).(bool); return b }

// Own: by would approve its own proposal, which only a human and the box may.
func Own(p *Proposal, by string) bool {
	return Hand(by) == Hand(p.Actor) && Hand(by) != "human" && by != "laib"
}

// Hand returns the hand part of an actor ("human:mdopp" → "human").
func Hand(actor string) string { return strings.SplitN(actor, ":", 2)[0] }

func git(ctx context.Context, repo string, args ...string) (string, error) {
	out, err := sysd.Run(ctx, "git", append([]string{"-C", repo, "-c", "user.name=laib", "-c", "user.email=laib@localhost"}, args...)...)
	if err != nil {
		return out, fmt.Errorf("git %s: %s", strings.Join(args, " "), out)
	}
	return out, nil
}

// Checkout is repo at ref in a folder of its own (a worktree, --detach or
// -b <branch>); drop removes it, also when ctx has ended.
func Checkout(ctx context.Context, repo, ref string, how ...string) (dir string, drop func(), err error) {
	if dir, err = os.MkdirTemp("", "laib-checkout-*"); err != nil {
		return "", func() {}, err
	}
	drop = func() {
		ctx := context.WithoutCancel(ctx)
		git(ctx, repo, "worktree", "remove", "--force", dir)
		os.RemoveAll(dir)
		git(ctx, repo, "worktree", "prune")
	}
	if _, err = git(ctx, repo, slices.Concat([]string{"worktree", "add", "-q"}, how, []string{dir, ref})...); err != nil {
		drop()
	}
	return dir, drop, err
}

// EnsureRepo makes sure the state dir is a Git repo with a main branch and
// at least one commit, so branches have something to start from.
func EnsureRepo(ctx context.Context, repo string) error {
	if _, err := os.Stat(filepath.Join(repo, ".git")); err != nil {
		if _, err := git(ctx, repo, "init", "-q", "-b", "main"); err != nil {
			return err
		}
	}
	if _, err := git(ctx, repo, "rev-parse", "--verify", "HEAD"); err != nil {
		if _, err := git(ctx, repo, "add", "-A"); err != nil {
			return err
		}
		if _, err := git(ctx, repo, "commit", "-q", "--allow-empty", "-m", "init: state repo"); err != nil {
			return err
		}
	}
	return nil
}

// CommitDirty records uncommitted edits in the main checkout as their own
// commit before a branch is cut or merged. A human's shell edits (a dns
// block in box.yml, a new secrets.age from laib secret set) are desired
// state and must not block a merge; agents have no file access, so what
// is dirty was done by a human on the box.
func CommitDirty(ctx context.Context, repo, actor string) error {
	if err := EnsureRepo(ctx, repo); err != nil {
		return err
	}
	status, err := git(ctx, repo, "status", "--porcelain")
	if err != nil {
		return err
	}
	if strings.TrimSpace(status) == "" {
		return nil
	}
	if _, err := git(ctx, repo, "add", "-A"); err != nil {
		return err
	}
	_, err = git(ctx, repo, "commit", "-q", "-m", "edits on the box", "--author", actor+" <"+actor+"@laib>")
	return err
}

// CommitSecrets commits secrets.age on main when it changed (#328): a
// secret a hook handed back, or one `laib secret set` wrote, is the box's
// truth, never part of a proposal a reject would drop.
func CommitSecrets(ctx context.Context, repo, why string) error {
	return CommitPath(ctx, repo, "secrets.age", why, "")
}

// Before is path as it was before the newest commit on main with this
// subject (#665: secrets.age before `secret rotate <NAME>`); nil without one.
func Before(ctx context.Context, repo, path, subject string) ([]byte, error) {
	log, err := git(ctx, repo, "log", "main", "--format=%H %s", "--", path)
	if err != nil {
		return nil, err
	}
	for _, l := range strings.Split(log, "\n") {
		if h, s, _ := strings.Cut(l, " "); s == subject { // the raw bytes: Run trims them
			return exec.CommandContext(ctx, "git", "-C", repo, "show", h+"^:"+path).Output()
		}
	}
	return nil, nil
}

// CommitPath commits one file on main when it changed, and nothing else:
// secrets.age (#328), aufgaben.yml, the box's to-do list (#667). actor,
// when set, is the commit's author.
func CommitPath(ctx context.Context, repo, path, why, actor string) error {
	defer LockRepo(repo)()
	if st, err := git(ctx, repo, "status", "--porcelain", "--", path); err != nil || st == "" {
		return err
	}
	if _, err := git(ctx, repo, "add", "--", path); err != nil {
		return err
	}
	args := []string{"commit", "-q", "-m", why}
	if actor != "" {
		args = append(args, "--author", actor+" <"+Hand(actor)+"@laib>")
	}
	_, err := git(ctx, repo, append(args, "--", path)...)
	return err
}

// judged is a proposal as the judge read it, with the files git status names.
func judged(kind string, v Verdict, status string) *Proposal {
	if kind != "template-update" {
		v.Human = append(v.Human, v.Settings...)
	}
	p := &Proposal{Kind: kind, Class: classOf(kind, v), Reasons: v.Human, Mints: v.Mints, Adds: v.Added, Removes: v.Removed, Facts: v.Facts, Changes: v.Changes, Lines: v.Lines}
	for _, line := range strings.Split(strings.TrimSpace(status), "\n") {
		// Run trims the output, so the two status columns may be gone; the
		// path is always the last field.
		if f := strings.Fields(line); len(f) > 0 {
			p.Files = append(p.Files, f[len(f)-1])
		}
	}
	return p
}

// Create commits the working tree to proposal/<id> and returns to main with
// a clean tree. The inbox entry lists the files the branch changes. The
// judge reads the dirty tree against a detached checkout of HEAD first.
func Create(ctx context.Context, repo, inbox, actor, reason string, judge Judge) (*Proposal, error) {
	ctx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 10*time.Minute) // a client gone cancels no git step half-way (#1308)
	defer cancel()
	if err := EnsureRepo(ctx, repo); err != nil {
		return nil, err
	}
	if err := CommitSecrets(ctx, repo, "secrets.age as the box has it"); err != nil {
		return nil, err
	}
	status, err := git(ctx, repo, "status", "--porcelain")
	if err != nil {
		return nil, err
	}
	if strings.TrimSpace(status) == "" {
		return nil, errors.New("nothing to propose: the state repo has no uncommitted change")
	}
	id, err := claim(ctx, repo, inbox)
	if err != nil {
		return nil, err
	}
	var verdict Verdict
	if judge != nil {
		head, drop, err := Checkout(ctx, repo, "HEAD", "--detach")
		if err != nil {
			return nil, err
		}
		verdict, err = judge(head, repo)
		drop()
		if err != nil {
			return nil, err
		}
	}
	p := judged("tree", verdict, status)
	p.ID, p.Actor, p.Reason, p.Branch, p.Tier, p.Status, p.Created, p.Probe = id, actor, reason, fmt.Sprintf("proposal/%d", id), "apply", "open", now(), IsProbe(ctx)
	if _, err := git(ctx, repo, "checkout", "-q", "-b", p.Branch); err != nil {
		return nil, err
	}
	fail := func(err error) (*Proposal, error) { // back on main with the edits uncommitted, no branch (#1308)
		git(ctx, repo, "checkout", "-q", p.Branch)
		git(ctx, repo, "symbolic-ref", "HEAD", "refs/heads/main")
		git(ctx, repo, "reset", "-q")
		git(ctx, repo, "branch", "-q", "-D", p.Branch)
		return nil, err
	}
	if _, err := git(ctx, repo, "add", "-A"); err != nil {
		return fail(err)
	}
	if _, err := git(ctx, repo, "commit", "-q", "-m", "proposal: "+reason, "--author", actor+" <"+actor+"@laib>"); err != nil {
		return fail(err)
	}
	if _, err := git(ctx, repo, "checkout", "-q", "main"); err != nil {
		return fail(err)
	}
	// the same change is already open (a timer proposing again, #50): reuse
	// it, drop this branch — the inbox holds one proposal per change
	if open, _ := List(inbox, true); len(open) > 0 {
		mine := Diff(ctx, repo, p)
		for _, o := range open {
			if o.Branch != p.Branch && o.Probe == p.Probe && Diff(ctx, repo, o) == mine {
				git(ctx, repo, "branch", "-q", "-D", p.Branch)
				return o, nil
			}
		}
	}
	if err := Save(inbox, p); err != nil {
		return fail(err)
	}
	return p, nil
}

// Diff returns the proposal's diff against main. values.yml carries secret
// references only, so this is safe to show.
func Diff(ctx context.Context, repo string, p *Proposal) string {
	out, err := sysd.Run(ctx, "git", "-C", repo, "diff", "main..."+p.Branch)
	if err != nil {
		return ""
	}
	return out
}

// ApproveChecked merges in a temporary worktree (#41): a conflict never
// reaches main (no markers, no half-merged state), the merged result is
// validated by check (state loads, renders) before main fast-forwards to
// it, and a proposal that fails either way is marked stale with the
// reason — "veraltet — neu vorschlagen". A branch with an intent that no
// longer merges is computed again on the current main (#637, re): applied
// when it is what the owner approved, filed fresh when it is not.
func ApproveChecked(ctx context.Context, repo, inbox string, p *Proposal, by string, check func(dir string) error, re *Recompute) error {
	if p.Status != "open" {
		return fmt.Errorf("proposal %d is %s", p.ID, p.Status)
	}
	if p.Probe {
		return ErrProbe
	}
	// A hand never approves its own proposal — except the human: on the
	// shell a human is the authority, and --add is how they install.
	// … and the box itself (the template-sync timer, actor laib) is not a
	// hand with a token: its proposals are approved by the box when the dial
	// says so (#50), the policy check is the caller's.
	if Own(p, by) {
		return ErrOwnProposal
	}
	defer LockRepo(repo)()
	if err := CommitDirty(ctx, repo, by); err != nil {
		return err
	}
	wt, drop, err := Checkout(ctx, repo, "main", "--detach")
	if err != nil {
		return err
	}
	defer drop()
	stale := func(reason string) error {
		p.Status, p.StaleReason, p.Decided, p.DecidedBy = "stale", reason, time.Now().UTC(), by
		Save(inbox, p)
		return fmt.Errorf("Vorschlag #%d ist veraltet — neu vorschlagen: %s", p.ID, reason)
	}
	done := func() error {
		stale("ändert auf dem aktuellen Stand nichts mehr: das steht schon so")
		return ErrDone
	}
	if out, err := git(ctx, wt, "merge", "-q", "--no-ff", "-m", fmt.Sprintf("approve #%d by %s: %s", p.ID, by, p.Reason), p.Branch); err != nil {
		git(ctx, wt, "merge", "--abort")
		files, _ := git(ctx, wt, "diff", "--name-only", "--diff-filter=U")
		git(ctx, wt, "reset", "-q", "--hard")
		conflict := "Konflikt mit dem aktuellen State in " + strings.TrimSpace(strings.ReplaceAll(files+" "+out, "\n", " "))
		if p.Intent == nil || re == nil {
			return stale(conflict)
		}
		fresh, err := recompute(ctx, repo, wt, p, by, re)
		if fresh != nil { // approval binds to content: what the owner saw is not what the intent makes now
			e, _ := p.Intent.edit(re)
			fresh, err = CreateFromEdit(ctx, repo, inbox, p.Actor, p.Reason, e, re.Judge)
		}
		var ic intentConflict
		switch {
		case errors.As(err, &ic):
			return stale(ic.Error())
		case err != nil && strings.Contains(err.Error(), "nothing to propose"):
			return done()
		case err != nil:
			return stale(conflict + "; neu berechnet: " + err.Error())
		case fresh != nil:
			fresh.Anchored(p.Anchor)
			if err := Save(inbox, fresh); err != nil {
				return err
			}
			p.Refiled = fresh.ID
			stale(fmt.Sprintf("geändert seit deiner Freigabe — neu vorgeschlagen als #%d", fresh.ID))
			return fmt.Errorf("Vorschlag #%d wurde nicht angewendet: geändert seit deiner Freigabe — neu vorgeschlagen als #%d", p.ID, fresh.ID)
		}
		p.Recomputed = true
	}
	// merged, and main is as it was: someone else did this already (#637) — no approval of nothing
	if _, err := git(ctx, wt, "diff", "--quiet", "HEAD^1", "HEAD"); err == nil {
		git(ctx, wt, "reset", "-q", "--hard", "main")
		return done()
	}
	if check != nil {
		if err := check(wt); err != nil {
			return stale("das Ergebnis lädt nicht: " + err.Error())
		}
	}
	sha, err := git(ctx, wt, "rev-parse", "HEAD")
	if err != nil {
		return err
	}
	if out, err := git(ctx, repo, "merge", "-q", "--ff-only", strings.TrimSpace(sha)); err != nil {
		return fmt.Errorf("main did not fast-forward to the merged result: %s", out)
	}
	git(ctx, repo, "branch", "-q", "-D", p.Branch)
	p.Status, p.Decided, p.DecidedBy, p.Merge = "approved", time.Now().UTC(), by, strings.TrimSpace(sha)
	if !p.Boxless() {
		p.Outcome = "waiting" // until the run that applies it (#609)
	}
	return Save(inbox, p)
}

// Reject drops the branch and keeps the owner's reason (#544).
func Reject(ctx context.Context, repo, inbox string, p *Proposal, by, reason string) error {
	if p.Status != "open" {
		return fmt.Errorf("proposal %d is %s", p.ID, p.Status)
	}
	git(ctx, repo, "branch", "-q", "-D", p.Branch)
	p.Status, p.Decided, p.DecidedBy = "rejected", time.Now().UTC(), by
	p.Outcome, p.RejectReason, p.Settled = "rejected", strings.TrimSpace(reason), p.Decided
	if Later(reason) {
		p.Outcome = "later"
	}
	return Save(inbox, p)
}

// Get loads one proposal.
func Get(inbox string, id int) (*Proposal, error) {
	b, err := os.ReadFile(filepath.Join(inbox, strconv.Itoa(id)+".json"))
	if err != nil {
		return nil, fmt.Errorf("proposal %d: %w", id, err)
	}
	var p Proposal
	return &p, json.Unmarshal(b, &p)
}

// List returns every proposal, newest first; openOnly filters.
func List(inbox string, openOnly bool) ([]*Proposal, error) {
	files, _ := filepath.Glob(filepath.Join(inbox, "*.json"))
	var out []*Proposal
	for _, f := range files {
		id, err := strconv.Atoi(strings.TrimSuffix(filepath.Base(f), ".json"))
		if err != nil {
			continue
		}
		p, err := Get(inbox, id)
		if err != nil {
			return nil, err
		}
		if openOnly && p.Status != "open" {
			continue
		}
		out = append(out, p)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ID > out[j].ID })
	return out, nil
}

func NextID(inbox string) (int, error) {
	if err := os.MkdirAll(inbox, 0o755); err != nil {
		return 0, err
	}
	all, err := List(inbox, false)
	if err != nil {
		return 0, err
	}
	if len(all) == 0 {
		return 1, nil
	}
	return all[0].ID + 1, nil
}

// claim is the next number free in the inbox and the repo (#1308): a branch without its inbox entry
// is an orphan (a propose cut off before its entry) and goes; one with an entry, or still checked out
// by a propose at work, is skipped.
func claim(ctx context.Context, repo, inbox string) (int, error) {
	id, err := NextID(inbox)
	for ; err == nil; id++ {
		branch := fmt.Sprintf("proposal/%d", id)
		if _, e := git(ctx, repo, "rev-parse", "-q", "--verify", "refs/heads/"+branch); e != nil {
			return id, nil
		} else if _, e := Get(inbox, id); e == nil {
			continue
		}
		git(ctx, repo, "worktree", "prune")
		if _, e := git(ctx, repo, "branch", "-q", "-D", branch); e == nil {
			journal.Append(filepath.Join(filepath.Dir(inbox), "journal"), journal.Entry{Actor: "laib", Verb: "propose", Result: "info", Detail: "verwaister Vorschlagszweig " + branch + " entfernt"})
			return id, nil
		}
	}
	return 0, err
}

// Save writes one inbox entry. A new one starts laib-notify at once (#968),
// so the owner hears of it in seconds, and so does a decided one (#1113, #1183):
// its chat line is marked; as is the run's end, the save that clears its step. The timer stays the fallback, so a red start fails nothing.
func Save(inbox string, p *Proposal) error {
	b, err := json.MarshalIndent(p, "", "  ")
	if err != nil {
		return err
	}
	path := filepath.Join(inbox, strconv.Itoa(p.ID)+".json")
	_, had := os.Stat(path)
	if err := atomicfile.Write(path+".tmp", path, b, 0o644); err != nil || had == nil && p.Status == "open" {
		return err
	}
	sysd.StartNoBlock(context.Background(), "laib-notify.service")
	return nil
}

func now() time.Time { return time.Now().UTC() }
