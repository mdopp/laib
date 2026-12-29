package inbox

import (
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/state"
)

// Ending a resident's access (owner 2026-12-29): the card's one sentence, the
// command behind it, and the person out of box.yml only when they are in it.
func TestARemovedPersonLeavesTheBoxFile(t *testing.T) {
	st := &state.State{}
	st.Box.People = map[string][]string{"anna": {"signal:+490000"}}
	for user, inFile := range map[string]bool{"anna": true, "ben": false} {
		var edit proposal.Edit
		var anchor proposal.Anchor
		words, facts, err := rotating(st, "", "person:"+user, false, &edit, &anchor, nil)
		does := "Der Zugang von " + user + " wird beendet; Dateien, Fotos und Kalender bleiben auf der Box"
		if err != nil || !slices.Equal(words, []string{does}) || anchor.Does != does || len(facts) != 2 || !strings.Contains(edit.Patch, "laib person_remove_kern "+user) {
			t.Errorf("%s: %v %+v %v %v", user, words, anchor, facts, err)
		}
		if v, da := edit.At["box.yml:people."+user]; da != inFile || v != nil || len(edit.At) != map[bool]int{true: 1}[inFile] {
			t.Errorf("%s: box.yml %v", user, edit.At)
		}
	}
	st.Box.People = map[string][]string{"MQTT_PASSWORD": {"signal:+490000"}} // a secret's name is no person
	var edit proposal.Edit
	if rotating(st, "", "MQTT_PASSWORD", false, &edit, &proposal.Anchor{}, nil); edit.At != nil {
		t.Errorf("a secret took a person out: %v", edit.At)
	}
}
