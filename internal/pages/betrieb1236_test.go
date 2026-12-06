package pages

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/skill"
	"github.com/mdopp/laib/internal/state"
)

// #1236: every admin task is on Laib's page; a Homes page or the Bote is the
// extra way, offered only when there is a Homes; a key's way is its form.
func TestATaskOnLaibsPageKeepsItsOtherWays(t *testing.T) {
	home := t.TempDir()
	env := &cli.Env{Paths: boxfs.Paths{Home: home, State: home}}
	os.WriteFile(filepath.Join(home, "aufgaben.yml"), []byte(`aufgaben:
  - {id: 1, titel: Stimme einrichten, seit: 2026-11-01, von: claude, weg: {seite: /stimme}}
  - {id: 2, titel: Mit dem Boten, seit: 2026-11-01, von: claude, weg: {gespraech: true}, erinnern: 2026-11-02}
  - {id: 3, titel: Discogs, seit: 2026-11-01, von: claude, weg: {schluessel: HOMES_DISCOGS_KEY}, fertig_wenn: schluessel HOMES_DISCOGS_KEY}
  - {id: 4, titel: Fertig, seit: 2026-11-01, von: claude, erledigt: {am: 2026-11-02, von: human:martin}}
`), 0o644)
	st := &state.State{Services: map[string]*state.Service{}}
	st.Box.Domain, st.Box.Laib.Host = "box.test", "laib"
	without := aufgabenPart(env, st)
	st.Services["homes"] = &state.Service{Name: "homes", Contract: state.Contract{Provides: []string{"homes"}, Routes: []state.Route{{Host: "home"}}}}
	with := aufgabenPart(env, st)
	for _, want := range []string{`<a href="https://home.box.test/stimme">Auch in Homes ›</a>`, "Der Bote führt auch im Gespräch hindurch.", `href="https://laib.box.test/schluessel?name=HOMES_DISCOGS_KEY"`, `class="card gelb" id=aufgabe-2`, "Laib hakt sie selbst ab"} {
		if !strings.Contains(with, want) {
			t.Errorf("with Homes the tasks lack %q:\n%s", want, with)
		}
	}
	if strings.Contains(without, "Auch in Homes") || !strings.Contains(without, "Stimme einrichten") || strings.Contains(with, "Fertig") {
		t.Errorf("without Homes a Homes page's task is on Laib's page without a link, a done one is gone:\n%s", without)
	}
}

// The morning report in words, from its one source, the journal's newest
// note of kind report; one that names a command goes under Details (#855).
func TestTheMorningReportIsOnLaibsPage(t *testing.T) {
	env := &cli.Env{Paths: boxfs.Paths{Journal: t.TempDir()}}
	if reportPart(env) != "" {
		t.Error("no report, yet a section")
	}
	day := time.Date(2026, 11, 15, 6, 30, 0, 0, time.Local)
	journal.Append(env.Paths.Journal, journal.Entry{T: day.Add(-24 * time.Hour), Actor: "ops", Verb: "note", Reason: "report", Detail: "Gestern."})
	journal.Append(env.Paths.Journal, journal.Entry{T: day, Actor: "ops", Verb: "note", Reason: "report", Detail: "Bitte laib diag laufen lassen."})
	journal.Append(env.Paths.Journal, journal.Entry{T: day.Add(time.Hour), Actor: "ops", Verb: "note", Reason: "watch", Detail: "Kein Bericht."})
	if got := reportPart(env); !strings.Contains(got, "Vom 15.11.2026 06:30: er nennt technische Angaben") || !strings.Contains(got, "<details>") || strings.Contains(got, "Gestern") || strings.Contains(got, "Kein Bericht") {
		t.Errorf("the latest report, its command under Details: %s", got)
	}
}

// ADR 0035: the load whole on Laib's page — swap, uptime, the GPU and who
// holds it, the temperatures warm and hot — and the Operator's skills, a
// skill that needs a look outside the fold; nothing of it only in Homes.
// Ablauf L-59
func TestLaibsPageHasTheWholeLoadAndTheSkills(t *testing.T) {
	disk := filepath.Join(t.TempDir(), "laib-disk")
	os.WriteFile(disk, []byte(`#!/bin/sh
echo '{"uptime_s":259200,"cpu":{"cores":16,"load":[0.5,0.4,0.3],"pct":12},"mem":{"total":64000000000,"used":30000000000},"swap":{"total":4000000000,"used":0},"disks":[{"role":"data","pct":40,"free":600000000000,"size":1000000000000}],"gpu":{"name":"RTX 3090","pct":7,"temp":86,"power":31,"powerLimit":350,"holder":"werkstatt","window":"14:00"},"temps":[{"name":"cpu","c":52},{"name":"nvme0","c":66}],"missing":["Lüfter (kein hwmon)"]}'
`), 0o755)
	t.Setenv("LAIB_DISK", disk)
	st := &state.State{}
	got := loadPart(context.Background(), st)
	for _, want := range []string{"Auslagerung 0,0 GB von 4,0 GB", "läuft seit 3 Tagen", "Grafikkarte RTX 3090 · 31 W von 350 W · gehalten von werkstatt bis 14:00",
		"<p class=muted>Temperatur Prozessor: 52 °C</p>", "<p class=rot>Temperatur Festplatte nvme0: 66 °C</p>", "<p class=gelb>Temperatur Grafikkarte: 86 °C</p>", "Nicht gemessen: Lüfter</p>", "Spiegel der Datenplatten"} {
		if !strings.Contains(got, want) {
			t.Errorf("the load lacks %q:\n%s", want, got)
		}
	}
	var w OperatorWork
	json.Unmarshal([]byte(`{"skills":{"sicherung":{"at":"2026-12-06T05:00:00Z","outcome":"error","why":"die Sicherung meldet einen Fehler"},"morgenbericht":{"at":"2026-12-06T06:30:00Z","outcome":"green"}}}`), &w.OpWork)
	page := skillsPart([]skill.Skill{{Name: "morgenbericht", Description: "Jeden Morgen ein Bericht.", Status: "active"}, {Name: "sicherung", Description: "Prüft die Sicherung.", Status: "active"}, {Name: "lehre", Status: "paused"}}, w)
	look, calm, _ := strings.Cut(page, "<details>")
	if !strings.Contains(look, "<b>sicherung</b> · aktiv") || !strings.Contains(look, "schiefgegangen — die Sicherung meldet einen Fehler") ||
		!strings.Contains(calm, "<b>morgenbericht</b> · aktiv") || !strings.Contains(calm, "lief, alles gut") || !strings.Contains(calm, "<b>lehre</b> · ruht") {
		t.Errorf("the skills: one that needs a look outside the fold, the calm ones in it:\n%s", page)
	}
	// ADR 0039: a Pflicht says when it runs, on its own line
	page = skillsPart([]skill.Skill{{Name: "aktualisierung", Status: "active", Trigger: skill.Trigger{Pflicht: "0 10 * * 6"}}, {Name: "sicherung", Status: "active"}}, w)
	if !strings.Contains(page, "Pflicht, Zeit „0 10 * * 6“") || strings.Count(page, "Pflicht, Zeit") != 1 {
		t.Errorf("a Pflicht's time on Laib's page:\n%s", page)
	}
}
