package skill

import (
	"os"
	"strings"
	"testing"
	"testing/fstest"
	"time"
)

// ADR 0039 §6: Homes says when a Pflicht runs in words, never as cron.
func TestATriggerInWords(t *testing.T) {
	for tr, want := range map[Trigger]string{
		{Pflicht: "0 10 * * 6"}:              "samstags 10:00",
		{Pflicht: "30 5 * * *"}:              "täglich 05:30",
		{Pflicht: "0 8 * * 1"}:               "montags 08:00",
		{Pflicht: "0 5 * * 0"}:               "sonntags 05:00",
		{Pflicht: "0 8 * * 1,4"}:             "montags und donnerstags 08:00",
		{Pflicht: "0 3 1 * *"}:               "am 1. jedes Monats 03:00",
		{Pflicht: "*/15 * * * *"}:            "nach dem Zeitplan „*/15 * * * *“",
		{Pflicht: "0 8 * * 1-5"}:             "nach dem Zeitplan „0 8 * * 1-5“",
		{Pflicht: "takt"}:                    "alle 10 Minuten",
		{Pflicht: "berichtszeit"}:            "jeden Morgen zur Berichtszeit (07:00)",
		{Pflicht: "ereignis: rot"}:           "wenn etwas rot wird",
		{Pflicht: "ereignis: durchgang-rot"}: "wenn ein Durchgang rot endet",
		{Every: "${TICK}"}:                   "alle 10 Minuten",
		{Daily: "${REPORT_AT}"}:              "jeden Morgen zur Berichtszeit (07:00)",
		{Daily: "06:30"}:                     "täglich 06:30",
		{Event: "red"}:                       "wenn etwas rot wird",
	} {
		if got := Text(tr, 10*time.Minute, "07:00"); got != want {
			t.Errorf("%+v: %q, want %q", tr, got, want)
		}
	}
}

// The next run is the Operator's rule: the next time after the last run, now
// when that has passed (it waits for a step or the model), a tick after the
// last for takt, none for an event; a paused one has none.
func TestTheNextRun(t *testing.T) {
	loc := time.FixedZone("box", 3600)
	now := time.Date(2026, 12, 7, 9, 0, 0, 0, loc) // a Monday
	sks := []Skill{
		{Name: "woche", Status: "active", Trigger: Trigger{Pflicht: "0 10 * * 6"}},
		{Name: "lief", Status: "active", Trigger: Trigger{Pflicht: "30 5 * * *"}},
		{Name: "faellig", Status: "active", Trigger: Trigger{Pflicht: "30 5 * * *"}},
		{Name: "takt", Status: "active", Trigger: Trigger{Pflicht: "takt"}},
		{Name: "rot", Status: "active", Trigger: Trigger{Pflicht: "ereignis: rot"}},
		{Name: "bericht", Status: "active", Trigger: Trigger{Pflicht: "berichtszeit"}},
		{Name: "ruht", Status: "paused", Trigger: Trigger{Pflicht: "30 5 * * *"}},
	}
	runs := map[string]Run{
		"lief":    {At: time.Date(2026, 12, 7, 5, 30, 10, 0, loc), Result: "green"},
		"faellig": {At: time.Date(2026, 12, 6, 5, 30, 0, 0, loc), Result: "skipped"},
		"takt":    {At: now.Add(-3 * time.Minute), Result: "unchanged"},
	}
	Times(sks, now, 10*time.Minute, "07:30", runs)
	want := map[string]time.Time{
		"woche":   time.Date(2026, 12, 12, 10, 0, 0, 0, loc),
		"lief":    time.Date(2026, 12, 8, 5, 30, 0, 0, loc),
		"faellig": now,
		"takt":    now.Add(7 * time.Minute),
		"bericht": time.Date(2026, 12, 8, 7, 30, 0, 0, loc),
	}
	for _, s := range sks {
		w, has := want[s.Name]
		switch {
		case !has && s.NextRun != nil:
			t.Errorf("%s: a next run %v, it has none", s.Name, s.NextRun)
		case has && (s.NextRun == nil || !s.NextRun.Equal(w)):
			t.Errorf("%s: next %v, want %v", s.Name, s.NextRun, w)
		}
	}
	if l := sks[1].LastRun; l == nil || l.Result != "green" {
		t.Errorf("the last run is the Operator's: %+v", l)
	}
	if sks[0].LastRun != nil {
		t.Errorf("a Pflicht the Operator reported no run for has none: %+v", sks[0].LastRun)
	}
}

// ADR 0039, Addendum 3: one loader reads every skill of laib's skills/ and
// the state repo's, and metadata.wer says who runs it — a Grundsatz (lesen)
// is read only, a Werkstatt Pflicht (werkstatt) carries its lane as its
// hand and its time; the shipped Modellausschau is one, montags 07:00.
// Ablauf L-164
func TestOneLoaderReadsEverySkillByWhoRunsIt(t *testing.T) {
	sks := Load(os.DirFS("../../skills"), t.TempDir())
	byWer := map[string]int{}
	for _, s := range sks {
		byWer[s.Wer]++
		if s.Refused != "" {
			t.Errorf("%s (wer %q) refused: %s", s.Name, s.Wer, s.Refused)
		}
	}
	if byWer["laib"] < 10 || byWer["lesen"] < 10 || byWer["werkstatt"] < 1 || len(byWer) != 3 {
		t.Errorf("every built-in skill names who runs it: %v", byWer)
	}
	g := Find(sks, "schreib-fuer-menschen")
	if g == nil || g.Kind != "grundsatz" || g.Status != "read" || g.Source != "laib" || g.Body == "" || g.Hand != "" || g.Trigger != (Trigger{}) {
		t.Errorf("a Grundsatz: %+v", g)
	}
	m := Find(sks, "modellausschau")
	if m == nil || m.Kind != "pflicht" || m.Status != "active" || m.Hand != "claude" || m.Trigger.Pflicht != "0 7 * * 1" || !strings.Contains(m.Body, "Modellausschau der Woche") {
		t.Fatalf("modellausschau: %+v", m)
	}
	loc := time.FixedZone("box", 3600)
	now := time.Date(2026, 12, 8, 9, 0, 0, 0, loc) // a Tuesday
	Times(sks, now, 10*time.Minute, "07:00", map[string]Run{"modellausschau": {At: time.Date(2026, 12, 7, 7, 0, 20, 0, loc)}})
	m = Find(sks, "modellausschau")
	if want := time.Date(2026, 12, 14, 7, 0, 0, 0, loc); m.TriggerText != "montags 07:00" || m.NextRun == nil || !m.NextRun.Equal(want) || m.LastRun == nil {
		t.Errorf("modellausschau's time: %q next %v last %+v", m.TriggerText, m.NextRun, m.LastRun)
	}
	dir := t.TempDir()
	for name, md := range map[string]string{
		"garten": "---\nname: garten\ndescription: Garten\nmetadata:\n  wer: werkstatt\n  trigger: \"0 10 * * 6\"\n  lane: qwen\n---\nSchau in den Garten.\n",
		"takt":   "---\nname: takt\ndescription: x\nmetadata:\n  wer: werkstatt\n  trigger: takt\n---\nText.\n",
		"spur":   "---\nname: spur\ndescription: x\nmetadata:\n  wer: werkstatt\n  trigger: \"0 10 * * 6\"\n  lane: gpt\n---\nText.\n",
		"ohne":   "---\nname: ohne\ndescription: x\nmetadata:\n  trigger: \"0 10 * * 6\"\nallowed-tools: laib_note\n---\nText.\n",
	} {
		os.MkdirAll(dir+"/skills/"+name, 0o755)
		os.WriteFile(dir+"/skills/"+name+"/SKILL.md", []byte(md), 0o644)
	}
	box := Load(fstest.MapFS{}, dir)
	if g := Find(box, "garten"); g == nil || g.Source != "box" || g.Hand != "qwen" || g.Status != "active" || g.Kind != "pflicht" {
		t.Errorf("a box skill of the Werkstatt with its lane: %+v", g)
	}
	for _, name := range []string{"takt", "spur", "ohne"} {
		if s := Find(box, name); s == nil || s.Status != "refused" && s.Refused == "" {
			t.Errorf("%s: want refused, got %+v", name, s)
		}
	}
}

// The two Pflichten on a red say different things, and each what it listens
// to: vorfall every red (ereignis rot), durchgang only a red Durchgang
// (ereignis durchgang-rot), as the Operator's runner fires them.
func TestTheShippedRedPflichtenSayWhatTheyListenTo(t *testing.T) {
	sks := Load(os.DirFS("../../skills"), t.TempDir())
	for name, want := range map[string][2]string{
		"vorfall":   {"ereignis: rot", "wenn etwas rot wird"},
		"durchgang": {"ereignis: durchgang-rot", "wenn ein Durchgang rot endet"},
	} {
		s := Find(sks, name)
		if s == nil || s.Refused != "" {
			t.Fatalf("%s: %+v", name, s)
		}
		if got := Text(s.Trigger, 10*time.Minute, "07:00"); s.Trigger.Pflicht != want[0] || got != want[1] {
			t.Errorf("%s: %q says %q, want %q: %q", name, s.Trigger.Pflicht, got, want[0], want[1])
		}
		if !strings.HasPrefix(s.Description, strings.ToUpper(want[1][:1])+want[1][1:]) {
			t.Errorf("%s: its description %q does not start with its time %q", name, s.Description, want[1])
		}
	}
}
