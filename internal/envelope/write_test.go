package envelope

import (
	"bytes"
	"context"
	"encoding/base64"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/backup"
	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/state"
)

// writeBox is a state with one service, whoami, its data under data/whoami,
// policy.yml the default plus extra; call runs a verb of this package as ops
// with stdin and gives its exit code and everything it said.
func writeBox(t *testing.T, extra string) (paths boxfs.Paths, data string, call func(verb func(context.Context, *cli.Env, []string) int, stdin string, args ...string) (int, string)) {
	t.Helper()
	home := t.TempDir()
	data = filepath.Join(home, "data")
	paths = boxfs.Paths{Home: home, State: filepath.Join(home, "state"), Journal: filepath.Join(home, "journal"), Secrets: filepath.Join(home, "state", "secrets.age"), Key: filepath.Join(home, "age.key"), Lock: filepath.Join(home, "apply.lock")}
	svc := filepath.Join(paths.State, "services", "whoami")
	os.MkdirAll(svc, 0o755)
	os.MkdirAll(filepath.Join(data, "whoami"), 0o755)
	os.MkdirAll(paths.Journal, 0o755)
	os.WriteFile(filepath.Join(paths.State, "box.yml"), []byte("domain: box.test\nlanIP: 10.0.0.2\ndataDir: "+data+"\n"), 0o644)
	os.WriteFile(filepath.Join(paths.State, "policy.yml"), []byte(state.DefaultPolicy+extra), 0o644)
	os.WriteFile(filepath.Join(svc, "laib.yml"), []byte("name: whoami\ndata:\n  - path: ${DATA_DIR}/whoami\ncredentials: [\"${DATA_DIR}/whoami/users.db\"]\n"), 0o644)
	os.WriteFile(filepath.Join(svc, "whoami.container"), []byte("[Container]\nImage=docker.io/traefik/whoami:v1.10\n"), 0o644)
	real := backup.ResticRun
	t.Cleanup(func() { backup.ResticRun = real })
	backup.ResticRun = func(context.Context, *state.State, string, ...string) (string, error) {
		return "snapshot fake saved", nil
	}
	call = func(verb func(context.Context, *cli.Env, []string) int, stdin string, args ...string) (int, string) {
		var out bytes.Buffer
		e := &cli.Env{Actor: "ops", Paths: paths, In: strings.NewReader(stdin), Out: &out, ErrOut: &out}
		return verb(context.Background(), e, append([]string{"whoami"}, args...)), out.String()
	}
	return paths, data, call
}

// The owner, 2026-12-21: „Laib lernt Bilder“. Write takes a picture's bytes
// as base64 with --encoding base64 and writes them byte for byte, its folder
// made when missing; the limit holds for the decoded bytes; without the flag
// stdin is written as given; any other flag, or stdin that is not base64, is
// refused before a write. Read gives the text back to the same hand, a credential not.
func TestWriteDecodesAPictureOnlyWithEncodingBase64(t *testing.T) {
	paths, data, call := writeBox(t, "envelope: {snapshot: optional}\n")
	jpeg := append([]byte{0xff, 0xd8, 0xff, 0xe0, 0x00}, bytes.Repeat([]byte{0x80, 0xfe}, 40)...)
	p := filepath.Join(data, "whoami", "raum", "1.jpg")
	write := func(stdin string, flags ...string) (int, string) {
		return call(Write, stdin, append([]string{p}, flags...)...)
	}
	if code, out := write(base64.StdEncoding.EncodeToString(jpeg), "--encoding", "base64"); code != cli.ExitOK || strings.Contains(out, "unlesbare") {
		t.Fatalf("a picture: exit %d: %s", code, out)
	}
	if b, _ := os.ReadFile(p); !bytes.Equal(b, jpeg) {
		t.Fatalf("not byte-exact: %d of %d bytes", len(b), len(jpeg))
	}
	if code, out := write("a=b"); code != cli.ExitOK {
		t.Fatalf("text: exit %d: %s", code, out)
	}
	if code, out := call(Read, "", p); code != cli.ExitOK || out != "a=b" {
		t.Fatalf("text not written as given, or not read back: exit %d: %q", code, out)
	}
	// a credential (#1313) is written as any file, but read only with an Einblick
	db := filepath.Join(data, "whoami", "users.db")
	if code, out := call(Write, "x", db); code != cli.ExitOK {
		t.Fatalf("writing a credential: exit %d: %s", code, out)
	}
	var said bytes.Buffer // a hand that may not ask for an Einblick: refused at once, no card
	if code := Read(context.Background(), &cli.Env{Actor: "resident", Paths: paths, Out: &said, ErrOut: &said}, []string{"whoami", db}); code == cli.ExitOK || !strings.Contains(said.String(), "hineinsehen nur mit einer Freigabe") {
		t.Fatalf("a credential was read without an Einblick: exit %d: %q", code, said.String())
	}
	// MaxWrite bytes as base64 are more than MaxWrite of stdin: taken; one byte more refused
	if code, out := write(base64.StdEncoding.EncodeToString(bytes.Repeat([]byte{0xff}, MaxWrite)), "--encoding", "base64"); code != cli.ExitOK {
		t.Fatalf("MaxWrite decoded: exit %d: %s", code, out)
	}
	if code, _ := write(base64.StdEncoding.EncodeToString(bytes.Repeat([]byte{0xfe}, MaxWrite+1)), "--encoding", "base64"); code == cli.ExitOK {
		t.Fatal("above MaxWrite decoded was written")
	}
	for _, c := range [][]string{{"kein base64!", "--encoding", "base64"}, {base64.StdEncoding.EncodeToString(jpeg), "--encoding", "hex"}, {base64.StdEncoding.EncodeToString(jpeg), "--encoding"}, {base64.StdEncoding.EncodeToString(jpeg), "--encoding", "base64", "x"}} {
		if code, _ := write(c[0], c[1:]...); code == cli.ExitOK {
			t.Errorf("%v was written", c[1:])
		}
		if b, _ := os.ReadFile(p); len(b) != MaxWrite || b[0] != 0xff {
			t.Errorf("%v changed the file", c[1:])
		}
	}
}

// The envelope around a write: the budget of the last hour is spent at
// exactly its number, and an unreadable journal line is said, not hidden.
func TestWriteStopsAtTheBudgetAndSaysASkippedJournalLine(t *testing.T) {
	paths, data, call := writeBox(t, "envelope: {snapshot: optional, budget: 1}\n")
	os.WriteFile(filepath.Join(paths.Journal, time.Now().UTC().Format("2006-01-02")+".jsonl"), []byte("kein json\n"), 0o644)
	p := filepath.Join(data, "whoami", "a.txt")
	if code, out := call(Write, "eins", p); code != cli.ExitOK || !strings.Contains(out, "1 unlesbare Journalzeilen übersprungen") {
		t.Fatalf("the first write of the hour: exit %d: %s", code, out)
	}
	for range 9 { // a write's budget is ten times the repairs' (#1641)
		if code, out := call(Write, "eins", p); code != cli.ExitOK {
			t.Fatalf("a write inside the budget: exit %d: %s", code, out)
		}
	}
	if code, out := call(Write, "zwei", p); code == cli.ExitOK || !strings.Contains(out, "Budget für whoami erschöpft") {
		t.Fatalf("the eleventh write, budget 1: exit %d: %s", code, out)
	}
	if b, _ := os.ReadFile(p); string(b) != "eins" {
		t.Fatalf("the refused write changed the file: %q", b)
	}
}
