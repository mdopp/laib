package main

import (
	"os"
	"path/filepath"
	"slices"
	"testing"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/registry"
)

// #1333, Ablauf L-89: the lint knows a site. Its folder is files and a
// path, no health needed (nothing runs); a unit, a port or a missing
// index.html is refused. A registry's sites/ folder is found like its
// templates/.
func TestLintKnowsASite(t *testing.T) {
	root := t.TempDir()
	c := "name: rezepte\nkind: site\ntemplate: {registry: laib-apps, name: rezepte, version: 1}\nroutes:\n  - {path: rezepte, exposure: internal, auth: one_factor, group: family}\n"
	dir := writeTemplate46(t, root, "rezepte", c, map[string]string{"index.html": "<!doctype html><h1>Rezepte</h1>\n", "news": "# news\nNeu\n"})
	if registry.LintTemplate(&cliEnv{}, dir) != cli.ExitOK {
		t.Fatal("a site with its index.html and a path does not lint")
	}
	for name, files := range map[string]map[string]string{
		"a unit":        {"rezepte.container": "[Container]\nImage=img\n"},
		"no index.html": {"index.html": ""},
	} {
		bad := writeTemplate46(t, t.TempDir(), "rezepte", c, files)
		if name == "no index.html" {
			os.Remove(filepath.Join(bad, "index.html"))
		}
		if registry.LintTemplate(&cliEnv{}, bad) == cli.ExitOK {
			t.Errorf("a site with %s lints", name)
		}
	}
	if bad := writeTemplate46(t, t.TempDir(), "rezepte", c+"ports:\n  - {port: 9, lan: false}\n", map[string]string{"index.html": "x"}); registry.LintTemplate(&cliEnv{}, bad) == cli.ExitOK {
		t.Error("a site with a port lints")
	}

	home := t.TempDir()
	site := filepath.Join(home, "registries", "laib-apps", "sites", "rezepte")
	os.MkdirAll(filepath.Dir(site), 0o755)
	os.Rename(dir, site)
	env := &cli.Env{Paths: boxfs.Paths{Home: home}}
	if got := registry.Available(env)["rezepte"]; !slices.Equal(got, []string{"laib-apps"}) {
		t.Fatalf("the registry's site is not available: %v", got)
	}
	fsys, err := inbox.TemplateFS(env, "rezepte")
	if err != nil {
		t.Fatal(err)
	}
	if b, err := fsys.Open("index.html"); err != nil {
		t.Fatalf("the site's template is not its folder: %v", err)
	} else {
		b.Close()
	}
}
