package operator

import (
	"cmp"
	"fmt"
	"maps"
	"regexp"
	"slices"
	"strings"
	"time"
)

// One case per cause, with a memory. In 30 days the box saw 184 escalations
// and 128 restarts, 173 and 114 of them within a day of the last one for the
// same service: a red that came and went opened a new incident at each
// return, and one the kernel posts every ten minutes opened one each time.
// A cause is what diag or the kernel says is broken, without what moves
// (counts, log quotes, the wording of a failed health check). Its case
// remembers what was said and tried, and nothing is done twice while
// nothing changed.
const (
	ruhe     = 6 * time.Hour    // not seen for so long, the case is over: the red's return is a new one
	erinnern = 24 * time.Hour   // an unchanged red is worked and said again this much later at the earliest
	settle   = 30 * time.Minute // a drift an apply or the ten-minute converge clears is no news
	laufzeit = 75 * time.Minute // a failed timer job gets its next run first (#1641)
)

// fall is one cause's case; the times are unix seconds, 0 is never.
type fall struct {
	Seit      int64    `json:"seit"`
	Zuletzt   int64    `json:"zuletzt"`
	Gesagt    int64    `json:"gesagt,omitempty"`
	Eskaliert int64    `json:"eskaliert,omitempty"`
	Neustart  []string `json:"neustart,omitempty"` // services restarted for it
	Karte     string   `json:"karte,omitempty"`    // what came of the repair or task filed for it
}

var (
	beiwerk = regexp.MustCompile(`„[^“]*(“|$)|\(geprüft [^)]*(\)|$)`)
	einheit = regexp.MustCompile(`^(?:.*: )?([a-z0-9-]+): (unit|health) (\S+)`)
	inaktiv = regexp.MustCompile(`nicht aktiv: ([a-z0-9][a-z0-9, -]*)`)
)

// ursache is a cause's key: severity, probe, service and what is broken.
func ursache(sev, probe, svc, detail string) string {
	switch probe {
	case "unit":
		detail, _, _ = strings.Cut(detail, " ")
	case "health":
		detail = ""
	default:
		detail, _, _ = strings.Cut(beiwerk.ReplaceAllString(detail, ""), ". ")
		detail = digits.ReplaceAllString(detail, "#")
	}
	return strings.TrimSpace(sev + " " + probe + " " + svc + " " + strings.TrimSpace(detail))
}

// ursachen are an incident's causes: its look's findings, or what the
// kernel's red names, every part of it, so a new part is never hidden.
func (t Trigger) ursachen() []string {
	if len(t.Ursachen) > 0 || t.Kind != "event" {
		return t.Ursachen
	}
	var out []string
	for _, part := range strings.Split(strings.TrimPrefix(t.Detail, "mehrere Dienste rot — "), "; ") {
		if m := einheit.FindStringSubmatch(part); m != nil {
			out = append(out, ursache("rot", m[2], m[1], m[3]))
		} else if m := inaktiv.FindStringSubmatch(part); m != nil {
			for _, svc := range strings.FieldsFunc(m[1], func(r rune) bool { return r == ',' || r == ' ' }) {
				out = append(out, "rot unit "+svc) // converge names the service, not the unit
			}
		} else {
			out = append(out, ursache("rot", "ereignis", t.Service, part))
		}
	}
	slices.Sort(out)
	return slices.Compact(out)
}

// fall is a cause's case, or that of one of the service's units when only
// the service is named; nil when there is none.
func (m *memory) fall(id string) *fall {
	if c := m.Faelle[id]; c != nil {
		return c
	}
	for _, k := range slices.Sorted(maps.Keys(m.Faelle)) {
		if strings.HasPrefix(id, "rot unit ") && strings.HasPrefix(k, id+" ") {
			return m.Faelle[k]
		}
	}
	return nil
}

// sehen notes the causes seen now and closes the cases quiet for ruhe.
func (m *memory) sehen(ids []string, now time.Time) {
	maps.DeleteFunc(m.Faelle, func(_ string, c *fall) bool { return now.Sub(time.Unix(c.Zuletzt, 0)) >= ruhe })
	for _, id := range ids {
		c := m.fall(id)
		if c == nil {
			c = &fall{Seit: now.Unix()}
			m.Faelle[id] = c
		}
		c.Zuletzt = now.Unix()
	}
}

// neu: not said yet, or a red last said a day ago.
func (m *memory) neu(id string, now time.Time) bool {
	c := m.fall(id)
	return c == nil || c.Gesagt == 0 || strings.HasPrefix(id, "rot ") && now.Sub(time.Unix(c.Gesagt, 0)) >= erinnern
}

// each runs f on the cases of ids.
func (m *memory) each(ids []string, f func(*fall)) {
	for _, id := range ids {
		if c := m.fall(id); c != nil {
			f(c)
		}
	}
}

// reif: a finding that clears itself is news only when it did not.
func (m *memory) reif(f finding, now time.Time) bool {
	wait := time.Duration(0)
	if f.Helfer != "" {
		wait = laufzeit
	} else if f.Probe == "drift" && len(f.Repair) > 0 {
		wait = settle
	}
	c := m.Faelle[f.id()]
	return wait == 0 || c != nil && now.Sub(time.Unix(c.Seit, 0)) >= wait
}

// hilfslauf: a failed oneshot of a timer. laib restart restarts the service
// and never runs the oneshot, so no restart is filed for it.
func (f finding) hilfslauf() bool { return f.Helfer != "" && strings.Contains(f.Detail, ".service ") }

// vorher is what the open cases of ids already hold, for the model and the note.
func (m *memory) vorher(ids []string) string {
	var out []string
	m.each(ids, func(c *fall) {
		if c.Gesagt == 0 && len(c.Neustart) == 0 {
			return
		}
		s := "bekannt seit " + time.Unix(c.Seit, 0).Format("02.01. 15:04")
		if len(c.Neustart) > 0 {
			s += ", ein Neustart von " + strings.Join(c.Neustart, " und ") + " half nicht auf Dauer"
		}
		if c.Eskaliert > 0 {
			s += ", weitergegeben am " + time.Unix(c.Eskaliert, 0).Format("02.01. um 15:04")
		}
		out = append(out, s)
	})
	slices.Sort(out)
	return strings.Join(slices.Compact(out), "; ")
}

// melden says whether a red the kernel posted is worth a session: a cause
// not yet said, a day passed, or something changed — an apply put new files
// in, so what was tried before it says nothing any more; a person asked.
func (o *Operator) melden(tr *Trigger, now time.Time) bool {
	m, ids := o.memory(), tr.ursachen()
	if strings.Contains(" "+tr.Detail, ": apply: ") {
		m.each(ids, func(c *fall) { c.Gesagt, c.Eskaliert, c.Neustart = 0, 0, nil })
	}
	neu := tr.Detail == "manual" || strings.Contains(tr.Detail, "wahl: nachdenken") ||
		slices.ContainsFunc(ids, func(id string) bool { return m.neu(id, now) })
	m.sehen(ids, now)
	if neu {
		tr.Vorher = m.vorher(ids)
		m.each(ids, func(c *fall) { c.Gesagt = now.Unix() })
	}
	o.remember(m)
	return neu
}

// dienst is the service a call names, typed or in the old one string.
func dienst(args map[string]any) string {
	svc, _ := args["service"].(string)
	line, _ := args["args"].(string)
	return cmp.Or(svc, append(strings.Fields(line), "")[0])
}

// schon is why a call of this session is not made again, or "".
func (g *gate) schon(tool string, args map[string]any) string {
	svc, ids, why := dienst(args), g.s.Trigger.ursachen(), ""
	switch tool {
	case "laib_restart", "laib_repair": // a restart as a card is the same restart
		probe, _ := args["probe"].(string)
		for _, id := range ids {
			if c := g.mem.fall(id); c != nil && slices.Contains(c.Neustart, svc) && strings.HasPrefix(id, "rot "+probe) {
				why = "ein Neustart von " + svc + " lief für diese Ursache schon und half nicht auf Dauer; such die Ursache, oder gib den Fall einmal weiter (escalate)"
			}
		}
		for id := range g.mem.Faelle {
			if probe == "unit" && strings.HasPrefix(id, "gelb unit "+svc+" ") && strings.HasSuffix(id, ".service") {
				why = "das ist ein Hilfslauf, der zu seiner Zeit wieder läuft; ein Neustart von " + svc + " startet ihn nicht"
			}
		}
	case "laib_escalate":
		if g.s.Trigger.Escalated || len(ids) > 0 && !slices.ContainsFunc(ids, func(id string) bool {
			c := g.mem.fall(id)
			return c == nil || g.now().Unix()-c.Eskaliert >= int64(erinnern.Seconds())
		}) {
			why = "der Fall ist schon weitergegeben, seitdem kam nichts Neues dazu; schreib die Notiz"
		}
	}
	return why
}

// getan keeps a restart or a hand-over that was made on its causes' cases;
// one the budget refused did nothing.
func (g *gate) getan(tool string, args map[string]any, out string, isErr bool) {
	restart := tool == "laib_restart" && !strings.Contains(out, "Budget")
	if !restart && (tool != "laib_escalate" || isErr) {
		return
	}
	ids := g.s.Trigger.ursachen()
	g.mem.sehen(ids, g.now())
	g.mem.each(ids, func(c *fall) {
		if !restart {
			c.Eskaliert = g.now().Unix()
		} else if svc := dienst(args); !slices.Contains(c.Neustart, svc) {
			c.Neustart = append(c.Neustart, svc)
		}
	})
	g.op.remember(g.mem)
}

// meldung is what the runner writes when it hands an incident over: what is
// broken, what was tried, the next step; then the evidence.
func (t Trigger) meldung(why, saw string) string {
	s := cmp.Or(t.Sagt, clip(t.Detail))
	if t.Vorher != "" {
		s += " Vorher: " + t.Vorher + "."
	}
	return fmt.Sprintf("%s%s Die Ursache ist noch offen (%s). Nächster Schritt: jemand muss hier nachsehen, die Box kommt allein nicht weiter. %s Befund: %s", s, t.said(), why, saw, clip(t.Detail))
}
