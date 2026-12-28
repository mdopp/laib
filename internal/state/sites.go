package state

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
)

// The household's small pages under one name (#1330, owner 2026-12-04):
// a route with path: is <sites.host>.<domain>/<path>/, so a new page needs
// no Strato record of its own. A site (kind: site, #1333) is files Caddy
// serves there: no unit, no image, no update run.

// siteExts are the files a site may ship; anything else in its folder
// (laib.yml, values.yml, news) is never served.
var siteExts = map[string]bool{".html": true, ".css": true, ".js": true, ".mjs": true, ".json": true, ".webmanifest": true, ".svg": true,
	".png": true, ".jpg": true, ".jpeg": true, ".webp": true, ".gif": true, ".ico": true, ".txt": true, ".woff2": true}

// SiteFile: a file a site serves, by its name.
func SiteFile(name string) bool { return siteExts[filepath.Ext(name)] }

// hostLabel is one DNS label: what box.yml sites.host may be.
var hostLabel = regexp.MustCompile(`^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$`)

// siteFiles: a site's files to serve, and the assets that are not among
// them (a site's .json is served, never copied next to units).
func siteFiles(dir, kind string, assets map[string]string) (map[string]string, map[string]string) {
	if kind != "site" {
		return nil, assets
	}
	site := map[string]string{}
	files, _ := os.ReadDir(dir)
	for _, f := range files {
		if b, err := os.ReadFile(filepath.Join(dir, f.Name())); err == nil && !f.IsDir() && SiteFile(f.Name()) {
			site[f.Name()] = string(b)
		}
	}
	return site, map[string]string{}
}

// HostRoutes are the routes with a name of their own, not a path (#1330).
func (c Contract) HostRoutes() []Route {
	var out []Route
	for _, r := range c.Routes {
		if r.Path == "" {
			out = append(out, r)
		}
	}
	return out
}

// PathRoutes are the routes under box.yml sites.host (#1330).
func (c Contract) PathRoutes() []Route {
	var out []Route
	for _, r := range c.Routes {
		if r.Path != "" {
			out = append(out, r)
		}
	}
	return out
}

// BasePath is what an app on a path builds its links from: /<path>, or ""
// for an app on a name of its own (${BASE_PATH}, #1330).
func (svc *Service) BasePath() string {
	if p := svc.Contract.PathRoutes(); len(p) > 0 {
		return "/" + p[0].Path
	}
	return ""
}

// lacksUnits: a service that is not a site needs a unit.
func (svc *Service) lacksUnits() bool { return len(svc.Units) == 0 && svc.Contract.Kind != "site" }

// sites checks the sites host, the sites and every path route, then sets
// each path route's host to sites.host: from here on a path route is a
// route on that name, which DNS, the certificate and AdGuard need once.
func (st *State) sites() []error {
	var errs []error
	host := st.Box.SitesHost()
	if !hostLabel.MatchString(host) || host == st.Box.Laib.Host {
		errs = append(errs, fmt.Errorf("box.yml: sites.host %q must be one lowercase DNS label, not laib.host", host))
	}
	paths := map[string]string{}
	for _, name := range st.ServiceNames() {
		svc := st.Services[name]
		errs = append(errs, svc.siteErrors()...)
		for i, r := range svc.Contract.Routes {
			if r.Path == "" && r.Host == host {
				errs = append(errs, fmt.Errorf("services/%s/laib.yml: routes[%d]: host %q is box.yml sites.host, the name of the paths: use path: instead (#1330)", name, i, host))
			}
			if r.Path == "" {
				continue
			}
			if prev := paths[r.Path]; prev != "" {
				errs = append(errs, fmt.Errorf("services/%s/laib.yml: path %q already published by %s", name, r.Path, prev))
			}
			paths[r.Path] = name
			if err := st.pathRouteError(svc, r); err != nil {
				errs = append(errs, fmt.Errorf("services/%s/laib.yml: routes[%d]: %w", name, i, err))
			}
			svc.Contract.Routes[i].Host = host
		}
	}
	return errs
}

// pathRouteError: what a route under sites.host cannot have. It has one
// path of the shared name, so nothing that belongs to a name of its own.
func (st *State) pathRouteError(svc *Service, r Route) error {
	site := svc.Contract.Kind == "site"
	switch {
	case r.Host != "":
		return fmt.Errorf("a route has host or path, not both")
	case !NameRe.MatchString(r.Path):
		return fmt.Errorf("path %q must match %s: one word, no slash", r.Path, NameRe)
	case site != (r.Port == 0):
		return fmt.Errorf("a site's path has no port (Caddy serves its files), an app's path has its port")
	case r.Exposure != "internal" && r.Exposure != "public":
		return fmt.Errorf("exposure must be internal or public")
	case r.Auth != "none" && r.Auth != "one_factor" && r.Auth != "two_factor":
		return fmt.Errorf("auth must be none, one_factor or two_factor")
	case r.Auth != "none" && st.Box.Roles.SSO == "":
		return fmt.Errorf("path %s wants auth but box.yml has no roles.sso", r.Path)
	case svc.Contract.PerPerson || len(r.Bypass)+len(r.LanBypass)+len(r.PublicPaths)+len(r.RedirectFrom) > 0 || r.Caddy != "" || r.Outside != "" || r.Certified.Ask != "":
		return fmt.Errorf("a path has no person's instances, bypass, publicPaths, redirectFrom, caddy or outside: those need a name of its own")
	}
	return nil
}

// siteErrors: a site is files and its paths, nothing that runs (#1333).
func (svc *Service) siteErrors() []error {
	c := svc.Contract
	switch {
	case c.Kind != "" && c.Kind != "site":
		return []error{fmt.Errorf("services/%s/laib.yml: kind must be site or empty, not %q", svc.Name, c.Kind)}
	case c.Kind == "":
		return nil
	case len(svc.Units)+len(svc.Hooks)+len(c.Secrets)+len(c.Data)+len(c.Ports) > 0 || c.OIDC != nil || c.Status != nil:
		return []error{fmt.Errorf("services/%s: a site is files Caddy serves: no unit, hook, secret, data, port or status; a page that stores something is an app (laib-app new) (#1333)", svc.Name)}
	case svc.Site["index.html"] == "":
		return []error{fmt.Errorf("services/%s: a site needs an index.html", svc.Name)}
	case len(c.Routes) == 0 || len(c.HostRoutes()) > 0:
		return []error{fmt.Errorf("services/%s/laib.yml: a site's routes are paths of box.yml sites.host (path: <name>), at least one", svc.Name)}
	}
	return nil
}
