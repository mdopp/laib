package review

import (
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/state"
)

// homes ADR 0007: a route that lets paths past the login at home says so
// in the review, new or changed; the same list again says nothing.
func TestLanBypassIsSaid(t *testing.T) {
	neu := state.Route{Host: "www", LanBypass: []string{"/gast/"}}
	if got := lanBypassChange(state.Route{Host: "www"}, neu); len(got) != 1 || !strings.Contains(got[0], "ohne Anmeldung, nur im WLAN zu Hause: /gast/") {
		t.Fatalf("new: %v", got)
	}
	if got := lanBypassChange(neu, neu); got != nil {
		t.Fatalf("unchanged: %v", got)
	}
	if got := lanBypassChange(neu, state.Route{Host: "www"}); got != nil {
		t.Fatalf("taken away: %v", got)
	}
}
