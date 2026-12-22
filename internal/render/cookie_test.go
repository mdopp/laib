package render

import (
	"path/filepath"
	"regexp"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/state"
)

const cookieLine = "header_up Cookie `authelia_session=[^;]*(;\\s*|$)` \"\"\n"

// withoutCookie is a Caddyfile without the line every upstream has, for a
// test that is about the rest.
func withoutCookie(caddy string) string {
	caddy = regexp.MustCompile(`(reverse_proxy [^ \n]+) \{\n\s*`+regexp.QuoteMeta(cookieLine)+`\s*\}\n`).ReplaceAllString(caddy, "$1\n")
	return regexp.MustCompile(`(?m)^\s*`+regexp.QuoteMeta(cookieLine)).ReplaceAllString(caddy, "")
}

// Authelia's session is the whole domain's: only its own portal gets it, no
// service behind Caddy, by whichever path a request comes.
func TestNoServiceGetsTheLogin(t *testing.T) {
	dirs, _ := filepath.Glob("../../testdata/golden/*/state")
	n, portals := 0, 0
	for _, dir := range dirs {
		st, err := state.Load(dir)
		if err != nil {
			t.Fatal(err)
		}
		out, err := Render(st, nil)
		if err != nil {
			t.Fatal(err)
		}
		lines := strings.Split(out["caddy/Caddyfile"], "\n")
		for i, l := range lines {
			if !strings.Contains(l, "reverse_proxy ") {
				continue
			}
			n++
			if strings.HasSuffix(l, "reverse_proxy 127.0.0.1:9091") {
				portals++
				continue
			}
			if !strings.HasSuffix(l, " {") || strings.TrimSpace(lines[i+1])+"\n" != cookieLine {
				t.Errorf("%s: %s hands the login on: %s", dir, strings.TrimSpace(l), strings.TrimSpace(lines[i+1]))
			}
		}
	}
	if n < 20 || portals == 0 {
		t.Fatalf("%d upstreams, %d portals: the check looked at too little", n, portals)
	}
	// and the expression takes that cookie alone, wherever it stands
	strip := regexp.MustCompile(`authelia_session=[^;]*(;\s*|$)`)
	for in, want := range map[string]string{"authelia_session=x": "", "authelia_session=x; a=1": "a=1", "a=1; authelia_session=x; b=2": "a=1; b=2", "a=1; authelia_session=x": "a=1; ", "a=1; b=2": "a=1; b=2"} {
		if got := strip.ReplaceAllString(in, ""); got != want {
			t.Errorf("%q → %q, want %q", in, got, want)
		}
	}
}
