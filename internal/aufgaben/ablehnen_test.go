package aufgaben

import (
	"strings"
	"testing"
	"time"
)

// Owner 2026-12-11: „Ich sollte auch die Möglichkeit haben, eine Aufgabe zu
// ‚ignorieren‘ oder abzulehnen.“ A rejected task is closed, never done,
// says who and when, and its subject is never added again, under any id.
// Ablauf L-166
func TestARejectedTaskIsClosedAndNeverAddedAgain(t *testing.T) {
	now := time.Date(2026, 12, 11, 9, 0, 0, 0, time.Local)
	list, a, _ := Add(nil, Aufgabe{Titel: "Ein Zertifikat für alle Namen: deSEC-Konto anlegen"}, "claude", now)
	list, w, _ := Add(list, Aufgabe{Titel: "Wächter von außen", FertigWenn: "watchdog"}, "claude", now)
	list, p, _ := Add(list, Aufgabe{Titel: "Stimme aufnehmen", Fuer: "person:anna"}, "claude", now)
	for _, id := range []int{a.ID, w.ID, p.ID} {
		if err := Reject(list, id, "homes:mdopp", "brauche ich nicht", now); err != nil {
			t.Fatal(err)
		}
	}
	got := list[0]
	if got.Open() || got.Erledigt != nil || got.Abgelehnt == nil || got.Abgelehnt.Von != "homes:mdopp" || got.Abgelehnt.Am != "2026-12-11" || got.Abgelehnt.Grund != "brauche ich nicht" {
		t.Fatalf("rejected: closed, not done, who, when and why: %+v", got)
	}
	if open, _ := Counts(list, "2026-12-11"); open != 0 {
		t.Fatalf("a rejected task is not open: %d", open)
	}
	for _, again := range []Aufgabe{
		{Titel: "ein Zertifikat für  alle Namen: deSEC-Konto anlegen."}, // the same title, spelled otherwise
		{Titel: "Wächter von außen einrichten", FertigWenn: "watchdog"}, // the same finding, another title
	} {
		if l, r, err := Add(list, again, "ops", now); err == nil || len(l) != 3 || r.Abgelehnt == nil || !strings.Contains(err.Error(), "abgelehnt") {
			t.Errorf("%q came back: %v, %d tasks", again.Titel, err, len(l))
		}
	}
	if l, _, err := Add(list, Aufgabe{Titel: "Stimme aufnehmen", Fuer: "person:ben"}, "claude", now); err != nil || len(l) != 4 {
		t.Errorf("anna's no is not ben's: %v", err)
	}
	if Reject(list, a.ID, "claude", "", now) == nil || Done(list, a.ID, "claude", "", now) == nil || Defer(list, a.ID, "2027-01-01") == nil {
		t.Error("a rejected task is neither rejected again, ticked off nor deferred")
	}
	if Reject(list, 99, "claude", "", now) == nil {
		t.Error("a task that is not there was rejected")
	}
}

// A task ticked off as done by mistake is set right: rejected, no longer done.
func TestADoneTaskCanBeSetRightAsRejected(t *testing.T) {
	now := time.Date(2026, 12, 11, 9, 0, 0, 0, time.Local)
	list, a, _ := Add(nil, Aufgabe{Titel: "Neues App-Passwort für die Anmelde-Mails (Gmail)"}, "claude", now)
	Done(list, a.ID, "claude", "", now)
	if err := Reject(list, a.ID, "human:mdopp", "", now); err != nil || list[0].Erledigt != nil || list[0].Abgelehnt == nil {
		t.Fatalf("done, then set right: %v %+v", err, list[0])
	}
}
