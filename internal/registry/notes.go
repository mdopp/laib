package registry

import (
	"context"
	"regexp"
	"slices"
	"strings"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/sysd"
)

// ADR 0034: a newer digest is a proposal a human taps, and our own image is
// proposed only with a signature from this household's CI. ADR 0035: the
// kernel asks no registry and reads no changelog for it — laib-updater does
// — but what it is about to run it checks itself: the digest's form, and
// our own image's signature, with the pinned cosign.

// Cosign is the pinned tool that checks our own images' signatures.
const Cosign = "ghcr.io/sigstore/cosign/cosign:v2.4.1@sha256:b03690aa52bfe94054187142fba24dc54137650682810633901767d8a3e15b31"

// SignedBy is who may sign our own image (keyless, GitHub's OIDC): a
// workflow of one of the owner's repositories, run on main.
const SignedBy = `^https://github\.com/mdopp/[A-Za-z0-9_.-]+/\.github/workflows/[A-Za-z0-9_.-]+@refs/heads/main$`

// Own: an image the owner's repositories build and sign.
func Own(image string) bool { return strings.HasPrefix(image, "ghcr.io/mdopp/") }

// Runs: the box runs this image by digest, among its tag's RepoDigests — a
// pin of what runs brings nothing new and needs no signature check.
func Runs(image string) bool {
	ref, digest, ok := strings.Cut(image, "@")
	out, _ := sysd.Run(context.Background(), "podman", "image", "inspect", "--format", "{{json .RepoDigests}}", ref)
	return ok && strings.Contains(out, "@"+digest)
}

// digestForm is what a pin must be: a name, its tag if any, and one sha256
// of 64 hex digits.
var digestForm = regexp.MustCompile(`^[a-z0-9][a-z0-9._/-]*(?::[0-9]+/[a-z0-9._/-]+)?(?::[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})?@sha256:[0-9a-f]{64}$`)

// Check is "" when the kernel may run image in place of old (ADR 0035): a
// value with a digest has the digest's form, and our own image by a new
// digest carries our CI's signature, by the pinned cosign — an image a
// registry's owner publishes for a service of that registry, repo
// (owner/name), its CI's (#1520) — checked here, whatever laib-updater
// said. A digest the box already runs, or the old value had, is nothing new.
func Check(repo, old, image string) string {
	_, d, pinned := strings.Cut(image, "@")
	if !pinned {
		return ""
	}
	if !digestForm.MatchString(image) {
		return image + " ist kein Image mit gültigem Digest (name:tag@sha256: und 64 Hex-Zeichen)"
	}
	signer, who := SignedBy, "Laibs CI"
	if repo != "" {
		signer, who = `^https://github\.com/(?i:`+regexp.QuoteMeta(repo)+`)/\.github/workflows/[A-Za-z0-9_.-]+@refs/heads/main$`, "der CI von "+repo
	}
	if repo == "" && !Own(image) || strings.HasSuffix(old, "@"+d) || Runs(image) {
		return ""
	}
	return verify(image, signer, who)
}

// shipped are our own images that come without the signature: the programs
// this binary pins, and usage-metrics 0.3.0, older than the signing.
var shipped = []string{render.OperatorImage, render.NotifyImage, render.HaushaltImage, render.UpdaterImage, render.LeaseImage,
	"ghcr.io/mdopp/usage-metrics:0.3.0@sha256:33df381dedd7c8a35a2cedbe93edf1b21915b31fc190fd2f147801b16d7b3716"}

// ofACard is a new app's image, built from its pull request and named by
// that commit: its card is the owner's yes, main signs the next one (#1332).
var ofACard = regexp.MustCompile(`:[0-9a-f]{40}$`)

// Unsigned is why the kernel does not run image, "" when it may: our own,
// new to the box, whether a proposal brought it, a template or a tag that
// moved, carries the CI's signature (ADR 0034).
func Unsigned(image string) string {
	if !Own(image) || slices.Contains(shipped, image) || ofACard.MatchString(image) || Runs(image) {
		return ""
	}
	return verify(image, SignedBy, "Laibs CI")
}

// buildsIn: the repo that builds an image of ours by this name; only its CI vouches for it (#1522).
var buildsIn = regexp.MustCompile(`^ghcr\.io/mdopp/(?:(homes|dokumente|archiv|usage-metrics)|(laib)-[a-z]+)(?:[:@]|$)`)

// verify is why image has no signature of signer's, by the pinned cosign.
func verify(image, signer, who string) string {
	if m := buildsIn.FindStringSubmatch(image); m != nil && signer == SignedBy {
		signer = strings.Replace(signer, "[A-Za-z0-9_.-]+", regexp.QuoteMeta(m[1]+m[2]), 1)
	}
	name, d, pinned := strings.Cut(image, "@")
	if i := strings.LastIndex(name, ":"); pinned && i > strings.LastIndex(name, "/") {
		name = name[:i]
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	if out, err := sysd.Run(ctx, "podman", "run", "--rm", Cosign, "verify", "--certificate-oidc-issuer", "https://token.actions.githubusercontent.com",
		"--certificate-identity-regexp", signer, strings.TrimSuffix(name+"@"+d, "@")); err != nil {
		return image + " ist nicht von " + who + " signiert, keine gültige Signatur: " + cli.Tail(strings.TrimSpace(out), 200)
	}
	return ""
}
