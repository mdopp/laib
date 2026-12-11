package diag

import (
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/aufgaben"
)

// Owner 2026-12-11: a rejected task mutes its finding for good, at info,
// naming the task; a red stays red; it is never closed by Laib, and a
// status finding asks for no new task on its subject.
// Ablauf L-166
func TestARejectedTaskMutesItsFindingForGood(t *testing.T) {
	no := &aufgaben.Abgelehnt{Am: "2026-12-11", Von: "homes:mdopp"}
	tasks := []aufgaben.Aufgabe{
		{ID: 30, Titel: "Wächter von außen", FertigWenn: "watchdog", Abgelehnt: no},
		{ID: 18, Titel: "Netzlaufwerk-Passwort festlegen", Fuer: "person:mdopp", FertigWenn: "status netzlaufwerk.mdopp", Abgelehnt: no},
	}
	got := cover([]Finding{
		{Severity: "gelb", Probe: "watchdog", Detail: "kein Wächter"},
		{Severity: "info", Probe: "status", Topic: "netzlaufwerk.mdopp", Detail: "ohne Passwort", NeueAufgabe: &aufgaben.Aufgabe{Titel: "Netzlaufwerk-Passwort festlegen"}},
		{Severity: "rot", Probe: "watchdog", Detail: "x"},
	}, tasks, "2027-06-01")
	if f := got[0]; f.Severity != "info" || f.Aufgabe != 30 || !strings.Contains(f.Detail, "abgelehnt: Box-Aufgabe #30") {
		t.Errorf("a rejected task's finding is muted, also long after: %+v", f)
	}
	if f := got[1]; f.NeueAufgabe != nil || f.Aufgabe != 18 {
		t.Errorf("a status finding asks for no new task on a rejected subject: %+v", f)
	}
	if f := got[2]; f.Severity != "rot" {
		t.Errorf("a red stays red: %+v", f)
	}
	if ids := gone(nil, tasks); len(ids) != 0 {
		t.Errorf("Laib closed a rejected task as done: %v", ids)
	}
	if got := cover([]Finding{{Severity: "gelb", Probe: "watchdog", Unmeasured: true}}, tasks, "2027-06-01"); got[0].Aufgabe != 0 || got[0].Severity != "gelb" {
		t.Errorf("an unmeasured finding is never covered: %+v", got[0])
	}
}
