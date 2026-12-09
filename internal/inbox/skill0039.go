package inbox

import (
	"bytes"
	"context"
	"crypto/sha256"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"slices"
	"strings"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/skill"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/skills"
	"gopkg.in/yaml.v3"
)

// The box's own skills (ADR 0039 §7): a skill written with the owner on a
// card enters the state repo by one proposal — its folder and its binding
// in policy.yml — and no Laib release touches it. A skill of a shipped
// one's name overrides it; the proposal keeps the shipped version it
// overrides beside it (skills/<name>/.laib/), so a release that changes that
// skill can show the owner the diff. Both are class human: files under
// skills/ and policy.yml.

// skillEdit is laib propose --skill <name> --hand <hand> [--decke <ceiling>]
// with the SKILL.md on stdin. A hand that may do more than propose is bound
// only when the proposer names its ceiling (--decke), and the card says it;
// no hand of a human's, and no verb of tier destroy is in any skill's
// vocabulary.
func skillEdit(st *state.State, name, hand, decke string, md []byte) (proposal.Edit, error) {
	if why := skill.Check(name, md); why != "" {
		return proposal.Edit{}, fmt.Errorf("SKILL.md: %s", why)
	}
	if wer := skill.WerOf(md); wer != "laib" { // the Werkstatt's lane or nobody runs it: no hand to bind
		if hand != "" {
			return proposal.Edit{}, fmt.Errorf("ein Skill mit wer: %s läuft unter keiner Hand von Laib (eine Routine in ihrer Spur, metadata.lane): ohne --hand", wer)
		}
		// At empty, not nil: the edit is its folder alone, no binding in policy.yml
		return proposal.Edit{Files: map[string][]byte{"skills/" + name + "/" + skill.PflichtFile: md}, At: map[string]*yaml.Node{}}, nil
	}
	h, ok := st.Policy.Hands[hand]
	if !ok || policy.IsHuman(hand) {
		return proposal.Edit{}, fmt.Errorf("%q ist keine Hand, unter der eine Pflicht laufen kann", hand)
	}
	if above := policy.Index(h.Ceiling) > policy.Index("propose"); above && decke != h.Ceiling {
		return proposal.Edit{}, fmt.Errorf("die Hand %s darf mehr als vorschlagen (Decke %s): nenne die Decke ausdrücklich (--decke %s); ein Mensch gibt diese Bindung dann einzeln frei", hand, h.Ceiling, h.Ceiling)
	}
	files := map[string][]byte{"skills/" + name + "/" + skill.PflichtFile: md}
	for _, f := range []string{skill.PflichtFile, "skill.yml"} {
		if b, err := fs.ReadFile(skills.FS, name+"/"+f); err == nil {
			files["skills/"+name+"/.laib/"+f] = b // the shipped version it overrides
		}
	}
	return proposal.Edit{Files: files, At: map[string]*yaml.Node{"policy.yml:skillHands." + name: {Kind: yaml.ScalarNode, Value: hand}}}, nil
}

// boxSkill: the edit of laib propose --skill, the SKILL.md read from stdin;
// it stands alone, a box skill and its hand being one card. Without
// --skill or --hand the edit is returned as it is.
func boxSkill(env *cli.Env, st *state.State, box map[string]string, edit proposal.Edit) (proposal.Edit, error) {
	if len(box) == 0 {
		return edit, nil
	}
	if edit.Patch != "" || edit.Set != nil || edit.Add != nil || edit.Grant != nil || edit.At != nil {
		return edit, errors.New("--skill steht allein: ein Skill der Box und seine Hand sind eine Karte")
	}
	md, err := io.ReadAll(io.LimitReader(env.Stdin(), 64<<10))
	if err != nil {
		return edit, err
	}
	return skillEdit(st, box["--skill"], box["--hand"], box["--decke"], md)
}

// ProposeOverrides: for each skill the box overrides whose shipped version
// this release changed, one card with the diff between the shipped version
// it overrode and the new one (the card's own diff of .laib/). Approved it
// records the new one as seen; the box's version stays until the owner
// changes it. Asked once per shipped version: open or rejected, not again.
func ProposeOverrides(ctx context.Context, env *cli.Env, st *state.State) ([]*proposal.Proposal, error) {
	bases, _ := filepath.Glob(filepath.Join(env.Paths.State, "skills", "*", ".laib", "*"))
	all, _ := proposal.List(cli.InboxDir(env), false)
	var out []*proposal.Proposal
	for _, base := range bases {
		name, file := filepath.Base(filepath.Dir(filepath.Dir(base))), filepath.Base(base)
		was, err1 := os.ReadFile(base)
		now, err2 := fs.ReadFile(skills.FS, name+"/"+file)
		if err1 != nil || err2 != nil || bytes.Equal(was, now) {
			continue
		}
		reason := fmt.Sprintf("Laib bringt eine neue Fassung der Pflicht %s, die diese Box mit ihrer eigenen überschreibt (Stand %.8x)", name, sha256.Sum256(now))
		if slices.ContainsFunc(all, func(p *proposal.Proposal) bool {
			return p.Reason == reason && (p.Status == "open" || p.Status == "rejected")
		}) {
			continue
		}
		rel := strings.TrimPrefix(base, env.Paths.State+string(filepath.Separator))
		p, err := proposal.CreateFromEdit(ctx, env.Paths.State, cli.InboxDir(env), env.Actor, reason, proposal.Edit{Files: map[string][]byte{filepath.ToSlash(rel): now}}, JudgeFor(st, env.Actor))
		if err != nil {
			return out, err
		}
		cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "propose", Reason: reason, Result: "info", Detail: fmt.Sprintf("#%d %s (%s)", p.ID, rel, p.Class)})
		out = append(out, p)
	}
	return out, nil
}
