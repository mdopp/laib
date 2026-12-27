package main

import (
	"context"
	"fmt"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/proposal"
)

// #270, ADR 0023 §6: the Operator's wish waits for the admin. It is a
// proposal only a human may free: approved, it is on the list of wishes
// (`laib wish list`); rejected, it is gone.
func TestAnOperatorWishWaitsForTheAdmin(t *testing.T) {
	c := newCbox(t)
	ctx := context.Background()
	c.env.Actor = "ops"
	for _, text := range []string{
		"Den Abfuhrkalender als Antwort für Homes und Bote einrichten.\n\nGesehen: 9 unbeantwortete Fragen zur Müllabfuhr in 7 Tagen.",
		"Die Energie-Seite von der Startseite nach hinten.\n\nGesehen: 0 Aufrufe in 7 Tagen.",
	} {
		if rc := c.wish(t, text); rc != cli.ExitOK {
			t.Fatalf("rc %d", rc)
		}
	}
	ps, err := proposal.List(cli.InboxDir(c.env), true)
	if err != nil || len(ps) != 2 {
		t.Fatalf("two proposals expected: %v %v", ps, err)
	}
	for _, p := range ps {
		if p.Class != "human" || !strings.Contains(strings.Join(p.Reasons, " "), "Wunsch an die Werkstatt") {
			t.Fatalf("#%d: class %s, reasons %v", p.ID, p.Class, p.Reasons)
		}
	}
	if strings.Contains(ps[0].Reason, "Energie") {
		ps[0], ps[1] = ps[1], ps[0]
	}
	c.env.Actor = "human:admin"
	if rc := inbox.Approve(ctx, c.env, []string{fmt.Sprint(ps[0].ID)}); rc != cli.ExitOK {
		t.Fatalf("approve rc %d", rc)
	}
	wishes := func() []inbox.Wish { return inbox.Wishes(mustState(t, c.env)) }
	if ws := wishes(); len(ws) != 1 || !strings.Contains(ws[0].Title, "Abfuhrkalender") {
		t.Fatalf("the approved wish is on the list: %+v", ws)
	}
	if rc := inbox.Reject(ctx, c.env, []string{fmt.Sprint(ps[1].ID)}); rc != cli.ExitOK {
		t.Fatalf("reject rc %d", rc)
	}
	if ws := wishes(); len(ws) != 1 {
		t.Fatalf("a rejected wish is on the list: %+v", ws)
	}
}
