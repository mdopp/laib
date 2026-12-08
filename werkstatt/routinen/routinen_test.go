package main

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func md(name, trigger, extra string) string {
	return "---\nname: " + name + "\ndescription: Wochenblick auf den Garten\nmetadata:\n  wer: werkstatt\n  trigger: \"" + trigger + "\"\n" + extra + "---\nSchau in den Garten und schreib, was fehlt.\n"
}

func parsed(t *testing.T, trigger string) Routine {
	t.Helper()
	r, err := Parse("garten", "box", []byte(md("garten", trigger, "")))
	if err != nil {
		t.Fatal(err)
	}
	return r
}

var berlin, _ = time.LoadLocation("Europe/Berlin")

func at(s string) time.Time {
	t, err := time.ParseInLocation("2006-01-02 15:04", s, berlin)
	if err != nil {
		panic(err)
	}
	return t
}

type fakeBrett struct {
	keys []string
	fail bool
}

func (b *fakeBrett) lay(r Routine, slot time.Time) (string, error) {
	if b.fail {
		return "", errors.New("das Brett antwortet nicht")
	}
	k := Key(r, slot)
	for _, x := range b.keys {
		if x == k {
			return k, nil // hermes' idempotency key: the same card again
		}
	}
	b.keys = append(b.keys, k)
	return k, nil
}

// ADR 0039 §5: a routine seen first waits for its next time; then one card
// per slot, on the passes of the Werkstatt's five-minute loop, and none
// sooner — a Saturday 10:00 routine lays one card a week.
// Ablauf L-112
func TestARoutineLaysOneCardPerSlot(t *testing.T) {
	rs := []Routine{parsed(t, "0 10 * * 6")}
	last, b := map[string]time.Time{}, &fakeBrett{}
	now := at("2026-12-05 10:30")  // a Saturday, first seen half an hour after its time
	for i := 0; i < 12*24*8; i++ { // eight days of five-minute passes
		Step(now, rs, last, b.lay)
		now = now.Add(5 * time.Minute)
	}
	want := []string{"routine:garten:2026-12-12T09:00Z"} // seen first after the 5th's slot: it waits for the 12th, 10:00 on the box's clock
	if strings.Join(b.keys, ",") != strings.Join(want, ",") {
		t.Errorf("cards %v, want %v", b.keys, want)
	}
}

// A pass whose card failed keeps its last run: the next pass tries the same
// slot with the same key, so hermes files it once even if the first try
// reached the board and only the answer was lost.
func TestAFailedCardIsTriedAgainUnderTheSameKey(t *testing.T) {
	rs := []Routine{parsed(t, "30 7 * * *")}
	last := map[string]time.Time{"garten": at("2026-12-06 07:31")}
	b := &fakeBrett{fail: true}
	if _, fehler := Step(at("2026-12-07 07:32"), rs, last, b.lay); len(fehler) != 1 {
		t.Fatalf("a failed card is an error: %v", fehler)
	}
	if !last["garten"].Equal(at("2026-12-06 07:31")) {
		t.Errorf("a failed card moved the last run to %v", last["garten"])
	}
	b.fail = false
	b.keys = []string{"routine:garten:2026-12-07T06:30Z"} // the lost answer: the card is there
	karten, _ := Step(at("2026-12-07 07:37"), rs, last, b.lay)
	if len(b.keys) != 1 || len(karten) != 1 {
		t.Errorf("the slot was filed twice: %v", b.keys)
	}
	if Step(at("2026-12-07 07:42"), rs, last, b.lay); len(b.keys) != 1 {
		t.Errorf("a third card for one slot: %v", b.keys)
	}
}

// A routine runs never sooner than ten minutes after its last run: the
// leaf refuses a time that fires more often, and a late pass that ran at
// 10:05 does not file the 10:10 slot of a „*/10“ routine again at 10:12.
func TestARoutineKeepsTheMinimumInterval(t *testing.T) {
	if _, err := Parse("garten", "box", []byte(md("garten", "*/5 * * * *", ""))); err == nil {
		t.Fatal("a routine every five minutes was taken")
	}
	rs := []Routine{parsed(t, "*/10 * * * *")}
	last, b := map[string]time.Time{"garten": at("2026-12-07 10:05")}, &fakeBrett{}
	if Step(at("2026-12-07 10:12"), rs, last, b.lay); len(b.keys) != 0 {
		t.Errorf("filed seven minutes after the last run: %v", b.keys)
	}
	if Step(at("2026-12-07 10:16"), rs, last, b.lay); len(b.keys) != 1 {
		t.Errorf("the 10:10 slot was not filed at 10:16: %v", b.keys)
	}
}

func TestOnlyACronTimeAndAKnownLaneMakeARoutine(t *testing.T) {
	for _, c := range []struct{ name, text string }{
		{"takt", md("garten", "takt", "")},
		{"an event", md("garten", "ereignis: rot", "")},
		{"no time", "---\nname: garten\ndescription: x\n---\ntext\n"},
		{"another name", md("rasen", "0 10 * * 6", "")},
		{"a lane that is none", md("garten", "0 10 * * 6", "  lane: bote\n")},
		{"no text", "---\nname: garten\ndescription: x\nmetadata:\n  wer: werkstatt\n  trigger: \"0 10 * * 6\"\n---\n"},
		{"an unknown field", "---\nname: garten\ndescription: x\nzeit: jetzt\nmetadata:\n  wer: werkstatt\n  trigger: \"0 10 * * 6\"\n---\ntext\n"},
		{"the Operator's", strings.Replace(md("garten", "0 10 * * 6", ""), "wer: werkstatt", "wer: laib", 1)},
		{"a Grundsatz", strings.Replace(md("garten", "0 10 * * 6", ""), "wer: werkstatt", "wer: lesen", 1)},
		{"nobody named", strings.Replace(md("garten", "0 10 * * 6", ""), "  wer: werkstatt\n", "", 1)},
	} {
		if _, err := Parse("garten", "box", []byte(c.text)); err == nil {
			t.Errorf("%s: taken", c.name)
		}
	}
	r, err := Parse("garten", "box", []byte(md("garten", "0 10 * * 6", "  lane: qwen\n")))
	if err != nil || r.Lane != "qwen" || r.Titel != "Wochenblick auf den Garten" || !strings.HasPrefix(r.Text, "Schau in den Garten") {
		t.Errorf("%+v %v", r, err)
	}
	if r := parsed(t, "0 10 * * 6"); r.Lane != "claude" {
		t.Errorf("the default lane is %q", r.Lane)
	}
}

// The image's routines and the box's (laib state, skills/<name>/SKILL.md,
// ADR 0039 Addendum 3): only wer werkstatt is a routine, everyone else's
// skill is passed over without a problem; the box's win, a refused file is
// a problem and no routine, a gone routine is forgotten, and only skills/ is
// read.
func TestLoadReadsTheImageAndTheBox(t *testing.T) {
	dir := t.TempDir()
	for name, text := range map[string]string{"garten": md("garten", "0 9 * * 6", ""), "kaputt": "kein Kopf",
		"lies": "---\nname: lies\ndescription: x\nmetadata:\n  wer: lesen\n---\ntext\n"} {
		os.MkdirAll(filepath.Join(dir, name), 0o755)
		os.WriteFile(filepath.Join(dir, name, "SKILL.md"), []byte(text), 0o644)
	}
	var asked []string
	state := func(args ...string) ([]byte, error) {
		asked = append(asked, strings.Join(args, " "))
		if len(args) == 0 {
			return json.Marshal([]string{"box.yml", "skills/garten/SKILL.md", "skills/rasen/SKILL.md", "skills/eigen/SKILL.md", "routinen/alt/SKILL.md", "skills/README.md"})
		}
		name := strings.Split(args[0], "/")[1]
		if name == "eigen" {
			return json.Marshal(map[string]string{"content": strings.Replace(md(name, "takt", ""), "wer: werkstatt", "wer: laib", 1)})
		}
		return json.Marshal(map[string]string{"content": md(name, "0 10 * * 6", "")})
	}
	rs, probleme := Load(dir, state)
	if len(rs) != 2 || rs[0].Name != "garten" || rs[0].Quelle != "box" || rs[0].Zeit != "0 10 * * 6" || rs[1].Name != "rasen" {
		t.Errorf("routines %+v", rs)
	}
	if len(probleme) != 1 || !strings.HasPrefix(probleme[0], "kaputt (werkstatt)") {
		t.Errorf("problems %v", probleme)
	}
	if strings.Join(asked, "|") != "|skills/garten/SKILL.md|skills/rasen/SKILL.md|skills/eigen/SKILL.md" {
		t.Errorf("laib state was asked %q", asked)
	}
	last := map[string]time.Time{"weg": time.Now()}
	Step(time.Now(), rs, last, (&fakeBrett{}).lay)
	if _, ok := last["weg"]; ok || len(last) != 2 {
		t.Errorf("memory %v", last)
	}
	if _, probleme := Load(dir, func(...string) ([]byte, error) { return nil, errors.New("laib: nicht erreichbar") }); len(probleme) != 2 {
		t.Errorf("laib away: %v", probleme)
	}
}

// The card goes to the board through hermes kanban create, with the lane,
// the key and the board by name, as werkstatt-laib-pruefung lays its cards.
func TestHermesIsAskedForOneCard(t *testing.T) {
	dir := t.TempDir()
	args := filepath.Join(dir, "args")
	fake := filepath.Join(dir, "hermes")
	os.WriteFile(fake, []byte("#!/bin/sh\nprintf '%s\\n' \"$HERMES_KANBAN_HOME\" \"$@\" > "+args+"\necho '{\"id\": \"t_7\"}'\n"), 0o755)
	id, err := Hermes(fake, "/brett")(parsed(t, "0 10 * * 6"), at("2026-12-12 10:00"))
	if err != nil || id != "t_7" {
		t.Fatalf("%q %v", id, err)
	}
	b, _ := os.ReadFile(args)
	want := "/brett\nkanban\n--board\nhaus\ncreate\nWochenblick auf den Garten\n--body\nSchau in den Garten und schreib, was fehlt.\n--assignee\nclaude\n--idempotency-key\nroutine:garten:2026-12-12T09:00Z\n--created-by\nwerkstatt\n--json\n"
	if string(b) != want {
		t.Errorf("hermes got\n%s\nwant\n%s", b, want)
	}
}

// laib#1433: an image routine with a run.py runs it instead of laying the
// card; the script gets the slot's key, the lane and its own Laib session,
// lays the card itself or only notes. A box routine never runs a script.
func TestAScriptRoutineRunsItsScript(t *testing.T) {
	dir := t.TempDir()
	os.MkdirAll(filepath.Join(dir, "ausschau"), 0o755)
	os.WriteFile(filepath.Join(dir, "ausschau", "SKILL.md"), []byte(md("ausschau", "0 7 * * 1", "")), 0o644)
	env := filepath.Join(dir, "env")
	os.WriteFile(filepath.Join(dir, "ausschau", "run.py"), []byte("import os, json\nopen("+strconvQuote(env)+", 'w').write(os.environ['ROUTINE_KEY'] + ' ' + os.environ['ROUTINE_LANE'] + ' ' + os.environ['LAIB_SESSION'])\nprint(json.dumps({'karte': 't_9'}))\n"), 0o644)
	state := func(args ...string) ([]byte, error) {
		if len(args) == 0 {
			return json.Marshal([]string{"skills/rasen/SKILL.md"})
		}
		return json.Marshal(map[string]string{"content": md("rasen", "0 10 * * 6", "")})
	}
	rs, probleme := Load(dir, state)
	if len(probleme) != 0 || len(rs) != 2 || rs[0].Skript == "" || rs[1].Skript != "" {
		t.Fatalf("%+v %v", rs, probleme)
	}
	id, err := Hermes("/nicht/da", "/brett")(rs[0], at("2026-12-14 07:00"))
	if err != nil || id != "t_9" {
		t.Fatalf("%q %v", id, err)
	}
	if b, _ := os.ReadFile(env); string(b) != "routine:ausschau:2026-12-14T06:00Z claude routine-ausschau" {
		t.Errorf("the script saw %q", b)
	}
	// nothing worth a card: the run counts, no card is named
	os.WriteFile(filepath.Join(dir, "ausschau", "run.py"), []byte("print('{\"karte\": \"\"}')\n"), 0o644)
	last := map[string]time.Time{"ausschau": at("2026-12-07 07:05")}
	karten, fehler := Step(at("2026-12-14 07:02"), rs[:1], last, Hermes("/nicht/da", "/brett"))
	if len(karten) != 0 || len(fehler) != 0 || !last["ausschau"].Equal(at("2026-12-14 07:02")) {
		t.Errorf("karten %v fehler %v last %v", karten, fehler, last)
	}
	// a failing script keeps its slot
	os.WriteFile(filepath.Join(dir, "ausschau", "run.py"), []byte("import sys\nsys.exit('kaputt')\n"), 0o644)
	last = map[string]time.Time{"ausschau": at("2026-12-07 07:05")}
	if _, fehler := Step(at("2026-12-14 07:02"), rs[:1], last, Hermes("/nicht/da", "/brett")); len(fehler) != 1 || !last["ausschau"].Equal(at("2026-12-07 07:05")) {
		t.Errorf("fehler %v last %v", fehler, last)
	}
}

func strconvQuote(s string) string { b, _ := json.Marshal(s); return string(b) }

// The routines the image ships (laib's skills/, wer werkstatt) parse, every
// other skill there is passed over, and the Modellausschau runs its script
// (laib#1433).
func TestTheImagesRoutinesParse(t *testing.T) {
	rs, probleme := Load("../../skills", nil)
	if len(probleme) != 0 || len(rs) != 1 {
		t.Fatalf("%v %v", rs, probleme)
	}
	for _, r := range rs {
		if r.Name == "modellausschau" && (r.Zeit != "0 7 * * 1" || r.Skript == "" || r.Lane != "claude") {
			t.Errorf("%+v", r)
		}
	}
}
