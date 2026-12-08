package inbox

import (
	"context"
	"io/fs"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/sysd"
	"github.com/mdopp/laib/skills"
)

const gartenblickMD = "---\nname: gartenblick\ndescription: Schaut jeden Morgen, ob der Rasensprenger lief.\nmetadata:\n  wer: laib\n  trigger: \"0 7 * * *\"\nallowed-tools: laib_status laib_note\n---\nSieh nach und schreib eine Notiz.\n"

// skillBox: the golden basic state as a git repo with a policy that has
// pflicht-lesen (propose) and ops (apply); git is real, the rest faked.
func skillBox(t *testing.T) *cli.Env {
	t.Helper()
	real := sysd.Run
	env, _, _ := chainBox(t)
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		if name == "git" {
			return real(ctx, name, args...)
		}
		return "", os.ErrNotExist
	}
	pol := "tiers: [read, propose, apply, destroy]\nhands:\n  ops: {ceiling: apply}\n  pflicht-lesen: {ceiling: propose, verbs: [status, diag, journal, inbox, note]}\n  arbeiter: {ceiling: propose, verbs: [status, propose]}\n  human: {ceiling: destroy}\n"
	os.WriteFile(filepath.Join(env.Paths.State, "policy.yml"), []byte(pol), 0o644)
	gitT(t, env.Paths.State, "init", "-q", "-b", "main")
	gitT(t, env.Paths.State, "add", "-A")
	gitT(t, env.Paths.State, "commit", "-q", "-m", "init")
	return env
}

func proposeSkill(t *testing.T, env *cli.Env, md string, args ...string) (int, string) {
	t.Helper()
	var out strings.Builder
	e := *env
	e.Out, e.ErrOut, e.In = &out, &out, strings.NewReader(md)
	code := Propose(context.Background(), &e, args)
	return code, out.String()
}

// ADR 0039 §7, Ablauf L-150: a skill written with the owner on a card is
// one proposal — its folder in the state repo and its binding in
// policy.yml — that only a human frees; main is untouched until then.
func TestABoxSkillIsOneCardWithItsFolderAndItsHand(t *testing.T) {
	env := skillBox(t)
	env.Actor = "arbeiter"
	code, out := proposeSkill(t, env, gartenblickMD, "--skill", "gartenblick", "--hand", "pflicht-lesen", "Gartenblick, mit dem Besitzer geschrieben")
	if code != cli.ExitOK || !strings.Contains(out, "Nur ein Mensch kann ihn freigeben:\n  - ") {
		t.Fatalf("exit %d: %s", code, out)
	}
	if es, _ := journal.Read(env.Paths.Journal, time.Time{}); len(es) == 0 || !strings.Contains(es[len(es)-1].Detail, "(human: ") {
		t.Errorf("the journal line lacks the class and the reasons: %+v", es)
	}
	ps, _ := proposal.List(cli.InboxDir(env), true)
	if len(ps) != 1 {
		t.Fatalf("want one card: %d", len(ps))
	}
	p := ps[0]
	if p.Class != "human" || !slices.Equal(p.Files, []string{"policy.yml", "skills/gartenblick/SKILL.md"}) {
		t.Errorf("class %s, files %v", p.Class, p.Files)
	}
	said := strings.Join(p.Reasons, "\n")
	for _, want := range []string{"gibt dem Operator die Pflicht gartenblick, Zeit „0 7 * * *“", "lässt die Pflicht gartenblick unter der Hand pflicht-lesen laufen (Decke propose)"} {
		if !strings.Contains(said, want) {
			t.Errorf("the card does not say %q:\n%s", want, said)
		}
	}
	diff := proposal.Diff(context.Background(), env.Paths.State, p)
	if !strings.Contains(diff, "+  gartenblick: pflicht-lesen") || !strings.Contains(diff, "+allowed-tools: laib_status laib_note") {
		t.Errorf("the card's diff:\n%s", diff)
	}
	if _, err := os.Stat(filepath.Join(env.Paths.State, "skills", "gartenblick")); err == nil {
		t.Error("main has the skill before a human decided")
	}
}

// What the kernel refuses before a card exists: a file it would not run, a
// hand that is none or a human's, a hand above propose without its ceiling
// named, and a skill proposal mixed with another edit.
func TestABoxSkillsBounds(t *testing.T) {
	env := skillBox(t)
	for _, c := range []struct {
		md   string
		args []string
		want string
	}{
		{strings.Replace(gartenblickMD, "name: gartenblick", "name: anders", 1), []string{"--skill", "gartenblick", "--hand", "pflicht-lesen"}, "muss der Name des Ordners sein"},
		{strings.Replace(gartenblickMD, "laib_note", "laib_approve", 1), []string{"--skill", "gartenblick", "--hand", "pflicht-lesen"}, "laib_approve gehört nicht"},
		{gartenblickMD, []string{"--skill", "gartenblick", "--hand", "gibtsnicht"}, "keine Hand"},
		{gartenblickMD, []string{"--skill", "gartenblick", "--hand", "human"}, "keine Hand"},
		{gartenblickMD, []string{"--skill", "gartenblick", "--hand", "ops"}, "darf mehr als vorschlagen (Decke apply): nenne die Decke ausdrücklich (--decke apply)"},
		{gartenblickMD, []string{"--skill", "gartenblick", "--hand", "ops", "--decke", "propose"}, "nenne die Decke ausdrücklich"},
		{gartenblickMD, []string{"--skill", "gartenblick", "--hand", "pflicht-lesen", "--set", "services/whoami/values.yml:X=1"}, "--skill steht allein"},
		{gartenblickMD, []string{"--skill", "gartenblick", "--hand"}, "keine Hand"},
	} {
		code, out := proposeSkill(t, env, c.md, append([]string{"Gartenblick"}, c.args...)...)
		if code == cli.ExitOK || !strings.Contains(out, c.want) {
			t.Errorf("%v: exit %d, %q, want %q", c.args, code, out, c.want)
		}
	}
	if code, out := proposeSkill(t, env, "", "Gartenblick", "--set"); code == cli.ExitOK || !strings.Contains(out, "--set wants path:KEY=VALUE") {
		t.Errorf("--set without its value: exit %d, %q", code, out)
	}
	if ps, _ := proposal.List(cli.InboxDir(env), true); len(ps) != 0 {
		t.Errorf("a refused skill left a card: %d", len(ps))
	}
	// named, the stronger hand is filed — and the card says what it may do
	code, out := proposeSkill(t, env, gartenblickMD, "--skill", "gartenblick", "--hand", "ops", "--decke", "apply", "Gartenblick")
	ps, _ := proposal.List(cli.InboxDir(env), true)
	if code != cli.ExitOK || len(ps) != 1 || !strings.Contains(strings.Join(ps[0].Reasons, "\n"), "darf mehr als vorschlagen, etwa neu starten oder anwenden — gib diese Karte einzeln frei") {
		t.Fatalf("exit %d %s: %+v", code, out, ps)
	}
}

// Overriding a shipped skill is deliberate: the card says it replaces
// Laib's, and the shipped version it overrides is kept beside it.
func TestOverridingAShippedSkillKeepsWhatItOverrides(t *testing.T) {
	env := skillBox(t)
	name := "aktualisierung"
	shipped, err := fs.ReadFile(skills.FS, name+"/SKILL.md")
	if err != nil {
		t.Skip("aktualisierung is not a SKILL.md in this tree")
	}
	md := strings.Replace(string(shipped), "0 10 * * 6", "0 9 * * 6", 1)
	if code, out := proposeSkill(t, env, md, "--skill", name, "--hand", "pflicht-lesen", "Samstags eine Stunde früher"); code != cli.ExitOK {
		t.Fatalf("exit %d: %s", code, out)
	}
	ps, _ := proposal.List(cli.InboxDir(env), true)
	p := ps[0]
	if !slices.Contains(p.Files, "skills/aktualisierung/.laib/SKILL.md") || !strings.Contains(strings.Join(p.Reasons, "\n"), "ersetzt die Pflicht gleichen Namens, die Laib mitbringt") {
		t.Errorf("files %v, reasons %v", p.Files, p.Reasons)
	}
	if b := gitT(t, env.Paths.State, "show", p.Branch+":skills/aktualisierung/.laib/SKILL.md"); b != strings.TrimSpace(string(shipped)) {
		t.Errorf("the kept version is not the shipped one:\n%s", b)
	}
}

// ADR 0039 §7, Ablauf L-151: a release that changes a skill the box
// overrides makes one card with the diff between the shipped version the
// box overrode and the new one; the box's own version stays; asked once.
func TestAReleaseThatChangesAnOverriddenSkillMakesACardWithTheDiff(t *testing.T) {
	env := skillBox(t)
	name := "aktualisierung"
	shipped, err := fs.ReadFile(skills.FS, name+"/SKILL.md")
	if err != nil {
		t.Skip("aktualisierung is not a SKILL.md in this tree")
	}
	dir := filepath.Join(env.Paths.State, "skills", name)
	os.MkdirAll(filepath.Join(dir, ".laib"), 0o755)
	own := strings.Replace(string(shipped), "0 10 * * 6", "0 9 * * 6", 1)
	old := strings.Replace(string(shipped), "Zum Schluss note", "Am Ende note", 1)
	os.WriteFile(filepath.Join(dir, "SKILL.md"), []byte(own), 0o644)
	os.WriteFile(filepath.Join(dir, ".laib", "SKILL.md"), []byte(old), 0o644)
	gitT(t, env.Paths.State, "add", "-A")
	gitT(t, env.Paths.State, "commit", "-q", "-m", "the box's own aktualisierung")
	st, err := cli.LoadState(env)
	if err != nil {
		t.Fatal(err)
	}
	env.Actor = "laib"
	ps, err := ProposeOverrides(context.Background(), env, st)
	if err != nil || len(ps) != 1 {
		t.Fatalf("want one card: %v %v", ps, err)
	}
	p := ps[0]
	diff := proposal.Diff(context.Background(), env.Paths.State, p)
	if p.Class != "human" || !slices.Equal(p.Files, []string{"skills/aktualisierung/.laib/SKILL.md"}) || !strings.Contains(diff, "-Am Ende note") || !strings.Contains(diff, "+Zum Schluss note") {
		t.Errorf("class %s files %v diff:\n%s", p.Class, p.Files, diff)
	}
	if !strings.Contains(strings.Join(p.Reasons, "\n"), "die eigene Fassung der Box bleibt") {
		t.Errorf("reasons: %v", p.Reasons)
	}
	if b, _ := os.ReadFile(filepath.Join(dir, "SKILL.md")); string(b) != own {
		t.Error("the box's own version changed")
	}
	if again, err := ProposeOverrides(context.Background(), env, st); len(again) != 0 || err != nil {
		t.Errorf("asked again while #%d is open: %v", p.ID, err)
	}
	if err := proposal.Reject(context.Background(), env.Paths.State, cli.InboxDir(env), p, "human:test", "nein"); err != nil {
		t.Fatal(err)
	}
	if again, err := ProposeOverrides(context.Background(), env, st); len(again) != 0 || err != nil {
		t.Errorf("asked again after the owner said no: %v", err)
	}
	os.WriteFile(filepath.Join(dir, ".laib", "SKILL.md"), shipped, 0o644)
	gitT(t, env.Paths.State, "commit", "-qam", "seen")
	os.RemoveAll(cli.InboxDir(env))
	if again, err := ProposeOverrides(context.Background(), env, st); len(again) != 0 || err != nil {
		t.Errorf("a base equal to the shipped version made a card: %v %v", again, err)
	}
}

// ADR 0039, Addendum 3, Ablauf L-112: a Werkstatt routine is a box skill
// with wer werkstatt — its folder alone, no hand of Laib's bound, its time
// on the card; one with a --hand is refused.
func TestARoutineIsABoxSkillWithoutAHand(t *testing.T) {
	env := skillBox(t)
	env.Actor = "arbeiter"
	md := strings.Replace(strings.Replace(gartenblickMD, "wer: laib", "wer: werkstatt", 1), "allowed-tools: laib_status laib_note\n", "", 1)
	if code, out := proposeSkill(t, env, md, "--skill", "gartenblick", "--hand", "pflicht-lesen", "x"); code == cli.ExitOK || !strings.Contains(out, "ohne --hand") {
		t.Errorf("a routine bound to a hand: exit %d: %s", code, out)
	}
	code, out := proposeSkill(t, env, md, "--skill", "gartenblick", "--hand", "", "Gartenblick für die Werkstatt")
	if code != cli.ExitOK {
		t.Fatalf("exit %d: %s", code, out)
	}
	ps, _ := proposal.List(cli.InboxDir(env), true)
	if len(ps) != 1 || ps[0].Class != "human" || !slices.Equal(ps[0].Files, []string{"skills/gartenblick/SKILL.md"}) || !strings.Contains(strings.Join(ps[0].Reasons, " "), "gibt der Werkstatt die Routine gartenblick, Zeit „0 7 * * *“") {
		t.Errorf("the routine's card: %+v", ps)
	}
}
