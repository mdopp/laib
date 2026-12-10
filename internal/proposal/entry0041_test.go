package proposal

import (
	"slices"
	"strings"
	"testing"
)

// ADR 0041: a value is said on the card by what it is. An entry of the
// box's (a model preset) in its words, its JSON only under Details; a
// template update's values only under Details; a removed value, an image
// and any other value each in their own line.
func TestEachValueIsItsOwnLineOnTheCard(t *testing.T) {
	news := &Proposal{News: []string{"Neu"}}
	plain := &Proposal{}
	entry := Change{Op: "~", Service: "llama", Key: "PRESET_Q", New: `{"alias":"q"}`, Says: "Modell „Q 5“ kommt dazu"}
	cases := []struct {
		name  string
		p     *Proposal
		v     Change
		lines []Line
		tech  []string
	}{
		{"an entry", plain, entry, []Line{{"→", "Sprachmodell: Modell „Q 5“ kommt dazu"}}, []string{`PRESET_Q: (leer) → {"alias":"q"}`}},
		{"a template's retired secret", news, Change{Op: "-", Service: "llama", Key: "OLD", Old: "!secret OLD"}, nil, []string{"Sprachmodell: OLD entfällt, die Vorlage braucht es nicht mehr (bisher ein Geheimnis (OLD))"}},
		{"a template's new value", news, Change{Op: "~", Service: "llama", Key: "PORT", New: "1"}, nil, []string{"Sprachmodell: PORT: (leer) → 1"}},
		{"a template's entry", news, entry, nil, []string{`Sprachmodell: PRESET_Q: (leer) → {"alias":"q"}`}},
		{"a removed value", plain, Change{Op: "-", Service: "llama", Key: "PORT", Old: "a@b"}, []Line{{"−", "Sprachmodell: PORT (bisher a)"}}, nil},
		{"a removed entry", plain, Change{Op: "-", Service: "llama", Key: "PRESET_Q", Old: "{}", Says: "Modell „Q“ entfällt"}, []Line{{"→", "Sprachmodell: Modell „Q“ entfällt"}}, []string{"PRESET_Q: {} → (leer)"}},
		{"another value", plain, Change{Op: "~", Service: "llama", Key: "PORT", Old: "1", New: "2"}, []Line{{"→", "Sprachmodell: PORT: 1 → 2"}}, nil},
	}
	for _, tc := range cases {
		lines, tech := valueLines(tc.p, tc.v)
		if !slices.Equal(lines, tc.lines) || !slices.Equal(tech, tc.tech) {
			t.Errorf("%s: %q %q, want %q %q", tc.name, lines, tech, tc.lines, tc.tech)
		}
	}
	if lines, tech := valueLines(plain, Change{Op: "~", Service: "llama", Key: "IMAGE", Old: "x:1", New: "x:2"}); len(lines) == 0 || !slices.Equal(tech, []string{"IMAGE: x:1 → x:2"}) {
		t.Errorf("an image: %q %q", lines, tech)
	}

	c := Card(&Proposal{Actor: "claude", Reason: "Q 5 testen", Kind: "values", Class: "human", Changes: []Change{entry}}, "box.test")
	if c.Summary != "Sprachmodell: Modell „Q 5“ kommt dazu" || strings.Contains(c.Summary+c.Changes[0].Text, "{") {
		t.Errorf("an entry's card: %q %q", c.Summary, c.Changes)
	}
	if c := Card(&Proposal{Kind: "values", Changes: []Change{entry, {Op: "~", Service: "llama", Key: "PORT", New: "1"}}}, "box.test"); strings.Contains(c.Summary, "Modell") {
		t.Errorf("two values are no entry's headline: %q", c.Summary)
	}
}
