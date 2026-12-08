package review

import (
	"strings"
	"testing"
)

func pflichtMD(trigger, text string) string {
	return "---\nname: gartenblick\ndescription: Schaut in den Garten.\nmetadata:\n  wer: laib\n  trigger: \"" + trigger + "\"\n---\n" + text + "\n"
}

func routineMD(trigger, text string) string {
	return strings.Replace(pflichtMD(trigger, text), "wer: laib", "wer: werkstatt", 1)
}

func mitWerkzeugen(tools string) string {
	return strings.Replace(pflichtMD("0 10 * * 6", "Schau."), "metadata:", "allowed-tools: "+tools+"\nmetadata:", 1)
}

// Ablauf L-108 (ADR 0039): a Pflicht's time is a box change. A new Pflicht
// and a changed time are a human's, and the card names the time before and
// after; a change of its text alone is a human's too (the Operator's work is
// ADR 0023's), and says the time stays.
func TestAChangedPflichtTimeIsAHumansProposal(t *testing.T) {
	const path = "skills/gartenblick/SKILL.md"
	for _, c := range []struct {
		name          string
		before, after string
		want          string
	}{
		{"new", "", pflichtMD("0 10 * * 6", "Schau."), "gibt dem Operator die Pflicht gartenblick, Zeit „0 10 * * 6“"},
		{"its time", pflichtMD("0 10 * * 6", "Schau."), pflichtMD("0 9 * * 6", "Schau."), "ändert die Zeit der Pflicht gartenblick: „0 10 * * 6“ → „0 9 * * 6“"},
		{"to takt", pflichtMD("0 10 * * 6", "Schau."), pflichtMD("takt", "Schau."), "„0 10 * * 6“ → „takt“"},
		{"its text", pflichtMD("0 10 * * 6", "Schau."), pflichtMD("0 10 * * 6", "Schau genauer."), "ändert den Text der Pflicht gartenblick, nicht ihre Zeit und nicht ihre Werkzeuge"},
		// #1442: what it may do is no text change, and a head that no longer parses says so
		{"its tools", mitWerkzeugen("laib_note"), mitWerkzeugen("laib_note laib_propose"), "ändert, was die Pflicht gartenblick tun darf: Werkzeuge „laib_note“ → „laib_note laib_propose“"},
		{"new with tools", "", mitWerkzeugen("laib_note"), "Zeit „0 10 * * 6“, Werkzeuge „laib_note“"},
		{"its head broken", mitWerkzeugen("laib_note"), "---\nname: gartenblick\nallowed-tools: [kaputt\n---\nSchau.\n", "so, dass ihr Kopf (Zeit, Werkzeuge) nicht mehr lesbar ist"},
	} {
		t.Run(c.name, func(t *testing.T) {
			base, changed := copyTree(t, golden), copyTree(t, golden)
			if c.before != "" {
				write(t, base, path, c.before, 0o644)
			}
			write(t, changed, path, c.after, 0o644)
			r := Dirs(base, changed)
			if got := strings.Join(r.Human, " | "); !strings.Contains(got, c.want) {
				t.Errorf("want a human's reason with %q, got: %q", c.want, got)
			}
		})
	}
}

// Ablauf L-112 (ADR 0039 §5, Addendum 3): a Werkstatt routine the owner
// sets on the box (skills/, metadata.wer werkstatt) enters the state repo
// only by a human's proposal, its time on the card as a Pflicht's; a
// Grundsatz (wer lesen) is said as one.
func TestARoutineOfTheWerkstattIsAHumansProposalWithItsTime(t *testing.T) {
	for _, c := range []struct {
		name, path    string
		before, after string
		want          string
	}{
		{"new", "skills/gartenblick/SKILL.md", "", routineMD("0 10 * * 6", "Schau."), "gibt der Werkstatt die Routine gartenblick, Zeit „0 10 * * 6“"},
		{"its time", "skills/gartenblick/SKILL.md", routineMD("0 10 * * 6", "Schau."), routineMD("0 9 * * 1", "Schau."), "ändert die Zeit der Routine gartenblick: „0 10 * * 6“ → „0 9 * * 1“"},
		{"its text", "skills/gartenblick/SKILL.md", routineMD("0 10 * * 6", "Schau."), routineMD("0 10 * * 6", "Schau genauer."), "ändert den Text der Routine gartenblick, nicht ihre Zeit"},
		{"a Grundsatz", "skills/gartenblick/SKILL.md", "", strings.Replace(pflichtMD("", "Lies."), "wer: laib", "wer: lesen", 1), "gibt der Werkstatt den Grundsatz gartenblick"},
	} {
		t.Run(c.name, func(t *testing.T) {
			base, changed := copyTree(t, golden), copyTree(t, golden)
			if c.before != "" {
				write(t, base, c.path, c.before, 0o644)
			}
			write(t, changed, c.path, c.after, 0o644)
			r := Dirs(base, changed)
			if got := strings.Join(r.Human, " | "); !strings.Contains(got, c.want) {
				t.Errorf("want a human's reason with %q, got: %q", c.want, got)
			}
		})
	}
}
