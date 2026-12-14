package main

import (
	"context"
	"regexp"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/mcp"
)

// laib#1565 (the owner, „3 ja“, „4 ja“): a worker of the Auftragsbrett reads
// the Operator's skills, and it may start the update run now — nothing more:
// a skill is enabled or paused by a human only, and the update run keeps
// every guard it has for anybody (a backup running, the lock, laib not green).
// Ablauf L-182
func TestTheWorkerReadsSkillsAndStartsTheUpdateRunUnderItsGuards(t *testing.T) {
	ctx := context.Background()
	env, _ := testBox(t)
	st, err := cli.LoadState(env)
	if err != nil {
		t.Fatal(err)
	}
	if !slices.Contains(st.Policy.Hands["arbeiter"].Verbs, "skill") {
		t.Fatalf("the hand arbeiter has no skill: %v", st.Policy.Hands["arbeiter"].Verbs)
	}
	if out, code := mcp.Call(ctx, env, st, "arbeiter", "laib_skill", map[string]any{"action": "list"}); code != cli.ExitOK {
		t.Fatalf("arbeiter's skill list: exit %d: %s", code, out)
	}
	if out, code := mcp.Call(ctx, env, st, "arbeiter", "laib_skill", map[string]any{"action": "pause", "name": "aktualisierung"}); code != cli.ExitRefused {
		t.Fatalf("arbeiter paused a skill: exit %d: %s", code, out)
	}
	// testBox's systemctl says every unit is active: the run counts as running, so it is held — by the run's
	// own guard, the same for every hand, not by the tier
	guards := regexp.MustCompile(`läuft schon|Sicherung läuft|gesperrt durch|nicht grün`)
	out, code := mcp.Call(ctx, env, st, "arbeiter", "laib_updates", map[string]any{"now": true})
	if code != cli.ExitRefused || strings.Contains(out, "darf den Update-Lauf nicht starten") || !guards.MatchString(out) {
		t.Fatalf("arbeiter's updates --now: exit %d: %s, want past the tier and held by a guard of the run", code, out)
	}
	// a hand below apply that is not the workers' is still refused at the tier
	var buf strings.Builder
	env.Actor, env.Out, env.ErrOut = "haushalt", &buf, &buf
	if code := cmdUpdates(ctx, env, []string{"--now"}); code != cli.ExitRefused || !strings.Contains(buf.String(), "darf den Update-Lauf nicht starten") {
		t.Fatalf("haushalt's updates --now: exit %d: %s, want refused at the tier", code, buf.String())
	}
}
