package pages

import (
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/state"
)

// #1429: an open Inbox card offers „Mit der Box besprechen“, a link to
// Homes for exactly this entry — and still its own Freigeben and Ablehnen:
// talking about it decides nothing. Without Homes or the Bote's board the
// link is not there (it would lead nowhere).
// Ablauf L-110
func TestAnOpenCardOffersToTalkItThroughWithTheBox(t *testing.T) {
	env := fixture856(t)
	p := &proposal.Proposal{ID: 12, Actor: "claude", Reason: "whoami bekommt mehr Speicher", Status: "open", Tier: "apply",
		Files: []string{"services/whoami/values.yml"}, Created: time.Now()}
	r := httptest.NewRequest("GET", "/inbox", nil)
	all := []*proposal.Proposal{p}

	with := card(r, env, all, p, "box.test", nil, "", "https://www.box.test/")
	want := `<a href="https://www.box.test/auftraege/besprechen/12">Mit der Box besprechen ›</a>`
	if !strings.Contains(with, want) {
		t.Fatalf("the card has no link to talk it through:\n%s", with)
	}
	for _, still := range []string{`action=/inbox/12/approve`, `action=/inbox/12/reject`} {
		if !strings.Contains(with, still) {
			t.Errorf("the card lost its decision (%s): talking it through must not replace deciding", still)
		}
	}
	if strings.Index(with, want) > strings.Index(with, "<details>") {
		t.Error("the link hides under Details: it belongs beside the decision")
	}
	if without := card(r, env, all, p, "box.test", nil, "", ""); strings.Contains(without, "besprechen") {
		t.Errorf("without Homes and the Bote the card links nowhere:\n%s", without)
	}
}

// The link is built from Homes' address and the entry's number only, as
// one escaped attribute: nothing of the proposal's text rides into it.
func TestTheTalkLinkCarriesOnlyTheNumber(t *testing.T) {
	if got := besprechen(`https://www.box.test/"><script>`, 3); strings.Contains(got, "<script>") {
		t.Fatalf("Homes' address is not escaped: %s", got)
	}
	if got := besprechen("https://www.box.test", 3); !strings.Contains(got, `href="https://www.box.test/auftraege/besprechen/3"`) {
		t.Fatalf("no slash between address and path: %s", got)
	}
}

// The link is there only while the box has Homes and the Bote: the talk
// is on the Bote's board, and Homes' app opens it.
func TestTheTalkNeedsHomesAndTheBote(t *testing.T) {
	homes := &state.Service{Name: "homes", Contract: state.Contract{Provides: []string{"homes"}, Routes: []state.Route{{Host: "www"}}}}
	st := &state.State{Services: map[string]*state.Service{"homes": homes}}
	st.Box.Domain = "box.test"
	if got := talkTo(st); got != "" {
		t.Errorf("no Bote, no board, but a link to %q", got)
	}
	st.Services["bote"] = &state.Service{Name: "bote"}
	if got := talkTo(st); got != "https://www.box.test/" {
		t.Errorf("Homes and the Bote: link to %q, want Homes' address", got)
	}
	delete(st.Services, "homes")
	if got := talkTo(st); got != "" {
		t.Errorf("no Homes, but a link to %q", got)
	}
}
