package render

import (
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/state"
)

// homesWWW is the shipped box's www site in the Caddyfile and Authelia's rules.
func homesWWW(t *testing.T) (site, access string) {
	t.Helper()
	out, err := Render(shippedBox(t), map[string]string{"HOMES_PROXY_SECRET": "psec"})
	if err != nil {
		t.Fatal(err)
	}
	caddy := out["caddy/Caddyfile"]
	i := strings.Index(caddy, "\nwww.x.home {\n")
	if i < 0 {
		t.Fatalf("no site www.x.home:\n%s", caddy)
	}
	return withoutCookie(caddy[i+1 : i+strings.Index(caddy[i:], "\n}\n")+3]), out["authelia/laib-access.yml"]
}

// Homes' guest page (owner 2026-12-18, homes ADR 0007): /gast/ on
// www.<domain> goes past Authelia from the LAN only, before every other
// handle, without the proxy secret; from outside the same path gets the
// „Nur zu Hause“ page. Authelia's bypass rule for it holds for the LAN's
// networks only. The rest of www is unchanged: /napi/ bypass, the login.
func TestHomesGuestPathOnlyAtHome(t *testing.T) {
	site, access := homesWWW(t)
	want := "\t@lanbypass {\n\t\tpath /gast/*\n\t\tremote_ip private_ranges\n\t}\n\thandle @lanbypass {\n\t\treverse_proxy 127.0.0.1:8650\n\t}\n" +
		"\t@lanbypass_aussen path /gast/*\n\thandle @lanbypass_aussen {\n\t\timport lanonly\n\t}\n"
	i, j, k := strings.Index(site, want), strings.Index(site, "@bypass path /napi/*"), strings.Index(site, "import authelia")
	if i < 0 || j < i || k < i {
		t.Fatalf("want the LAN-only guest path first, then /napi/, then the login:\n%s", site)
	}
	if strings.Contains(site[i:i+len(want)], "X-Homes-Proxy") {
		t.Error("the guest path carries the proxy secret")
	}
	if !regexp.MustCompile(`domain: www\.x\.home\s+policy: bypass\s+resources: \["\^/gast/\.\*\$"\]\s+networks: \["192\.168\.0\.0/16"`).MatchString(access) {
		t.Errorf("Authelia lacks the LAN-only bypass for /gast/:\n%s", access)
	}
	for _, n := range Net(shippedBox(t)).Names {
		if n.Name == "www.x.home" && strings.Join(n.LanBypass, ",") != "/gast/" {
			t.Errorf("laib net: %+v", n)
		}
	}
}

// lanBypass only where it means something: path prefixes ending in / on a
// public route with a login (an internal one has bypass for that), never
// on a person's route.
func TestLanBypassOnlyOnAPublicRouteWithALogin(t *testing.T) {
	for _, bad := range []string{
		"    exposure: internal\n    auth: one_factor\n    lanBypass: [/gast/]",
		"    exposure: public\n    auth: none\n    lanBypass: [/gast/]",
		"    exposure: public\n    auth: one_factor\n    lanBypass: [/gast]",
		"    exposure: public\n    auth: one_factor\n    lanBypass: [/]",
		"    exposure: public\n    auth: one_factor\n    lanBypass: [gast/]",
	} {
		dir := t.TempDir()
		copyTree(t, "../../testdata/golden/perperson/state", dir)
		f := filepath.Join(dir, "services", "leser", "laib.yml")
		b, _ := os.ReadFile(f)
		s := strings.Replace(string(b), "    exposure: internal\n    auth: one_factor\n    publicPaths: [/share/, /api/public/]", bad, 1)
		if s == string(b) {
			t.Fatal("the golden leser route changed: adapt the test")
		}
		os.WriteFile(f, []byte(s), 0o644)
		if _, err := state.Load(dir); err == nil || !strings.Contains(err.Error(), "lanBypass") {
			t.Errorf("%q loads: %v", bad, err)
		}
	}
}

// With LAIB_CADDY naming a caddy binary, www's site runs in Caddy itself:
// from the LAN /gast/ reaches Homes without a login and without the proxy
// header, from outside it and every way out of it through `..` does not,
// and from the LAN everything else still goes to the login.
func TestCaddyHomesAddressAndGuestPathOnTheRealBinary(t *testing.T) {
	bin := os.Getenv("LAIB_CADDY")
	if bin == "" {
		t.Skip("LAIB_CADDY names no caddy binary")
	}
	app := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintf(w, "app %s proxy=%q user=%q xff=%q", r.URL.Path, r.Header.Get("X-Homes-Proxy"), r.Header.Get("Remote-User"), r.Header.Values("X-Forwarded-For"))
	}))
	defer app.Close()
	site, _ := homesWWW(t)
	site = strings.ReplaceAll(site, "127.0.0.1:8650", strings.TrimPrefix(app.URL, "http://"))
	site = strings.Replace(site, "\timport authelia\n", "\trespond \"login\" 401\n", 1)
	run := func(lan string) string {
		s := strings.ReplaceAll(site, "remote_ip private_ranges", "remote_ip "+lan)
		l, _ := net.Listen("tcp", "127.0.0.1:0")
		addr := l.Addr().String()
		l.Close()
		caddyfile := "{\n\tadmin off\n\tauto_https off\n\torder request_header first\n}\n\n(down) {\n}\n\n(lanonly) {\n\thandle {\n\t\trespond \"Nur zu Hause\" 403\n\t}\n}\n\n" +
			strings.Replace(s, "www.x.home {", "http://www.x.home:"+strings.Split(addr, ":")[1]+" {", 1) + "\n"
		f := filepath.Join(t.TempDir(), "Caddyfile")
		os.WriteFile(f, []byte(caddyfile), 0o644)
		cmd := exec.Command(bin, "run", "--config", f, "--adapter", "caddyfile")
		cmd.Stderr = io.Discard
		if err := cmd.Start(); err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { cmd.Process.Kill(); cmd.Wait() })
		for range 50 {
			if c, err := net.Dial("tcp", addr); err == nil {
				c.Close()
				break
			}
			time.Sleep(100 * time.Millisecond)
		}
		return addr
	}
	getMit := func(addr, path string, hdr http.Header) string {
		req, _ := http.NewRequest("GET", "http://"+addr+"/", nil)
		req.URL.Opaque = path
		req.Host = "www.x.home"
		req.Header = hdr
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		body, _ := io.ReadAll(resp.Body)
		return fmt.Sprintf("%d %s", resp.StatusCode, body)
	}
	get := func(addr, path string, hdr ...string) string {
		h := http.Header{}
		for i := 0; i+1 < len(hdr); i += 2 {
			h.Set(hdr[i], hdr[i+1])
		}
		return getMit(addr, path, h)
	}
	home := run("127.0.0.0/8") // the test's 127.0.0.1 at home
	// Caddy sends no secret of its own here and drops the client's Remote-User and X-Forwarded-For; a
	// client's own X-Homes-Proxy passes as on /napi/ (Homes reads neither header on these paths)
	got := get(home, "/gast/abc", "Remote-User", "anna", "X-Forwarded-For", "203.0.113.9")
	if got != `200 app /gast/abc proxy="" user="" xff=["127.0.0.1"]` {
		t.Errorf("at home: %s", got)
	}
	for _, p := range []string{"/box", "/gast", "/gast/../box", "/gast/%2e%2e/box"} {
		if got := get(home, p); got != "401 login" && !strings.HasPrefix(got, "404") {
			t.Errorf("at home %s: %s", p, got)
		}
	}
	away := run("192.0.2.0/24") // the test's 127.0.0.1 outside
	for _, p := range []string{"/gast/abc", "/gast/", "/gast/x/../y"} {
		if got := get(away, p, "X-Forwarded-For", "192.168.1.5"); got != "403 Nur zu Hause" {
			t.Errorf("outside %s: %s", p, got)
		}
	}
	// the app's requests: Homes switches the house for a device only from home, by the one X-Forwarded-For Caddy
	// writes (homes ADR 0009); whatever a client writes there itself is gone
	for _, forged := range [][]string{{"192.168.178.20"}, {"192.168.178.20, 10.0.0.1"}, {"10.0.0.1", "192.168.178.20"}} {
		if got := getMit(away, "/napi/kann", http.Header{"X-Forwarded-For": forged, "Forwarded": {"for=192.168.178.20"}, "X-Real-Ip": {"192.168.178.20"}}); got != `200 app /napi/kann proxy="" user="" xff=["127.0.0.1"]` {
			t.Errorf("outside /napi/ claiming %v: %s", forged, got)
		}
	}
}
