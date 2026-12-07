// Package trigger is when a Pflicht runs (ADR 0039): the one field of a
// skill's SKILL.md that Laib reads, metadata.trigger, parsed and evaluated
// without a model. Four forms:
//
//   - a cron expression of five fields, minute hour day-of-month month
//     day-of-week („30 5 * * *“, „0 10 * * 6“), on the box's clock;
//   - „takt“: every tick of the Operator (OPERATOR_TICK);
//   - „berichtszeit“: daily at the box's report hour (box.yml
//     operator.reportAt, OPERATOR_REPORT_AT), a box setting, not the file's;
//   - „ereignis: <name>“: when Laib raises that event (rot: a red journal
//     line or a red a look sees first; durchgang-rot: a Durchgang of
//     approvals ended red).
//
// A shared leaf: the kernel checks the field when it lists a skill, the
// Operator decides when a Pflicht is due. It imports nothing of laib.
package trigger

import (
	"errors"
	"fmt"
	"slices"
	"strconv"
	"strings"
	"time"
)

// MinGap is how often a cron Pflicht may run at most (ADR 0039): Laib
// refuses an expression that fires closer, and the Operator never runs one
// sooner after its last run. What must run more often is takt's.
const MinGap = 10 * time.Minute

// Events are the events Laib raises; a new one comes with the code that
// raises it.
var Events = []string{"rot", "durchgang-rot"}

// T is a parsed trigger: exactly one of a cron expression, takt,
// berichtszeit or an event.
type T struct {
	Takt         bool
	Berichtszeit bool
	Ereignis     string
	cron         *spec
}

type spec struct {
	min, hour, dom, month, dow uint64
	anyDom, anyDow             bool
}

// Parse reads a trigger, or says in German why it is none.
func Parse(s string) (T, error) {
	s = strings.TrimSpace(s)
	switch {
	case s == "":
		return T{}, errors.New("metadata.trigger fehlt: ein Cron-Ausdruck wie „30 5 * * *“, takt, berichtszeit oder „ereignis: rot“")
	case s == "takt":
		return T{Takt: true}, nil
	case s == "berichtszeit":
		return T{Berichtszeit: true}, nil
	case strings.HasPrefix(s, "ereignis:"):
		e := strings.TrimSpace(strings.TrimPrefix(s, "ereignis:"))
		if !slices.Contains(Events, e) {
			return T{}, fmt.Errorf("ereignis %q gibt es nicht (es gibt: %s)", e, strings.Join(Events, ", "))
		}
		return T{Ereignis: e}, nil
	}
	f := strings.Fields(s)
	if len(f) != 5 {
		return T{}, fmt.Errorf("trigger %q: ein Cron-Ausdruck hat fünf Felder (Minute Stunde Tag Monat Wochentag), dazu gibt es takt, berichtszeit und „ereignis: rot“", s)
	}
	var c spec
	var err error
	for i, p := range []struct {
		dst      *uint64
		lo, hi   int
		any      *bool
		name     string
		sundayIs bool
	}{{&c.min, 0, 59, nil, "Minute", false}, {&c.hour, 0, 23, nil, "Stunde", false}, {&c.dom, 1, 31, &c.anyDom, "Tag", false},
		{&c.month, 1, 12, nil, "Monat", false}, {&c.dow, 0, 7, &c.anyDow, "Wochentag", true}} {
		var star bool
		if *p.dst, star, err = field(f[i], p.lo, p.hi); err != nil {
			return T{}, fmt.Errorf("trigger %q, %s: %v", s, p.name, err)
		}
		if p.any != nil {
			*p.any = star
		}
		if p.sundayIs && *p.dst&(1<<7) != 0 {
			*p.dst |= 1 // 7 is Sunday too
		}
	}
	t := T{cron: &c}
	if gap, ok := t.gap(); !ok {
		return T{}, fmt.Errorf("trigger %q trifft nie zu", s)
	} else if gap < MinGap {
		return T{}, fmt.Errorf("trigger %q läuft alle %s, öfter als alle %s (ADR 0039); was öfter laufen muss, nimmt takt", s, gap, MinGap)
	}
	return t, nil
}

// field reads one cron field: *, a number, a range a-b, a list, each with
// an optional step /n. star says it was * (for the day rule).
func field(s string, lo, hi int) (uint64, bool, error) {
	var set uint64
	for _, part := range strings.Split(s, ",") {
		rng, step := part, 1
		if r, n, ok := strings.Cut(part, "/"); ok {
			v, err := strconv.Atoi(n)
			if err != nil || v < 1 {
				return 0, false, fmt.Errorf("%q ist kein Schritt", n)
			}
			rng, step = r, v
		}
		a, b := lo, hi
		if rng != "*" {
			x, y, isRange := strings.Cut(rng, "-")
			var err1, err2 error
			a, err1 = strconv.Atoi(x)
			b, err2 = a, nil
			if isRange {
				b, err2 = strconv.Atoi(y)
			} else if step > 1 {
				b = hi
			}
			if err1 != nil || err2 != nil || a < lo || b > hi || a > b {
				return 0, false, fmt.Errorf("%q liegt nicht zwischen %d und %d", rng, lo, hi)
			}
		}
		for v := a; v <= b; v += step {
			set |= 1 << v
		}
	}
	return set, s == "*", nil
}

func has(set uint64, v int) bool { return set&(1<<v) != 0 }

func (c *spec) day(t time.Time) bool {
	dom, dow := has(c.dom, t.Day()), has(c.dow, int(t.Weekday()))
	if c.anyDom || c.anyDow {
		return dom && dow
	}
	return dom || dow // both restricted: either matches, as cron reads it
}

// At is t with berichtszeit resolved to the report hour reportAt ("07:00"):
// daily at that minute; one that is no time never fires. Every other
// trigger stays as it is.
func (t T) At(reportAt string) T {
	c, err := time.Parse("15:04", reportAt)
	if !t.Berichtszeit || err != nil {
		return t
	}
	r, _ := Parse(fmt.Sprintf("%d %d * * *", c.Minute(), c.Hour()))
	return r
}

// Next is the first time after after that the expression matches, on
// after's clock; zero for takt, an event or none within five years.
func (t T) Next(after time.Time) time.Time {
	c := t.cron
	if c == nil {
		return time.Time{}
	}
	loc := after.Location()
	n := after.Truncate(time.Minute).Add(time.Minute)
	limit := n.AddDate(5, 0, 0)
	for n.Before(limit) {
		y, m, d := n.Date()
		switch {
		case !has(c.month, int(m)):
			n = time.Date(y, m+1, 1, 0, 0, 0, 0, loc)
		case !c.day(n):
			n = time.Date(y, m, d+1, 0, 0, 0, 0, loc)
		case !has(c.hour, n.Hour()):
			n = time.Date(y, m, d, n.Hour()+1, 0, 0, 0, loc)
		case !has(c.min, n.Minute()):
			n = n.Add(time.Minute)
		default:
			return n
		}
	}
	return time.Time{}
}

// gap is the shortest time between two runs over two years, in UTC; ok is
// false when it never fires.
func (t T) gap() (time.Duration, bool) {
	prev := t.Next(time.Date(2027, 1, 1, 0, 0, 0, 0, time.UTC).Add(-time.Minute))
	if prev.IsZero() {
		return 0, false
	}
	gap, end := time.Duration(1<<62), prev.AddDate(2, 0, 0)
	for i := 0; i < 20000 && prev.Before(end) && gap >= MinGap; i++ {
		n := t.Next(prev)
		if n.IsZero() {
			break
		}
		gap, prev = min(gap, n.Sub(prev)), n
	}
	return gap, true
}

// Due says whether the Pflicht runs at now, its last run at last: a cron
// one when a time it names has come since, and never sooner than MinGap;
// takt when a tick has passed; an event never by the clock.
func (t T) Due(now, last time.Time, tick time.Duration) bool {
	switch {
	case t.Takt:
		return tick > 0 && now.Sub(last) >= tick
	case t.cron == nil:
		return false
	}
	n := t.Next(last.In(now.Location()))
	return !n.IsZero() && !now.Before(n) && now.Sub(last) >= MinGap
}
