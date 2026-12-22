package proposal

import (
	"slices"
	"testing"
)

// A changed value the template does not leave free is a person's reason on
// any proposal but a template's update, whose new values are the template's.
func TestAChangedSettingIsAReasonButForATemplatesUpdate(t *testing.T) {
	v := Verdict{Human: []string{"a"}, Settings: []string{"b"}}
	for kind, want := range map[string][]string{"values": {"a", "b"}, "patch": {"a", "b"}, "tree": {"a", "b"}, "template-update": {"a"}} {
		if p := judged(kind, v, ""); !slices.Equal(p.Reasons, want) || p.Class != "human" {
			t.Errorf("%s: %v %s, want %v", kind, p.Reasons, p.Class, want)
		}
	}
	v = Verdict{Settings: []string{"b"}}
	if p := judged("template-update", v, " M a\n?? b/c"); p.Class != "template-update" || !slices.Equal(p.Files, []string{"a", "b/c"}) {
		t.Errorf("an update of values alone: %s %v", p.Class, p.Files)
	}
	if p := judged("values", v, ""); p.Class != "human" {
		t.Errorf("a setting alone: %s", p.Class)
	}
}
