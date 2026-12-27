package main

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/envelope"
)

// readJSON runs laib read as MCP does (JSON) and decodes its answer.
func readJSON(t *testing.T, env *cliEnv, path string) (map[string]any, int) {
	t.Helper()
	var out, errOut strings.Builder
	env.Out, env.ErrOut, env.JSON = &out, &errOut, true
	code := verb(t, "read").Run(context.Background(), env, []string{"whoami", path})
	got := map[string]any{}
	if code == cli.ExitOK {
		if err := json.Unmarshal([]byte(out.String()), &got); err != nil {
			t.Fatalf("not JSON: %v\n%s", err, out.String())
		}
	}
	return got, code
}

// The owner, 2026-12-19: „Laib muss Bilder lesen lernen“. A room photo is
// not UTF-8: read answers its bytes as base64, whole and unchanged, not a
// string with its invalid bytes replaced; above 1 MiB of raw bytes it is
// cut there and says the full size.
func TestReadAnswersAPictureAsBase64(t *testing.T) {
	env, data := testBox(t)
	dir := filepath.Join(data, "whoami", "raumfotos", "kueche")
	os.MkdirAll(dir, 0o755)
	jpeg := append([]byte{0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10, 'J', 'F', 'I', 'F', 0x00}, bytes.Repeat([]byte{0x80, 0xfe, 0x00}, 100)...)
	small := filepath.Join(dir, "1.jpg")
	os.WriteFile(small, jpeg, 0o644)
	got, code := readJSON(t, env, small)
	if code != cli.ExitOK || got["encoding"] != "base64" || got["truncated"] != false || got["size"] != float64(len(jpeg)) {
		t.Fatalf("exit %d: %v", code, got)
	}
	if b, err := base64.StdEncoding.DecodeString(got["content"].(string)); err != nil || !bytes.Equal(b, jpeg) {
		t.Fatalf("the bytes changed on the way (%v)", err)
	}

	big := filepath.Join(dir, "2.jpg")
	os.WriteFile(big, bytes.Repeat(jpeg, envelope.MaxRead/len(jpeg)+10), 0o644)
	got, _ = readJSON(t, env, big)
	b, _ := base64.StdEncoding.DecodeString(got["content"].(string))
	if got["encoding"] != "base64" || got["truncated"] != true || len(b) != envelope.MaxRead || got["size"].(float64) <= float64(envelope.MaxRead) {
		t.Fatalf("over 1 MiB: encoding %v, truncated %v, %d raw bytes, size %v", got["encoding"], got["truncated"], len(b), got["size"])
	}
}

// Text stays text and is still redacted, also when the 1 MiB cut splits its
// last letter; a password hash in it never leaves as base64.
func TestReadKeepsTextRedactedAndCutTextIsText(t *testing.T) {
	env, data := testBox(t)
	dir := filepath.Join(data, "whoami")
	os.MkdirAll(dir, 0o755)
	conf := filepath.Join(dir, "conf.yaml")
	os.WriteFile(conf, []byte("name: Küche\npassword: "+bcrypt1054+"\n"), 0o644)
	got, _ := readJSON(t, env, conf)
	if _, ok := got["encoding"]; ok || strings.Contains(got["content"].(string), bcrypt1054[7:30]) || !strings.Contains(got["content"].(string), "Küche") {
		t.Fatalf("text not answered redacted as text: %v", got)
	}
	long := filepath.Join(dir, "lang.txt")
	os.WriteFile(long, []byte("a"+strings.Repeat("ü", envelope.MaxRead)), 0o644) // the cut falls inside an ü
	got, _ = readJSON(t, env, long)
	if _, ok := got["encoding"]; ok || got["truncated"] != true {
		t.Fatalf("cut text became binary: encoding %v, truncated %v", got["encoding"], got["truncated"])
	}
	// #1637: a database is no picture: it leaves scrubbed, never whole as base64
	db := filepath.Join(dir, "db.sqlite3")
	os.WriteFile(db, []byte("SQLite format 3\x00\xff\xfe\x00"+bcrypt1054+"\x00\xff"), 0o644)
	got, code := readJSON(t, env, db)
	if _, ok := got["encoding"]; code != cli.ExitOK || ok || strings.Contains(got["content"].(string), bcrypt1054[7:30]) {
		t.Fatalf("exit %d, a database with a password hash left unredacted: %v", code, got)
	}
}

// A folder in the data paths lists its entries (name, size, dir, mtime), one
// level, at most 500; a path outside them is still refused.
func TestReadListsAFolderAndRefusesOutside(t *testing.T) {
	env, data := testBox(t)
	dir := filepath.Join(data, "whoami", "raumfotos")
	os.MkdirAll(filepath.Join(dir, "kueche", "tief"), 0o755)
	os.WriteFile(filepath.Join(dir, "a.jpg"), []byte("abc"), 0o644)
	got, code := readJSON(t, env, dir)
	if code != cli.ExitOK {
		t.Fatalf("a folder: exit %d", code)
	}
	ents := got["entries"].([]any)
	byName := map[string]map[string]any{}
	for _, e := range ents {
		m := e.(map[string]any)
		byName[m["name"].(string)] = m
	}
	if len(ents) != 2 || byName["a.jpg"]["size"] != float64(3) || byName["a.jpg"]["dir"] != false || byName["kueche"]["dir"] != true || byName["a.jpg"]["mtime"] == "" || got["truncated"] != false {
		t.Fatalf("not the folder's two entries, one level: %v", got)
	}

	many := filepath.Join(data, "whoami", "viele")
	os.MkdirAll(many, 0o755)
	for i := range envelope.MaxEntries + 3 {
		os.WriteFile(filepath.Join(many, fmt.Sprint(i)), nil, 0o644)
	}
	got, _ = readJSON(t, env, many)
	if len(got["entries"].([]any)) != envelope.MaxEntries || got["truncated"] != true {
		t.Fatalf("%d entries, truncated %v", len(got["entries"].([]any)), got["truncated"])
	}

	for _, outside := range []string{data, env.Paths.Secrets, filepath.Join(data, "whoami", "..", "andere")} {
		if _, code := readJSON(t, env, outside); code == cli.ExitOK {
			t.Errorf("%s outside the data paths was read", outside)
		}
	}
}
