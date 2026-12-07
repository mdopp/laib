package policy

import (
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/state"
)

// ADR 0039 §3: a skill runs under the hand policy.yml binds it to, ops when
// none; a binding names a hand that exists and is no human's; a skill's
// switch is active or paused.
func TestASkillsHandAndItsLines(t *testing.T) {
	hands := map[string]state.Hand{"ops": {Ceiling: "apply"}, "eng": {Ceiling: "propose", Verbs: []string{"note"}}, "human": {Ceiling: "destroy"}}
	p := state.Policy{Hands: hands, SkillHands: map[string]string{"nutzung": "eng"}, Skills: map[string]string{"nutzung": "paused", "vorfall": "active"}}
	if err := Validate(p); err != nil {
		t.Fatal(err)
	}
	if SkillHand(p, "nutzung") != "eng" || SkillHand(p, "vorfall") != "ops" {
		t.Errorf("hands: %s %s", SkillHand(p, "nutzung"), SkillHand(p, "vorfall"))
	}
	for _, c := range []struct {
		skills, binding map[string]string
		want            string
	}{
		{map[string]string{"x": "an"}, nil, "skills.x must be active or paused"},
		{nil, map[string]string{"x": "gibtsnicht"}, "skillHands.x"},
		{nil, map[string]string{"x": "human"}, "skillHands.x"},
	} {
		q := state.Policy{Hands: hands, Skills: c.skills, SkillHands: c.binding}
		if err := Validate(q); err == nil || !strings.Contains(err.Error(), c.want) {
			t.Errorf("%v %v: %v, want %q", c.skills, c.binding, err, c.want)
		}
	}
}
