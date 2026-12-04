package policy

import (
	"strings"
	"testing"

	"gopkg.in/yaml.v3"

	"github.com/mdopp/laib/internal/state"
)

// #575: the defaults live in one place (state.DefaultPolicy, what laib init
// writes); Missing names the verbs a built-in hand lacks, Grant adds them as
// a line edit that keeps every comment.
func TestDefaultPolicyIsTheOnePlace(t *testing.T) {
	var p state.Policy
	if err := yaml.Unmarshal([]byte(state.DefaultPolicy), &p); err != nil {
		t.Fatal(err)
	}
	if err := Validate(p); err != nil {
		t.Fatal(err)
	}
	if !MayVerb(p, "homes", "scan") || !MayVerb(p, "homes", "note") || !MayVerb(p, "homes", "aufgabe") || len(Missing(p, false))+len(Missing(p, true)) != 0 { // note: Homes journals who switched in HA (#591)
		t.Fatalf("the defaults lack their own verbs: %v", Missing(p, false))
	}
	if !Allowed(p, "bote", "propose") || !MayVerb(p, "bote", "note") { // note is propose-tier: the Bote journals who switched in HA (#591)
		t.Fatal("the Bote's hand may not note")
	}
	if strings.Join(p.Hands["laib"].Verbs, ",") != strings.Join(state.BoxHand.Verbs, ",") || strings.Join(p.Hands["notify"].Verbs, ",") != strings.Join(state.NotifyHand.Verbs, ",") {
		t.Fatal("the hands Load supplies are not the defaults")
	}
}

func TestMissingAddsToBuiltInVerbListsAndNarrowsTheUnlisted(t *testing.T) {
	cur := state.Policy{Hands: map[string]state.Hand{
		"homes":  {Ceiling: "apply", Verbs: []string{"status", "inbox"}},
		"claude": {Ceiling: "apply"},                            // no list here nor in the defaults: every verb stays
		"notify": {Ceiling: "propose", Verbs: []string{"diag"}}, // the owner's own extra verbs stay
		"kiosk":  {Ceiling: "read", Verbs: []string{"status"}},  // the owner's hand
		"bote":   {Ceiling: "propose"},                          // no list, the defaults have one: it narrows (#1365)
	}}
	got := Missing(cur, false)
	if strings.Join(got["homes"], ",") != "journal,restart,person_invite,person_pending,person_signal,calendar,zuhause,scan,note,tell,aufgabe,wish,module,auslastung,befunde" || strings.Join(got["notify"], ",") != "updates,inbox,note" ||
		strings.Join(got["bote"], ",") != "status,diag,inbox,journal,note,escalate,propose,wish,aufgabe,person_signal,scan" || len(got) != 3 {
		t.Fatalf("%v", got)
	}
	if got := Missing(cur, true); len(got) != 1 || len(got["homes"]) != 2 {
		t.Fatalf("paths: %v", got)
	}
}

func TestGrantIsALineEdit(t *testing.T) {
	text := "tiers: [read]\n# a comment the owner wrote\nhands:\n  homes: {ceiling: apply, verbs: [status, inbox]}   # the family's pages\n  kiosk: {ceiling: read}\napprovals:\n  destroy: {by: human}\n"
	out, err := Grant([]byte(text), "homes", false, "scan", "journal")
	if err != nil {
		t.Fatal(err)
	}
	want := strings.Replace(text, "[status, inbox]", "[status, inbox, scan, journal]", 1)
	if string(out) != want {
		t.Fatalf("got\n%s\nwant\n%s", out, want)
	}
	// a hand without a verb list gets one, after its ceiling: that narrows it (#1365)
	if out, err := Grant([]byte(text), "kiosk", false, "status"); err != nil || !strings.Contains(string(out), "  kiosk: {ceiling: read, verbs: [status]}\n") {
		t.Fatalf("kiosk: %v\n%s", err, out)
	}
	for hand, why := range map[string]string{"nobody": "no such hand", "destroy": "not a hand"} {
		if _, err := Grant([]byte(text), hand, false, "scan"); err == nil {
			t.Fatalf("%s (%s): granted", hand, why)
		}
	}
	block := "hands:\n  homes:\n    ceiling: apply\n    verbs:\n      - status\n"
	if _, err := Grant([]byte(block), "homes", false, "scan"); err == nil {
		t.Fatal("a block list was edited blindly")
	}
}
