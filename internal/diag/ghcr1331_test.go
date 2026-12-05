package diag

import (
	"testing"

	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/state"
)

// #1331: the read token for the household's images is an owner's key of
// the box once it has a registry; Laib's status names it missing only
// while a service of a registry runs an image (a site has none).
func TestTheReadTokenIsMissingOnlyForARegistrysApp(t *testing.T) {
	st, err := state.Load("../../testdata/golden/basic/state")
	if err != nil {
		t.Fatal(err)
	}
	sec := map[string]string{"DNS_API_TOKEN": "x"}
	listed := func() bool {
		for _, k := range render.OwnerSecrets(st) {
			if k.Name == render.GHCRKey {
				return k.Owner != nil && k.Owner.Hilfe != "" && k.Service == ""
			}
		}
		return false
	}
	if listed() {
		t.Fatal("a box without a registry is asked for the read token")
	}
	st.Box.Registries = []state.Registry{{Name: "laib-apps", URL: "https://github.com/mdopp/laib-apps"}}
	if !listed() {
		t.Fatal("a box with a registry has no form for the read token")
	}
	if fs := keyFindings(st, sec); len(fs) != 0 {
		t.Fatalf("no app of the registry runs, yet: %+v", fs)
	}
	who := st.Services["whoami"]
	who.Contract.Template.Registry, who.Contract.Kind = "laib-apps", "site"
	if fs := keyFindings(st, sec); len(fs) != 0 {
		t.Fatalf("a site has no image: %+v", fs)
	}
	who.Contract.Kind = ""
	fs := keyFindings(st, sec)
	if len(fs) != 1 || fs[0].Topic != render.GHCRKey || fs[0].Fix != "Schlüssel hinterlegen: https://laib.example.home/schluessel?name=GHCR_READ_TOKEN" {
		t.Fatalf("an app of the registry without the read token: %+v", fs)
	}
	if fs := keyFindings(st, map[string]string{"DNS_API_TOKEN": "x", render.GHCRKey: "t"}); len(fs) != 0 {
		t.Fatalf("the token there: %+v", fs)
	}
}
