package pages

import (
	"cmp"
	"fmt"
	"html"
	"net/http"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/mdopp/laib/internal/apply"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/state"
)

// Inbox is the Inbox page: the open decision cards oldest first, each
// decided one in its place with what the box does with it and what came
// of it (#686, #941), „Zuletzt entschieden“ at the bottom, what is stale.
func Inbox(env *cli.Env) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		taps := decisionsNow() // before the list: a tap read as done is done in the list (#941)
		all, err := proposal.List(cli.InboxDir(env), false)
		var b strings.Builder
		b.WriteString(head(1, "Inbox"))
		if err != nil {
			b.WriteString(failure("Die Box kann die Vorschläge gerade nicht ganz lesen. Lade die Seite in einer Minute noch einmal.", err.Error()))
		}
		cards, _, bottom, open := placed(r, env, all, taps)
		if may, _ := oneByOne(approvable(env, open)); len(may) > 1 {
			fmt.Fprintf(&b, `<p><a href="/inbox/alle"><button class=go>Alle freigeben (%d)</button></a></p>`, len(may))
		}
		if cards == "" {
			b.WriteString("<p>Keine offenen Vorschläge.</p>")
		}
		b.WriteString(cards + bottom + staleLines(all))
		page(w, "Inbox", b.String())
	}
}

// InboxStand is what the live script swaps in (#686, #941): each decided
// card for its place, by id, and „Zuletzt entschieden“. The open cards
// are not in it, so a reason being typed is never touched.
func InboxStand(env *cli.Env) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		taps := decisionsNow()
		all, _ := proposal.List(cli.InboxDir(env), false)
		_, live, bottom, _ := placed(r, env, all, taps)
		fragment(w, live+bottom)
	}
}

// placed puts every card in its place (#941), so nothing moves when one is
// decided: the open ones and those decided in the last 15 minutes by id,
// oldest first — a decided one as it ends, where it was (#686), a tap that
// failed with its reason above its buttons (#854) — and older decisions
// under „Zuletzt entschieden“, always at the bottom. live: the decided
// ones in their places, for the live script. taps: the taps on their way,
// read before all, so a tap done between the two reads still runs.
func placed(r *http.Request, env *cli.Env, all []*proposal.Proposal, taps map[int]string) (cards, live, bottom string, open []*proposal.Proposal) {
	domain, box, homes := "", []string(nil), ""
	if st, err := cli.LoadState(env); err == nil {
		domain, box, homes = st.Box.Domain, st.Warnings, talkTo(st)
	}
	dir, locked := cli.InboxDir(env), apply.LockHolder(env.Paths) != ""
	all = proposal.Fold(all) // the box's template updates as one card (#1239)
	slices.SortFunc(all, func(a, b *proposal.Proposal) int { return a.ID - b.ID })
	heads := order(all, domain) // hoch first, steps together (ADR 0037 §7)
	var top, ended strings.Builder
	type past struct {
		at   time.Time
		html string
	}
	var older []past
	for _, p := range all {
		decision := taps[p.ID]
		f, failed := failedTap(dir, p.ID)
		failed = failed && decision == "" && len(p.Spaeter) == 0 // a rollback that conflicts: its card offers the way (owner 2026-12-05)
		if onCard(all, p, decision) {
			continue
		}
		if p.Status == "open" && decision == "" {
			open = append(open, p)
			red := ""
			if failed {
				red = failure(f.say, f.raw)
			}
			c := card(r, env, all, p, domain, box, red, homes)
			top.WriteString(heads[p.ID] + c)
			if failed {
				ended.WriteString(c)
			}
			continue
		}
		text, class, running := progress(p, decision, locked)
		at := p.Decided
		if w, ok := wishOf(env, p); ok && text == "fertig" { // what came of an approved wish (#978), and when
			text, at = "Wunsch "+w.Status+strings.TrimSuffix(": "+w.Grund, ": "), slices.MaxFunc([]time.Time{at, w.Am}, time.Time.Compare)
		}
		recent := failed || time.Since(p.Decided) < 15*time.Minute
		here := upHere(p)
		if !(running || failed || p.Status == "approved" || p.Status == "rejected" && recent) {
			continue
		}
		if failed {
			text, class = f.say, "rot"
		}
		if here {
			c := decidedCard(p, all, domain, text, class, running, failed, f.raw, true)
			top.WriteString(heads[p.ID] + c)
			ended.WriteString(c)
			continue
		}
		older = append(older, past{at, decidedCard(p, all, domain, text, class, running, failed, f.raw, false)})
	}
	// „Zuletzt entschieden“: the five decided last, the newest at the top (owner, 2026-10-30: it
	// listed #1–#5 from migration day, the cards sorted by id for their places above)
	slices.SortStableFunc(older, func(a, b past) int { return b.at.Compare(a.at) })
	bottom = "<div id=laeuft></div>"
	if len(older) > 0 {
		var list strings.Builder
		for _, o := range older[:min(5, len(older))] {
			list.WriteString(o.html)
		}
		bottom = "<div id=laeuft><h2>Zuletzt entschieden</h2><div class=liste>" + list.String() + "</div></div>"
	}
	return top.String(), ended.String(), bottom, open
}

// wishOf is the wish an approved proposal added (#978), as it stands now.
func wishOf(env *cli.Env, p *proposal.Proposal) (inbox.Wish, bool) {
	for _, f := range p.Files {
		if id, ok := strings.CutPrefix(f, "wishes/"); ok && p.Status == "approved" {
			w, err := inbox.ReadWish(env.Paths.State, strings.TrimSuffix(id, ".md"), nil)
			return w, err == nil
		}
	}
	return inbox.Wish{}, false
}

// decidedCard is a card as it ends (#686): what the box does now, then
// what came of it; no decision buttons. here: in its place, with its
// headline as an open card has it; else one line under „Zuletzt
// entschieden“. data-run while it runs, with its limit (#854).
func decidedCard(p *proposal.Proposal, all []*proposal.Proposal, domain, text, class string, running, failed bool, raw string, here bool) string {
	var b strings.Builder
	run := ""
	if running {
		run = " data-run"
	}
	titel, _, _ := worte(p, proposal.Card(p, domain))
	summary := html.EscapeString(titel)
	if here {
		fmt.Fprintf(&b, "<section class=\"card %s\" id=%d data-f%s><h2>%s</h2><p class=state>%s</p><p class=fakten>#%d</p>", class, p.ID, run, summary, html.EscapeString(text), p.ID)
	} else {
		fmt.Fprintf(&b, "<div class=\"card %s\" id=%d data-f%s><b>%s</b><span class=state>%s</span><span class=fakten>%s · #%d</span>", class, p.ID, run, summary, html.EscapeString(text), p.Decided.Local().Format("02.01. 15:04"), p.ID)
	}
	if running {
		b.WriteString(frist("Meist ist sie in ein, zwei Minuten fertig, mit Arbeit davor auch länger."))
	}
	if p.Recomputed { // its branch no longer merged; laib applied its intent to the current main (#637)
		b.WriteString("<span class=note>neu berechnet auf dem aktuellen Stand</span>")
	}
	if undo, _ := proposal.Undoing(p); text == "fertig" && undo && len(p.Spaeter) == 0 { // what was approved can be taken back (#41), where that undoes something (#852), never by one stray tap: it asks in place, without script on a page (owner 2026-12-05)
		fmt.Fprintf(&b, `<form method=post action=/inbox/%d/rollback onsubmit="%s"><button onclick="const s=this.nextElementSibling;this.hidden=true;s.hidden=false;s.querySelectorAll('button').forEach(b=>b._t=Date.now());return false">Zurücknehmen</button><span class=sicher hidden><span class=frage>Wirklich zurücknehmen?</span><button type=button onclick="const s=this.parentNode;s.hidden=true;s.previousElementSibling.hidden=false;s.previousElementSibling._t=Date.now()">Nein</button><button name=sicher value=ja>Ja, zurücknehmen</button></span></form>`, p.ID, tap("wird zurückgenommen …"))
	}
	if len(p.Spaeter) > 0 && p.Outcome != "rolled-back" { // its rollback conflicts with later cards: all of them, or nothing (owner 2026-12-05)
		mit, hat := strings.Trim(fmt.Sprint(p.Spaeter), "[]"), map[bool]string{true: "hat", false: "haben"}[len(p.Spaeter) == 1]
		und := strings.ReplaceAll(mit, " ", " und #")
		fmt.Fprintf(&b, `<form method=post action=/inbox/%d/rollback onsubmit="%s"><input type=hidden name=mit value="%s"><span class=frage>#%d lässt sich nicht allein zurücknehmen, weil #%s dieselbe Datei danach geändert %s. Zurück auf den Stand vor #%d? Das nimmt auch #%s zurück.</span><button type=button onclick="this.form.textContent='Bleibt, wie es ist.'">Nein</button><button name=sicher value=ja>Ja, alle zurücknehmen</button></form>`, p.ID, tap("wird zurückgenommen …"), mit, p.ID, und, hat, p.ID, und)
	}
	b.WriteString(wayButtons(all, p)) // a red run with data (#853): its two ways on, while they are open
	if failed {
		b.WriteString(details(raw))
	}
	return b.String() + map[bool]string{true: "</section>", false: "</div>"}[here]
}

// staleLines are the stale proposals still to act on (#716). One a later
// proposal on the same file or with the same reason answered is not shown:
// re-filed, decided or superseded, except the re-filed one still waiting.
// What git said stays behind the details.
func staleLines(all []*proposal.Proposal) string {
	var b strings.Builder
	for _, p := range all {
		if p.Status != "stale" || strings.HasPrefix(p.StaleReason, "ändert auf dem aktuellen Stand nichts mehr") {
			continue // "das steht schon so": nothing to do
		}
		if slices.ContainsFunc(all, func(q *proposal.Proposal) bool {
			same := q.Reason == p.Reason && p.Reason != "" || slices.ContainsFunc(q.Files, func(f string) bool { return slices.Contains(p.Files, f) })
			return q.ID > p.ID && same && !(q.ID == p.Refiled && q.Status == "open")
		}) {
			continue
		}
		if p.Refiled != 0 { // #637: the content changed since the approval
			fmt.Fprintf(&b, "<p class=gelb>#%d nicht angewendet: %s</p>", p.ID, html.EscapeString(p.StaleReason))
			continue
		}
		fmt.Fprintf(&b, "<p class=gelb>#%d ist veraltet: es passt nicht mehr zum aktuellen Stand — bitte neu vorschlagen.</p><details><summary>Details</summary><pre>%s</pre></details>", p.ID, html.EscapeString(p.StaleReason))
	}
	return b.String()
}

// progress is what an Inbox card says about a decision taken (#686): the
// tap on its way, the run's step while a run holds the lock, waiting, or
// how it ended. running: its block comes again, and no button shows.
func progress(p *proposal.Proposal, decision string, locked bool) (text, class string, running bool) {
	switch {
	case decision != "":
		return decision, "gelb", true
	case p.Status == "rejected" && strings.HasPrefix(p.RejectReason, "Weg gewählt"): // a choice card, closed by its choice (ADR 0036)
		return p.RejectReason, "info", false
	case p.Status == "rejected": // #854: a no ends visibly, like a yes
		return "abgelehnt", "info", false
	case p.Step != "" && locked:
		return p.Step + " …", "gelb", true
	case p.Outcome == "waiting" && locked:
		return "wartet, bis die Box mit der Arbeit davor fertig ist", "gelb", true
	case p.Outcome == "waiting":
		return "fängt gleich an", "gelb", true
	case p.Outcome == "rolled-back" && p.Refiled != 0: // #1209: a precondition, the change waits as a fresh card
		return p.Because, "gelb", false
	case p.Outcome == "rolled-back" && p.Because == "": // taken back on request: done, not red
		return "zurückgenommen", "info", false
	case p.Outcome == "rolled-back" && p.Ursache != "": // the Operator read the run (Durchgang rot)
		return "zurückgenommen, " + strings.TrimSuffix(p.Because, ".") + ". Der Operator hat nachgesehen: " + p.Ursache, "rot", false
	case p.Outcome == "rolled-back" && strings.Contains(p.Because, "Journal"):
		return "zurückgenommen, " + p.Because, "rot", false
	case p.Outcome == "rolled-back": // and the next step (#854)
		return "zurückgenommen, " + p.Because + ". Die Box ist wieder wie vorher; was schiefging, steht im Journal.", "rot", false
	case p.Because != "": // a repair whose verb failed (#753)
		return p.Because, "rot", false
	}
	return "fertig", "grün", false
}

// card is one open proposal's decision card (#58, #616), compact (ADR
// 0037 §7, owner 2026-11-28: „viel Text, Reihenfolge unklar, viel Scrollen,
// obwohl man meist eh nur freigibt“): the headline, what it does in one
// line, its weight niedrig · mittel · hoch and whether it comes back, the
// button row — everything else under Details, the diff only under the
// technical details inside. red: a tap on it that failed, above everything
// else. One button row on every card (#941): Freigeben (or its ways, ADR
// 0036) left, Ablehnen right; a no takes a second tap, with its reason. A
// „hoch“ card's Freigeben is in its details, named for what it does.
// homes: Homes' address while the box has the Bote's board, for „Mit der
// Box besprechen“ ("" leaves it out).
func card(r *http.Request, env *cli.Env, all []*proposal.Proposal, p *proposal.Proposal, domain string, box []string, red, homes string) string {
	c := proposal.Card(p, domain, box...)
	titel, text, fakten := worte(p, c)
	b := &strings.Builder{}
	fmt.Fprintf(b, "<section class=\"card %s\" id=%d data-f><h2>%s</h2>%s", c.Risk, p.ID, html.EscapeString(titel), red) // /inbox#N, where a message links (#857)
	fmt.Fprintf(b, "<p>%s</p><p class=fakten>%s · #%d</p>", html.EscapeString(text), html.EscapeString(fakten), p.ID)
	heikel := c.Risk == "hoch" || len(p.Snapshot) > 0 || !c.Undoable && (!p.Boxless() || strings.Contains(strings.Join(p.Runs, " "), "person_")) // what one tap does not bring back
	if heikel {
		fmt.Fprintf(b, "<p class=risiko>%s</p>", html.EscapeString(c.RiskWhy))
	}
	waits := inbox.WaitsOf(env, p) // #1194: what it waits for, where that is done
	for _, w := range waits {
		fmt.Fprintf(b, "<p class=gelb>%s", html.EscapeString(w.Text))
		if w.Link != "" {
			fmt.Fprintf(b, ` <a href="%s">Dorthin ›</a>`, html.EscapeString(w.Link))
		}
		b.WriteString("</p>")
	}
	if p.Ursache != "" { // a red run's follow-up: what the Operator read as its cause (Durchgang rot)
		fmt.Fprintf(b, "<p>Der Operator hat nachgesehen: %s</p>", html.EscapeString(p.Ursache))
	}
	accent := map[bool]string{false: "go"}[heikel] // there „Freigeben“ does not read as the default (#852)
	// a no asks for its reason (#544), optional, only after the first tap (#941)
	approve, inside := DecisionForm(p.ID, "approve", "Freigeben", accent), ""
	switch {
	case p.Probe: // ADR 0039 §6: shown, never approved
		approve = ""
		b.WriteString("<p class=gelb><strong>Probe</strong> aus einem Ausprobieren — ändert nichts, kann nicht freigegeben werden.</p>")
	case p.Freigabe != "" && len(waits) > 0:
		approve = "<span>Freigegeben: Laib wendet ihn von selbst an, sobald nichts mehr fehlt.</span>"
	case len(p.Wahl) > 0:
		approve = wayButtons(all, p)
	case c.Approve != "": // hoch: only with the details open, and it says what it does
		approve, inside = "<span class=muted>Freigeben unter „Mehr“</span>", "<div class=knoepfe>"+DecisionForm(p.ID, "approve", c.Approve, "")+"</div>"
	}
	fmt.Fprintf(b, `<div class=knoepfe>%s<button type=button class=still aria-expanded=false onclick="const f=this.parentNode.nextElementSibling;f.hidden=false;this.setAttribute('aria-expanded','true');f.querySelector('input').focus()">Ablehnen</button></div>`, approve)
	fmt.Fprintf(b, `<form class=nein method=post action=/inbox/%d/reject hidden onsubmit="%s"><input name=grund maxlength=200 placeholder="Warum nicht? (optional)" aria-label="Warum nicht? (optional)"><span class=knoepfe><button>Ablehnen bestätigen</button><button type=button class=still onclick="this.form.hidden=true;this.form.previousElementSibling.lastChild.setAttribute('aria-expanded','false')">Abbrechen</button></span></form>`, p.ID, tap("wird abgelehnt …"))
	fmt.Fprintf(b, "<details class=mehr><summary>Mehr</summary>%s<p>%s</p><p><span class=\"risk %s\">%s</span> · rückgängig: %s %s</p>", besprechen(homes, p.ID), html.EscapeString(c.RiskWhy),
		c.Risk, map[string]string{"gering": "niedrig"}[c.Risk]+strings.TrimPrefix(c.Risk, "gering"), map[bool]string{true: "ja", false: "nein"}[c.Undoable], html.EscapeString(strings.TrimSuffix("· "+c.Decider, "· ")))
	if len(c.Changes) > 0 {
		b.WriteString("<h3>Was sich ändert</h3><ul class=changes>")
		for _, l := range c.Changes {
			op := strings.TrimSuffix("<b>"+strings.Trim(l.Op, "=")+"</b> ", "<b></b> ")
			fmt.Fprintf(b, "<li>%s%s</li>", op, html.EscapeString(l.Text))
		}
		b.WriteString("</ul>")
	}
	b.WriteString("<h3>Was das für euch bedeutet</h3><ul>")
	for _, i := range c.Impact {
		fmt.Fprintf(b, "<li%s>%s</li>", map[bool]string{true: " class=gelb"}[strings.HasPrefix(i, "Achtung")], html.EscapeString(i))
	}
	b.WriteString("</ul>")
	fmt.Fprintf(b, "<h3>Wer will das und warum</h3><p>%s</p><h3>Rückgängig</h3><p>%s</p>", strings.ReplaceAll(html.EscapeString(c.Why), "\n", "<br>"), html.EscapeString(c.Reversible))
	for _, w := range c.Warnings {
		fmt.Fprintf(b, "<p class=gelb>Hinweis: %s</p>", html.EscapeString(w))
	}
	fmt.Fprintf(b, "%s<details><summary>Technische Details</summary><p class=muted>%s</p><pre>%s</pre></details></details>",
		inside, html.EscapeString(c.Details), html.EscapeString(proposal.Diff(r.Context(), env.Paths.State, p)))
	return b.String() + "</section>"
}

var satzEnde, versionen = regexp.MustCompile(`([^\s.]{3}[.!?])\s+(\p{Lu})`), regexp.MustCompile(`: \S+ → \S+$`)

// worte is what a card says first (gestaltung ADR 0002, rule 28; owner
// 2026-12-28): what it brings, in the proposer's words, and below it, never
// left out, what Laib computed itself. A „hoch“ card, and a reason in
// technical words, keep Laib's own headline.
func worte(p *proposal.Proposal, c proposal.Decision) (titel, text, fakten string) {
	who, _, _ := strings.Cut(strings.Replace(c.Why, " wünscht", " schlägt", 1), " schlägt")
	f := []string{strings.NewReplacer("Von Der ", "Vom ", "Von Die ", "Von der ").Replace("Von " + who)}
	wish := slices.ContainsFunc(p.Files, func(f string) bool { return strings.HasPrefix(f, "wishes/") })
	reason, laib := strings.TrimPrefix(strings.TrimPrefix(p.Reason, "Wunsch an die Werkstatt: "), "Wunsch: "), versionen.ReplaceAllString(strings.TrimSuffix(c.Summary, ": "+p.Reason), "")
	titel = c.Summary
	if c.Risk != "hoch" && reason != "" && len(p.News) == 0 && p.Kind != "template-update" && (wish || !p.Boxless()) && !proposal.Technical(reason) {
		titel = reason
		if m := satzEnde.FindStringSubmatchIndex(reason); m != nil {
			titel, text = reason[:m[3]], reason[m[4]:]
		}
		if len([]rune(titel)) > 120 {
			titel, text = laib, reason
		} else if wish {
			titel = "Wunsch: " + titel
		} else {
			f = append(f, laib)
		}
	}
	f = append(f, strings.TrimSuffix(cmp.Or(append(slices.Clone(c.Impact), c.RiskWhy)[0], c.RiskWhy), "."))
	return strings.TrimSuffix(titel, "."), text, strings.Join(f, " · ") + map[bool]string{true: " · lässt sich zurücknehmen"}[c.Undoable]
}

// talkTo is Homes' address while the box has the Bote, whose board the
// talk is on (ADR 0038); "" without either.
func talkTo(st *state.State) string {
	if _, bote := st.Services["bote"]; !bote {
		return ""
	}
	return render.HomesURL(st)
}

// besprechen is „Mit der Box besprechen“ (Ablauf L-110): a link to Homes,
// whose app opens a card on the Auftragsbrett with this entry and its
// worker explains it; the same entry opens the same card. Only a link:
// Laib reaches no board and holds no key to one (ADR 0038), and the
// decision stays on this card — a worker cannot approve (#1402).
func besprechen(homes string, id int) string {
	if homes == "" {
		return ""
	}
	return fmt.Sprintf(`<p class=besprechen><a href="%s">Mit der Box besprechen ›</a></p>`,
		html.EscapeString(strings.TrimSuffix(homes, "/")+"/auftraege/besprechen/"+strconv.Itoa(id)))
}

// onCard: p is a way of a choice card (ADR 0036), tapped there: no card of its own while both are open, or once the card closed it.
func onCard(all []*proposal.Proposal, p *proposal.Proposal, decision string) bool {
	h := proposal.WayOf(all, p)
	return h != nil && (p.Status == "open" && decision == "" && h.Status == "open" || p.Status == "rejected" && strings.Contains(p.RejectReason, "Weg gewählt"))
}

// wayButtons are one button per way whose proposal is open: a choice card's, in place of Freigeben (ADR 0036), and a red run's two.
func wayButtons(all []*proposal.Proposal, p *proposal.Proposal) (b string) {
	for _, w := range p.Wahl {
		if slices.ContainsFunc(all, func(q *proposal.Proposal) bool {
			return q.ID == w.Vorschlag && q.Status == "open" && DecisionState(q.ID) == ""
		}) {
			b += DecisionForm(w.Vorschlag, "approve", w.Label, "")
		}
	}
	return b
}

// approvable are the open proposals a human on the box page may approve
// (#686): their tier within the human hand's ceiling. inbox.Decide checks
// each again when it is approved.
func approvable(env *cli.Env, open []*proposal.Proposal) []*proposal.Proposal {
	st, err := cli.LoadState(env)
	if err != nil {
		return nil
	}
	return slices.DeleteFunc(slices.Clone(open), func(p *proposal.Proposal) bool {
		return p.Status != "open" || p.Probe || p.Freigabe != "" || DecisionState(p.ID) != "" || !policy.Allowed(st.Policy, "human", p.Tier) ||
			len(p.Wahl) > 0 || proposal.WayOf(open, p) != nil // a choice card's ways exclude each other (ADR 0036)
	})
}

// oneByOne splits off what „Alle freigeben“ leaves for its own Freigeben
// (#799): what deletes (tier destroy, a removed service) and what the review
// flagged (class human, a warning). left says which and why, for the page.
func oneByOne(may []*proposal.Proposal) ([]*proposal.Proposal, string) {
	var b strings.Builder
	rest := slices.DeleteFunc(may, func(p *proposal.Proposal) bool {
		why := ""
		switch {
		case p.Tier == "destroy":
			why = "löscht etwas, das nicht mit einem Tipp zurückkommt"
		case p.Class == "remove":
			why = "entfernt einen Dienst"
		case p.Class == "human":
			why = "Laib will, dass du ihn dir selbst ansiehst"
		case proposal.Card(p, "").Approve != "": // hoch (ADR 0037 §7): only after its details
			why = "ist „hoch“: freigeben erst, wenn du die Details gelesen hast"
		case len(p.Warnings) > 0:
			why = "hat einen Hinweis"
		default:
			return false
		}
		fmt.Fprintf(&b, "<li>#%d · %s: %s</li>", p.ID, html.EscapeString(proposal.Card(p, "").Summary), why)
		return true
	})
	if b.Len() == 0 {
		return rest, ""
	}
	return rest, "<h2>Diese gibst du einzeln frei</h2><p>Jeden mit seinem eigenen Knopf in der Inbox, dort siehst du, was er tut:</p><ul>" + b.String() + "</ul>"
}

// ApproveAll is „Alle freigeben“ (#686): GET is the one confirmation, the
// cards it covers by number; POST approves exactly those, one after the
// other, each with its own run — so a red one is taken back alone — and
// the Inbox shows each as it is processed. It sits behind the box page's
// second factor like Freigeben, and no token reaches it. What deletes or
// what the review flagged it leaves for its own Freigeben (#799).
func ApproveAll(env *cli.Env) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		open, _ := proposal.List(cli.InboxDir(env), true)
		may, left := oneByOne(approvable(env, proposal.Fold(open)))
		if r.Method != http.MethodPost {
			if len(may) == 0 {
				page(w, "Inbox", "<p>Keine Vorschläge, die du gemeinsam freigeben kannst.</p>"+left+"<p><a href=/inbox>Inbox</a></p>")
				return
			}
			var b strings.Builder
			fmt.Fprintf(&b, "<h1>Alle freigeben</h1><p>Du gibst diese %d Vorschläge frei. Die Box wendet sie nacheinander an; geht einer schief, nimmt sie ihn zurück, die anderen bleiben.</p><form method=post action=/inbox/alle onsubmit=\"const b=this.querySelector('button');b.disabled=true;b.textContent='wird freigegeben …'\"><div class=liste>", len(may))
			for _, p := range may {
				c := proposal.Card(p, "")
				titel, _, fakten := worte(p, c)
				fmt.Fprintf(&b, "<div class=card><input type=hidden name=id value=%d><b>%s</b><span class=\"risk %s\">%s</span><span class=fakten>%s · #%d</span></div>", p.ID, html.EscapeString(titel), c.Risk, c.Risk, html.EscapeString(fakten), p.ID)
			}
			fmt.Fprintf(&b, "</div><p><button class=go>Ja, alle %d freigeben</button> <a href=/inbox>Abbrechen</a></p></form>%s", len(may), left)
			page(w, "Inbox", b.String())
			return
		}
		r.ParseForm()
		var ids []int
		for _, p := range may { // exactly what the owner saw and still open
			if slices.Contains(r.Form["id"], strconv.Itoa(p.ID)) {
				ids = append(ids, p.ID)
				setDecision(p.ID, "kommt gleich dran")
			}
		}
		slices.Sort(ids)
		actor := webActor(r)
		go func() {
			for _, id := range ids {
				setDecision(id, "wird freigegeben …")
				decide(env, actor, id, "approve", []string{strconv.Itoa(id)}, 15*time.Minute)
			}
		}()
		http.Redirect(w, r, "/inbox", http.StatusSeeOther)
	}
}

// upHere: a card stays in its place while open, for 15 minutes once decided, and a routine one
// for a day: the morning report's „Zurücknehmen“ (ADR 0037).
func upHere(p *proposal.Proposal) bool {
	return p.Status == "open" || time.Since(p.Decided) < 15*time.Minute || p.Routine != "" && time.Since(p.Decided) < 24*time.Hour
}
