package review

import (
	"strings"
	"testing"
)

func pflichtMD(trigger, text string) string {
	return "---\nname: gartenblick\ndescription: Schaut in den Garten.\nmetadata:\n  trigger: \"" + trigger + "\"\n---\n" + text + "\n"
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
		{"its text", pflichtMD("0 10 * * 6", "Schau."), pflichtMD("0 10 * * 6", "Schau genauer."), "ändert den Text der Pflicht gartenblick, nicht ihre Zeit"},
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
