package pages

import (
	"cmp"
	"context"
	"encoding/json"
	"fmt"
	"html"
	"net/http"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/mdopp/laib/internal/aufgaben"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/diag"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/skill"
	"github.com/mdopp/laib/internal/state"
)

// Laib stands without the layers above (#1236, ADR 0035): what an admin
// needs to keep the box running is on Laib's own Status page, also when
// Homes shows the same — the admins' tasks with a way to do them here, the
// last whole diag's findings, the load and the morning report. The load is
// measured beside CollectStatus: laib-disk samples the CPU for a second.
func betrieb(ctx context.Context, env *cli.Env, st *state.State) func() string {
	load := make(chan string, 1)
	go func() { load <- loadPart(ctx, st) }()
	return func() string { return aufgabenPart(env, st) + befundePart(env) + <-load + reportPart(env) }
}

// aufgabenPart: the open tasks of the admins and everyone's, by id for a
// link (/#aufgabe-N), each with its other ways and its two forms; a
// person's own stay that person's (#878).
func aufgabenPart(env *cli.Env, st *state.State) string {
	list, err := aufgaben.Load(env.Paths.State)
	b := strings.Builder{}
	b.WriteString("<h2 id=aufgaben>Aufgaben</h2>")
	if err != nil {
		return b.String() + failure("Die Box-Aufgaben lassen sich gerade nicht lesen. Lade die Seite in einer Minute noch einmal.", err.Error())
	}
	now, homes, n := time.Now(), strings.TrimSuffix(render.HomesURL(st), "/"), 0
	today, later := now.Format(time.DateOnly), now.AddDate(0, 0, 7).Format(time.DateOnly)
	for _, a := range list {
		if !a.Open() || !aufgaben.Sees(a, false, "") {
			continue
		}
		n++
		meta, class, ways := fmt.Sprintf("#%d · seit %s", a.ID, a.Seit), "", ""
		if a.Due(today) {
			meta, class = meta+" · fällig", " gelb"
		} else if a.Erinnern != "" {
			meta += " · erinnert ab " + a.Erinnern
		}
		if aufgaben.ClosesItself(a.FertigWenn) {
			meta += " · Laib hakt sie selbst ab, sobald es gemessen erledigt ist"
		}
		if w := a.Weg; w != nil && w.Schluessel != "" {
			ways += `<a href="` + html.EscapeString(render.KeyLink(st, w.Schluessel)) + `">Schlüssel eintragen ›</a>`
		} else if w != nil && w.Seite != "" && homes != "" {
			ways += `<a href="` + html.EscapeString(homes+w.Seite) + `">Auch in Homes ›</a>`
		} else if w != nil && w.Gespraech {
			ways += "<span class=muted>Der Bote führt auch im Gespräch hindurch.</span>"
		}
		fmt.Fprintf(&b, `<div class="card%s" id=aufgabe-%d data-f><b>%s</b><span class=note>%s</span><small class=muted>%s</small>%s`, class, a.ID, html.EscapeString(a.Titel), html.EscapeString(a.Warum), html.EscapeString(meta), ways)
		fmt.Fprintf(&b, `<form method=post action=/aufgabe/%d/erledigt><button>Erledigt</button></form><form method=post action=/aufgabe/%d/zurueckstellen><input type=date name=bis value=%s aria-label="Erinnern ab"> <button>Zurückstellen</button></form></div>`, a.ID, a.ID, later)
	}
	if n == 0 {
		b.WriteString("<p class=muted>Keine offenen Aufgaben.</p>")
	}
	return b.String()
}

// Aufgabe is a task's two taps on the Status page (#1236): erledigt, or
// zurückstellen until a day. Bookkeeping as `laib aufgabe` does it: one
// commit, one journal line, as the person Authelia names.
func Aufgabe(env *cli.Env) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		id, _ := strconv.Atoi(r.PathValue("id"))
		tat, by, bis := r.PathValue("tat"), webActor(r), r.FormValue("bis")
		back := "<p><a href=/#aufgaben>Zurück zur Status-Seite</a></p>"
		st, err := cli.LoadState(env)
		if err == nil && tat != "erledigt" && tat != "zurueckstellen" {
			err = fmt.Errorf("%q kann man mit einer Box-Aufgabe nicht tun", tat)
		}
		if err == nil {
			err = aufgaben.Update(r.Context(), env.Paths.State, by, func(list []aufgaben.Aufgabe) ([]aufgaben.Aufgabe, string, error) {
				if i := slices.IndexFunc(list, func(a aufgaben.Aufgabe) bool { return a.ID == id }); i >= 0 && !aufgaben.Sees(list[i], false, "") {
					return list, "", fmt.Errorf("Box-Aufgabe #%d gibt es nicht", id) // a person's own: as if it were not there
				}
				if tat == "erledigt" {
					return list, fmt.Sprintf("aufgabe erledigt #%d", id), aufgaben.Done(list, id, by, "", time.Now())
				}
				return list, fmt.Sprintf("aufgabe zurueckstellen #%d bis %s", id, bis), aufgaben.Defer(list, id, bis)
			})
		}
		if err != nil {
			page(w, "Status", failure(fmt.Sprintf("Box-Aufgabe #%d ließ sich nicht %s; warum, steht unter Details. Lade die Status-Seite neu und versuch es noch einmal.", id, map[bool]string{true: "abhaken", false: "zurückstellen"}[tat == "erledigt"]), err.Error())+back)
			return
		}
		detail, say := fmt.Sprintf("erledigt #%d", id), fmt.Sprintf("Box-Aufgabe #%d ist erledigt.", id)
		if tat == "zurueckstellen" {
			detail, say = fmt.Sprintf("zurueckstellen #%d bis %s", id, bis), fmt.Sprintf("Box-Aufgabe #%d ist zurückgestellt, Laib erinnert ab %s wieder.", id, bis)
		}
		cli.Record(env, st, journal.Entry{Actor: by, Verb: "aufgabe", Result: "info", Detail: detail + " auf der Box-Seite"})
		page(w, "Status", "<p>"+html.EscapeString(say)+"</p>"+back)
	}
}

// befundePart: the last whole diag run's red and yellow findings in words,
// diag's line under Details; the live ones are above and on the cards.
func befundePart(env *cli.Env) string {
	at, fs := diag.LastRun(env.Paths.Home)
	if at.IsZero() {
		return "<h2>Befunde</h2><p class=muted>Die Box hat sich noch nicht ganz durchgesehen; das macht sie jede Nacht.</p>"
	}
	b := strings.Builder{}
	fmt.Fprintf(&b, "<h2>Befunde</h2><p class=muted>Letzte ganze Durchsicht %s.</p>", at.Local().Format("02.01. 15:04"))
	for _, f := range fs {
		if f.Severity == "rot" || f.Severity == "gelb" {
			fmt.Fprintf(&b, `<div class="card %s" data-f><span class=note>%s</span>%s</div>`, f.Severity, html.EscapeString(diag.Say(f)+map[bool]string{true: " Sieh in der Inbox nach, ob eine Reparatur wartet."}[f.Severity == "rot"]), details(strings.TrimSpace(f.Service+" "+f.Probe+": "+f.Detail+" "+f.Fix)))
		}
	}
	return b.String()
}

// loadPart: what the box carries now, laib-disk's measure (laib auslastung),
// whole (ADR 0035: nothing operational only in Homes): CPU, memory, swap,
// uptime, the disks, the GPU and who holds it, the temperatures; the
// RAID's state is diag's probe, under Befunde.
func loadPart(ctx context.Context, st *state.State) string {
	raw, err := diag.Load(ctx, st)
	var l struct {
		Uptime int64 `json:"uptime_s"`
		CPU    struct {
			Cores int
			Load  [3]float64
			Pct   float64
		}
		Mem, Swap struct{ Total, Used uint64 }
		Disks     []struct {
			Role       string
			Pct        float64
			Free, Size uint64
		}
		GPU *struct {
			Name, Holder, Window, Model string
			Pct, Temp                   int
			Power, PowerLimit           float64
		}
		Temps []struct {
			Name string
			C    float64
		}
		Missing []string
	}
	if err == nil {
		err = json.Unmarshal(raw, &l)
	}
	if err != nil {
		return "<h2>Auslastung</h2><p class=muted>Die Auslastung lässt sich gerade nicht messen.</p>" + details(err.Error())
	}
	gb := func(n uint64) string { return strings.Replace(fmt.Sprintf("%.1f GB", float64(n)/1e9), ".", ",", 1) }
	b := strings.Builder{}
	fmt.Fprintf(&b, "<h2>Auslastung</h2><p>Prozessor %.0f %% · Last %.2f bei %d Kernen · Arbeitsspeicher %s von %s", l.CPU.Pct, l.CPU.Load[0], l.CPU.Cores, gb(l.Mem.Used), gb(l.Mem.Total))
	if l.Swap.Total > 0 {
		fmt.Fprintf(&b, " · Auslagerung %s von %s", gb(l.Swap.Used), gb(l.Swap.Total))
	}
	if l.Uptime >= 48*3600 {
		fmt.Fprintf(&b, " · läuft seit %d Tagen", l.Uptime/86400)
	} else if l.Uptime > 0 {
		fmt.Fprintf(&b, " · läuft seit %d Stunden", l.Uptime/3600)
	}
	if l.GPU != nil {
		fmt.Fprintf(&b, " · Grafikkarte %d %%", l.GPU.Pct)
	}
	b.WriteString("</p>")
	for _, d := range l.Disks {
		fmt.Fprintf(&b, "<p class=%s>%s: %.0f %% belegt, %s von %s frei</p>", map[bool]string{true: "gelb", false: "muted"}[d.Pct >= 85], map[string]string{"system": "Systemplatte", "data": "Datenplatte", "boot": "Startbereich"}[d.Role], d.Pct, gb(d.Free), gb(d.Size))
	}
	b.WriteString("<p class=muted>Ob der Spiegel der Datenplatten heil ist, steht unter Befunde, sobald ihm etwas fehlt.</p>")
	if g := l.GPU; g != nil {
		who := "für den Haushalt, Modell " + g.Model
		if g.Holder != "" {
			who = "gehalten von " + g.Holder + " bis " + g.Window
		}
		fmt.Fprintf(&b, "<p>Grafikkarte %s · %.0f W von %.0f W · %s</p>", html.EscapeString(g.Name), g.Power, g.PowerLimit, html.EscapeString(who))
		l.Temps = append(l.Temps, struct {
			Name string
			C    float64
		}{"gpu", float64(g.Temp)})
	}
	for _, t := range l.Temps { // yellow from warm, red ten degrees above (as Homes' Auslastung had it)
		name, warm := "Festplatte "+t.Name, 55.0
		if t.Name == "cpu" || t.Name == "gpu" {
			name, warm = map[string]string{"cpu": "Prozessor", "gpu": "Grafikkarte"}[t.Name], map[string]float64{"cpu": 80, "gpu": 83}[t.Name]
		}
		class := "muted"
		if t.C >= warm+10 {
			class = "rot"
		} else if t.C >= warm {
			class = "gelb"
		}
		fmt.Fprintf(&b, "<p class=%s>Temperatur %s: %.0f °C</p>", class, html.EscapeString(name), t.C)
	}
	for _, m := range l.Missing {
		m, _, _ = strings.Cut(m, " (") // the reason is for an agent
		b.WriteString("<p class=muted>Nicht gemessen: " + html.EscapeString(m) + "</p>")
	}
	return b.String()
}

// reportPart: the Operator's latest morning report, the journal's newest
// note of kind report — the one source Homes read too (#798, #1236).
func reportPart(env *cli.Env) string {
	es, err := journal.Newest(env.Paths.Journal, time.Time{}, 1, func(e journal.Entry) bool { return e.Verb == "note" && e.Reason == "report" })
	if err != nil || len(es) == 0 {
		return ""
	}
	day, s := es[0].T.Local().Format("02.01.2006 15:04"), strings.TrimSpace(es[0].Detail)
	if proposal.Technical(s) {
		return "<h2>Morgenbericht</h2><p class=muted>Vom " + day + ": er nennt technische Angaben, sie stehen unter Details.</p>" + details(s)
	}
	return "<h2>Morgenbericht</h2><p class=muted>Vom " + day + "</p><p>" + html.EscapeString(s) + "</p>"
}

// skillsPart: the Operator's skills (ADR 0023, ADR 0035: no longer only in
// Homes), each with its state and its last run; those that need nobody
// folded under „Alle Fähigkeiten“. Switching one is `laib skill`.
func skillsPart(sks []skill.Skill, w OperatorWork) string {
	ended := map[string]string{"green": "lief, alles gut", "unchanged": "lief, nichts Neues", "skipped": "übersprungen", "escalated": "an dich weitergegeben", "rejected": "abgewiesen", "error": "schiefgegangen"}
	word := map[string]string{"active": "aktiv", "paused": "ruht", "refused": "verweigert"}
	said := func(s string) string { // a run's why in words, a technical one under Details (#855)
		if s = strings.TrimSpace(s); proposal.Technical(s) {
			return details(s)
		}
		return html.EscapeString(s)
	}
	var calm, look strings.Builder
	for _, s := range sks {
		run, ran := w.Skills[s.Name]
		line := fmt.Sprintf("<b>%s</b> · %s<span class=note>%s</span>", html.EscapeString(s.Name), word[s.Status], html.EscapeString(s.Description))
		if s.Trigger.Pflicht != "" { // a Pflicht says when it runs (ADR 0039)
			line += "<small class=muted>Pflicht, Zeit „" + html.EscapeString(s.Trigger.Pflicht) + "“</small>"
		}
		if s.Hand != "" { // the hand it runs under, the owner's binding in policy.yml (ADR 0039 §3)
			line += "<small class=muted>läuft unter der Hand " + html.EscapeString(s.Hand) + "</small>"
		}
		if s.Refused != "" {
			line += "<small class=muted>Laib lässt sie nicht laufen: " + said(s.Refused) + "</small>"
		}
		if ran && !run.At.IsZero() {
			line += fmt.Sprintf("<small class=muted>zuletzt %s: %s", run.At.Local().Format("02.01. 15:04"), html.EscapeString(cmp.Or(ended[run.Outcome], run.Outcome)))
			for _, x := range []string{run.Why, run.Caused} {
				if strings.TrimSpace(x) != "" {
					line += " — " + said(x)
				}
			}
			line += "</small>"
		}
		if s.Status == "refused" || ran && run.Outcome != "" && !map[string]bool{"green": true, "unchanged": true, "skipped": true}[run.Outcome] {
			look.WriteString(`<div class="card gelb" data-f>` + line + "</div>")
		} else {
			calm.WriteString(`<div class=card data-f>` + line + "</div>")
		}
	}
	if len(sks) == 0 {
		return "<h2>Fähigkeiten des Operators</h2><p class=muted>Der Operator hat noch keine Fähigkeit.</p>"
	}
	return "<h2>Fähigkeiten des Operators</h2>" + look.String() + "<details><summary>Alle Fähigkeiten, die gerade niemanden brauchen</summary>" + calm.String() + "</details><p class=muted>Ein- und ausschalten geht in der Werkstatt.</p>"
}
