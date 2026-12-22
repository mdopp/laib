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
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/state"
)

// #1330, #1333 (owner 2026-12-04): the household's small pages under one
// name, box.yml sites.host (default apps), each a path with its own rule.
// The golden case sites has three: rezepte (a site, the family at home),
// einladung (a site, everyone, no login) and spiel (an app, the admins).

func sitesState(t *testing.T, edit func(dir string)) *state.State {
	t.Helper()
	dir := t.TempDir()
	copyTree(t, "../../testdata/golden/sites/state", dir)
	if edit != nil {
		edit(dir)
	}
	st, err := state.Load(dir)
	if err != nil {
		t.Fatal(err)
	}
	return st
}

func sitesSiteOf(t *testing.T, st *state.State) string {
	t.Helper()
	out, err := Render(st, nil)
	if err != nil {
		t.Fatal(err)
	}
	return regexp.MustCompile(`(?ms)^` + regexp.QuoteMeta(fqdn(st, st.Box.SitesHost())) + ` \{\n.*?^\}$`).FindString(withoutCookie(out["caddy/Caddyfile"]))
}

func appendFile(t *testing.T, f, s string) {
	t.Helper()
	b, err := os.ReadFile(f)
	if err != nil {
		t.Fatal(err)
	}
	os.WriteFile(f, append(b, s...), 0o644)
}

// Ablauf L-89: one name, a handle per path; the family's page behind the
// LAN and Authelia, the guests' without either, the client's Remote-* gone
// before anything else.
func TestSitesAreOneNameWithAHandlePerPath(t *testing.T) {
	st := sitesState(t, nil)
	site := sitesSiteOf(t, st)
	if !strings.HasPrefix(site, "apps.example.home {\n\trequest_header -Remote-*\n") {
		t.Fatalf("want apps.example.home, the default sites.host, stripping the client's Remote-* first:\n%s", site)
	}
	family := "\thandle /rezepte/* {\n\t\thandle @lan {\n\t\t\troute {\n\t\t\t\timport authelia\n\t\t\t\turi strip_prefix /rezepte\n\t\t\t\troot * /srv/sites/rezepte\n\t\t\t\tfile_server\n\t\t\t}\n\t\t}\n\t\timport lanonly\n\t}\n"
	guests := "\thandle /einladung/* {\n\t\troute {\n\t\t\turi strip_prefix /einladung\n\t\t\troot * /srv/sites/einladung\n\t\t\tfile_server\n\t\t}\n\t}\n"
	for _, want := range []string{family, guests, "\tredir /rezepte /rezepte/ 308\n", "\t\t\t\turi strip_prefix /spiel\n\t\t\t\treverse_proxy 127.0.0.1:18123 {\n\t\t\t\t\theader_up X-Spiel-Proxy", "\thandle {\n\t\timport unknown\n\t}\n}"} {
		if !strings.Contains(site, want) {
			t.Errorf("the sites host lacks\n%s\nin\n%s", want, site)
		}
	}
	// Authelia sees the whole path: its check comes before the prefix goes
	if a, u := strings.Index(site, "import authelia"), strings.Index(site, "uri strip_prefix /rezepte"); a > u {
		t.Error("forward_auth after strip_prefix: Authelia would judge / instead of /rezepte/")
	}
	out, _ := Render(st, nil)
	if out["sites/rezepte/index.html"] == "" || out["sites/rezepte/stil.css"] == "" || out["sites/einladung/index.html"] == "" {
		t.Fatalf("the sites' files are not rendered: %v", slices.Sorted(func(yield func(string) bool) {
			for k := range out {
				if !yield(k) {
					return
				}
			}
		}))
	}
	for k := range out {
		if strings.HasPrefix(k, "quadlet/rezepte/") || k == "sites/rezepte/news" || k == "sites/rezepte/laib.yml" {
			t.Errorf("a site renders %s: no unit, nothing but its files", k)
		}
	}
	if !strings.Contains(out["quadlet/spiel/spiel.container"], "Environment=BASE_PATH=/spiel\n") {
		t.Error("an app on a path gets BASE_PATH=/<path>")
	}
}

// No path route, no sites host: a name is certified only once a page needs it.
func TestNoSitesHostWithoutAPath(t *testing.T) {
	st, err := state.Load("../../testdata/golden/basic/state")
	if err != nil {
		t.Fatal(err)
	}
	out, _ := Render(st, nil)
	if strings.Contains(out["caddy/Caddyfile"], "apps.example.home") || strings.Contains(out["authelia/laib-access.yml"], "apps.example.home") {
		t.Fatal("the sites host is rendered without a page on it")
	}
}

// sites.host is the box's word, never written in the code.
func TestSitesHostIsBoxYML(t *testing.T) {
	st := sitesState(t, func(dir string) { appendFile(t, filepath.Join(dir, "box.yml"), "sites: {host: seiten}\n") })
	if site := sitesSiteOf(t, st); !strings.HasPrefix(site, "seiten.example.home {") {
		t.Fatalf("sites.host seiten: %q", site)
	}
	out, _ := Render(st, nil)
	if !strings.Contains(out["authelia/laib-access.yml"], "- domain: seiten.example.home\n      policy: one_factor\n      resources: [\"^/rezepte([/?].*)?$\"]\n") {
		t.Fatalf("Authelia's rule follows sites.host:\n%s", out["authelia/laib-access.yml"])
	}
	if got := RouteURL(st, st.Services["rezepte"].Contract.Routes[0]); got != "https://seiten.example.home/rezepte/" {
		t.Fatalf("RouteURL: %s", got)
	}
}

// laib net names each path with its rule; the guests' path makes the name
// no guest name, so at home it stays the box's for the family's paths.
func TestNetShowsThePaths(t *testing.T) {
	st := sitesState(t, nil)
	got := map[string]NetName{}
	for _, n := range Net(st).Names {
		got[n.Name] = n
	}
	r, e, s := got["apps.example.home/rezepte/"], got["apps.example.home/einladung/"], got["apps.example.home/spiel/"]
	if !r.ForwardAuth || r.Policy != "one_factor" || r.Subject != "family, admins" || r.Reach != "nur LAN" || r.Upstream != "rezepte /srv/sites/rezepte" {
		t.Errorf("rezepte: %+v", r)
	}
	if e.ForwardAuth || e.Policy != "bypass" || e.Reach != "LAN+Internet" {
		t.Errorf("einladung: %+v", e)
	}
	if !s.ForwardAuth || s.Policy != "two_factor" || s.Subject != "admins" || s.Upstream != "spiel 127.0.0.1:18123" {
		t.Errorf("spiel: %+v", s)
	}
	if _, ok := got["apps.example.home"]; ok {
		t.Error("the sites host itself is no route")
	}
	if slices.Contains(GuestNames(st), "apps.example.home") {
		t.Error("a public path made the shared name a guest name: the family's paths would leave the house")
	}
	if !strings.Contains(Net(st).Mermaid(st), "apps.example.home/rezepte/") {
		t.Error("the flowchart lacks the path")
	}
}

// What a path or a site cannot be, said when the state loads.
func TestSitesAreChecked(t *testing.T) {
	svc := func(dir, name string) string { return filepath.Join(dir, "services", name, "laib.yml") }
	for want, edit := range map[string]func(dir string){
		"already published by": func(dir string) {
			os.WriteFile(svc(dir, "einladung"), []byte("name: einladung\nkind: site\nroutes:\n  - {path: rezepte, exposure: public, auth: none}\n"), 0o644)
		},
		"is box.yml sites.host": func(dir string) {
			b, _ := os.ReadFile(svc(dir, "spiel"))
			os.WriteFile(svc(dir, "spiel"), []byte(strings.Replace(string(b), "path: spiel", "host: apps", 1)), 0o644)
		},
		"a site's path has no port": func(dir string) {
			os.WriteFile(svc(dir, "einladung"), []byte("name: einladung\nkind: site\nroutes:\n  - {path: einladung, port: 9999, exposure: public, auth: none}\n"), 0o644)
		},
		"an app's path has its port": func(dir string) {
			b, _ := os.ReadFile(svc(dir, "spiel"))
			os.WriteFile(svc(dir, "spiel"), []byte(strings.Replace(string(b), "    port: 18123\n", "", 1)), 0o644)
		},
		"a site is files Caddy serves": func(dir string) {
			os.WriteFile(filepath.Join(dir, "services", "einladung", "einladung.container"), []byte("[Container]\nImage=x\n"), 0o644)
		},
		"a site needs an index.html": func(dir string) { os.Remove(filepath.Join(dir, "services", "einladung", "index.html")) },
		"kind must be site":          func(dir string) { appendFile(t, svc(dir, "spiel"), "kind: seite\n") },
		"sites.host":                 func(dir string) { appendFile(t, filepath.Join(dir, "box.yml"), "sites: {host: Apps.x}\n") },
		"host or path, not both": func(dir string) {
			b, _ := os.ReadFile(svc(dir, "spiel"))
			os.WriteFile(svc(dir, "spiel"), []byte(strings.Replace(string(b), "path: spiel", "path: spiel\n    host: spiel", 1)), 0o644)
		},
		"need a name of its own": func(dir string) {
			b, _ := os.ReadFile(svc(dir, "spiel"))
			os.WriteFile(svc(dir, "spiel"), []byte(strings.Replace(string(b), "path: spiel", "path: spiel\n    bypass: [/api/]", 1)), 0o644)
		},
		"a site's routes are paths": func(dir string) {
			os.WriteFile(svc(dir, "einladung"), []byte("name: einladung\nkind: site\nroutes:\n  - {host: einladung, port: 1, exposure: public, auth: none}\n"), 0o644)
		},
	} {
		dir := t.TempDir()
		copyTree(t, "../../testdata/golden/sites/state", dir)
		edit(dir)
		if _, err := state.Load(dir); err == nil || !strings.Contains(err.Error(), want) {
			t.Errorf("want %q, got %v", want, err)
		}
	}
}

// Ablauf L-89, in Caddy itself (LAIB_CADDY names a caddy binary; CI's
// golden check validates the file, this runs it): a stand-in Authelia
// lets a request through only with its own session cookie, and copies
// the user it knows. The family's page sends to the login, the guests'
// does not, a forged Remote-User changes neither, the app on a path sees
// its own paths without the prefix and Authelia's user, never the forged one.
func TestSitesInCaddyItself(t *testing.T) {
	bin := os.Getenv("LAIB_CADDY")
	if bin == "" {
		t.Skip("LAIB_CADDY names no caddy binary")
	}
	var judged []string
	authelia := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		judged = append(judged, r.Header.Get("X-Forwarded-Uri"))
		if c, err := r.Cookie("authelia_session"); err == nil && c.Value == "anna" {
			w.Header().Set("Remote-User", "anna")
			return
		}
		http.Redirect(w, r, "https://auth.example.home/?rd=x", http.StatusFound)
	}))
	defer authelia.Close()
	app := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintf(w, "app %s user=%s", r.URL.Path, r.Header.Get("Remote-User"))
	}))
	defer app.Close()

	st := sitesState(t, nil)
	files := t.TempDir()
	out, _ := Render(st, nil)
	for k, v := range out {
		if rest, ok := strings.CutPrefix(k, "sites/"); ok {
			os.MkdirAll(filepath.Join(files, filepath.Dir(rest)), 0o755)
			os.WriteFile(filepath.Join(files, rest), []byte(v), 0o644)
		}
	}
	l, _ := net.Listen("tcp", "127.0.0.1:0")
	addr := l.Addr().String()
	l.Close()
	site := sitesSiteOf(t, st)
	site = strings.ReplaceAll(site, "127.0.0.1:18123", strings.TrimPrefix(app.URL, "http://"))
	site = strings.ReplaceAll(site, SitesRoot, files)
	site = strings.Replace(site, "apps.example.home {", "http://apps.example.home:"+strings.Split(addr, ":")[1]+" {", 1)
	caddyfile := "{\n\tadmin off\n\tauto_https off\n\torder request_header first\n}\n\n(down) {\n}\n\n(lanonly) {\n\thandle {\n\t\trespond \"Nur zu Hause\" 403\n\t}\n}\n\n(unknown) {\n\trespond \"unbekannt\" 404\n}\n\n" +
		"(authelia) {\n\tforward_auth " + strings.TrimPrefix(authelia.URL, "http://") + " {\n\t\turi /api/authz/forward-auth\n\t\tcopy_headers Remote-User\n\t}\n}\n\n" + site + "\n"
	f := filepath.Join(t.TempDir(), "Caddyfile")
	os.WriteFile(f, []byte(caddyfile), 0o644)
	cmd := exec.Command(bin, "run", "--config", f, "--adapter", "caddyfile")
	cmd.Stderr = io.Discard
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	defer cmd.Process.Kill()
	for i := 0; i < 50; i++ {
		if c, err := net.Dial("tcp", addr); err == nil {
			c.Close()
			break
		}
		time.Sleep(100 * time.Millisecond)
	}
	client := &http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	get := func(path, cookie string) string {
		t.Helper()
		req, _ := http.NewRequest("GET", "http://"+addr+path, nil)
		req.Host = "apps.example.home"
		req.Header.Set("Remote-User", "mallory") // forged: changes nothing
		if cookie != "" {
			req.AddCookie(&http.Cookie{Name: "authelia_session", Value: cookie})
		}
		resp, err := client.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		body, _ := io.ReadAll(resp.Body)
		if resp.StatusCode/100 == 3 {
			return fmt.Sprint(resp.StatusCode, " ", resp.Header.Get("Location"))
		}
		return fmt.Sprint(resp.StatusCode, " ", strings.TrimSpace(string(body)))
	}
	for _, c := range []struct{ path, cookie, want string }{
		{"/rezepte/", "", "302 https://auth.example.home/?rd=x"},
		{"/rezepte/", "anna", "200 " + strings.TrimSpace(out["sites/rezepte/index.html"])},
		{"/rezepte/stil.css", "anna", "200 body{margin:0}"},
		{"/rezepte", "", "308 /rezepte/"},
		{"/einladung/", "", "200 " + strings.TrimSpace(out["sites/einladung/index.html"])},
		{"/einladung/laib.yml", "", "404 "},
		{"/einladung/../rezepte/", "", "302 https://auth.example.home/?rd=x"},
		{"/spiel/", "", "302 https://auth.example.home/?rd=x"},
		{"/spiel/a/b", "anna", "200 app /a/b user=anna"},
		{"/", "", "302 https://auth.example.home/?rd=x"},
		{"/", "anna", "200 " + strings.TrimSpace(out["sites/index.html"])},
		{"/index.html", "anna", "404 unbekannt"},
		{"/anderes/", "anna", "404 unbekannt"},
	} {
		if got := get(c.path, c.cookie); got != c.want {
			t.Errorf("%s (session %q, forged Remote-User): got %q, want %q", c.path, c.cookie, got, c.want)
		}
	}
	if !slices.Contains(judged, "/rezepte/") || !slices.Contains(judged, "/spiel/a/b") {
		t.Errorf("Authelia must judge the whole path, its rule is per path: %v", judged)
	}
}

// Ablauf L-164: the apps' list at apps.<domain>/: every path with its name,
// its line (beschreibung, else its newest news) and its link, what limits
// it said; behind the LAN and the family's login; none without a path.
func TestAppsIndexListsEveryPath(t *testing.T) {
	st := sitesState(t, func(dir string) {
		appendFile(t, filepath.Join(dir, "services/rezepte/laib.yml"), "title: Rezepte <Familie>\nbeschreibung: Was wir gern kochen\n")
		os.WriteFile(filepath.Join(dir, "services/spiel/news"), []byte("# news\nNeu: ein Spiel für die Admins.\nNeu: älter.\n"), 0o644)
	})
	out, _ := Render(st, nil)
	idx := out["sites/index.html"]
	for _, want := range []string{
		`<li><a href="/rezepte/">Rezepte &lt;Familie&gt;</a><br>Was wir gern kochen <span class=muted>nur zu Hause</span></li>`,
		`<li><a href="/spiel/">Spiel</a><br>Ein Spiel für die Admins. <span class=muted>nur zu Hause, nur für Admins</span></li>`,
		`<li><a href="/einladung/">Einladung</a><br> <span class=muted></span></li>`,
		`<meta name=viewport`, `var(--accent)`,
	} {
		if !strings.Contains(idx, want) {
			t.Errorf("the list lacks %s:\n%s", want, idx)
		}
	}
	if !strings.Contains(sitesSiteOf(t, st), "\thandle / {\n\t\thandle @lan {\n\t\t\troute {\n\t\t\t\timport authelia\n\t\t\t\troot * /srv/sites\n\t\t\t\tfile_server\n\t\t\t}\n\t\t}\n\t\timport lanonly\n\t}\n\thandle {\n\t\timport unknown") {
		t.Error("/ is the list, at home and signed in, before the unknown page")
	}
	if !strings.Contains(out["authelia/laib-access.yml"], "- domain: apps.example.home\n      policy: one_factor\n      resources: [\"^/([?].*)?$\"]\n      subject: [\"group:family\", \"group:admins\"]\n") {
		t.Errorf("Authelia's rule for /:\n%s", out["authelia/laib-access.yml"])
	}
	basic, _ := state.Load("../../testdata/golden/basic/state")
	if b, _ := Render(basic, nil); b["sites/index.html"] != "" {
		t.Error("a list without a path on it")
	}
	// ${APPS_URL}: Homes' tile „Apps“ opens it; empty while there is no list
	if got := variables(st, st.Services["spiel"], nil)["APPS_URL"]; got != "https://apps.example.home/" {
		t.Errorf("APPS_URL = %q", got)
	}
	if got, ok := variables(basic, basic.Services[basic.ServiceNames()[0]], nil)["APPS_URL"]; !ok || got != "" {
		t.Errorf("APPS_URL without a path = %q, %v: empty, and declared", got, ok)
	}
	if b, _ := os.ReadFile("../../templates/homes/homes.container"); !strings.Contains(string(b), "Environment=HOMES_APPS_URL=${APPS_URL}\n") {
		t.Error("Homes gets the list's address as HOMES_APPS_URL")
	}
}
