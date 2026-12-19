package main

import (
	"context"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/diag"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/sysd"
)

// #1585 (the owner: restart only when a restart can fix it) and the box on
// 2026-12-19: werkstatt-messung.service failed with „no secret with name or
// id "laib.werkstatt.werkstatt.LAIB_PI_TOKEN": no such secret“ after pi's
// secret went (laib#1620), and the Operator filed „Reparieren: … — laib
// restart werkstatt“. A restart brings no podman secret back: such a failed
// unit is still a finding, but it offers no restart, and laib repair files
// none. The same unit failed for another reason still offers the restart;
// an old „no such secret“ before its last start does not count.
func TestAUnitThatLacksASecretOffersNoRestart(t *testing.T) {
	ctx := context.Background()
	env, _ := testBox(t)
	st, _ := cli.LoadState(env)
	journal := ""
	prev := sysd.Run
	t.Cleanup(func() { sysd.Run = prev })
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		switch {
		case name == "systemctl" && slices.Contains(args, "is-active") && slices.Contains(args, "whoami.service"):
			return "failed", nil
		case name == "journalctl" && slices.Contains(args, "whoami.service"):
			return journal, nil
		}
		return prev(ctx, name, args...)
	}
	unit := func() diag.Finding {
		t.Helper()
		for _, f := range diag.Probes(ctx, env, st, "whoami") {
			if f.Probe == "unit" {
				return f
			}
		}
		t.Fatal("no unit finding for the failed whoami")
		return diag.Finding{}
	}
	const missing = "2026-12-19T09:17:01+00:00 box systemd[1413]: Starting whoami.service - whoami...\n" +
		"2026-12-19T09:17:01+00:00 box podman[2562928]: Error: no secret with name or id \"laib.whoami.whoami.TOKEN\": no such secret\n" +
		"2026-12-19T09:17:01+00:00 box systemd[1413]: whoami.service: Main process exited, code=exited, status=255/EXCEPTION\n" +
		"2026-12-19T09:17:01+00:00 box systemd[1413]: whoami.service: Failed with result 'exit-code'."
	journal = missing
	if f := unit(); f.Repair != nil || f.Severity != "rot" || !strings.Contains(f.Detail, "ein Schlüssel fehlt, ein Neustart hilft nicht") {
		t.Fatalf("a unit that lacks a secret: a red finding that says why, no restart: %+v", f)
	}
	out, code := mcp.Call(ctx, env, st, "ops", "laib_repair", map[string]any{"probe": "unit", "service": "whoami"})
	if code == cli.ExitOK || !strings.Contains(out, "keine Reparatur") {
		t.Fatalf("laib repair filed a restart for a missing secret: exit %d: %s", code, out)
	}
	if ps, _ := proposal.List(cli.InboxDir(env), false); len(ps) != 0 {
		t.Fatalf("a restart card for a missing secret: %+v", ps)
	}
	// started again since, and failed for another reason: the restart is offered again
	journal = missing + "\n2026-12-19T10:00:00+00:00 box systemd[1413]: Starting whoami.service - whoami...\n" +
		"2026-12-19T10:00:01+00:00 box systemd[1413]: whoami.service: Failed with result 'exit-code'."
	if f := unit(); !slices.Equal(f.Repair, []string{"restart", "whoami"}) || strings.Contains(f.Detail, "Schlüssel") {
		t.Fatalf("a failure after the last start without the secret offers the restart: %+v", f)
	}
}
