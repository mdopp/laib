// Package inbox is the change flow (#309): propose, the judge every
// proposal passes (the state must render, the content review names what
// only a human may allow, a token above the proposer's ceiling is refused),
// approve, reject, the canary auto-approve, add, the inbox listing and
// rollback by proposal. Trust kernel: a proposal's class comes from its
// content (ADR 0019 §2b).
package inbox

import (
	"cmp"
	"context"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"maps"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/mdopp/laib/internal/apply"
	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/templates"

	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/review"
	"github.com/mdopp/laib/internal/skill"
	"github.com/mdopp/laib/internal/state"
	"gopkg.in/yaml.v3"
)

// Propose has two shapes. A human with a shell: `laib propose "<grund>"`
// commits the working tree. An agent over MCP (issue #11): `--patch` (diff
// on stdin), `--set services/x/values.yml:KEY=VALUE`, `--add <template>
// [--name n] [--person p] [KEY=VALUE…]`, applied in a worktree and validated first.
func Propose(ctx context.Context, env *cli.Env, args []string) int {
	st, err := cli.LoadState(env)
	if err != nil {
		return env.Fail(err)
	}
	if !policy.Allowed(st.Policy, proposal.Hand(env.Actor), "propose") {
		return cli.Refused(env, env.Actor+" may not propose")
	}
	var edit proposal.Edit
	var anchor proposal.Anchor
	var words, waits []string
	args, pr := cutFlag(args, "--pr")         // a new page from a pull request (#1332): its head's template, merged on the approve
	args, rotate := cutFlag(args, "--rotate") // a secret laib makes anew once a human approves (#1548)
	args, weg := cutFlag(args, "--weg")       // a secret nothing reads, dropped once a human approves (owner 2026-12-18)
	usePatch, word, tplName := false, "", ""
	box := map[string]string{} // --skill, --hand, --decke: a box skill and its binding (ADR 0039 §7)
	for i := 0; i < len(args); i++ {
		switch args[i] {
		case "--patch":
			usePatch = true
		case "--skill", "--hand", "--decke": // a missing value is refused by skillEdit
			box[args[i]] = strings.Join(args[i+1:min(i+2, len(args))], "")
			i++
		case "--probe": // a trial's proposal (ADR 0039 §6): shown, never approved
			ctx = proposal.WithProbe(ctx)
		case "--finding", "--evidence", "--undo", "--source", "--note", "--wartet", "--routine": // the anchor (#544); a note, ADR 0034's summary; what it waits for (#1194); ADR 0037
			if i+1 >= len(args) {
				return env.Fail(fmt.Errorf("%s wants a value", args[i]))
			}
			v := strings.TrimSpace(args[i+1])
			switch args[i] {
			case "--wartet":
				waits = append(waits, v)
			case "--routine": // the Operator's versionen calls these new images normal
				word = v
			default:
				answers(&anchor, args[i], v)
			}
			i++
		case "--set":
			if i+1 >= len(args) {
				return env.Fail(errors.New("--set wants path:KEY=VALUE"))
			}
			k, v, ok := strings.Cut(args[i+1], "=")
			if !ok {
				return env.Fail(errors.New("--set wants path:KEY=VALUE"))
			}
			if edit.Set == nil {
				edit.Set = map[string]string{}
			}
			edit.Set[k] = v
			i++
		case "--path": // a value at a named path, as YAML (#598)
			usage := errors.New("--path wants file:a.b.c=VALUE (a YAML value; empty removes it)")
			if i+1 >= len(args) {
				return env.Fail(usage)
			}
			k, v, ok := strings.Cut(args[i+1], "=")
			var doc yaml.Node
			if err := yaml.Unmarshal([]byte(v), &doc); !ok || !strings.Contains(k, ":") || err != nil {
				return env.Fail(usage)
			}
			if edit.At == nil {
				edit.At = map[string]*yaml.Node{}
			}
			edit.At[k] = nil
			if len(doc.Content) > 0 {
				edit.At[k] = doc.Content[0]
			}
			i++
		case "--grant":
			if i+2 >= len(args) {
				return env.Fail(errors.New("--grant wants <hand> <verb>"))
			}
			g, err := grantEdit(st, args[i+1], args[i+2])
			if err != nil {
				return env.Fail(err)
			}
			edit.Grant = append(edit.Grant, g)
			i += 2
		case "--add":
			if i+1 >= len(args) {
				return env.Fail(errors.New("--add wants a template name"))
			}
			tpl, err := addTemplate(env, args[i+1], pr)
			if err != nil {
				return env.Fail(err)
			}
			edit.Add, tplName = &proposal.AddService{Name: args[i+1], Template: tpl, Values: map[string]string{}}, args[i+1]
			i++
		case "--name":
			if edit.Add == nil || i+1 >= len(args) {
				return env.Fail(errors.New("--name follows --add"))
			}
			edit.Add.Name = args[i+1]
			i++
		case "--person": // a per-person template for one person, as <template>-<person> (#986)
			if edit.Add == nil || i+1 >= len(args) {
				return env.Fail(errors.New("--person follows --add"))
			}
			edit.Add.Person, edit.Add.Name = args[i+1], edit.Add.Name+"-"+args[i+1]
			i++
		default:
			if edit.Add != nil && isValueArg(args[i]) {
				k, v, _ := strings.Cut(args[i], "=")
				edit.Add.Values[k] = v
				continue
			}
			words = append(words, args[i])
		}
	}
	if usePatch {
		b, err := io.ReadAll(env.Stdin())
		if err != nil {
			return env.Fail(err)
		}
		edit.Patch = string(b)
	}
	head, link, cleanup, err := fromPR(ctx, env, st, pr, tplName, &edit, &waits)
	if err != nil {
		return env.Fail(err)
	}
	defer cleanup()
	words, facts, rotateErr := rotating(st, rotate, weg, usePatch, &edit, &anchor, words)
	withSkill, skillErr := boxSkill(env, st, box, edit) // the paths a caller may name are its own; a skill's binding is the card's
	if err := errors.Join(MayPaths(st, env.Actor, edit), checkWaits(st, waits), skillErr, rotateErr); err != nil {
		return cli.Refused(env, err.Error())
	}
	edit = withSkill
	reason := strings.Join(words, " ")
	if reason == "" {
		return env.Fail(errors.New("usage: laib propose [--patch|--set path:KEY=VALUE|--path file:a.b=VALUE|--add <template> [--name n] [--person p] [KEY=VALUE…]|--grant <hand> <verb>|--skill <name> --hand <hand> [--decke apply] (SKILL.md on stdin)] \"<grund>\""))
	}
	// the finding a proposal answers is one diag shows now, or laib measures nothing (#544)
	if anchor.Finding != "" && Present != nil && !Present(ctx, env, st, anchor.Finding) {
		return env.Fail(fmt.Errorf("Befund %q steht nicht in laib diag: nenne probe und Dienst eines Befunds, den diag jetzt zeigt", anchor.Finding))
	}
	var p *proposal.Proposal
	if edit.Patch == "" && edit.Set == nil && edit.Add == nil && edit.Grant == nil && edit.At == nil {
		if env.MCP {
			return env.Fail(errors.New("over MCP a proposal needs content: --patch (with the patch property), --set path:KEY=VALUE, --path file:a.b=VALUE, --add <template> or --grant <hand> <verb>"))
		}
		p, err = proposal.Create(ctx, env.Paths.State, cli.InboxDir(env), env.Actor, reason, JudgeFor(st, env.Actor))
	} else {
		p, err = proposal.CreateFromEdit(ctx, env.Paths.State, cli.InboxDir(env), env.Actor, reason, edit, JudgeFor(st, env.Actor))
	}
	if err != nil {
		return env.Fail(err)
	}
	p.WartetAuf, p.Facts = waits, append(p.Facts, facts...)
	markPR(p, pr, head, link)
	if err := Anchor(cli.InboxDir(env), p, anchor); err != nil {
		return env.Fail(err)
	}
	supersede(ctx, env, st, p)
	cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "propose", Reason: p.Reason, Result: "info", Detail: fmt.Sprintf("#%d %s (%s%s)", p.ID, strings.Join(p.Files, " "), p.Class, reasonsSuffix(p))})
	if auto, code := itself(ctx, env, st, p, word); auto {
		return code
	}
	if env.JSON {
		return cli.Emit(env, p)
	}
	if p.Class == "human" {
		fmt.Fprintf(env.W(), "Vorschlag #%d angelegt (%s). Nur ein Mensch kann ihn freigeben:\n", p.ID, strings.Join(p.Files, ", "))
		for _, r := range p.Reasons {
			fmt.Fprintln(env.W(), "  -", r)
		}
	} else {
		fmt.Fprintf(env.W(), "Vorschlag #%d angelegt (%s). Braucht Freigabe durch eine andere Hand mit Stufe apply.\n", p.ID, strings.Join(p.Files, ", "))
	}
	for _, w := range p.Warnings {
		fmt.Fprintln(env.W(), "HINWEIS:", w)
	}
	return cli.ExitOK
}

// itself: laib decides p on its own — a routine image (ADR 0037), or the
// dial says laib decides this class: approve as laib, apply, and roll back
// on a red verify. A warning (a second service for one purpose) and
// anything the judge named always go to a human, but a routine's image.
func itself(ctx context.Context, env *cli.Env, st *state.State, p *proposal.Proposal, word string) (bool, int) {
	if p.Probe { // a trial changes nothing (ADR 0039 §6)
		return false, cli.ExitOK
	}
	if word != "" {
		return routine(ctx, env, st, p, word)
	}
	if policy.Auto(st.Policy, p.Class) && len(p.Warnings) == 0 && proposal.Hand(env.Actor) != "human" && env.Ceiling == "" { // Auto is never true for human or remove; approvals[tier] binds hands, not laib's own delegation
		return true, AutoApprove(ctx, env, p)
	}
	return false, cli.ExitOK
}

// JudgeFor is the judge every proposal passes: the state must render, the
// content review (internal/review) names what only a human may allow, and
// a token for a hand above the proposer's own ceiling is refused outright
// (#34: a template may never mint a token stronger than the hand that
// asked for it; a human may mint anything).
func JudgeFor(st *state.State, actor string) proposal.Judge {
	return func(base, changed string) (proposal.Verdict, error) {
		cst, err := cli.LoadState(&cli.Env{Paths: boxfs.Paths{State: changed}})
		if err != nil {
			return proposal.Verdict{}, err
		}
		if _, err := render.Render(cst, nil); err != nil {
			return proposal.Verdict{}, fmt.Errorf("the proposed state does not render: %w", err)
		}
		r := review.Dirs(base, changed)
		hand := proposal.Hand(actor)
		if hand != "human" {
			mine := policy.Index(st.Policy.Hands[hand].Ceiling)
			for _, h := range r.Mints {
				if policy.Index(st.Policy.Hands[h].Ceiling) > mine || h == "human" {
					return proposal.Verdict{}, fmt.Errorf("%s may not add a Laib token for hand %s (ceiling %s is above its own %s): a human proposes that", actor, h, st.Policy.Hands[h].Ceiling, st.Policy.Hands[hand].Ceiling)
				}
			}
		}
		for i := range r.Changes {
			if err := judgeImage(st, &r.Changes[i]); err != nil {
				return proposal.Verdict{}, err
			}
		}
		return r.Verdict, nil
	}
}

// ImageVersion is an image's version label, as laib-updater reads it from
// the registry, "" when it has none or the updater does not answer; main
// sets it (#959, ADR 0035). It is the card's word, nothing the kernel runs by.
var ImageVersion func(image string) string

// CheckImage is "" when the kernel may run an image in place of the old
// value: a digest of the right form, our own image signed by our CI or a
// registry's by repo's CI (#1520) — the kernel's own check, never the
// updater's word; Runs whether the box runs an image by digest; main sets
// both (ADR 0034, 0035).
var CheckImage func(repo, old, image string) string
var Runs func(image string) bool

// judgeImage: a new digest carries the versions it names, for the card's
// words (#959), and whether it pins what runs; our own image comes only
// with our CI's signature, a digest it already runs passes (ADR 0034).
func judgeImage(st *state.State, c *proposal.Change) error {
	if !imageChange(*c) {
		return nil
	}
	if ImageVersion != nil {
		c.OldVersion, c.NewVersion = ImageVersion(c.Old), ImageVersion(c.New)
	}
	c.Pin = Runs != nil && strings.HasPrefix(c.New, c.Old+"@") && Runs(c.New)
	if why := checkImage(st, *c); why != "" {
		return fmt.Errorf("%s: %s, Laib schlägt es nicht vor (ADR 0034)", c.Service, why)
	}
	return nil
}

func imageChange(c proposal.Change) bool {
	return c.Op == "~" && strings.HasSuffix(c.Key, "IMAGE") && strings.Contains(c.New, "@")
}

func checkImage(st *state.State, c proposal.Change) string {
	if CheckImage == nil || c.Pin {
		return ""
	}
	repo := "" // #1520: the registry's whose template it is, when its owner publishes the image
	if svc := st.Services[c.Service]; svc != nil {
		for _, r := range st.Box.Registries {
			if g := ghRepo.FindStringSubmatch(r.URL); g != nil && r.Name == svc.Contract.Template.Registry && strings.HasPrefix(c.New, "ghcr.io/"+strings.ToLower(g[1])+"/") {
				repo = g[1] + "/" + g[2]
			}
		}
	}
	return CheckImage(repo, c.Old, c.New)
}

// checked is the run's code and reason after checkBatch: refused, with
// its reason journaled, when an image does not hold; else as they were.
func checked(env *cli.Env, st *state.State, batch []*proposal.Proposal, code int, because string) (int, string) {
	if why := checkBatch(st, batch); why != "" {
		cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "apply", Result: "red", Detail: why})
		return cli.ExitRefused, why
	}
	return code, because
}

// checkBatch is the check before a run applies its approvals (ADR 0035):
// every new image digest they bring, checked again by the kernel itself
// — the proposal's word and the updater's count for nothing here. The
// first that fails, in the owner's words; "" when all hold.
func checkBatch(st *state.State, batch []*proposal.Proposal) string {
	for _, p := range batch {
		for _, c := range p.Changes {
			if !imageChange(c) {
				continue
			}
			if why := checkImage(st, c); why != "" {
				return "weil Laib das neue Programm für " + c.Service + " vor dem Einspielen geprüft hat und es nicht stimmt: " + why
			}
		}
	}
	return ""
}

// answers puts what a flag says the proposal answers into its place.
func answers(a *proposal.Anchor, flag, v string) {
	switch flag {
	case "--finding":
		a.Finding = strings.Join(strings.Fields(v), " ")
	case "--evidence":
		a.Evidence = v
	case "--undo":
		a.Undo = v
	case "--note":
		note(a, v)
	case "--source":
		a.Sources = append(a.Sources, v)
	}
}

// note is --note <service>/<KEY>=<text> (ADR 0034): one line, capped, as the card shows it.
func note(a *proposal.Anchor, v string) {
	k, text, _ := strings.Cut(v, "=")
	if r := []rune(strings.Join(strings.Fields(text), " ")); len(r) > 400 {
		text = string(r[:400]) + " …"
	} else {
		text = string(r)
	}
	if a.Notes == nil {
		a.Notes = map[string]string{}
	}
	a.Notes[k] = text
}

// Present says whether laib diag shows a finding ("<probe> <service>")
// now; main sets it to the diag chore's probes (#544).
var Present func(ctx context.Context, env *cli.Env, st *state.State, finding string) bool

// Anchor stores what a proposal answers (#544). A proposal that rests on an
// outside source is class human: what the web says, a person checks; so is
// every proposal of an Auftragsbrett worker (fromWorker, #1400).
func Anchor(inbox string, p *proposal.Proposal, a proposal.Anchor) error {
	if !fromWorker(p) && a.Finding == "" && a.Evidence == "" && a.Undo == "" && a.Wish == "" && len(a.Sources) == 0 && len(a.Notes) == 0 && len(p.WartetAuf) == 0 {
		return nil
	}
	p.Anchored(a)
	return proposal.Save(inbox, p)
}

// fromWorker: what an Auftragsbrett worker proposes (#1402, #1400) is a
// person's to decide, whatever its class: the worker reads cards, repos and
// the web, so a page it read may have written the proposal. Never the dial
// (Auto is never true for human), never another hand's approval.
// It says whether p was one; Anchor saves it.
func fromWorker(p *proposal.Proposal) bool {
	if proposal.Hand(p.Actor) != "arbeiter" {
		return false
	}
	if p.Class != "human" {
		p.Class = "human"
		p.Reasons = append(p.Reasons, "von einem Arbeiter des Auftragsbretts, der Karten, Repos und das Netz liest: nur ein Mensch gibt ihn frei")
	}
	return true
}

func reasonsSuffix(p *proposal.Proposal) string {
	if len(p.Reasons) == 0 {
		return ""
	}
	return ": " + strings.Join(p.Reasons, "; ")
}

// OnCard puts a template update of the box's own sync on the one open card
// of its kind (#1239), named by the Laib release that brought it; one still
// open from an earlier release joins it, so the owner decides them at once.
func OnCard(env *cli.Env, p *proposal.Proposal) {
	if env.Actor != "laib" || p.Kind != "template-update" {
		return
	}
	p.Karte = "Laib " + cli.Version
	open, _ := proposal.List(cli.InboxDir(env), true)
	for _, q := range open {
		if q.Kind == "template-update" && q.Actor == "laib" && q.Karte != p.Karte {
			q.Karte = p.Karte
			proposal.Save(cli.InboxDir(env), q)
		}
	}
}

// Inert journals a template update of svc that runs as before (#1239):
// only comments changed, so no card and no restart; once in 30 days.
func Inert(env *cli.Env, svc string) {
	e := journal.Entry{Actor: env.Actor, Verb: "template", Service: svc, Result: "info", Detail: "die Vorlage von " + svc + " ändert nur Kommentare: keine Karte, kein Neustart"}
	same := func(o journal.Entry) bool { return o.Detail == e.Detail }
	if seen, _ := journal.Newest(env.Paths.Journal, time.Now().AddDate(0, 0, -30), 1, same); len(seen) == 0 {
		journal.Append(env.Paths.Journal, e)
	}
}

// AutoApprove is the "canary by rollback": laib merges, and the run that
// applies it reverts the merge when its verify is red (#609: with the rest
// of that run); the journal carries both so the human sees what was tried.
func AutoApprove(ctx context.Context, env *cli.Env, p *proposal.Proposal) int {
	laibEnv := &cli.Env{Paths: env.Paths, JSON: env.JSON, Actor: "laib", In: env.In, MCP: env.MCP}
	st, err := cli.LoadState(env)
	if err != nil {
		return env.Fail(err)
	}
	if held, code := hold(env, st, p, "laib"); held {
		return code
	}
	if err := proposal.ApproveChecked(ctx, env.Paths.State, cli.InboxDir(env), p, "laib", stateLoads, recomputeFor(env, st, p)); err != nil {
		return env.Fail(err)
	}
	if st, err = cli.LoadState(env); err != nil {
		return env.Fail(err)
	}
	cli.Record(laibEnv, st, journal.Entry{Actor: "laib", Verb: "approve", Reason: p.Reason, Result: "info", Detail: fmt.Sprintf("#%d von %s, Klasse %s %s%s", p.ID, p.Actor, p.Class, how(p), recomputed(p))})
	return Carry(ctx, laibEnv)
}

// Decide approves or rejects (#609): an approve is the merge, under the
// state repo's short lock, never the box's; Approve then starts the run.
func Decide(ctx context.Context, env *cli.Env, args []string, approve bool) int {
	if len(args) < 1 || approve && len(args) > 1 {
		return env.Fail(errors.New("usage: laib approve <id> · laib reject <id> [\"<grund>\"]"))
	}
	id, err := strconv.Atoi(strings.TrimPrefix(args[0], "#"))
	if err != nil {
		return env.Fail(err)
	}
	st, err := cli.LoadState(env)
	if err != nil {
		return env.Fail(err)
	}
	p, err := proposal.Get(cli.InboxDir(env), id)
	if err != nil {
		return env.Fail(err)
	}
	ps := []*proposal.Proposal{p}
	if open, _ := proposal.List(cli.InboxDir(env), true); p.Karte != "" && p.Status == "open" { // one card, decided once (#1239)
		ps = slices.DeleteFunc(open, func(q *proposal.Proposal) bool { return q.Karte != p.Karte })
		// in their order, but one only a human may approve ("human" sorts first) refuses before any is merged
		slices.Reverse(ps)
		slices.SortStableFunc(ps, func(a, b *proposal.Proposal) int { return strings.Compare(a.Class, b.Class) })
	}
	for _, p := range ps {
		if code := decide(ctx, env, st, p, args, approve); code != cli.ExitOK {
			return code
		}
	}
	return cli.ExitOK
}

func decide(ctx context.Context, env *cli.Env, st *state.State, p *proposal.Proposal, args []string, approve bool) int {
	if !policy.Allowed(st.Policy, proposal.Hand(env.Actor), p.Tier) {
		return cli.Refused(env, fmt.Sprintf("%s may not decide a %s-tier proposal", env.Actor, p.Tier))
	}
	if approve && p.Probe { // ADR 0039 §6: a trial's proposal is shown, never approved
		cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "approve", Reason: p.Reason, Result: "info", Detail: fmt.Sprintf("#%d nicht freigegeben: eine Probe", p.ID)})
		return cli.Refused(env, fmt.Sprintf("#%d: %s", p.ID, proposal.ErrProbe))
	}
	if approve && !policy.IsHuman(proposal.Hand(env.Actor)) && policy.NeedsHuman(st.Policy, p.Tier, p.Class) {
		why := cmp.Or(strings.Join(p.Reasons, "; "), "Stufe "+p.Tier+" verlangt einen Menschen (policy.yml approvals)")
		fmt.Fprintf(env.Errw(), "laib: %s may not approve #%d — nur ein Mensch: %s\n", env.Actor, p.ID, why)
		cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "approve", Reason: p.Reason, Result: "info", Detail: fmt.Sprintf("#%d abgelehnt für %s: nur ein Mensch — %s", p.ID, env.Actor, why)})
		return cli.ExitRefused
	}
	if !approve {
		// the owner's reason is the Operator's strongest lesson (#544); "nicht jetzt" is free
		why := strings.Join(args[1:], " ")
		if err := proposal.Reject(ctx, env.Paths.State, cli.InboxDir(env), p, env.Actor, why); err != nil {
			return env.Fail(err)
		}
		cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "reject", Reason: p.Reason, Result: "info", Detail: strings.TrimSuffix(fmt.Sprintf("#%d von %s: %s", p.ID, p.Actor, why), ": ")})
		closeWays(ctx, env, p, false)
		fmt.Fprintf(env.W(), "Vorschlag #%d abgelehnt.\n", p.ID)
		if p.PR != "" { // a no closes the page's pull request with the reason (#1332)
			if err := decidePR(ctx, env, st, p, false, why); err != nil {
				fmt.Fprintf(env.W(), "Der Pull Request %s bleibt offen: %s\n", p.PR, err)
			}
		}
		return cli.ExitOK
	}
	if held, code := hold(env, st, p, env.Actor); held {
		return code
	}
	if p.PR != "" && p.Status == "open" { // the card's head merged first: nothing installs unmerged (#1332)
		if err := decidePR(ctx, env, st, p, true, ""); err != nil {
			cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "approve", Reason: p.Reason, Result: "red", Detail: fmt.Sprintf("#%d: %s", p.ID, err)})
			return cli.Refused(env, err.Error())
		}
	}
	if err := proposal.ApproveChecked(ctx, env.Paths.State, cli.InboxDir(env), p, env.Actor, stateLoads, recomputeFor(env, st, p)); err != nil {
		if errors.Is(err, proposal.ErrDone) { // no failure: the next of its card goes on
			cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "approve", Reason: p.Reason, Result: "info", Detail: fmt.Sprintf("#%d: %s", p.ID, err)})
			fmt.Fprintf(env.W(), "#%d: %s\n", p.ID, err)
			return cli.ExitOK
		}
		if errors.Is(err, proposal.ErrOwnProposal) {
			return cli.Refused(env, err.Error())
		}
		return env.Fail(err)
	}
	cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "approve", Reason: p.Reason, Result: "info", Detail: fmt.Sprintf("#%d von %s%s", p.ID, p.Actor, recomputed(p))})
	if len(p.Removes) > 0 { // owner 2026-12-18: a service that goes takes its secrets; a revert brings them back
		if err := DropGone(ctx, env, st, fmt.Sprintf("approve #%d", p.ID)); err != nil {
			return env.Fail(err)
		}
	}
	closeWays(ctx, env, p, true) // a choice card's other ways, ADR 0036
	if p.Recomputed && !env.JSON {
		fmt.Fprintf(env.W(), "#%d neu berechnet auf dem aktuellen Stand\n", p.ID)
	}
	var err error
	if st, err = cli.LoadState(env); err != nil {
		return env.Fail(err)
	}
	return RunRepairs(ctx, env, st, p) // only what lies in repairs/; its verb takes the lock itself
}

// Approve is `laib approve`: the merge, then the run (Carry), here and now
// when the lock is free, so the shell sees the apply; behind a running
// apply it answers at once and the run after it carries the proposal.
func Approve(ctx context.Context, env *cli.Env, args []string) int {
	if code := Decide(ctx, env, args, true); code != cli.ExitOK {
		return code
	}
	return Carry(ctx, env)
}
func Reject(ctx context.Context, env *cli.Env, args []string) int {
	return Decide(ctx, env, args, false)
}

// TemplateFS finds a template: a registry under /mnt/data/laib/registries
// first (issue #14), then the built-ins embedded in the binary.
func TemplateFS(env *cli.Env, name string) (fs.FS, error) {
	clones, _ := filepath.Glob(filepath.Join(env.Paths.Home, "registries", "*"))
	for _, dir := range []string{"templates/", "sites/"} { // a site's folder: its template and its files (#1333)
		for _, clone := range clones {
			if tpl, err := folder(clone, dir+name); err == nil {
				return tpl, nil
			}
		}
	}
	sub, err := fs.Sub(templates.FS, name)
	if err != nil {
		return nil, err
	}
	if _, err := fs.Stat(sub, "laib.yml"); err != nil {
		return nil, fmt.Errorf("no template %q (built-in or in a registry)", name)
	}
	return sub, nil
}

// Add is the human's install verb: `laib add <template> [--name n]
// [--person p] [KEY=VALUE…] ["reason"]` — the --add proposal, approved by the same
// human, applied. Agents keep proposing; this is sugar for the shell.
func Add(ctx context.Context, env *cli.Env, args []string) int {
	if len(args) < 1 {
		return env.Fail(errors.New("usage: laib add <template> [--name <service>] [--person <person>] [KEY=VALUE…] [\"<grund>\"]"))
	}
	st, err := cli.LoadState(env)
	if err != nil {
		return env.Fail(err)
	}
	tpl, err := TemplateFS(env, args[0])
	if err != nil {
		return env.Fail(err)
	}
	add := &proposal.AddService{Name: args[0], Template: tpl, Values: map[string]string{}}
	var words []string
	for i := 1; i < len(args); i++ {
		switch {
		case args[i] == "--name" && i+1 < len(args):
			add.Name = args[i+1]
			i++
		case args[i] == "--person" && i+1 < len(args):
			add.Person, add.Name = args[i+1], add.Name+"-"+args[i+1]
			i++
		case isValueArg(args[i]):
			k, v, _ := strings.Cut(args[i], "=")
			add.Values[k] = v
		default:
			words = append(words, args[i])
		}
	}
	reason := cmp.Or(strings.Join(words, " "), fmt.Sprint("add ", add.Name))
	// the same add again after its apply was cut short (lock, power cut):
	// the service is in the state already, so finish the apply (#294)
	if svc, ok := st.Services[add.Name]; ok && svc.Contract.Template.Name == args[0] {
		fmt.Fprintf(env.W(), "%s ist schon im Zustand: rolle es aus\n", add.Name)
		return apply.ApplyLocked(ctx, env, st, add.Name, reason)
	}
	p, err := proposal.CreateFromEdit(ctx, env.Paths.State, cli.InboxDir(env), env.Actor, reason, proposal.Edit{Add: add}, JudgeFor(st, env.Actor))
	if err != nil {
		return env.Fail(err)
	}
	for _, w := range p.Warnings {
		fmt.Fprintln(env.W(), "HINWEIS:", w)
	}
	if err := proposal.ApproveChecked(ctx, env.Paths.State, cli.InboxDir(env), p, env.Actor, stateLoads, recomputeFor(env, st, p)); err != nil {
		return env.Fail(err)
	}
	cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "approve", Reason: p.Reason, Result: "info", Detail: fmt.Sprintf("#%d add %s", p.ID, add.Name)})
	return Carry(ctx, env)
}

// List lists proposals: the open ones in full, with their cards. --all adds
// the decided ones newest first, without card, reasons and warnings, at
// most --limit of them (20; 0 for all, #579); `laib inbox <id>` is one in full.
func List(_ context.Context, env *cli.Env, args []string) int {
	openOnly, limit, id := true, 20, 0
	for i := 0; i < len(args); i++ {
		n, err := strconv.Atoi(args[i])
		switch {
		case args[i] == "--all":
			openOnly = false
		case args[i] == "--limit" && i+1 < len(args):
			i++
			if limit, err = strconv.Atoi(args[i]); err != nil {
				return env.Fail(fmt.Errorf("--limit %q: keine Zahl", args[i]))
			}
		case err == nil:
			id = n
		}
	}
	ps, err := listed(env, openOnly, id)
	if err != nil {
		return env.Fail(err)
	}
	decided := 0
	ps = slices.DeleteFunc(ps, func(p *proposal.Proposal) bool {
		if id != 0 || p.Status == "open" {
			return id != 0 && p.ID != id
		}
		decided++
		p.Reasons, p.Warnings, p.Facts = nil, nil, nil
		return limit > 0 && decided > limit
	})
	if id != 0 && len(ps) == 0 {
		return env.Fail(fmt.Errorf("kein Vorschlag #%d", id))
	}
	full := func(p *proposal.Proposal) bool { return id != 0 || p.Status == "open" }
	domain, box := "", []string(nil)
	if st, err := cli.LoadState(env); err == nil {
		domain, box = st.Box.Domain, st.Warnings
	}
	if env.JSON {
		type withCard struct {
			*proposal.Proposal
			Card   proposal.Decision `json:"card"`
			Wartet []Wait            `json:"wartet,omitempty"` // #1194
		}
		out := []any{}
		for _, p := range ps {
			if full(p) {
				out = append(out, withCard{p, proposal.Card(p, domain, box...), WaitsOf(env, p)})
			} else {
				out = append(out, p)
			}
		}
		if id != 0 {
			return cli.Emit(env, out[0])
		}
		return cli.Emit(env, out)
	}
	if len(ps) == 0 {
		fmt.Fprintln(env.W(), "Inbox leer")
		return 0
	}
	for _, p := range ps {
		fmt.Fprintf(env.W(), "#%-3d %-9s %-8s %-14s %s  (%s)\n", p.ID, p.Status, p.Tier, p.Actor, p.Reason, p.Created.Format("02.01. 15:04"))
		if !full(p) {
			continue
		}
		c := proposal.Card(p, domain, box...)
		fmt.Fprintf(env.W(), "     %s  [%s: %s]\n", c.Summary, c.Risk, c.RiskWhy)
		printWaits(env, p)
		for _, l := range c.Changes {
			fmt.Fprintf(env.W(), "     %s %s\n", l.Op, l.Text)
		}
		for _, i := range c.Impact {
			fmt.Fprintf(env.W(), "     · %s\n", i)
		}
		for _, w := range c.Warnings {
			fmt.Fprintf(env.W(), "     Hinweis: %s\n", w)
		}
		fmt.Fprintf(env.W(), "     %s\n     %s\n     sicherer Knopf: %s\n", c.Why, c.Reversible, c.Primary)
		if c.Decider != "" {
			fmt.Fprintln(env.W(), "    ", c.Decider)
		}
		fmt.Fprintf(env.W(), "     technisch: %s\n", c.Details)
		if p.Class == "human" {
			fmt.Fprintln(env.W(), "     nur ein Mensch kann freigeben:")
			for _, r := range p.Reasons {
				fmt.Fprintln(env.W(), "       -", r)
			}
		}
	}
	return 0
}

// listed: the proposals `laib inbox` shows, the box's template updates of
// one release as one card (#1239); one by its number as it is.
func listed(env *cli.Env, openOnly bool, id int) ([]*proposal.Proposal, error) {
	ps, err := proposal.List(cli.InboxDir(env), openOnly && id == 0)
	if id != 0 {
		return ps, err
	}
	return proposal.Fold(ps), err
}

// recomputeFor is what approve computes p again with when its branch no
// longer merges (#637): the proposer's judge, the templates as they are now.
func recomputeFor(env *cli.Env, st *state.State, p *proposal.Proposal) *proposal.Recompute {
	return &proposal.Recompute{Judge: JudgeFor(st, p.Actor), Template: func(name string) (fs.FS, error) { return TemplateFS(env, name) }}
}

// recomputed is the journal's note on an approve computed again (#637).
func recomputed(p *proposal.Proposal) string {
	if p.Recomputed {
		return " — neu berechnet auf dem aktuellen Stand"
	}
	return ""
}

// stateLoads is the check every approve runs on the merged result (#41):
// the state and its policy load, and render, or main does not move.
func stateLoads(dir string) error {
	st, err := cli.LoadState(&cli.Env{Paths: boxfs.Paths{State: dir}})
	if err != nil {
		return err
	}
	_, err = render.Render(st, nil)
	return err
}

// valueKey is a template value's name at the start of an argument.
var valueKey = regexp.MustCompile(`^[A-Z][A-Z0-9_]*=`)

// isValueArg: KEY=VALUE, not a word of the reason. A value may hold blanks
// when its key is a value's name ("SMTP_FROM=Die Box <box@…>", #359).
func isValueArg(a string) bool {
	return valueKey.MatchString(a) || strings.Contains(a, "=") && !strings.Contains(a, " ")
}

// MayPaths refuses the first path policy.yml does not let the actor's hand
// propose a value at (#598), before anything is written.
func MayPaths(st *state.State, actor string, e proposal.Edit) error {
	paths := slices.Collect(maps.Keys(e.At))
	if len(st.Policy.Hands[proposal.Hand(actor)].Paths) > 0 { // a hand with paths is held to them by --set too
		paths = slices.AppendSeq(paths, maps.Keys(e.Set))
	}
	slices.Sort(paths)
	for _, p := range paths {
		if !policy.MayPath(st.Policy, proposal.Hand(actor), p) {
			return fmt.Errorf("%s darf keinen Wert für %s vorschlagen: policy.yml gibt der Hand diesen Pfad nicht (paths)", proposal.Hand(actor), p)
		}
	}
	return nil
}

const defaultsReason = "Neue Standard-Verben für eingebaute Hände: "

// ProposeDefaults files one proposal that adds the verbs and path grants the built-in hands
// lack against state.DefaultPolicy (#575), and gives one without a verb list the
// default's list, which narrows it (#1365), run by `laib updates --run` right
// after laib-images' ExecStartPre updated Laib, so the new release's
// defaults decide. policy.yml makes it class human. Nothing while one is
// open, nothing again for verbs the owner rejected; a hand whose list is
// not on one line stays the owner's. nil without a proposal.
func ProposeDefaults(ctx context.Context, env *cli.Env, st *state.State) (*proposal.Proposal, error) {
	text, err := os.ReadFile(filepath.Join(env.Paths.State, "policy.yml"))
	if err != nil {
		return nil, err
	}
	var adds []string
	var grants []proposal.Grant
	for _, paths := range []bool{false, true} { // the verbs, then the path grants (#598)
		miss := policy.Missing(st.Policy, paths)
		for _, hand := range slices.Sorted(maps.Keys(miss)) {
			if b, err := policy.Grant(text, hand, paths, miss[hand]...); err == nil {
				text, adds = b, append(adds, defaultsWords(st, hand, paths, miss[hand]))
				grants = append(grants, proposal.Grant{Hand: hand, Paths: paths, Items: miss[hand]})
			}
		}
	}
	// the built-in skills' own tools a narrowed hand lacks (#932) — ops, or the
	// hand a skill is bound to (ADR 0039 §3): DefaultPolicy's ops has no verb
	// list, so the comparison above never sees them; one filed by hand with
	// diag's command (laib propose --grant) is not asked twice
	all, _ := proposal.List(cli.InboxDir(env), false)
	need, by := map[string][]string{}, map[string][]string{}
	for _, sk := range mcp.SkillsFor(env, st, "ops") {
		for _, t := range sk.Tools {
			asked := slices.ContainsFunc(all, func(p *proposal.Proposal) bool {
				return p.Status == "open" && strings.Contains(p.Reason, "Fähigkeit "+sk.Name+" braucht "+t)
			})
			granted := slices.ContainsFunc(grants, func(g proposal.Grant) bool {
				return !g.Paths && slices.Contains(g.Items, t) && g.Hand == skill.Lacks(sk.Denied[t])
			})
			if h := skill.Lacks(sk.Denied[t]); sk.Source == "laib" && sk.Status == "active" && !asked && !granted && h != "" {
				need[h], by[h+" "+t] = append(need[h], t), append(by[h+" "+t], sk.Name)
			}
		}
	}
	for _, h := range slices.Sorted(maps.Keys(need)) {
		slices.Sort(need[h])
		ts := slices.Compact(need[h])
		if b, err := policy.Grant(text, h, false, ts...); err == nil {
			var why []string
			for _, t := range ts {
				why = append(why, "+"+t+" (Fähigkeit "+strings.Join(by[h+" "+t], ", ")+")")
			}
			text, adds = b, append(adds, h+" "+strings.Join(why, " "))
			grants = append(grants, proposal.Grant{Hand: h, Items: ts})
		}
	}
	reason := defaultsReason + strings.Join(adds, ", ")
	if len(adds) == 0 || slices.ContainsFunc(all, func(p *proposal.Proposal) bool {
		return (p.Status == "open" && strings.HasPrefix(p.Reason, defaultsReason)) || (p.Status == "rejected" && p.Reason == reason)
	}) {
		return nil, nil
	}
	p, err := proposal.CreateFromEdit(ctx, env.Paths.State, cli.InboxDir(env), env.Actor, reason, proposal.Edit{Grant: grants}, JudgeFor(st, env.Actor))
	if err != nil {
		return nil, err
	}
	cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "propose", Reason: reason, Result: "info", Detail: fmt.Sprintf("#%d policy.yml (%s)", p.ID, p.Class)})
	return p, nil
}

// defaultsWords: one hand's grant in the reason; a list where it had none narrows it (#1365).
func defaultsWords(st *state.State, hand string, paths bool, items []string) string {
	if !paths && len(st.Policy.Hands[hand].Verbs) == 0 {
		return hand + " nur noch (" + strings.Join(items, ", ") + ")"
	}
	return hand + " +" + strings.Join(items, " +")
}

// grantEdit is `laib propose --grant <hand> <verb>` (#575): one verb added
// to one hand's verb list, as a policy.yml line edit.
func grantEdit(st *state.State, hand, verb string) (proposal.Grant, error) {
	h, ok := st.Policy.Hands[hand]
	switch {
	case !policy.KnownVerbs[verb]:
		return proposal.Grant{}, fmt.Errorf("--grant: %q ist kein Verb von laib", verb)
	case !ok:
		return proposal.Grant{}, fmt.Errorf("--grant: policy.yml kennt keine Hand %q", hand)
	case len(h.Verbs) == 0:
		return proposal.Grant{}, fmt.Errorf("--grant: %s hat keine Verbliste und darf schon jedes Verb bis zu ihrer Obergrenze", hand)
	case slices.Contains(h.Verbs, verb):
		return proposal.Grant{}, fmt.Errorf("--grant: %s darf %s schon", hand, verb)
	}
	return proposal.Grant{Hand: hand, Items: []string{verb}}, nil
}
