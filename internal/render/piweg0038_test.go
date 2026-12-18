package render

import (
	"strings"
	"testing"
)

// ADR 0038 §3 (owner 2026-12-18: „Eigentlich sollte pi doch schon weg
// sein.“): pi is retired. The shipped box renders no pi.<domain> site, no
// autoloop unit, no listener on pi-web-ui's port 8791 and no pi hand's
// secret in any unit.
func TestPiIsGoneFromTheRenderedBox(t *testing.T) {
	out, err := Render(shippedBox(t), map[string]string{})
	if err != nil {
		t.Fatal(err)
	}
	if out["quadlet/werkstatt/werkstatt.container"] == "" || !strings.Contains(out["caddy/Caddyfile"], "\nwww.x.home {\n") {
		t.Fatal("the Werkstatt or the Caddyfile did not render; this test would see nothing")
	}
	if strings.Contains(out["caddy/Caddyfile"], "pi.x.home") {
		t.Errorf("the Caddyfile still serves pi.<domain>:\n%s", out["caddy/Caddyfile"])
	}
	for file, text := range out {
		if strings.Contains(file, "autoloop") {
			t.Errorf("%s rendered: the autoloop went with pi", file)
		}
		for _, s := range []string{"8791", "LAIB_PI_TOKEN", "WERKSTATT_PI_GIT_TOKEN", "pi-web"} {
			if strings.Contains(text, s) {
				t.Errorf("%s still names %s", file, s)
			}
		}
	}
}
