package inbox

import (
	"testing"

	"github.com/mdopp/laib/internal/state"
)

// #1365: the default sync's reason says a grant as „+verb“ and a new list
// where a hand had none as „nur noch (…)“, since that narrows it.
func TestDefaultsWordsSayWhatNarrows(t *testing.T) {
	st := &state.State{Policy: state.Policy{Hands: map[string]state.Hand{
		"homes": {Ceiling: "apply", Verbs: []string{"status"}},
		"bote":  {Ceiling: "propose"},
	}}}
	for _, c := range []struct {
		hand  string
		paths bool
		want  string
	}{
		{"homes", false, "homes +scan +note"},
		{"bote", false, "bote nur noch (scan, note)"},
		{"bote", true, "bote +scan +note"},
	} {
		if got := defaultsWords(st, c.hand, c.paths, []string{"scan", "note"}); got != c.want {
			t.Errorf("%s paths=%v: %q, want %q", c.hand, c.paths, got, c.want)
		}
	}
}
