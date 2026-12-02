package main

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/envelope"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/proposal"
)

// credentialBox is privateBox with whoami not private but declaring an
// auth stack's stores as credentials (#1313).
func credentialBox(t *testing.T) (*cliEnv, string, *[]string) {
	t.Helper()
	env, data, calls := privateBox(t, "approval")
	p := filepath.Join(env.Paths.State, "services", "whoami", "laib.yml")
	b, _ := os.ReadFile(p)
	b = []byte(strings.TrimPrefix(string(b), "private: approval\n") + "credentials:\n  - ${DATA_DIR}/whoami/cfg/users.db*\n  - ${DATA_DIR}/whoami/cfg/sessions\n  - ${DATA_DIR}/whoami/cfg/*.key\n")
	os.WriteFile(p, b, 0o644)
	if err := proposal.CommitDirty(context.Background(), env.Paths.State, "human:test"); err != nil {
		t.Fatal(err)
	}
	for _, f := range []string{"users.db", "users.db-wal", "tls.key", "sessions/abc"} {
		os.MkdirAll(filepath.Dir(filepath.Join(data, "whoami", "cfg", f)), 0o755)
		os.WriteFile(filepath.Join(data, "whoami", "cfg", f), []byte("Versicherungsnummer 4711"), 0o644)
	}
	return env, data, calls
}

// An agent's read, look and exec of a credential store in a service that
// is not private is refused and files one Einblick; everything else of the
// service reads as before; the human reads without a card.
// Ablauf L-82
func TestCredentialsNeedAnEinblick(t *testing.T) {
	env, data, calls := credentialBox(t)
	ctx := context.Background()
	cfg := filepath.Join(data, "whoami", "cfg")
	for _, f := range []string{"users.db", "users.db-wal", "tls.key", "sessions/abc", "x/../users.db"} {
		if code := envelope.Read(ctx, quiet(env, "claude"), []string{"whoami", filepath.Join(cfg, f)}); code != cli.ExitRefused {
			t.Errorf("claude's read of %s: exit %d, want refused", f, code)
		}
	}
	for _, cmd := range [][]string{
		{"cat", "/data/users.db"}, {"ls", "/data/sessions"}, {"grep", "-r", "x", "/data"}, {"grep", "-Rn", "x", "/"},
		{"find", "/data", "-execdir", "cat", "{}", "+"}, {"sha256sum", "users.db"},
	} {
		if code := envelope.Look(ctx, quiet(env, "claude"), append([]string{"whoami", "--"}, cmd...)); code != cli.ExitRefused {
			t.Errorf("claude's look %v: exit %d, want refused", cmd, code)
		}
	}
	for _, cmd := range [][]string{{"sh", "-c", "cat /data/*.db"}, {"sqlite3", "/data/users.db", ".dump"}, {"sh", "-c", "cat /data/tls.key"}} {
		if code := envelope.Exec(ctx, quiet(env, "claude"), append([]string{"whoami", "--"}, cmd...)); code != cli.ExitRefused {
			t.Errorf("claude's exec %v: exit %d, want refused", cmd, code)
		}
	}
	if n := podmanExecs(*calls); n != 0 {
		t.Fatalf("podman exec ran %d times on a credential", n)
	}
	if open, _ := proposal.List(cli.InboxDir(env), true); len(open) != 1 || !strings.HasPrefix(open[0].Reason, "Einblick:") {
		t.Fatalf("want one Einblick filed, got %d", len(open))
	}
	os.WriteFile(filepath.Join(cfg, "config.yml"), []byte("log: info\n"), 0o644)
	for _, args := range [][]string{{"whoami", filepath.Join(cfg, "config.yml")}} {
		if code := envelope.Read(ctx, quiet(env, "claude"), args); code != cli.ExitOK {
			t.Errorf("claude's read of a plain file: exit %d", code)
		}
	}
	for _, cmd := range [][]string{{"cat", "/data/config.yml"}, {"grep", "-i", "sessions", "/data/log.txt"}, {"ls", "-la", "/data"}, {"grep", "auth", "users"}} {
		if code := envelope.Look(ctx, quiet(env, "claude"), append([]string{"whoami", "--"}, cmd...)); code != cli.ExitOK {
			t.Errorf("claude's look %v of no credential: exit %d", cmd, code)
		}
	}
	if code := envelope.Read(ctx, quiet(env, "human:test"), []string{"whoami", filepath.Join(cfg, "users.db")}); code != cli.ExitOK {
		t.Fatalf("the human's read: exit %d", code)
	}
}

// Within an approved Einblick the agent reads the credential, and the
// journal keeps only the size of what a look showed.
func TestCredentialOutputStaysOutOfTheJournal(t *testing.T) {
	env, _, _ := credentialBox(t)
	ctx := context.Background()
	look := func() int {
		return envelope.Look(ctx, quiet(env, "ops"), []string{"whoami", "--", "cat", "/data/users.db"})
	}
	if code := look(); code != cli.ExitRefused {
		t.Fatalf("ops' look without an Einblick: exit %d", code)
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	if len(open) != 1 {
		t.Fatalf("want one Einblick, got %d", len(open))
	}
	p := open[0]
	p.Status, p.DecidedBy, p.Decided = "approved", "human:test", time.Now()
	proposal.Save(cli.InboxDir(env), p)
	if code := look(); code != cli.ExitOK {
		t.Fatalf("ops' look within the hour: exit %d", code)
	}
	es, _ := journal.Read(env.Paths.Journal, time.Now().Add(-time.Hour))
	for _, e := range es {
		if strings.Contains(e.Detail, "4711") {
			t.Fatalf("the journal kept a credential's text: %+v", e)
		}
	}
}
