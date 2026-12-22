package main

import (
	"bytes"
	"context"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/registry"
	"github.com/mdopp/laib/internal/secrets"
)

// Owner 2026-12-22: „files.dopp.cloud kann heute weg.“ A box that still has
// File Browser: until the update is approved its route names no person, so
// it lets nobody in; the update stops it and takes its unit, its route and
// its podman secret, and leaves Samba's unit, the files and its own folder.
// Ablauf L-80
func TestTheUpdateTakesFileBrowserOffTheBox(t *testing.T) {
	ctx := context.Background()
	c := newCbox(t)
	c.env.Out, c.env.ErrOut = io.Discard, io.Discard
	paths := c.env.Paths

	// the template as 2.95.0 shipped it: today's and what went
	tpl := filepath.Join(paths.Home, "registries", "test", "templates", "file-share")
	ship := func(old bool) {
		os.RemoveAll(tpl)
		copyDir(t, "../../templates/file-share", tpl)
		edit := func(name string, change func(string) string) {
			b, _ := os.ReadFile(filepath.Join(tpl, name))
			now := change(string(b))
			if now == string(b) {
				t.Fatalf("%s: nothing to change, adapt the test", name)
			}
			os.WriteFile(filepath.Join(tpl, name), []byte(now), 0o644)
		}
		edit("laib.yml", func(s string) string { return regexp.MustCompile(`(?m)^\s+http: .*\n`).ReplaceAllString(s, "") }) // nothing listens here
		if !old {
			return
		}
		edit("laib.yml", func(s string) string {
			s = strings.Replace(s, "\nsecrets:\n", "\n  - host: files\n    port: 8088\n    exposure: internal\n    auth: one_factor\n    userHeader: FILEBROWSER_USER_HEADER\nsecrets:\n  - name: FILEBROWSER_USER_HEADER\n", 1)
			s = strings.Replace(s, "\ndata:\n", "\ndata:\n  - path: ${DATA_DIR}/file-share/filebrowser\n", 1)
			return strings.Replace(s, "\nports:\n", "\nports:\n  - {port: 8088, lan: false}\n", 1)
		})
		edit("values.example.yml", func(s string) string {
			return s + "\nFILEBROWSER_USER_HEADER: !secret FILEBROWSER_USER_HEADER\nFILEBROWSER_IMAGE: docker.io/filebrowser/filebrowser:latest\nFILEBROWSER_ADMIN_USER: core\n"
		})
		os.WriteFile(filepath.Join(tpl, "file-share-filebrowser.container"), []byte("[Container]\nImage=${FILEBROWSER_IMAGE}\nPublishPort=127.0.0.1:8088:8088\nEnvironment=FB_USER_HEADER=${FILEBROWSER_USER_HEADER}\nVolume=${DATA_DIR}/file-share/filebrowser:/database:z\n\n[Install]\nWantedBy=default.target\n"), 0o644)
		os.WriteFile(filepath.Join(tpl, "filebrowser-start.sh"), []byte("#!/bin/sh\n"), 0o644)
	}
	box := filepath.Join(paths.State, "box.yml")
	b, _ := os.ReadFile(box)
	os.WriteFile(box, []byte(strings.Replace(string(b), "hostNetwork: [caddy]", "hostNetwork: [caddy, file-share]", 1)), 0o644)
	sec, _ := secrets.Load(paths.Secrets, paths.Key)
	sec["FILE_SHARE_LDAP_PASSWORD"] = "ldap-X1"
	secrets.Save(paths.Secrets, paths.Key, sec)
	if err := proposal.CommitDirty(ctx, paths.State, "human:test"); err != nil {
		t.Fatal(err)
	}
	ship(true)
	var said bytes.Buffer
	c.env.Out, c.env.ErrOut = &said, &said
	if rc := inbox.Add(ctx, c.env, []string{"file-share"}); rc != cli.ExitOK {
		t.Fatalf("add: %d\n%s", rc, said.String())
	}
	st, err := cli.LoadState(c.env)
	if err != nil {
		t.Fatal(err)
	}

	quadlet := filepath.Join(paths.Quadlet, "file-share")
	caddy := func() string {
		b, _ := os.ReadFile(filepath.Join(paths.Render, "caddy", "Caddyfile"))
		return string(b)
	}
	unit := func(name string) string { b, _ := os.ReadFile(filepath.Join(quadlet, name)); return string(b) }
	site := regexp.MustCompile(`(?ms)^files\.example\.home \{\n.*?^\}$`)
	sec, _ = secrets.Load(paths.Secrets, paths.Key)
	header, samba := sec["FILEBROWSER_USER_HEADER"], unit("file-share-samba.container")
	if s := site.FindString(caddy()); s == "" || header == "" || strings.Contains(s, header) || unit("file-share-filebrowser.container") == "" || samba == "" {
		t.Fatalf("before: File Browser runs, and Caddy no longer names a person to it:\n%s", s)
	}
	data := filepath.Join(st.Box.DataDir, "file-share")
	kept := []string{filepath.Join(data, "data", "notes", "a.md"), filepath.Join(data, "data", "personen", "anna", "b.txt"), filepath.Join(data, "filebrowser", "filebrowser.db")}
	for _, f := range kept {
		os.MkdirAll(filepath.Dir(f), 0o755)
		os.WriteFile(f, []byte("bleibt"), 0o644)
	}

	ship(false)
	c.calls = nil
	registry.Update(ctx, &cliEnv{Paths: paths, Actor: "laib", Out: io.Discard, ErrOut: io.Discard}, st, "file-share")
	open, _ := proposal.List(cli.InboxDir(c.env), true)
	if len(open) != 1 {
		t.Fatalf("want one card, got %d", len(open))
	}
	said.Reset()
	if rc := inbox.Approve(ctx, c.env, []string{fmt.Sprint(open[0].ID)}); rc != cli.ExitOK {
		t.Fatalf("approve: %d\n%s", rc, said.String())
	}

	if s := caddy(); site.MatchString(s) || strings.Contains(s, "8088") || !strings.Contains(s, "sync.example.home {") {
		t.Errorf("files is still a route, or sync is none:\n%s", s)
	}
	if b, _ := os.ReadFile(filepath.Join(paths.Render, "authelia", "laib-access.yml")); strings.Contains(string(b), "files.") || !strings.Contains(string(b), "sync.") {
		t.Errorf("Authelia's rules: %s", b)
	}
	if unit("file-share-filebrowser.container") != "" {
		t.Error("the unit is still there")
	}
	stop := slices.IndexFunc(c.calls, func(l string) bool {
		return strings.HasPrefix(l, "systemctl --user stop") && strings.Contains(l, "file-share-filebrowser.service")
	})
	gone := slices.Index(c.calls, "podman secret rm laib.file-share.file-share-filebrowser.FB_USER_HEADER")
	if stop < 0 || gone < stop {
		t.Errorf("the container stops (%d), then its secret goes (%d): %q", stop, gone, c.calls)
	}
	if now := unit("file-share-samba.container"); now != samba {
		t.Errorf("Samba's unit changed:\n%s", now)
	}
	for _, f := range kept {
		if b, _ := os.ReadFile(f); string(b) != "bleibt" {
			t.Errorf("%s is gone", f)
		}
	}
	v, _ := os.ReadFile(filepath.Join(paths.State, "services", "file-share", "values.yml"))
	if strings.Contains(string(v), "FILEBROWSER_USER_HEADER") || strings.Contains(string(v), "FILEBROWSER_IMAGE") {
		t.Errorf("values.yml still names the secret, or the image for the nightly updates:\n%s", v)
	}
	for _, dir := range []string{quadlet, filepath.Join(paths.State, "services", "file-share")} {
		if left, _ := filepath.Glob(filepath.Join(dir, "*filebrowser*")); len(left) > 0 {
			t.Errorf("left behind: %q", left)
		}
	}
}
