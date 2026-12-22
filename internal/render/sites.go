package render

import (
	"cmp"
	"fmt"
	"html"
	"os"
	"path/filepath"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/mdopp/laib/internal/state"
)

// The household's small pages under one name (#1330, #1333): box.yml
// sites.host is one Caddy site, each path route a handle under it, each
// with Authelia's rule for its path, so family, admins and everyone work
// side by side on the one name. A site's files are rendered to
// render/sites/<service>/, which Caddy serves read-only at /srv/sites.

// SitesRoot is where Caddy reads the sites' files (the caddy template mounts render/sites there).
const SitesRoot = "/srv/sites"

// RouteURL is a route's address: https://<host>.<domain>/, or
// https://<sites.host>.<domain>/<path>/ for a route on a path.
func RouteURL(st *state.State, r state.Route) string {
	u := "https://" + fqdn(st, r.Host) + "/"
	if r.Path != "" {
		u += r.Path + "/"
	}
	return u
}

// own: what a service renders besides its units: a site its files, any
// other service its values hash.
func own(name string, svc *state.Service) Output {
	out := Output{}
	if svc.Contract.Kind != "site" {
		out["quadlet/"+name+"/"+ValuesFile] = values(name, svc)
		return out
	}
	for file, content := range svc.Site {
		out["sites/"+name+"/"+file] = content
	}
	return out
}

// pathRoute is one route under sites.host with its service.
type pathRoute struct {
	svc   *state.Service
	route state.Route
}

func pathRoutes(st *state.State) []pathRoute {
	var out []pathRoute
	for _, name := range st.ServiceNames() {
		for _, r := range st.Services[name].Contract.PathRoutes() {
			out = append(out, pathRoute{st.Services[name], r})
		}
	}
	return out
}

// pathResource is Authelia's resource for a path: /<path> itself, below
// it, or with a query; /<path>x is not it.
func pathResource(p string) string { return "^/" + p + "([/?].*)?$" }

// pathRules: one Authelia rule per path, before the host's own; the
// host has none, so anything else on it is denied by default.
func pathRules(st *state.State) []accessRule {
	var rules []accessRule
	if len(pathRoutes(st)) > 0 { // the apps' list at / is the family's, as most of its pages
		rules = append(rules, accessRule{Domain: fqdn(st, st.Box.SitesHost()), Policy: "one_factor", Subjects: []string{"family", "admins"}, Resource: "^/([?].*)?$"})
	}
	for _, p := range pathRoutes(st) {
		rule := accessRule{Domain: fqdn(st, p.route.Host), Policy: policyOf(p.route), Resource: pathResource(p.route.Path)}
		if rule.Policy != "bypass" {
			rule.Subjects = subjects(p.route)
		}
		rules = append(rules, rule)
	}
	return rules
}

// sitesSite is the Caddy site of sites.host, or "" while no route has a
// path: no name is rendered (or certified) before a page needs it.
func sitesSite(st *state.State, secrets map[string]string) string {
	routes := pathRoutes(st)
	if len(routes) == 0 {
		return ""
	}
	var b strings.Builder
	fmt.Fprintf(&b, "%s {\n%s\timport down\n\t@lan remote_ip private_ranges\n", fqdn(st, st.Box.SitesHost()), stripRemote)
	for _, p := range routes {
		r := p.route
		fmt.Fprintf(&b, "\tredir /%[1]s /%[1]s/ 308\n\thandle /%[1]s/* {\n", r.Path)
		indent := "\t\t"
		if r.Exposure == "internal" {
			b.WriteString("\t\thandle @lan {\n")
			indent = "\t\t\t"
		}
		// route keeps the order: Authelia sees the whole path (its rule is
		// per path), the app or the folder then gets it without the prefix
		b.WriteString(indent + "route {\n")
		if forwardAuth(st, p.svc.Name, r) {
			b.WriteString(indent + "\timport authelia\n")
		}
		fmt.Fprintf(&b, "%s\turi strip_prefix /%s\n", indent, r.Path)
		if p.svc.Contract.Kind == "site" {
			fmt.Fprintf(&b, "%s\troot * %s/%s\n%s\tfile_server\n", indent, SitesRoot, p.svc.Name, indent)
		} else {
			b.WriteString(proxyTo(st, indent+"\t", p.svc, r, secrets))
		}
		b.WriteString(indent + "}\n")
		if r.Exposure == "internal" {
			b.WriteString("\t\t}\n\t\timport lanonly\n")
		}
		b.WriteString("\t}\n")
	}
	// the apps' list (appsIndex): / alone, at home and signed in, as the family's pages
	b.WriteString("\thandle / {\n\t\thandle @lan {\n\t\t\troute {\n")
	if st.Box.Roles.SSO != "" {
		b.WriteString("\t\t\t\timport authelia\n")
	}
	b.WriteString("\t\t\t\troot * " + SitesRoot + "\n\t\t\t\tfile_server\n\t\t\t}\n\t\t}\n\t\timport lanonly\n\t}\n")
	b.WriteString("\thandle {\n\t\timport unknown\n\t}\n}\n\n")
	return b.String()
}

// upstream is a reverse_proxy to a service of the box. It gets no login of
// Authelia's: the session cookie is the whole domain's, and whoever holds
// it is that person everywhere. header is a name and its value.
func upstream(indent string, port int, header ...string) string {
	set := ""
	if len(header) == 2 {
		set = fmt.Sprintf("%s\theader_up %s %q\n", indent, header[0], header[1])
	}
	return fmt.Sprintf("%[1]sreverse_proxy 127.0.0.1:%[2]d {\n%[1]s\theader_up Cookie `authelia_session=[^;]*(;\\s*|$)` \"\"\n%[3]s%[1]s}\n", indent, port, set)
}

// proxyTo is a route's upstream, with the proxy secret's header when the
// route names one (ADR 0012 §3); Authelia's own portal keeps its cookie.
func proxyTo(st *state.State, indent string, svc *state.Service, r state.Route, secrets map[string]string) string {
	if svc.Name == st.Box.Roles.SSO && r.Port == ssoPort(st) {
		return fmt.Sprintf("%sreverse_proxy 127.0.0.1:%d\n", indent, r.Port)
	}
	if r.UserHeader != "" {
		return upstream(indent, r.Port, secretValue(secrets, r.UserHeader), "{http.request.header.Remote-User}")
	}
	if r.ProxySecret == "" {
		return upstream(indent, r.Port)
	}
	name, base := r.ProxyHeader, svc.Name
	if svc.Contract.Person != "" {
		base = svc.Contract.Template.Name // one header name for every instance (#986)
	}
	if name == "" {
		name = "X-" + strings.ToUpper(base[:1]) + base[1:] + "-Proxy"
	}
	return upstream(indent, r.Port, name, secretValue(secrets, r.ProxySecret))
}

// pathNames: the paths on the network map (#1330), the name with its path.
func pathNames(st *state.State, rules []accessRule) []NetName {
	var out []NetName
	for _, p := range pathRoutes(st) {
		r, a := p.route, accessRule{}
		for _, x := range rules {
			if x.Domain == fqdn(st, r.Host) && x.Resource == pathResource(r.Path) {
				a = x
			}
		}
		up := fmt.Sprintf("%s 127.0.0.1:%d", p.svc.Name, r.Port)
		if p.svc.Contract.Kind == "site" {
			up = p.svc.Name + " " + SitesRoot + "/" + p.svc.Name
		}
		reach := map[string]string{"internal": "nur LAN"}[r.Exposure]
		out = append(out, NetName{Name: fqdn(st, r.Host) + "/" + r.Path + "/", Reach: cmp.Or(reach, "LAN+Internet"), ForwardAuth: forwardAuth(st, p.svc.Name, r),
			Policy: a.Policy, Subject: strings.Join(a.Subjects, ", "), Upstream: up, LoginProbe: r.LoginProbe, Site: p.svc.Contract.Kind == "site"})
	}
	return out
}

// appsURL is the apps' list (${APPS_URL}), "" while no route has a path.
func appsURL(st *state.State) string {
	if len(pathRoutes(st)) == 0 {
		return ""
	}
	return "https://" + fqdn(st, st.Box.SitesHost()) + "/"
}

// appsIndex is the list at sites.host's / (owner 2026-12-09: nobody has to
// remember a link): each page and app on a path with its name, its line
// and its link, rendered with the routes. One file for every viewer, so it
// is behind what the family's pages ask: at home, signed in.
func appsIndex(st *state.State) Output {
	var b strings.Builder
	for _, p := range pathRoutes(st) {
		c, r := p.svc.Contract, p.route
		note := map[string]string{"internal": "nur zu Hause"}[r.Exposure]
		if r.Group == "admins" {
			note = strings.TrimPrefix(note+", nur für Admins", ", ")
		}
		fmt.Fprintf(&b, `<li><a href="/%s/">%s</a><br>%s <span class=muted>%s</span></li>`, r.Path, html.EscapeString(cmp.Or(c.Title, upper(p.svc.Name))), html.EscapeString(cmp.Or(c.Beschreibung, newsLine(p.svc))), note)
	}
	if b.Len() == 0 {
		return nil
	}
	return Output{"sites/index.html": page("Apps", "ul{list-style:none;padding:0}li{padding:.6rem 0;border-top:1px solid var(--muted)}li a{font-weight:600}",
		"<h1>Apps</h1><p class=muted>Die Seiten und kleinen Programme der Box an einem Ort. Merk dir nur diese Adresse.</p><ul>"+b.String()+"</ul>")}
}

// newsLine: the newest line of a service's news (#687), for one without beschreibung.
func newsLine(svc *state.Service) string {
	b, _ := os.ReadFile(filepath.Join(svc.Dir, "news"))
	for _, l := range strings.Split(string(b), "\n") {
		if l = strings.TrimSpace(l); l != "" && l[0] != '#' {
			return upper(strings.TrimPrefix(l, "Neu: "))
		}
	}
	return ""
}

func upper(s string) string {
	r, n := utf8.DecodeRuneInString(s)
	return string(unicode.ToUpper(r)) + s[n:]
}
