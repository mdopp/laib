package trigger

import (
	"strings"
	"testing"
	"time"
)

func at(s string) time.Time {
	t, err := time.ParseInLocation("2006-01-02 15:04", s, time.UTC)
	if err != nil {
		panic(err)
	}
	return t
}

// ADR 0039: the three forms, and what is refused with its reason.
func TestParseTheThreeFormsAndRefusesTheRest(t *testing.T) {
	for _, ok := range []string{"30 5 * * *", "0 10 * * 6", "0 10 * * 7", "*/10 * * * *", "0 6-22/2 * * 1-5", "15 3 1,15 * *", "takt", "berichtszeit", "ereignis: rot", " ereignis:rot ", "ereignis: durchgang-rot"} {
		if _, err := Parse(ok); err != nil {
			t.Errorf("%q: %v", ok, err)
		}
	}
	for in, why := range map[string]string{
		"":                "fehlt",
		"* * * * *":       "öfter als alle 10m0s",
		"*/5 * * * *":     "öfter als",
		"0,5 3 * * *":     "öfter als",
		"0 10 * *":        "fünf Felder",
		"60 * * * *":      "Minute",
		"0 24 * * *":      "Stunde",
		"0 0 0 * *":       "Tag",
		"0 0 * 13 *":      "Monat",
		"0 0 * * 8":       "Wochentag",
		"0 0 * * Sa":      "Wochentag",
		"*/0 * * * *":     "Schritt",
		"0 0 31 2 *":      "nie",
		"ereignis: grün":  "gibt es nicht",
		"jeden Samstag":   "fünf Felder",
		"@weekly":         "fünf Felder",
		"0 10 * * 6 2027": "fünf Felder",
	} {
		_, err := Parse(in)
		if err == nil || !strings.Contains(err.Error(), why) {
			t.Errorf("%q: %v, want %q", in, err, why)
		}
	}
}

// ADR 0039: Due on cron, takt and ereignis, with the minimum interval.
func TestDue(t *testing.T) {
	sat, _ := Parse("0 10 * * 6") // aktualisierung: Saturday 10:00
	daily, _ := Parse("30 5 * * *")
	every, _ := Parse("*/10 * * * *")
	takt, _ := Parse("takt")
	rot, _ := Parse("ereignis: rot")
	tick := 10 * time.Minute
	for _, c := range []struct {
		name      string
		tr        T
		now, last string
		want      bool
	}{
		// 2026-12-05 is a Saturday
		{"saturday's slot came", sat, "2026-12-05 10:00", "2026-11-28 10:00", true},
		{"before the slot", sat, "2026-12-05 09:59", "2026-11-28 10:00", false},
		{"already ran this slot", sat, "2026-12-05 18:00", "2026-12-05 10:01", false},
		{"a box that was off catches up once", sat, "2026-12-09 08:00", "2026-11-21 10:00", true},
		{"midweek after a run", sat, "2026-12-09 08:00", "2026-12-05 10:00", false},
		{"daily, today's time", daily, "2026-12-06 05:30", "2026-12-05 05:30", true},
		{"daily, before today's time", daily, "2026-12-06 05:29", "2026-12-05 05:30", false},
		{"every ten minutes", every, "2026-12-06 05:40", "2026-12-06 05:30", true},
		{"min interval: a slot right after a late run waits", every, "2026-12-06 05:40", "2026-12-06 05:35", false},
		{"takt after a tick", takt, "2026-12-06 05:40", "2026-12-06 05:30", true},
		{"takt within a tick", takt, "2026-12-06 05:39", "2026-12-06 05:30", false},
		{"an event is never due by the clock", rot, "2026-12-06 05:40", "2026-01-01 00:00", false},
	} {
		if got := c.tr.Due(at(c.now), at(c.last), tick); got != c.want {
			t.Errorf("%s: Due(%s, last %s) = %v", c.name, c.now, c.last, got)
		}
	}
}

// Both day fields restricted: either matches, as cron reads it; 7 is Sunday.
func TestNextReadsTheDayFieldsAsCronDoes(t *testing.T) {
	tr, _ := Parse("0 8 1 * 0")
	if n := tr.Next(at("2026-12-01 09:00")); !n.Equal(at("2026-12-06 08:00")) {
		t.Errorf("the next Sunday or first: %s", n)
	}
	sun, _ := Parse("0 8 * * 7")
	if n := sun.Next(at("2026-12-01 09:00")); !n.Equal(at("2026-12-06 08:00")) {
		t.Errorf("7 is Sunday: %s", n)
	}
	leap, _ := Parse("0 0 29 2 *")
	if n := leap.Next(at("2026-03-01 00:00")); !n.Equal(at("2028-02-29 00:00")) {
		t.Errorf("the next 29 February: %s", n)
	}
}

// ADR 0039: berichtszeit is the box's report hour, a box setting: the word in
// the file, the hour from OPERATOR_REPORT_AT; morgenbericht and lehre run then.
func TestBerichtszeitRunsAtTheReportHour(t *testing.T) {
	b, err := Parse("berichtszeit")
	if err != nil || !b.Berichtszeit {
		t.Fatalf("berichtszeit: %v %+v", err, b)
	}
	if b.Due(at("2026-12-06 07:00"), at("2026-12-05 07:00"), 10*time.Minute) {
		t.Error("an unresolved berichtszeit fired: it has no hour of its own")
	}
	for _, c := range []struct {
		reportAt, now, last string
		want                bool
	}{
		{"07:00", "2026-12-06 07:00", "2026-12-05 07:00", true},
		{"07:00", "2026-12-06 06:59", "2026-12-05 07:00", false},
		{"07:00", "2026-12-06 09:00", "2026-12-06 07:01", false},
		{"06:15", "2026-12-06 06:15", "2026-12-05 06:15", true},
		{"06:15", "2026-12-06 06:14", "2026-12-05 06:15", false},
		{"kaputt", "2026-12-06 07:00", "2026-12-05 07:00", false},
	} {
		if got := b.At(c.reportAt).Due(at(c.now), at(c.last), 10*time.Minute); got != c.want {
			t.Errorf("report hour %s: Due(%s, last %s) = %v", c.reportAt, c.now, c.last, got)
		}
	}
	if sat, _ := Parse("0 10 * * 6"); sat.At("07:00").Next(at("2026-12-01 00:00")) != sat.Next(at("2026-12-01 00:00")) {
		t.Error("At changed a cron trigger")
	}
}
