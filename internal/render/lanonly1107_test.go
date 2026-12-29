package render

import (
	"strings"
	"testing"
)

// owner 2026-11-07, 2026-12-29: only www, auth and the domain itself face the internet;
// the family's apps are LAN-only, reached at home or through the Fritz!Box's
// WireGuard, whose clients have private addresses. /share there is Immich Public
// Proxy alone: Caddy lets only its paths through.
// Ablauf L-42
func TestTheFamilysAppsAreLANOnlyAndFotosIsTheSharesAlone(t *testing.T) {
	st := shippedBox(t)
	out, err := Render(st, map[string]string{})
	if err != nil {
		t.Fatal(err)
	}
	caddy := withoutCookie(out["caddy/Caddyfile"])
	site := func(host string) string {
		t.Helper()
		i := strings.Index(caddy, "\n"+host+".x.home {\n")
		if i < 0 {
			t.Fatalf("no site %s:\n%s", host, caddy)
		}
		return caddy[i : i+strings.Index(caddy[i:], "\n}\n")]
	}
	for _, h := range []string{"home", "caldav", "media", "photos", "vault", "musik"} {
		if s := site(h); !strings.Contains(s, "@lan remote_ip private_ranges") || !strings.Contains(s, "import lanonly") {
			t.Errorf("%s is not LAN-only:\n%s", h, s)
		}
	}
	// owner 2026-12-29: nobody opened these pages, or the domain itself answers for them (kontakt, fotos)
	for _, h := range []string{"llama", "hoerbuecher", "beets", "sync", "ldap", "kontakt", "fotos"} {
		if strings.Contains(caddy, "\n"+h+".x.home") {
			t.Errorf("%s has an address again", h)
		}
	}
	// musik checks its logins itself (the party's TV and guests, owner 2026-12-26): what goes to it goes from home only
	m := site("musik")
	if !strings.Contains(m, "\thandle @lan {\n\t\treverse_proxy 127.0.0.1:8095") || strings.Count(m, "8095") != 1 || strings.Contains(m, "import authelia") {
		t.Errorf("musik answers outside @lan, or asks Authelia:\n%s", m)
	}
	for _, h := range []string{"auth"} {
		if s := site(h); strings.Contains(s, "@lan") {
			t.Errorf("%s should face the internet:\n%s", h, s)
		}
	}
	// the shared albums, on the domain itself: Immich Public Proxy's paths only, never Immich (2283)
	f := caddy[strings.Index(caddy, "\nx.home {\n"):]
	f = f[:strings.Index(f, "\n}\n")]
	for _, want := range []string{"@album path /share /share/* /s/* /upload/healthcheck", "handle @album {", "zone fotos {", "path_regexp ^/(share|s)/[^/]+/?$", "key {remote_host}", "reverse_proxy 127.0.0.1:2284"} {
		if !strings.Contains(f, want) {
			t.Errorf("the domain lacks %q:\n%s", want, f)
		}
	}
	if strings.Contains(f, "import authelia") || strings.Contains(f, "2283") || strings.Contains(f, "@lan") {
		t.Errorf("the domain asks for a login, or reaches Immich:\n%s", f)
	}
}
