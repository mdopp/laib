package proposal

import (
	"context"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"testing/fstest"

	"github.com/mdopp/laib/internal/state"
)

// #1333, Ablauf L-89: a site is installed like any template and a changed
// page arrives as an ordinary template update: the new file in the diff,
// its news on the card, a file the page no longer has gone from the box.
func TestASiteIsAddedAndUpdatedLikeATemplate(t *testing.T) {
	ctx := context.Background()
	repo, inbox := goldenRepo(t)
	contract := "name: rezepte\nkind: site\ntemplate: {registry: laib-apps, name: rezepte, version: 1}\nroutes:\n  - {path: rezepte, exposure: internal, auth: one_factor, group: family}\n"
	v1 := fstest.MapFS{
		"laib.yml":   {Data: []byte(contract)},
		"index.html": {Data: []byte("<!doctype html><h1>Rezepte</h1>\n")},
		"alt.svg":    {Data: []byte("<svg/>\n")},
		"news":       {Data: []byte("# what each change brings\nNeu: die Seite Rezepte\n")},
	}
	p, err := CreateFromEdit(ctx, repo, inbox, "claude", "Rezepte für die Familie", Edit{Add: &AddService{Name: "rezepte", Template: v1, Values: map[string]string{}}}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if !slices.Contains(p.Files, "services/rezepte/index.html") {
		t.Fatalf("the page is part of the proposal: %v", p.Files)
	}
	if err := Approve(ctx, repo, inbox, p, "human"); err != nil {
		t.Fatal(err)
	}
	v2 := fstest.MapFS{
		"laib.yml":   v1["laib.yml"],
		"index.html": {Data: []byte("<!doctype html><h1>Rezepte</h1><p>Neu: Suppen</p>\n")},
		"news":       {Data: []byte("# what each change brings\nDie Rezepte haben jetzt Suppen\nNeu: die Seite Rezepte\n")},
	}
	u, err := CreateFromEdit(ctx, repo, inbox, "laib", "template update rezepte", Edit{Update: &UpdateService{Name: "rezepte", From: "rezepte", Template: v2}}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if !slices.Equal(u.News, []string{"Die Rezepte haben jetzt Suppen"}) {
		t.Errorf("the card's headline is the page's news: %q", u.News)
	}
	if !slices.Contains(u.Files, "services/rezepte/index.html") || !slices.Contains(u.Files, "services/rezepte/alt.svg") {
		t.Errorf("the changed page and the dropped picture are in the update: %v", u.Files)
	}
	if !strings.Contains(Diff(ctx, repo, u), "Neu: Suppen") {
		t.Errorf("the diff shows the page's change:\n%s", Diff(ctx, repo, u))
	}
	if err := Approve(ctx, repo, inbox, u, "human"); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(filepath.Join(repo, "services", "rezepte", "alt.svg")); err == nil {
		t.Error("a file the page no longer ships stays on the box and is still served")
	}
}

// dropped: what an update removes when the template no longer ships it, a
// unit, the post-deploy hook, a site's file and what it brought; the box's own files stay.
func TestDroppedFiles(t *testing.T) {
	dir := t.TempDir()
	os.MkdirAll(filepath.Join(dir, state.BaseDir), 0o755)
	os.WriteFile(filepath.Join(dir, state.BaseDir, "start.sh"), nil, 0o644) // the template brought it
	for name, want := range map[string]bool{"x.container": true, "x.pod": true, "x.timer": true, "post-deploy": true, "pre-start": false,
		"index.html": true, "bild.png": true, "values.yml": false, "notes.md": false, "start.sh": true, "own.sh": false} {
		if got := dropped(dir, name); got != want {
			t.Errorf("dropped(%q) = %v, want %v", name, got, want)
		}
	}
}
