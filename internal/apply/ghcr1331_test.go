package apply

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/plan"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

func authEntries(t *testing.T) map[string]map[string]string {
	t.Helper()
	b, err := os.ReadFile(AuthFile())
	if err != nil {
		t.Fatal(err)
	}
	var f struct {
		Auths map[string]map[string]string `json:"auths"`
	}
	if err := json.Unmarshal(b, &f); err != nil {
		t.Fatal(err)
	}
	return f.Auths
}

// #1331: GHCR_READ_TOKEN becomes podman's login for ghcr.io, in the file
// podman reads after a reboot, 0600, beside what else is there; without it
// Laib's entry goes, and an entry Laib did not write stays.
func TestTheReadTokenIsPodmansLoginForGhcr(t *testing.T) {
	t.Setenv("XDG_CONFIG_HOME", t.TempDir())
	st := &state.State{Box: state.Box{Registries: []state.Registry{{Name: "laib-apps", URL: "https://github.com/mdopp/laib-apps"}}}}
	if err := RegistryLogin(st, map[string]string{}); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(AuthFile()); !os.IsNotExist(err) {
		t.Fatalf("no token, no file of Laib's: %v", err)
	}
	os.MkdirAll(filepath.Dir(AuthFile()), 0o700)
	os.WriteFile(AuthFile(), []byte(`{"auths":{"quay.io":{"auth":"eDp5"}},"credHelpers":{}}`), 0o600)
	if err := RegistryLogin(st, map[string]string{render.GHCRKey: "ghp_secret"}); err != nil {
		t.Fatal(err)
	}
	fi, _ := os.Stat(AuthFile())
	if fi.Mode().Perm() != 0o600 {
		t.Fatalf("auth.json is %v, want 0600", fi.Mode().Perm())
	}
	got := authEntries(t)
	if want := base64.StdEncoding.EncodeToString([]byte("mdopp:ghp_secret")); got["ghcr.io"]["auth"] != want || got["ghcr.io"]["laib"] != render.GHCRKey {
		t.Fatalf("ghcr.io's entry: %v", got["ghcr.io"])
	}
	if got["quay.io"]["auth"] != "eDp5" {
		t.Fatalf("another registry's login went: %v", got)
	}
	if b, _ := os.ReadFile(AuthFile()); !strings.Contains(string(b), "credHelpers") {
		t.Fatalf("the file's other keys went: %s", b)
	}
	if err := RegistryLogin(st, map[string]string{}); err != nil {
		t.Fatal(err)
	}
	if got := authEntries(t); got["ghcr.io"] != nil || got["quay.io"] == nil {
		t.Fatalf("the token removed: Laib's entry goes, the others stay: %v", got)
	}
	// install-box.sh --token's own login (#37) is not Laib's to take out
	os.WriteFile(AuthFile(), []byte(`{"auths":{"ghcr.io":{"auth":"bWRvcHA6eA=="}}}`), 0o600)
	if err := RegistryLogin(st, map[string]string{}); err != nil {
		t.Fatal(err)
	}
	if got := authEntries(t); got["ghcr.io"]["auth"] != "bWRvcHA6eA==" {
		t.Fatalf("an entry Laib did not write was changed: %v", got)
	}
}

// Ablauf L-101: a private image pulls with the token, and without it (or
// with one GitHub refuses) the apply is red with a German sentence and the
// key's form, never the raw podman error.
func TestAPrivateImagePullsWithTheReadTokenAndSaysWhyWithout(t *testing.T) {
	for _, tc := range []struct {
		token string
		ok    bool
		want  string
	}{
		{"ghp_good", true, ""},
		{"", false, "ist privat, und der Box fehlt der Lesezugang"},
		{"ghp_expired", false, "abgelaufen oder darf dieses Paket nicht lesen"},
	} {
		t.Setenv("XDG_CONFIG_HOME", t.TempDir())
		st, paths, _ := roleBox(t)
		st.Box.Registries = []state.Registry{{Name: "laib-apps", URL: "https://github.com/mdopp/laib-apps"}}
		inner := sysd.Run
		sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
			line := name + " " + strings.Join(args, " ")
			switch {
			case strings.HasPrefix(line, "podman pull"):
				// ghcr answers as podman prints it: the login is read from the file at the pull
				b, _ := os.ReadFile(AuthFile())
				if strings.Contains(string(b), base64.StdEncoding.EncodeToString([]byte("mdopp:ghp_good"))) {
					return "sha256:abc", nil
				}
				return "Error: initializing source docker://ghcr.io/mdopp/rezepte:latest: reading manifest latest in ghcr.io/mdopp/rezepte: unauthorized", errors.New("exit status 125")
			case strings.HasPrefix(line, "podman image exists"):
				return "", errors.New("exit status 1")
			}
			return inner(ctx, name, args...)
		}
		key := "quadlet/whoami/whoami.container"
		p := &plan.Plan{Services: []string{"whoami"}, Output: render.Output(map[string]string{key: "[Container]\nImage=ghcr.io/mdopp/rezepte:latest\n\n[Install]\nWantedBy=default.target\n"}), Changes: []plan.Change{{Path: key, Target: plan.Target(paths, key), Service: "whoami", Kind: "add"}}}
		sec := map[string]string{}
		if tc.token != "" {
			sec[render.GHCRKey] = tc.token
		}
		res, err := Run(context.Background(), st, p, paths, sec, "add rezepte")
		sysd.Run = inner
		if err != nil {
			t.Fatal(err)
		}
		var pull *Check
		for i, c := range res.Checks {
			if c.What == "pull ghcr.io/mdopp/rezepte:latest" {
				pull = &res.Checks[i]
			}
		}
		if tc.ok {
			if pull != nil {
				t.Fatalf("with the token the private image pulls: %+v", *pull)
			}
			continue
		}
		if pull == nil || pull.OK || res.Green {
			t.Fatalf("token %q: the refused pull is red: %+v", tc.token, res.Checks)
		}
		if !strings.Contains(pull.Detail, tc.want) || !strings.Contains(pull.Detail, "/schluessel?name="+render.GHCRKey) || strings.Contains(pull.Detail, "unauthorized") || strings.Contains(pull.Detail, "ghp_") {
			t.Fatalf("token %q: the reason is %q", tc.token, pull.Detail)
		}
	}
}

// #1144: a registry's download limit is said in one German sentence, for any
// registry; every other failure stays podman's.
func TestADownloadLimitIsSaidInPlainWords(t *testing.T) {
	limit := "Error: initializing source docker://python:3.13-alpine: toomanyrequests: You have reached your unauthenticated pull rate limit"
	got := pullRefused(&state.State{}, nil, "docker.io/library/python:3.13-alpine", limit)
	if !strings.Contains(got, "docker.io/library/python") || !strings.Contains(got, "sechs Stunden") || strings.Contains(got, "toomany") {
		t.Fatalf("limit: %q", got)
	}
	if got := pullRefused(&state.State{}, nil, "docker.io/library/python:3.13-alpine", "Error: no such host"); got != "" {
		t.Fatalf("another failure: %q", got)
	}
}
