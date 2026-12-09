package skill

import (
	"fmt"
	"strings"
	"time"

	"github.com/mdopp/laib/trigger"
)

// What laib skill list shows Homes besides each skill's verdict (ADR 0039
// §6): its kind, its text, its time in words and its last and next run. A
// Pflicht is the Operator's (wer laib) or the Werkstatt's (wer werkstatt,
// its hand the lane that works its card); a Grundsatz (wer lesen) and the
// Werkstatt's knowledge (wissen) are listed beside them, read only: no
// trigger, no hand, nothing anyone runs.

// Run is a skill's last run as the Operator reported it.
type Run struct {
	At     time.Time `json:"at"`
	Result string    `json:"result"`
}

// Wissen is the Werkstatt's knowledge as one read-only entry.
func Wissen(text string) Skill {
	return Skill{Name: "wissen", Kind: "wissen", Source: "box", Status: "read",
		Description: "Was die Werkstatt über den Besitzer und diese Box gelernt hat; geändert nur mit seinem Ja auf der Karte „Wissen“.",
		Body:        strings.TrimSpace(text)}
}

// Times sets a Pflicht's time in words and its next run: tick is the
// Operator's (box.yml operator.tick), reportAt the report hour, runs the
// Operator's last runs by name (nil when it did not answer).
func Times(sks []Skill, now time.Time, tick time.Duration, reportAt string, runs map[string]Run) {
	for i := range sks {
		s := &sks[i]
		if r, ok := runs[s.Name]; ok && !r.At.IsZero() {
			s.LastRun = &r
		}
		s.TriggerText = Text(s.Trigger, tick, reportAt)
		if s.Status != "active" {
			continue
		}
		var last time.Time
		if s.LastRun != nil {
			last = s.LastRun.At
		}
		if n := next(s.Trigger, now, last, tick, reportAt); !n.IsZero() {
			s.NextRun = &n
		}
	}
}

var weekday = []string{"sonntags", "montags", "dienstags", "mittwochs", "donnerstags", "freitags", "samstags", "sonntags"}

// Text is a trigger in plain German: „samstags 10:00“, „täglich 05:30“,
// „alle 10 Minuten“, „wenn etwas rot wird“.
func Text(t Trigger, tick time.Duration, reportAt string) string {
	every := fmt.Sprintf("alle %d Minuten", int(tick.Minutes()))
	switch p := t.Pflicht; {
	case p == "takt", t.Every != "":
		return every
	case p == "berichtszeit", t.Daily == "${REPORT_AT}":
		return "jeden Morgen zur Berichtszeit (" + reportAt + ")"
	case p == "ereignis: rot", t.Event == "red":
		return "wenn etwas rot wird"
	case p == "ereignis: durchgang-rot":
		return "wenn ein Durchgang rot endet"
	case t.Daily != "":
		return "täglich " + t.Daily
	case t.Weekly != "":
		return t.Weekly
	case p != "":
		return cronText(p)
	}
	return ""
}

// cronText says the usual shapes — one time a day, on some weekdays or one
// day of the month — and names the expression otherwise.
func cronText(p string) string {
	f := strings.Fields(p)
	var m, h int
	if len(f) != 5 || f[3] != "*" || sscan(f[0], &m) != nil || sscan(f[1], &h) != nil {
		return "nach dem Zeitplan „" + p + "“"
	}
	at := fmt.Sprintf("%02d:%02d", h, m)
	switch {
	case f[2] == "*" && f[4] == "*":
		return "täglich " + at
	case f[2] == "*":
		var days []string
		for _, d := range strings.Split(f[4], ",") {
			var n int
			if sscan(d, &n) != nil || n > 7 {
				return "nach dem Zeitplan „" + p + "“"
			}
			days = append(days, weekday[n])
		}
		return strings.Join(days, " und ") + " " + at
	case f[4] == "*" && sscan(f[2], &m) == nil:
		return fmt.Sprintf("am %d. jedes Monats %s", m, at)
	}
	return "nach dem Zeitplan „" + p + "“"
}

func sscan(s string, n *int) error {
	_, err := fmt.Sscanf(s, "%d", n)
	if err == nil && fmt.Sprint(*n) != s {
		return fmt.Errorf("%q", s)
	}
	return err
}

// next is when the Operator runs it next: a cron time after its last run
// (now when that has passed: it waits for the model or the next step), a
// tick after the last; an event has none.
func next(t Trigger, now, last time.Time, tick time.Duration, reportAt string) time.Time {
	p := t.Pflicht
	if p == "berichtszeit" {
		var h, m int
		fmt.Sscanf(reportAt, "%d:%d", &h, &m)
		p = fmt.Sprintf("%d %d * * *", m, h)
	}
	if p == "takt" {
		if last.IsZero() {
			return now.Add(tick)
		}
		return later(last.Add(tick), now)
	}
	tr, err := trigger.Parse(p)
	if err != nil || tr.Ereignis != "" {
		return time.Time{}
	}
	if last.IsZero() {
		return tr.Next(now)
	}
	return later(tr.Next(last.In(now.Location())), now)
}

func later(t, now time.Time) time.Time {
	if t.Before(now) {
		return now
	}
	return t
}
