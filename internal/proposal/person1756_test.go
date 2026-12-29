package proposal

import (
	"slices"
	"strings"
	"testing"
)

// A repair that also changes box.yml (ending a resident's access, owner
// 2026-12-29) speaks its own sentence; the review's words are details.
func TestARepairWithAFileSaysWhatItDoes(t *testing.T) {
	does, grund := "Der Zugang von anna wird beendet; Dateien, Fotos und Kalender bleiben auf der Box", "eine Reparatur, die niemand kennt (repairs/x.md)"
	p := Proposal{Actor: "homes", Reason: does + " — laib person_remove_kern anna", Tier: "apply", Class: "tree", Kind: "tree", Reasons: []string{grund},
		Files: []string{"box.yml", "repairs/x.md"}, Anchor: Anchor{Does: does, Undo: "neu einladen"}}
	c := Card(&p, "box.test")
	if c.Summary != does {
		t.Errorf("the card says %q", c.Summary)
	}
	if slices.ContainsFunc(c.Impact, func(s string) bool { return strings.Contains(s, "repairs/") }) || !strings.Contains(c.Details, grund) {
		t.Errorf("impact %q, details %q", c.Impact, c.Details)
	}
	if one, _ := Undoing(&p); one {
		t.Error("one tap does not bring an access back")
	}
	p.Anchor.Does = "" // no repair: the reason stands with the consequences
	if c := Card(&p, "box.test"); strings.Contains(c.Details, grund) && !slices.ContainsFunc(c.Impact, func(s string) bool { return s != "" }) {
		t.Errorf("details without a repair: %q", c.Details)
	}
}
