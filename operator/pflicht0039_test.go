package operator

import (
	"context"
	"slices"
	"strings"
	"testing"
	"time"
)

// ADR 0039: a Pflicht's time is its metadata.trigger, evaluated here
// without a model — cron, takt, ereignis — never sooner than the minimum
// interval after its last run.
func TestDueReadsAPflichtsTrigger(t *testing.T) {
	sat := time.Date(2026, 12, 5, 10, 0, 0, 0, time.Local) // a Saturday
	for _, c := range []struct {
		trigger   string
		now, last time.Time
		want      bool
	}{
		{"0 10 * * 6", sat, sat.AddDate(0, 0, -7), true},
		{"0 10 * * 6", sat.Add(-time.Minute), sat.AddDate(0, 0, -7), false},
		{"0 10 * * 6", sat.Add(3 * time.Hour), sat, false},
		{"*/10 * * * *", sat.Add(10 * time.Minute), sat.Add(5 * time.Minute), false}, // the minimum interval
		{"*/10 * * * *", sat.Add(20 * time.Minute), sat.Add(5 * time.Minute), true},
		{"takt", sat, sat.Add(-10 * time.Minute), true},
		{"takt", sat, sat.Add(-9 * time.Minute), false},
		{"ereignis: rot", sat, sat.AddDate(-1, 0, 0), false},
		{"* * * * *", sat, sat.AddDate(-1, 0, 0), false}, // refused: more often than the minimum
	} {
		if got := Due(SkillTrigger{Pflicht: c.trigger}, c.now, c.last, "10m", "07:00"); got != c.want {
			t.Errorf("%q at %s, last %s: %v", c.trigger, c.now.Format("Mon 15:04"), c.last.Format("Mon 02.01. 15:04"), got)
		}
	}
}

// The pilot keeps its slot: aktualisierung, seen first, waits for its next
// Saturday 10:00, runs then once, and a slot the busy model skipped is
// tried again at the next step, as a weekly one always was.
func TestTheRunnerRunsAPflichtAtItsTime(t *testing.T) {
	lease, catalogue := werkstatt, loaded
	llm, _ := fakeLease(t, &lease, &catalogue, []Message{{Role: "assistant", Content: "fertig"}})
	mcp, calls := fakeMCP(t, map[string]string{"laib_updates": "[]", "laib_diag": "[]", "laib_inbox": "[]"})
	clock := time.Date(2026, 12, 3, 12, 0, 0, 0, time.Local) // Thursday
	op := &Operator{Skills: "../skills", MCP: &MCP{URL: mcp.URL, Token: "tok"}, LLM: &LLM{URL: llm.URL + "/v1", Model: "qwen"}, Home: t.TempDir(), Now: func() time.Time { return clock }}
	sk := skillFor(t, Trigger{}, "aktualisierung")
	sk.ruled, sk.Limits, sk.Modell = false, nil, "" // as the kernel lists it: the runner reads the rules
	r := &Runner{Op: op}
	r.LoadLast()
	step := func(at time.Time) []Session {
		clock = at
		return r.Step(context.Background(), at, []Skill{sk})
	}
	if ss := step(clock); len(ss) != 0 || !r.Last["aktualisierung"].Equal(clock) {
		t.Fatalf("a Pflicht seen first ran instead of waiting for its time: %+v", ss)
	}
	sat := time.Date(2026, 12, 5, 10, 0, 0, 0, time.Local)
	if ss := step(sat.Add(-time.Minute)); len(ss) != 0 {
		t.Fatalf("ran before its time: %+v", ss)
	}
	if ss := step(sat); len(ss) != 1 || ss[0].Outcome != "skipped" || countPrefix(*calls, "laib_updates") != 0 || !strings.Contains(strings.Join(*calls, " "), "Die Pflicht aktualisierung wartet") {
		t.Fatalf("the card is lent: the slot waits before its script works: %+v %v", ss, *calls)
	}
	lease = household
	if ss := step(sat.Add(10 * time.Minute)); len(ss) != 1 || ss[0].Outcome != "idle" || countPrefix(*calls, "laib_updates") != 1 {
		t.Fatalf("the skipped slot was not tried again: %+v %v", ss, *calls)
	}
	if ss := step(sat.Add(20 * time.Minute)); len(ss) != 0 {
		t.Fatalf("ran twice for one slot: %+v", ss)
	}
	if ss := step(sat.AddDate(0, 0, 7)); len(ss) != 1 {
		t.Fatalf("the next Saturday: %+v", ss)
	}
}

// ADR 0039: the kernel grants a Pflicht allowed-tools ∩ the hand's verbs
// (cmd/laib/pflicht0039_gate_test.go); its script's RULES are a second
// fence in the Operator: they narrow what the session is offered and what
// its script may call, never widen it — not even when the kernel's grant
// were wider. aktualisierung's session keeps #287's guarantee: it proposes,
// it never applies, restarts, executes or writes.
func TestAPflichtsRulesNarrowTheHandsGrant(t *testing.T) {
	sk := skillFor(t, Trigger{}, "aktualisierung")
	wide := sk // as if the kernel had granted every verb the hand ops reaches
	wide.ruled, wide.Granted = false, append(slices.Clone(sk.Granted), "apply", "restart", "exec", "write", "repair")
	wide, err := (&Operator{Skills: "../skills"}).rules(context.Background(), wide)
	if err != nil || !sameSet(wide.Granted, sk.Granted) {
		t.Fatalf("RULES let a wider grant through: %v %v", wide.Granted, err)
	}
	if want := []string{"diag", "inbox", "updates", "note", "propose"}; !sameSet(sk.Granted, want) {
		t.Fatalf("granted %v, want only the RULES' tools %v", sk.Granted, want)
	}
	for _, typed := range []bool{true, false} {
		for tool := range sk.menu(typed) {
			if tool != "laib_note" && tool != "laib_propose" {
				t.Errorf("a judgement's menu offers %s", tool)
			}
		}
	}
	mcp, calls := fakeMCP(t, map[string]string{"laib_restart": "neu gestartet"})
	g := &gate{sk: sk, mcp: &MCP{URL: mcp.URL, Token: "tok", Skill: sk.Name}, s: &Session{}, used: map[string]int{}, mem: &memory{}}
	for _, tool := range []string{"laib_restart", "laib_apply", "laib_exec", "laib_write"} {
		if _, _, why := g.call(context.Background(), tool, nil); !strings.Contains(why, "nicht gewährt") {
			t.Errorf("its script called %s: %q", tool, why)
		}
	}
	if len(*calls) != 0 {
		t.Fatalf("a refused call reached laib: %v", *calls)
	}
	wider := sk
	wider.ruled, wider.Granted = false, []string{"note", "propose"} // a hand that lacks updates, inbox, diag
	wider, err = (&Operator{Skills: "../skills"}).rules(context.Background(), wider)
	if err != nil || !sameSet(wider.Granted, []string{"note", "propose"}) {
		t.Fatalf("RULES widened a grant: %v %v", wider.Granted, err)
	}
}

// #1443: a Pflicht the owner set on the box has no script and so no RULES;
// it still files at most three proposals of each kind a session, as
// aktualisierung's RULES say for it.
func TestABoxPflichtProposesAtMostThreeTimes(t *testing.T) {
	sk := Skill{Name: "gartenblick", Format: "pflicht", Granted: []string{"note", "propose", "repair", "wish"}}
	sk, err := (&Operator{}).rules(context.Background(), sk)
	if err != nil {
		t.Fatal(err)
	}
	mcp, calls := fakeMCP(t, map[string]string{"laib_propose": "Vorschlag #1", "laib_repair": "Vorschlag #2", "laib_wish": "Vorschlag #3"})
	g := &gate{sk: sk, mcp: &MCP{URL: mcp.URL, Token: "tok", Skill: sk.Name}, s: &Session{}, used: map[string]int{}, mem: &memory{}}
	for _, tool := range []string{"laib_propose", "laib_repair", "laib_wish"} {
		for i := 1; i <= 4; i++ {
			_, _, why := g.call(context.Background(), tool, nil)
			if (i <= 3) != (why == "") || i == 4 && !strings.Contains(why, "höchstens 3 Mal") {
				t.Errorf("%s, call %d: %q", tool, i, why)
			}
		}
	}
	if len(*calls) != 9 {
		t.Errorf("%d calls reached laib, want 9", len(*calls))
	}
}

func sameSet(a, b []string) bool {
	a, b = slices.Clone(a), slices.Clone(b)
	slices.Sort(a)
	slices.Sort(b)
	return slices.Equal(a, b)
}
