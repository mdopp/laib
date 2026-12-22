package operator

import (
	"strings"
	"sync"
	"time"
)

// Gatherer turns reds close together into one incident session (#287): a
// cascade — lldap, then Authelia, then Caddy — is one cause, and three
// sessions would restart the three symptoms. The first red opens a window
// of Wait; every red inside it joins; then Fire gets one trigger for the
// first service with every red in its detail.
type Gatherer struct {
	Wait time.Duration
	Fire func(Trigger)
	mu   sync.Mutex
	open *Trigger
}

// Add takes one red and the events it raised besides rot (ADR 0039).
func (g *Gatherer) Add(service, detail string, ereignisse ...string) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.open != nil {
		g.open.Detail += "; " + service + ": " + detail
		g.open.Ereignisse = append(g.open.Ereignisse, ereignisse...)
		return
	}
	g.open = &Trigger{Kind: "event", Service: service, Detail: service + ": " + detail, Ereignisse: ereignisse}
	time.AfterFunc(g.Wait, func() {
		g.mu.Lock()
		tr := *g.open
		g.open = nil
		g.mu.Unlock()
		if strings.Count(tr.Detail, "; ") > 0 {
			tr.Detail = "mehrere Dienste rot — " + tr.Detail
		}
		g.Fire(tr)
	})
}

// Ereignisse are the events a red raises besides rot (ADR 0039):
// durchgang-rot for the red line of a Durchgang, Laib's run of approvals
// („Freigaben #3, #4 (…)“, internal/inbox).
func Ereignisse(verb, reason string) []string {
	if verb == "apply" && strings.HasPrefix(reason, "Freigaben #") {
		return []string{"durchgang-rot"}
	}
	return nil
}

// Opens: a red the kernel posts opens an incident unless it is ours, an
// escalation, a hand's exec or write — its command, not the service (#908:
// a quoting error restarted scan mid-stack) —, a card that could not be
// applied, which its person sees where she tapped, the count of reds at a
// boot, which the next look reads one by one once the box settled, or an
// action the budget refused.
func Opens(verb, actor, result, detail string) bool {
	refused := strings.Contains(" exec write restart start stop ", " "+verb+" ") && strings.HasPrefix(detail, "Budget erschöpft (") || strings.Contains(detail, "Budget für ")
	return result == "red" && actor != "ops" && !refused && !strings.Contains(" escalate notify exec write approve ready ", " "+verb+" ")
}
