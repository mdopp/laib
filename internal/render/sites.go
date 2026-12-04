package render

import (
	"cmp"
	"fmt"
	"strings"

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
			proxyTo(&b, indent+"\t", p.svc, r, secrets)
		}
		b.WriteString(indent + "}\n")
		if r.Exposure == "internal" {
			b.WriteString("\t\t}\n\t\timport lanonly\n")
		}
		b.WriteString("\t}\n")
	}
	b.WriteString("\thandle {\n\t\timport unknown\n\t}\n}\n\n")
	return b.String()
}

// proxyTo is a route's reverse_proxy, with the proxy secret's header when
// the route names one (ADR 0012 §3).
func proxyTo(b *strings.Builder, indent string, svc *state.Service, r state.Route, secrets map[string]string) {
	if r.ProxySecret == "" {
		fmt.Fprintf(b, "%sreverse_proxy 127.0.0.1:%d\n", indent, r.Port)
		return
	}
	name, base := r.ProxyHeader, svc.Name
	if svc.Contract.Person != "" {
		base = svc.Contract.Template.Name // one header name for every instance (#986)
	}
	if name == "" {
		name = "X-" + strings.ToUpper(base[:1]) + base[1:] + "-Proxy"
	}
	fmt.Fprintf(b, "%sreverse_proxy 127.0.0.1:%d {\n%s\theader_up %s %q\n%s}\n", indent, r.Port, indent, name, secretValue(secrets, r.ProxySecret), indent)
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
