package main

import (
	"context"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/mcp"
)

// Homes' Skills tab took up to 10 s (owner, 2026-12-07): skill list took the
// exclusive path and waited for every running read. Listing runs beside
// other reads; enable and pause still run alone.
func TestSkillListRunsBesideReadsAndPauseStillRunsAlone(t *testing.T) {
	env, _ := testBox(t)
	st := mustState(t, env)
	mcp.Mu.RLock() // another read is running, a laib diag say
	for _, args := range []map[string]any{{"action": "list"}, {"args": "list"}, {}} {
		done := make(chan struct{})
		go func() { mcp.Call(context.Background(), env, st, "homes", "laib_skill", args); close(done) }()
		select {
		case <-done:
		case <-time.After(3 * time.Second):
			mcp.Mu.RUnlock()
			t.Fatalf("skill list %v waited for a running read", args)
		}
	}
	done := make(chan struct{})
	go func() {
		mcp.Call(context.Background(), env, st, "claude", "laib_skill", map[string]any{"action": "pause", "name": "aktualisierung"})
		close(done)
	}()
	select {
	case <-done:
		mcp.Mu.RUnlock()
		t.Fatal("skill pause ran while a read held the lock")
	case <-time.After(300 * time.Millisecond):
	}
	mcp.Mu.RUnlock()
	<-done
}
