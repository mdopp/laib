package registry

import (
	"context"
	"errors"
	"regexp"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/sysd"
)

// ADR 0034, decision 3: our own image counts as ours only with a signature
// from a workflow of the owner's repositories on main, checked by the
// pinned cosign; what cosign refuses is a reason in words, never a pass.
func TestVerifyChecksOurCIsSignature(t *testing.T) {
	real := sysd.Run
	t.Cleanup(func() { sysd.Run = real })
	var argv []string
	signed := false
	sysd.Run = func(_ context.Context, name string, args ...string) (string, error) {
		if args[0] == "image" {
			return "[]", nil
		}
		argv = append([]string{name}, args...)
		if !signed {
			return "Error: no matching signatures: none of the expected identities matched", errors.New("exit status 1")
		}
		return "Verification for ghcr.io/mdopp/homes@sha256:h2 -- The cosign claims were validated", nil
	}
	h2 := "ghcr.io/mdopp/homes:latest@sha256:" + strings.Repeat("2", 64)
	if why := Check("", "ghcr.io/mdopp/homes:latest", h2); !strings.Contains(why, "keine gültige Signatur") || !strings.Contains(why, "no matching signatures") {
		t.Fatalf("an unsigned image passed: %q", why)
	}
	for _, want := range []string{"podman", Cosign, "verify", strings.Replace(SignedBy, "[A-Za-z0-9_.-]+", "homes", 1), "https://token.actions.githubusercontent.com", "ghcr.io/mdopp/homes@sha256:" + strings.Repeat("2", 64)} {
		if !slices.Contains(argv, want) {
			t.Errorf("cosign is not run as pinned: %q lacks %q", argv, want)
		}
	}
	signed = true
	if why := Check("", "ghcr.io/mdopp/homes:latest", h2); why != "" {
		t.Fatalf("a signed image: %q", why)
	}
	if !Own("ghcr.io/mdopp/homes") || Own("ghcr.io/mdopp-evil/homes") || Own("docker.io/mdopp/homes") {
		t.Fatal("Own names the owner's ghcr namespace only")
	}
}

// #1522: a built-in's image is vouched for by the repo that builds it: the
// signature of laib-apps' CI, or of any other repo of the owner's, is not
// asked for and does not pass; an app of a registry keeps the owner's repos.
func TestABuiltInsImageIsSignedByItsOwnRepo(t *testing.T) {
	real := sysd.Run
	t.Cleanup(func() { sysd.Run = real })
	var signer string
	sysd.Run = func(_ context.Context, name string, args ...string) (string, error) {
		if i := slices.Index(args, "--certificate-identity-regexp"); i > 0 {
			signer = args[i+1]
		}
		return "[]", nil
	}
	by := func(repo string) string {
		return "https://github.com/mdopp/" + repo + "/.github/workflows/x.yml@refs/heads/main"
	}
	d := "@sha256:" + strings.Repeat("4", 64)
	for _, c := range []struct{ image, repo, other string }{
		{"ghcr.io/mdopp/homes:latest" + d, "homes", "laib-apps"},
		{"ghcr.io/mdopp/homes:latest", "homes", "laib-apps"},
		{"ghcr.io/mdopp/laib-caddy" + d, "laib", "laib-apps"},
		{"ghcr.io/mdopp/archiv:latest" + d, "archiv", "homes"},
		{"ghcr.io/mdopp/rundgang:x" + d, "laib-apps", ""},
	} {
		signer = ""
		Unsigned(c.image)
		re := regexp.MustCompile(signer)
		if signer == "" || !re.MatchString(by(c.repo)) || c.other != "" && re.MatchString(by(c.other)) {
			t.Errorf("%s is asked of %q, want %s and not %q", c.image, signer, c.repo, c.other)
		}
	}
}

// Whatever brings an image of ours to the box, it is checked: by its
// digest, or as its tag stands; not a third party's, not what this release
// ships or a card named by its commit, not what the box has.
func TestAnImageOfOursNewToTheBoxIsSigned(t *testing.T) {
	real := sysd.Run
	t.Cleanup(func() { sysd.Run = real })
	var asked []string
	have := "[]"
	sysd.Run = func(_ context.Context, name string, args ...string) (string, error) {
		if args[0] == "image" {
			return have, nil
		}
		asked = append(asked, args[len(args)-1])
		return "no signatures found", errors.New("exit status 1")
	}
	d := "@sha256:" + strings.Repeat("3", 64)
	for image, ref := range map[string]string{
		"ghcr.io/mdopp/homes:latest":                       "ghcr.io/mdopp/homes:latest",
		"ghcr.io/mdopp/homes:latest" + d:                   "ghcr.io/mdopp/homes" + d,
		"ghcr.io/mdopp/neu:" + strings.Repeat("a", 40) + d: "ghcr.io/mdopp/neu" + d,
		"docker.io/library/redis:7":                        "",
		render.OperatorImage:                               "",
		"ghcr.io/mdopp/neu:" + strings.Repeat("a", 40):     "",
	} {
		asked = nil
		why := Unsigned(image)
		if (why != "") != (ref != "") || ref != "" && !slices.Equal(asked, []string{ref}) {
			t.Errorf("%s: %q, asked for %v, want %q", image, why, asked, ref)
		}
	}
	have = `["ghcr.io/mdopp/homes` + d + `"]`
	if why := Unsigned("ghcr.io/mdopp/homes:latest" + d); why != "" {
		t.Errorf("what the box has: %s", why)
	}
}
