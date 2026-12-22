package operator

import (
	"cmp"
	"context"
	"encoding/json"
	"fmt"
	"log"
	"maps"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"time"
)

// What the runner remembers of diag (#543): 131 notes in 72 hours, every
// one repeating the same yellow findings, and not one proposal. Whether a
// look found something new is code, not prompt (CLAUDE.md rule 1).

// finding is one laib diag result as the runner reads it.
type finding struct {
	Severity string   `json:"severity"`
	Probe    string   `json:"probe"`
	Service  string   `json:"service"`
	Detail   string   `json:"detail"`
	Repair   []string `json:"repair"`
	Wartet   string   `json:"wartet"` // why diag expects this red now (#907, #908)
	Helfer   string   `json:"helfer"` // a failed timer job's sentence: the service itself runs
	Say      string   `json:"say"`    // what it means to a person (#855)
	Topic    string   `json:"topic"`
	// the task a template's status file asks for (#1168): diag stops asking once it is open
	NeueAufgabe *struct {
		Titel, Warum, Fuer string
		Weg                *struct{ Seite string }
	} `json:"neue_aufgabe"`
}

var digits = regexp.MustCompile(`[0-9]+`)

// id is a finding's identity: its cause (fall.go), so an age ("vor 3 h"), a
// percentage or a count that moves on every look is not a new finding.
func (f finding) id() string { return ursache(f.Severity, f.Probe, f.Service, f.Detail) }

// label is what a note names a finding by, from its id.
func label(id string) string {
	p := strings.SplitN(id, " ", 4)
	if len(p) < 3 {
		return id
	}
	return strings.TrimSpace(p[1] + " " + p[2])
}

// parseDiag reads laib diag's JSON: the findings and each one's raw form,
// fix included, for the model.
func parseDiag(text string) ([]finding, []json.RawMessage, bool) {
	var raw []json.RawMessage
	if json.Unmarshal([]byte(text), &raw) != nil {
		return nil, nil, false
	}
	fs := make([]finding, len(raw))
	for i, r := range raw {
		if json.Unmarshal(r, &fs[i]) != nil {
			return nil, nil, false
		}
	}
	return fs, raw, true
}

// blick reads a diag result into the cases and drops what is no news: a
// drift or a failed timer job that may clear itself (reif), and for the
// ten-minute look what the weekly aktualisierung reports (#550, #528), Home
// Assistant's "Update: …" and "Firmware: …", and a red diag expects while an
// apply or a pause holds the service (#907): its return as red is news.
func (m *memory) blick(fs []finding, raw []json.RawMessage, now time.Time, look bool) ([]finding, []json.RawMessage) {
	cur := ids(fs)
	maps.DeleteFunc(m.Faelle, func(id string, c *fall) bool { // quiet for ruhe, and gone: closed; what outlasts an outage keeps its case
		return now.Sub(time.Unix(c.Zuletzt, 0)) >= ruhe && !slices.Contains(cur, id)
	})
	m.sehen(cur, now)
	kf, kr := []finding{}, []json.RawMessage{}
	for i, f := range fs {
		version := f.Probe == "status" && (strings.HasPrefix(f.Detail, "Update: ") || strings.HasPrefix(f.Detail, "Firmware: "))
		if look && f.Severity == "info" && (version || f.Wartet != "") || !m.reif(f, now) {
			continue
		}
		kf, kr = append(kf, f), append(kr, raw[i])
	}
	return kf, kr
}

// ids is the findings' identities, sorted and once each; never nil, so a
// look that found nothing is remembered as such.
func ids(fs []finding, more ...string) []string {
	out := append([]string{}, more...)
	for _, f := range fs {
		out = append(out, f.id())
	}
	slices.Sort(out)
	return slices.Compact(out)
}

// memory lives under OPERATOR_HOME (findings.json): per skill the findings
// its last session that ended without an error saw, and per cause its case.
type memory struct {
	Seen   map[string][]string `json:"seen"`
	Faelle map[string]*fall    `json:"faelle"`
	// before the cases (until 2.89): what came of a finding, taken over once
	Repaired map[string]string `json:"repaired,omitempty"`
}

func (o *Operator) memory() *memory {
	m := &memory{}
	if o.Home != "" {
		if b, err := os.ReadFile(filepath.Join(o.Home, "findings.json")); err == nil {
			json.Unmarshal(b, m)
		}
	}
	if m.Seen == nil {
		m.Seen = map[string][]string{}
	}
	if m.Faelle == nil {
		m.Faelle = map[string]*fall{}
	}
	for id, v := range m.Repaired { // so a card the owner refused is not filed again
		if p, t := strings.SplitN(id, " ", 4), o.clock(); len(p) == 4 {
			m.Faelle[ursache(p[0], p[1], p[2], p[3])] = &fall{Seit: t.Unix(), Zuletzt: t.Unix(), Gesagt: t.Unix(), Karte: v}
		}
	}
	m.Repaired = nil
	return m
}

func (o *Operator) remember(m *memory) {
	if o.Home == "" {
		return
	}
	os.MkdirAll(o.Home, 0o755)
	b, _ := json.Marshal(m)
	os.WriteFile(filepath.Join(o.Home, "findings.json"), b, 0o644)
}

// news is a diag result as the model sees it: what the skill's last session
// already saw drops out, a red only where its incident is known (a look) —
// and two lines say what was left out and what is no longer there. So a
// yellow the owner alone can fix (the RAID mirror, the watchdog, the NAS)
// is in one note and one report, not in every one.
func news(fs []finding, raw []json.RawMessage, seen []string, known func(string) bool) string {
	if seen == nil {
		b, _ := json.Marshal(raw)
		return string(b)
	}
	keep, old := []json.RawMessage{}, []string{}
	for i, f := range fs {
		if f.Severity != "rot" && slices.Contains(seen, f.id()) || known(f.id()) {
			old = append(old, label(f.id()))
			continue
		}
		keep = append(keep, raw[i])
	}
	b, _ := json.Marshal(keep)
	out := string(b)
	if len(old) > 0 {
		out += fmt.Sprintf("\nSchon gemeldet und unverändert, nicht wiederholen: %d %s (%s).", len(old), map[bool]string{true: "Befund", false: "Befunde"}[len(old) == 1], strings.Join(old, ", "))
	}
	now := ids(fs)
	var gone []string
	for _, id := range seen {
		if !slices.Contains(now, id) {
			gone = append(gone, label(id))
		}
	}
	if len(gone) > 0 {
		out += "\nSeit der letzten Sitzung nicht mehr da: " + strings.Join(gone, ", ") + "."
	}
	return out
}

// aufgaben adds, as the look's skill, each task diag's findings ask for
// (#1168), once per look: laib closes it when the finding is measured gone.
// One Laib refuses (a bad person, a policy without aufgabe) is logged, named
// in the note and asked again a day later (#1181), not on every look. The
// result is the note's line for the owner. A skill without aufgabe granted
// asks nothing: the policy's no is diag's skill finding (#543).
func (o *Operator) aufgaben(ctx context.Context, mcp *MCP, sk Skill, fs []finding, m *memory, now time.Time) string {
	var h strings.Builder
	for _, f := range fs {
		a, id, c := f.NeueAufgabe, f.id(), m.Faelle[f.id()]
		if a == nil || c == nil || f.Topic == "" || !slices.Contains(sk.Granted, "aufgabe") || c.Karte != "" && !(strings.HasPrefix(c.Karte, "aufgabe ") && c.Karte[8:] < now.UTC().Format(time.RFC3339)) {
			continue
		}
		args := map[string]any{"action": "add", "titel": a.Titel, "warum": a.Warum, "fuer": a.Fuer, "fertig_wenn": "status " + f.Topic, "weg": "gespraech"}
		if a.Weg != nil && a.Weg.Seite != "" {
			args["weg"] = a.Weg.Seite
		}
		if out, isErr, err := mcp.Call(ctx, "laib_aufgabe", args); err == nil && isErr {
			c.Karte = "aufgabe " + now.Add(24*time.Hour).UTC().Format(time.RFC3339)
			log.Printf("aufgabe %q für %s abgelehnt: %s", a.Titel, label(id), firstLine(out))
			fmt.Fprintf(&h, " %s: Aufgabe „%s“ ließ sich nicht anlegen: %s.", label(id), a.Titel, firstLine(cmp.Or(out, "ohne Grund")))
			o.remember(m)
		}
	}
	return strings.TrimSpace(h.String())
}

// repairs files laib repair for every finding that is not red and carries a
// repair verb (#543): diag knows the fix, a human approves it. Red is the
// incident session's. A cause is filed once: not again while its case is
// open, whatever came of the card. A failed timer job gets none (hilfslauf).
// The result is the note's line for the owner.
func (o *Operator) repairs(ctx context.Context, mcp *MCP, fs []finding, m *memory) string {
	var h strings.Builder
	for _, f := range fs {
		id, c := f.id(), m.Faelle[f.id()]
		if f.Severity == "rot" || len(f.Repair) == 0 || f.hilfslauf() || c == nil || c.Karte != "" {
			continue
		}
		args := map[string]any{"probe": f.Probe}
		if f.Service != "" {
			args["service"] = f.Service
		}
		cmdline := "laib " + strings.Join(f.Repair, " ")
		out, isErr, err := mcp.Call(ctx, "laib_repair", args)
		switch {
		case err != nil:
			continue // laib away: the next look tries again
		case isErr:
			c.Karte = "refused"
			fmt.Fprintf(&h, " %s: %s ließ sich nicht vorschlagen: %s.", label(id), cmdline, firstLine(cmp.Or(out, "ohne Grund")))
		default:
			c.Karte = "proposed"
			fmt.Fprintf(&h, " %s: Reparatur %s vorgeschlagen, für einen Menschen.", label(id), cmdline)
		}
	}
	o.remember(m)
	return strings.TrimSpace(h.String())
}
