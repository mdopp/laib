package main

import (
	"bytes"
	"context"
	"encoding/base64"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/envelope"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/mcp"
)

// The owner, 2026-12-21: „Laib lernt Bilder“. laib write takes a picture's
// bytes as base64 (encoding base64, the shape laib read answers in) and
// writes them byte for byte, under the same rules as text: the limit holds
// for the decoded bytes, a path outside the data paths is refused, the
// journal says it, the file is 0644 as a text write's.
func TestWriteTakesAPictureAsBase64AndReadGivesItBack(t *testing.T) {
	ctx := context.Background()
	env, data, _ := envBox(t)
	st, _ := cli.LoadState(env)
	jpeg := append([]byte{0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10, 'J', 'F', 'I', 'F', 0x00}, bytes.Repeat([]byte{0x80, 0xfe, 0x00, 0xd8}, 300)...)
	p := filepath.Join(data, "whoami", "cfg", "raum", "1.jpg")
	write := func(path, stdin string, extra map[string]any) (string, int) {
		a := map[string]any{"service": "whoami", "path": path, "stdin": stdin}
		for k, v := range extra {
			a[k] = v
		}
		return mcp.Call(ctx, env, st, "claude", "laib_write", a)
	}
	if out, code := write(p, base64.StdEncoding.EncodeToString(jpeg), map[string]any{"encoding": "base64"}); code != cli.ExitOK {
		t.Fatalf("a picture as base64: exit %d: %s", code, out)
	}
	if b, _ := os.ReadFile(p); !bytes.Equal(b, jpeg) {
		t.Fatalf("written bytes differ: %d of %d", len(b), len(jpeg))
	}
	if fi, _ := os.Stat(p); fi.Mode().Perm() != 0o644 {
		t.Fatalf("mode %v, a text write's is 0644", fi.Mode().Perm())
	}
	got, code := readJSON(t, &cliEnv{Actor: env.Actor, Paths: env.Paths}, p)
	if b, err := base64.StdEncoding.DecodeString(got["content"].(string)); code != cli.ExitOK || got["encoding"] != "base64" || err != nil || !bytes.Equal(b, jpeg) {
		t.Fatalf("write → read is not byte-exact (exit %d, %v)", code, err)
	}
	es, _, _ := journal.ReadCounted(env.Paths.Journal, time.Now().Add(-time.Hour))
	if i := slices.IndexFunc(es, func(e journal.Entry) bool {
		return e.Verb == "write" && e.Detail == p+" (0 → "+itoa(len(jpeg))+" Bytes)"
	}); i < 0 {
		t.Fatalf("no journal entry with the decoded size: %+v", es)
	}

	// text, without encoding, is written as given, unchanged
	txt := filepath.Join(data, "whoami", "cfg", "app.conf")
	if out, code := write(txt, "key=Küche\n", nil); code != cli.ExitOK {
		t.Fatalf("a text write: exit %d: %s", code, out)
	}
	if b, _ := os.ReadFile(txt); string(b) != "key=Küche\n" {
		t.Fatalf("text changed: %q", b)
	}

	// the limit holds for the decoded bytes: MaxWrite as base64 (more than 8 MiB of text) is taken, one byte more refused
	big := filepath.Join(data, "whoami", "cfg", "big.jpg")
	if out, code := write(big, base64.StdEncoding.EncodeToString(bytes.Repeat([]byte{0xff}, envelope.MaxWrite)), map[string]any{"encoding": "base64"}); code != cli.ExitOK {
		t.Fatalf("MaxWrite bytes as base64: exit %d: %s", code, out)
	}
	if out, code := write(big, base64.StdEncoding.EncodeToString(bytes.Repeat([]byte{0xfe}, envelope.MaxWrite+1)), map[string]any{"encoding": "base64"}); code == cli.ExitOK || !strings.Contains(out, "zu groß") {
		t.Fatalf("over MaxWrite decoded was not refused: exit %d: %s", code, out)
	}
	if b, _ := os.ReadFile(big); len(b) != envelope.MaxWrite || b[0] != 0xff {
		t.Fatalf("the refused write changed the file (%d bytes)", len(b))
	}

	// outside the data paths, refused as before; no base64, or another encoding, refused before anything is written
	for _, c := range []struct {
		path, stdin string
		extra       map[string]any
	}{
		{filepath.Join(data, "andere", "1.jpg"), base64.StdEncoding.EncodeToString(jpeg), map[string]any{"encoding": "base64"}},
		{filepath.Join(data, "whoami", "cfg", "2.jpg"), "kein base64!", map[string]any{"encoding": "base64"}},
		{filepath.Join(data, "whoami", "cfg", "3.jpg"), base64.StdEncoding.EncodeToString(jpeg), map[string]any{"encoding": "hex"}},
		{filepath.Join(data, "whoami", "cfg", "4.jpg"), base64.StdEncoding.EncodeToString(jpeg), map[string]any{"args": "whoami " + filepath.Join(data, "whoami", "cfg", "4.jpg") + " --encoding hex"}},
	} {
		if out, code := write(c.path, c.stdin, c.extra); code == cli.ExitOK {
			t.Errorf("%s (%v) was written: %s", c.path, c.extra, out)
		}
		if _, err := os.Stat(c.path); err == nil {
			t.Errorf("%s exists after a refused write", c.path)
		}
	}
}
