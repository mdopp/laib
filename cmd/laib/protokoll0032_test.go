package main

import (
	"bytes"
	"context"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/envelope"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/sysd"
)

const nachricht = "Body: Treffen um acht, Anna +4915100000000"

// journalBox: whoami is private (or not); its container wrote a message
// into the journal, systemd its exit. journalctl -t answers as the real one.
func journalBox(t *testing.T, mode string) *cliEnv {
	t.Helper()
	env, _, _ := privateBox(t, "approval")
	p := filepath.Join(env.Paths.State, "services", "whoami", "laib.yml")
	b, _ := os.ReadFile(p)
	os.WriteFile(p, bytes.Replace(b, []byte("private: approval\n"), []byte(mode), 1), 0o644)
	if err := proposal.CommitDirty(context.Background(), env.Paths.State, "human:test"); err != nil {
		t.Fatal(err)
	}
	run := sysd.Run
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		if name != "journalctl" {
			return run(ctx, name, args...)
		}
		var out string
		for _, l := range []struct{ tag, text string }{{"systemd-whoami", nachricht}, {"podman", "container died"}, {"systemd", "whoami.service: Failed with result 'exit-code'."}} {
			if !slices.Contains(args, "-t") || slices.Contains(args, l.tag) {
				out += "2026-12-22T10:00:00+0000 laib " + l.tag + "[1]: " + l.text + "\n"
			}
		}
		return out, nil
	}
	return env
}

// signal-cli wrote every message into the journal, and every hand with logs
// read them (2026-12-22): of a private service an agent gets start, end and
// failure; what its programs write, only a human or a hand with an Einblick.
// Ablauf L-203
func TestTheLogsOfAPrivateServiceHoldNoMessage(t *testing.T) {
	env := journalBox(t, "private: approval\n")
	reads := map[string]func(*cliEnv) int{
		"logs": func(e *cliEnv) int { return cmdLogs(context.Background(), e, []string{"whoami"}) },
		"logs --grep": func(e *cliEnv) int {
			return cmdLogs(context.Background(), e, []string{"whoami", "--grep", "Treffen|Failed"})
		},
		"inspect": func(e *cliEnv) int { return envelope.Inspect(context.Background(), e, []string{"whoami"}) },
	}
	for name, read := range reads {
		for _, actor := range []string{"claude", "ops", "bote", "human:test"} {
			var buf bytes.Buffer
			e := quiet(env, actor)
			e.Out = &buf
			read(e)
			if got := strings.Contains(buf.String(), "Treffen"); got != (actor == "human:test") {
				t.Errorf("%s as %s: the message is shown: %v\n%s", name, actor, got, buf.String())
			}
			if !strings.Contains(buf.String(), "Failed with result") {
				t.Errorf("%s as %s: why it failed must stay readable:\n%s", name, actor, buf.String())
			}
			if actor != "human:test" && !strings.Contains(buf.String(), "Einblick") {
				t.Errorf("%s as %s: nothing says that lines are missing", name, actor)
			}
		}
	}

	envelope.Look(context.Background(), quiet(env, "claude"), []string{"whoami", "--", "ls"}) // files the Einblick
	open, _ := proposal.List(cli.InboxDir(env), true)
	if len(open) != 1 {
		t.Fatalf("want one Einblick, got %d (reading logs files none)", len(open))
	}
	open[0].Status, open[0].DecidedBy, open[0].Decided = "approved", "human:test", time.Now()
	if err := proposal.Save(cli.InboxDir(env), open[0]); err != nil {
		t.Fatal(err)
	}
	for actor, want := range map[string]bool{"claude": true, "ops": false} {
		var buf bytes.Buffer
		e := quiet(env, actor)
		e.Out = &buf
		cmdLogs(context.Background(), e, []string{"whoami"})
		if got := strings.Contains(buf.String(), "Treffen"); got != want {
			t.Errorf("after claude's Einblick, %s sees the message: %v, want %v", actor, got, want)
		}
	}
}

func TestTheLogsOfAnOpenServiceAreWhole(t *testing.T) {
	env := journalBox(t, "")
	var buf bytes.Buffer
	e := quiet(env, "ops")
	e.Out = &buf
	if cmdLogs(context.Background(), e, []string{"whoami"}); !strings.Contains(buf.String(), nachricht) || strings.Contains(buf.String(), "Einblick") {
		t.Errorf("not private, unchanged:\n%s", buf.String())
	}
}
