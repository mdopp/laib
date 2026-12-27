package frage

import (
	"context"
	"testing"
)

// Ablauf L-221. 2026-12-27: „Okay Nabu, wie spät ist es?“ ended in a web search and „das weiß ich
// nicht“. The time is in Home Assistant's prompt: no search, no model.
func TestTheTimeIsNoSearch(t *testing.T) {
	const system = "Antworte kurz.\nGeräte: Sofalicht\nSatellit: d1\nJetzt: Sonntag, 27.12.2026, 11:50 Uhr"
	c := Config{SearxURL: "http://127.0.0.1:1", ModelURL: "http://127.0.0.1:1"} // both would fail
	for _, q := range []string{"Okay Nabu, wie spät ist es?", "Wie viel Uhr haben wir gerade", "Sag mir die Uhrzeit"} {
		if got := c.spoken(context.Background(), q, system); got != "Es ist 11:50 Uhr." {
			t.Errorf("%q: %q", q, got)
		}
	}
	for _, q := range []string{"Wie wird das Wetter?", "Wie spät fährt der letzte Zug nach Bonn", "Wie spät ist es in New York?", "Was ist eine Uhr?"} {
		if asksTime.MatchString(q) {
			t.Errorf("%q is no question for the house's clock", q)
		}
	}
	if got := c.spoken(context.Background(), "Wie spät ist es?", "Antworte kurz."); got != "Ich komme gerade nicht ans Internet. Versuch es gleich noch einmal." {
		t.Errorf("without the house's time nothing is made up: %q", got)
	}
}
