package review

import (
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/state"
)

// homes ADR 0013: a home-only name that opens to devices outside says so, once.
func TestCertifiedIsSaid(t *testing.T) {
	zu := state.Route{Host: "photos", Exposure: "internal", Auth: "none"}
	auf := zu
	auf.Certified.When, auf.Certified.Ask = "AN", "127.0.0.1:8650/x"
	if got := reachChange(zu, auf); len(got) != 1 || !strings.Contains(got[0], "macht photos aus dem Internet erreichbar, nur für Geräte mit") {
		t.Fatalf("on: %v", got)
	}
	if got := append(reachChange(auf, auf), reachChange(auf, zu)...); got != nil {
		t.Fatalf("unchanged or off: %v", got)
	}
}
