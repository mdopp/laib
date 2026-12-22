package inbox

import (
	"testing"

	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/state"
	"gopkg.in/yaml.v3"
)

// A hand with path grants sets a value there alone, by --path and by --set;
// a hand with a verb list and no paths has no --path, its --set is reviewed
// like any proposal; one without a list names any path.
func TestAHandWithPathsIsHeldToThemBySetToo(t *testing.T) {
	st := &state.State{Policy: state.Policy{Hands: map[string]state.Hand{
		"haushalt": {Ceiling: "propose", Verbs: []string{"propose"}, Paths: []string{"zuhause", "services/*/values.yml:SCANNER"}},
		"bote":     {Ceiling: "propose", Verbs: []string{"propose"}},
		"claude":   {Ceiling: "apply"},
	}}}
	const scanner, other = "services/scan/values.yml:SCANNER", "services/scan/values.yml:HA_URL"
	set := func(keys ...string) proposal.Edit {
		e := proposal.Edit{Set: map[string]string{}}
		for _, k := range keys {
			e.Set[k] = "x"
		}
		return e
	}
	at := func(key string) proposal.Edit { return proposal.Edit{At: map[string]*yaml.Node{key: nil}} }
	for _, c := range []struct {
		hand string
		e    proposal.Edit
		ok   bool
	}{
		{"haushalt", set(scanner), true}, {"haushalt", set(other), false}, {"haushalt", set(scanner, other), false},
		{"haushalt", at("box.yml:zuhause"), true}, {"haushalt", at(other), false},
		{"bote", set(other), true}, {"bote", at(other), false},
		{"claude", set(other), true}, {"claude", at(other), true},
	} {
		if err := MayPaths(st, c.hand, c.e); (err == nil) != c.ok {
			t.Errorf("%s %+v: %v, want allowed %v", c.hand, c.e, err, c.ok)
		}
	}
}
