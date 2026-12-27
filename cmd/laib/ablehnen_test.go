package main

import (
	"os/exec"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
)

// Owner 2026-12-11: a task can be rejected, with an optional reason, over
// the MCP tool, by the person or for the person (Homes with --von, claude
// in the owner's session); never by the Operator's hand. It is closed as
// abgelehnt with who and when, one commit and one journal line without
// the reason, and nobody adds its subject again.
// Ablauf L-220
func TestATaskIsRejectedForThePersonAndNotAddedAgain(t *testing.T) {
	env, _ := testBox(t)
	withHaushalt(t, env)
	t.Setenv("LAIB_DISK", "/nonexistent")
	for _, titel := range []string{"Ein Zertifikat für alle Namen", "Neues App-Passwort (Gmail)", "Wächter von außen"} {
		if _, out, code := callAufgabe(t, env, "claude", map[string]any{"action": "add", "titel": titel, "weg": "laib", "erinnern": "2030-01-01"}); code != cli.ExitOK {
			t.Fatalf("add: %s", out)
		}
	}
	if _, out, code := callAufgabe(t, env, "ops", map[string]any{"action": "ablehnen", "id": "1"}); code == cli.ExitOK {
		t.Fatalf("the Operator rejected a task: %s", out)
	}
	if _, out, code := callAufgabe(t, env, "homes", map[string]any{"action": "ablehnen", "id": "1"}); code == cli.ExitOK {
		t.Fatalf("Homes rejected a task for nobody: %s", out)
	}
	got, out, code := callAufgabe(t, env, "homes", map[string]any{"action": "ablehnen", "id": "1", "von": "mdopp", "grund": "Strato reicht mir"})
	if a := got.Aufgabe; code != cli.ExitOK || a.Abgelehnt == nil || a.Abgelehnt.Von != "homes:mdopp" || a.Abgelehnt.Am != time.Now().Format(time.DateOnly) ||
		a.Abgelehnt.Grund != "Strato reicht mir" || a.Erledigt != nil || !strings.Contains(got.Message, "abgelehnt") {
		t.Fatalf("Homes rejects for mdopp: exit %d: %s", code, out)
	}
	callAufgabe(t, env, "claude", map[string]any{"action": "erledigt", "id": "2"}) // ticked off by mistake …
	if got, out, code = callAufgabe(t, env, "claude", map[string]any{"action": "ablehnen", "id": "2"}); code != cli.ExitOK || got.Aufgabe.Erledigt != nil || got.Aufgabe.Abgelehnt.Von != "claude" {
		t.Fatalf("… and set right: %s", out)
	}
	if _, out, code := callAufgabe(t, env, "claude", map[string]any{"action": "ablehnen", "id": "2"}); code == cli.ExitOK || !strings.Contains(out, "schon abgelehnt") {
		t.Fatalf("rejected twice: %s", out)
	}
	for _, hand := range []string{"claude", "ops", "homes"} {
		if _, out, code := callAufgabe(t, env, hand, map[string]any{"action": "add", "titel": "ein Zertifikat für alle Namen", "weg": "laib", "erinnern": "2030-01-01", "von": "mdopp"}); code == cli.ExitOK || !strings.Contains(out, "abgelehnt") {
			t.Fatalf("%s added a rejected subject again: %s", hand, out)
		}
	}
	got, _, _ = callAufgabe(t, env, "claude", map[string]any{"action": "list"})
	if got.Offen != 1 || len(got.Aufgaben) != 1 || got.Aufgaben[0].ID != 3 {
		t.Fatalf("list shows only the open one: %+v", got)
	}
	got, _, _ = callAufgabe(t, env, "claude", map[string]any{"action": "list", "alle": true})
	if len(got.Aufgaben) != 3 || got.Aufgaben[0].Abgelehnt == nil {
		t.Fatalf("list --alle shows the rejected ones: %+v", got)
	}
	es, _ := journal.Read(env.Paths.Journal, time.Time{})
	es = slices.DeleteFunc(es, func(e journal.Entry) bool { return e.Verb != "aufgabe" || !strings.HasPrefix(e.Detail, "ablehnen") })
	if len(es) != 2 || es[0].Actor != "homes:mdopp" || es[0].Detail != "ablehnen #1" {
		t.Fatalf("one journal line per rejection, without the reason: %+v", es)
	}
	log, _ := exec.Command("git", "-C", env.Paths.State, "log", "--format=%s", "--", "aufgaben.yml").Output()
	if !strings.Contains(string(log), "aufgabe ablehnen #1") {
		t.Fatalf("a rejection is a commit of aufgaben.yml: %s", log)
	}
}
