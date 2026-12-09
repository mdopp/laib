package registry

import (
	"context"
	"errors"
	"regexp"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/sysd"
)

// Ablauf L-57. #1520: an image of a registry's service is checked against
// that registry repo's CI, not Laib's: cosign gets the repo's identity, the
// pattern takes its workflows on main and no other repo's, and the refusal
// names the repo. An image of another owner is checked too when the
// registry is that owner's.
func TestARegistrysImageIsCheckedAgainstItsOwnRepo(t *testing.T) {
	real := sysd.Run
	t.Cleanup(func() { sysd.Run = real })
	var signer string
	sysd.Run = func(_ context.Context, name string, args ...string) (string, error) {
		if args[0] == "image" {
			return "[]", nil
		}
		signer = args[slices.Index(args, "--certificate-identity-regexp")+1]
		return "no matching signatures", errors.New("exit status 1")
	}
	d := func(c string) string { return "@sha256:" + strings.Repeat(c, 64) }
	why := Check("mdopp/laib-apps", "ghcr.io/mdopp/modelltest:a"+d("a"), "ghcr.io/mdopp/modelltest:b"+d("b"))
	if !strings.Contains(why, "nicht von der CI von mdopp/laib-apps signiert") || !strings.Contains(why, "no matching signatures") {
		t.Fatalf("the refusal: %q", why)
	}
	re := regexp.MustCompile(signer)
	for id, want := range map[string]bool{
		"https://github.com/mdopp/laib-apps/.github/workflows/apps.yml@refs/heads/main":   true,
		"https://github.com/mdopp/Laib-Apps/.github/workflows/apps.yml@refs/heads/main":   true,
		"https://github.com/mdopp/laib/.github/workflows/frage-image.yml@refs/heads/main": false,
		"https://github.com/mdopp/laib-apps/.github/workflows/apps.yml@refs/heads/x":      false,
		"https://github.com/mdopp/laib-apps2/.github/workflows/apps.yml@refs/heads/main":  false,
		"https://github.com/evil/laib-apps/.github/workflows/apps.yml@refs/heads/main":    false,
	} {
		if re.MatchString(id) != want {
			t.Errorf("%s: matched %v, want %v (pattern %s)", id, !want, want, signer)
		}
	}
	signer = ""
	if why := Check("anna/apps", "ghcr.io/anna/x:1", "ghcr.io/anna/x:1"+d("b")); why == "" || !strings.Contains(signer, "anna/apps") {
		t.Fatalf("another owner's registry image went unchecked: %q %q", why, signer)
	}
}
