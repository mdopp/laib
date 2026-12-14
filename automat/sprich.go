package automat

import (
	"cmp"
	"context"
	"fmt"
	"sort"
	"strings"

	"github.com/mdopp/laib/mcpserver"
)

// sprich is the voice's dry run (owner 2026-12-14, audit Q2, option A): a
// sentence goes to Home Assistant's own Assist agent only to be recognized,
// never executed. HA has that mode: the WebSocket command
// conversation/agent/homeassistant/debug (Settings → Voice assistants →
// Debug; core components/conversation/http.py, default_agent
// async_debug_recognize) answers per sentence the intent, its slots and the
// entities it would target, and calls no service. It asks the built-in
// agent only: when the box's voice pipeline hands sentences to another agent
// (a language model), that one is not asked, and the answer says so.

// debugResult is one sentence's answer of the debug command (nil: no intent).
type debugResult struct {
	Match    bool
	Source   string
	Intent   struct{ Name string }
	Template string                            `json:"sentence_template"`
	Targets  map[string]struct{ Matched bool } `json:"targets"`
	Offen    map[string]any                    `json:"unmatched_slots"`
}

const nurEingebaut = " (Geprüft hat der eingebaute Sprachagent von Home Assistant; reicht die Sprach-Pipeline Sätze an einen anderen Agenten weiter, etwa ein Sprachmodell, wurde der nicht gefragt.)"

func (c *client) sprichTool() mcpserver.Tool {
	s := map[string]any{"type": "string"}
	return mcpserver.Tool{Name: "sprich", Description: "Probelauf für den Sprachassistenten: welche Absicht (Intent) und welche Geräte Home Assistants eingebauter Assist-Agent in einem Satz erkennen würde. Nur erkennen, nichts wird geschaltet. satz; sprache (de, en …; leer: die von Home Assistant).",
		Schema: map[string]any{"type": "object", "properties": map[string]any{"satz": s, "sprache": s}, "required": []string{"satz"}},
		Call:   c.sprich}
}

func (c *client) sprich(ctx context.Context, a map[string]any) (string, error) {
	satz := strings.TrimSpace(mcpserver.Str(a, "satz"))
	if satz == "" || len(satz) > 500 {
		return "", fmt.Errorf("ein Satz von 1 bis 500 Zeichen, so wie man ihn sagen würde")
	}
	cmd := map[string]any{"type": "conversation/agent/homeassistant/debug", "sentences": []string{satz}}
	if l := mcpserver.Str(a, "sprache"); l != "" {
		cmd["language"] = l
	}
	var out struct{ Results []*debugResult }
	if err := c.command(ctx, cmd, &out); err != nil {
		return "", err
	}
	if len(out.Results) == 0 || out.Results[0] == nil {
		return "Nur geprüft, nichts geschaltet. Home Assistant versteht den Satz nicht (kein Intent)." + nurEingebaut, nil
	}
	r := out.Results[0]
	if r.Source == "trigger" {
		return fmt.Sprintf("Nur geprüft, nichts geschaltet. Der Satz löst die Automation mit dem Satz „%s“ aus (sie liefe dann; hier lief sie nicht).%s", r.Template, nurEingebaut), nil
	}
	namen := map[string]string{}
	if sts, err := c.states(ctx); err == nil {
		for _, s := range sts {
			namen[s.EntityID], _ = s.Attributes["friendly_name"].(string)
		}
	}
	var trifft, nicht, offen []string
	for id, t := range r.Targets {
		e := id
		if n := namen[id]; n != "" {
			e += " (" + n + ")"
		}
		if t.Matched {
			trifft = append(trifft, e)
		} else {
			nicht = append(nicht, e)
		}
	}
	for k, v := range r.Offen {
		offen = append(offen, fmt.Sprintf("%s „%v“", k, v))
	}
	sort.Strings(trifft)
	sort.Strings(nicht)
	sort.Strings(offen)
	art := map[string]string{"custom": "eigener Satz", "builtin": "eingebauter Satz"}[r.Source]
	b := fmt.Sprintf("Nur geprüft, nichts geschaltet. Erkannt: %s", r.Intent.Name)
	if art != "" || r.Template != "" {
		b += fmt.Sprintf(" (%s „%s“)", strings.TrimSpace(art), r.Template)
	}
	b += ". Träfe: " + cmp.Or(strings.Join(trifft, ", "), "kein Gerät")
	if len(nicht) > 0 {
		b += "; nicht getroffen: " + strings.Join(nicht, ", ")
	}
	if len(offen) > 0 {
		b += "; offen (nicht gefunden): " + strings.Join(offen, ", ")
	}
	if !r.Match {
		b += ". So würde Home Assistant den Satz nicht ausführen"
	}
	return b + "." + nurEingebaut, nil
}
