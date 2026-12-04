package main

import (
	"context"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/envelope"
)

// look is read-only for every hand: a program that runs another program or
// writes or deletes with a flag is refused before anything runs in the
// container (GHSA-82vj-mcw4-8c8m). The positive control shows the box can run
// a look at all, so a broken test box cannot pass.
func TestLookRefusesProgramsThatRunOrWrite(t *testing.T) {
	env, _, calls := envBox(t)
	ctx := context.Background()
	for _, actor := range []string{"bote", "claude", "ops", "human:test"} {
		for _, cmd := range [][]string{
			{"env", "sh", "-c", "id"},
			{"/usr/bin/env", "id"},
			{"find", "/", "-exec", "id", "+"},
			{"find", "/tmp", "-delete"},
			{"sort", "-o", "/etc/passwd", "/etc/hosts"},
			{"uniq", "/etc/hosts", "/etc/passwd"},
			{"hostname", "nobody"},
			{"file", "-C", "-m", "/tmp/x"},
			{"ip", "link", "set", "eth0", "down"},
			{"ss", "-K"},
			{"sh", "-c", "id"},
		} {
			if code := envelope.Look(ctx, quiet(env, actor), append([]string{"whoami", "--"}, cmd...)); code != cli.ExitRefused {
				t.Errorf("look %v by %s: exit %d, want refused", cmd, actor, code)
			}
		}
	}
	if n := podmanExecs(*calls); n != 0 {
		t.Fatalf("a refused look still ran podman exec %d times", n)
	}
	if code := envelope.Look(ctx, quiet(env, "claude"), []string{"whoami", "--", "cat", "/etc/hostname"}); code != cli.ExitOK || podmanExecs(*calls) != 1 {
		t.Fatalf("a plain cat: exit %d, %d execs; the test box cannot look at all", code, podmanExecs(*calls))
	}
}
