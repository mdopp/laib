package inbox

import (
	"testing"

	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/state"
)

// Ablauf L-57. #1520: a new image of a service from a registry is checked
// against the CI of the repo its template came from, when that repo's
// owner publishes it; a built-in's, a third party's image and an unknown
// registry's fall to Laib's own check, and the repo reaches CheckImage.
func TestARegistrysServiceIsSignedByItsRepo(t *testing.T) {
	svc := func(reg string) *state.Service {
		return &state.Service{Contract: state.Contract{Template: state.TemplateRef{Registry: reg}}}
	}
	st := &state.State{
		Box:      state.Box{Registries: []state.Registry{{Name: "laib-apps", URL: "https://github.com/mdopp/laib-apps.git"}, {Name: "fremd", URL: "https://gitlab.com/x/y"}, {Name: "anna", URL: "https://github.com/Anna/apps"}}},
		Services: map[string]*state.Service{"modelltest": svc("laib-apps"), "homes": svc(""), "alt": svc("weg"), "gl": svc("fremd"), "annas": svc("anna")},
	}
	real := CheckImage
	t.Cleanup(func() { CheckImage = real })
	var got string
	CheckImage = func(repo, old, image string) string { got = repo; return "" }
	for _, c := range []struct{ service, image, want string }{
		{"modelltest", "ghcr.io/mdopp/modelltest:x@sha256:a", "mdopp/laib-apps"},
		{"modelltest", "docker.io/library/postgres:16@sha256:a", ""},
		{"modelltest", "ghcr.io/mdopp-evil/modelltest@sha256:a", ""},
		{"homes", "ghcr.io/mdopp/homes:latest@sha256:a", ""},
		{"alt", "ghcr.io/mdopp/alt@sha256:a", ""},
		{"gl", "ghcr.io/x/y@sha256:a", ""},
		{"neu", "ghcr.io/mdopp/neu@sha256:a", ""},
		{"annas", "ghcr.io/anna/x@sha256:a", "Anna/apps"},
	} {
		got = "?"
		checkImage(st, proposal.Change{Op: "~", Service: c.service, Key: "IMAGE", Old: "x", New: c.image})
		if got != c.want {
			t.Errorf("%s %s: repo %q, want %q", c.service, c.image, got, c.want)
		}
	}
}
