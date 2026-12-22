package render

import (
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/state"
)

// A browser that saw a name of the box over https comes back over https
// alone, for that name only and for 30 days; the bare LAN address stays
// plain http, and a box with Caddy's own CA promises nothing.
func TestHTTPSNamesAskForHTTPSAlone(t *testing.T) {
	const line = "\theader ?Strict-Transport-Security \"max-age=2592000\"\n"
	for _, c := range []struct {
		golden, tls string
		want        bool
	}{{"gast", "", true}, {"perperson", "", true}, {"nuc", "internal", false}} {
		st, err := state.Load("../../testdata/golden/" + c.golden + "/state")
		if err != nil {
			t.Fatal(err)
		}
		if st.Box.TLS != c.tls {
			t.Fatalf("%s: tls %q, the case is about %q", c.golden, st.Box.TLS, c.tls)
		}
		out, err := Render(st, nil)
		if err != nil {
			t.Fatal(err)
		}
		sites := 0
		for _, block := range strings.Split(out["caddy/Caddyfile"], "\n}\n\n") {
			name, body, _ := strings.Cut(strings.TrimLeft(block, "\n"), " {\n")
			if i := strings.LastIndex(name, "\n"); i >= 0 {
				name = name[i+1:]
			}
			https := strings.HasSuffix(name, st.Box.Domain)
			if https {
				sites++
			}
			if strings.Contains(body, line) != (https && c.want) {
				t.Errorf("%s: %s: promises https %v, want %v", c.golden, name, !(https && c.want), https && c.want)
			}
		}
		if sites < 4 || strings.Contains(out["caddy/Caddyfile"], "includeSubDomains") || strings.Contains(out["caddy/Caddyfile"], "preload") {
			t.Errorf("%s: %d https names, or a promise for other names", c.golden, sites)
		}
	}
}
