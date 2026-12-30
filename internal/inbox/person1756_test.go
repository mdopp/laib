package inbox

import (
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/state"
)

// Ending a resident's access (owner 2026-12-29): the card's one sentence and the
// command behind it, laib's own; box.yml is the command's, once the account is gone (#1766).
func TestTheCardThatEndsAnAccessOnlyRunsItsCommand(t *testing.T) {
	st := &state.State{}
	st.Box.People = map[string][]string{"anna": {"signal:+490000"}}
	for _, user := range []string{"anna", "ben"} {
		var edit proposal.Edit
		var anchor proposal.Anchor
		words, facts, err := rotating(st, "", "person:"+user, false, &edit, &anchor, nil)
		does := "Der Zugang von " + user + " wird beendet; Dateien, Fotos und Kalender bleiben auf der Box"
		if err != nil || !slices.Equal(words, []string{does}) || anchor.Does != does || len(facts) != 2 || !strings.Contains(edit.Patch, "laib person_remove_kern "+user) {
			t.Errorf("%s: %v %+v %v %v", user, words, anchor, facts, err)
		}
		if edit.At != nil || !edit.Own {
			t.Errorf("%s: %+v", user, edit)
		}
	}
}
