package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// What Laib hands out is made of may be passed on, and every part is named
// with its own words: the programs of a release and of every image.
func TestEveryPartMayBePassedOn(t *testing.T) {
	programme, err := filepath.Glob("../../*/cmd/*")
	if err != nil || len(programme) < 10 {
		t.Fatal(programme, err)
	}
	args := []string{"../..", "./cmd/laib"}
	for _, p := range programme {
		args = append(args, "../..", "./"+strings.TrimPrefix(filepath.ToSlash(p), "../../"))
	}
	var b strings.Builder
	if err := schreib(&b, args); err != nil {
		t.Fatal(err)
	}
	for _, s := range []string{"\nGo go1.", "filippo.io/age v", "github.com/coreos/butane v", "(BSD)", "(Apache-2.0)"} {
		if !strings.Contains(b.String(), s) {
			t.Errorf("without %q", s)
		}
	}
	if strings.Contains(b.String(), "\n"+unsere) {
		t.Error("its own parts are not somebody else's")
	}
}

func TestWhatAsksForMoreStopsTheBuild(t *testing.T) {
	const mit = "Permission is hereby granted, free of charge, to any person"
	for _, x := range []struct{ name, text, art string }{
		{"LICENSE", mit, "MIT"},
		{"LICENSE.md", "Apache License\n   Version 2.0, January 2004", "Apache-2.0"},
		{"COPYING", "GNU GENERAL PUBLIC LICENSE Version 3", ""},
		{"LICENSE", "GNU Lesser General Public License. " + mit, ""},
		{"LICENSE", "Mozilla Public License Version 2.0", ""},
		{"LICENSE", "All rights reserved.", ""},
		{"README", mit, ""},
	} {
		dir := t.TempDir()
		if err := os.WriteFile(filepath.Join(dir, x.name), []byte(x.text), 0o644); err != nil {
			t.Fatal(err)
		}
		if art, _, err := lizenz(dir); art != x.art || (err != nil) != (x.art == "") {
			t.Errorf("%s %q: %q %v", x.name, x.text, art, err)
		}
	}
}
