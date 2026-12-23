package automat

import (
	"cmp"
	"context"
	"fmt"
	"regexp"
	"slices"
	"strings"

	"github.com/mdopp/laib/mcpserver"
)

// The Werkstatt's settings of Home Assistant (owner 2026-12-10: „Wenn die
// Werkstatt nicht mit Home Assistant arbeiten kann, notfalls mit Code, dann
// ist das System kaputt“): which entities Assist hears, an entity's name,
// aliases and area, and a voice assistant nobody uses any more. Only on the Werkstatt's path, behind the same gate as an
// automation: each change is a draft whose code goes to the owner, never to
// the agent (homes ADR 0004 §3). The Bote's path does not carry these tools.

var entityRe = regexp.MustCompile(`^[a-z0-9_]+\.[a-z0-9_]+$`)

// splitList is "a, b,,c" as [a b c].
func splitList(s string) []string {
	var out []string
	for _, x := range strings.Split(s, ",") {
		if x = strings.TrimSpace(x); x != "" && !slices.Contains(out, x) {
			out = append(out, x)
		}
	}
	return out
}

// regEntry is the part of an entity registry entry these tools read.
type regEntry struct {
	EntityID     string `json:"entity_id"`
	Name         *string
	OriginalName *string `json:"original_name"`
	Aliases      []*string
	AreaID       *string `json:"area_id"`
	DeviceID     string  `json:"device_id"`
}

func (e regEntry) label() string {
	for _, n := range []*string{e.Name, e.OriginalName} {
		if n != nil && *n != "" {
			return *n
		}
	}
	return e.EntityID
}

func (c *client) entry(ctx context.Context, id string) (regEntry, error) {
	if !entityRe.MatchString(id) {
		return regEntry{}, fmt.Errorf("%q ist keine Entitäts-ID wie cover.wohnzimmer", id)
	}
	var e regEntry
	if err := c.command(ctx, map[string]any{"type": "config/entity_registry/get", "entity_id": id}, &e); err != nil {
		return regEntry{}, fmt.Errorf("%s kennt Home Assistant nicht (oder sie hat keine feste ID): %w", id, err)
	}
	return e, nil
}

// names is "A", "A und B", "A, B und C".
func names(n []string) string {
	if len(n) < 2 {
		return strings.Join(n, "")
	}
	return strings.Join(n[:len(n)-1], ", ") + " und " + n[len(n)-1]
}

// settingsTools is nil on the Bote's path.
func (c *client) settingsTools() []mcpserver.Tool {
	if !c.cfg.Werkstatt {
		return nil
	}
	str := mcpserver.Str
	obj := func(props map[string]any, required ...string) map[string]any {
		return map[string]any{"type": "object", "properties": props, "required": required}
	}
	s := map[string]any{"type": "string"}
	expose := func(on bool) func(context.Context, map[string]any) (string, error) {
		return func(ctx context.Context, a map[string]any) (string, error) {
			return c.exposeDraft(ctx, splitList(str(a, "ids")), on)
		}
	}
	return []mcpserver.Tool{c.sprichTool(),
		{Name: "freigeben", Description: "Entitäten für den Sprachassistenten (Assist) freigeben, damit „Wohnzimmer, Jalousien runter“ sie findet. ids: entity_ids mit Komma. Wird erst mit dem Code des Besitzers ausgeführt.",
			Schema: obj(map[string]any{"ids": s}, "ids"), Call: expose(true)},
		{Name: "verbergen", Description: "Entitäten vor dem Sprachassistenten (Assist) verbergen. ids: entity_ids mit Komma. Wird erst mit dem Code des Besitzers ausgeführt.",
			Schema: obj(map[string]any{"ids": s}, "ids"), Call: expose(false)},
		{Name: "umbenennen", Description: "Den Namen einer Entität in Home Assistant ändern (id, name; leerer name: wieder der Name des Geräts). Wird erst mit dem Code des Besitzers ausgeführt.",
			Schema: obj(map[string]any{"id": s, "name": s}, "id"),
			Call: func(ctx context.Context, a map[string]any) (string, error) {
				e, err := c.entry(ctx, str(a, "id"))
				if err != nil {
					return "", err
				}
				var name any
				to := "den Namen des Geräts"
				if n := strings.TrimSpace(str(a, "name")); n != "" {
					name, to = n, "„"+n+"“"
				}
				return c.draft(ctx, pendingChange{Kind: "registry", ID: e.EntityID, Update: map[string]any{"name": name}},
					fmt.Sprintf("„%s“ (%s) heißt dann %s.", e.label(), e.EntityID, to))
			}},
		{Name: "alias", Description: "Die anderen Namen (Aliase) einer Entität setzen, unter denen der Sprachassistent sie auch findet (id, aliase mit Komma; leer: keine). Ersetzt die bisherigen. Wird erst mit dem Code des Besitzers ausgeführt.",
			Schema: obj(map[string]any{"id": s, "aliase": s}, "id"),
			Call: func(ctx context.Context, a map[string]any) (string, error) {
				e, err := c.entry(ctx, str(a, "id"))
				if err != nil {
					return "", err
				}
				want := splitList(str(a, "aliase"))
				aliases := []any{}
				for _, x := range e.Aliases {
					if x == nil { // HA's marker for the entity's own name (2026.10): it stays
						aliases = append(aliases, nil)
					}
				}
				for _, x := range want {
					aliases = append(aliases, x)
				}
				text := fmt.Sprintf("„%s“ (%s) hört dann auch auf: %s.", e.label(), e.EntityID, names(quote(want)))
				if len(want) == 0 {
					text = fmt.Sprintf("„%s“ (%s) hat dann keine anderen Namen mehr.", e.label(), e.EntityID)
				}
				return c.draft(ctx, pendingChange{Kind: "registry", ID: e.EntityID, Update: map[string]any{"aliases": aliases}}, text)
			}},
		{Name: "bereich", Description: "Den Bereich (Raum) setzen (id, bereich: Name oder area_id; leer: kein eigener). Steht die Entität für ihr Gerät (kein eigener Name), zieht das ganze Gerät um, sonst nur die Entität. Wird erst mit dem Code des Besitzers ausgeführt.",
			Schema: obj(map[string]any{"id": s, "bereich": s}, "id"),
			Call: func(ctx context.Context, a map[string]any) (string, error) {
				return c.areaDraft(ctx, str(a, "id"), strings.TrimSpace(str(a, "bereich")))
			}},
		{Name: "assistent_loeschen", Description: "Einen Sprachassistenten (Assist-Pipeline) löschen (name). Nie den bevorzugten oder einen, den ein Sprachgerät benutzt; lässt sich nicht zurückholen. Wird erst mit dem Code des Besitzers ausgeführt.",
			Schema: obj(map[string]any{"name": s}, "name"),
			Call: func(ctx context.Context, a map[string]any) (string, error) {
				return c.assistantDraft(ctx, strings.TrimSpace(str(a, "name")))
			}},
	}
}

func quote(n []string) []string {
	out := make([]string, len(n))
	for i, x := range n {
		out[i] = "„" + x + "“"
	}
	return out
}

// areaDraft drafts the room of id. An entity without a name of its own stands
// for its device: HA wants the room on the device and files a repair for one
// on the entity, so the device moves and the entity's own room goes.
func (c *client) areaDraft(ctx context.Context, id, want string) (string, error) {
	e, err := c.entry(ctx, id)
	if err != nil {
		return "", err
	}
	p := pendingChange{Kind: "registry", ID: e.EntityID, Update: map[string]any{"area_id": nil}}
	if want == "" {
		text := "gehört dann zu keinem Bereich mehr."
		if e.DeviceID != "" {
			text = "hat dann keinen eigenen Raum mehr, es gilt der Raum seines Geräts."
		}
		return c.draft(ctx, p, fmt.Sprintf("„%s“ (%s) %s", e.label(), e.EntityID, text))
	}
	var areas []struct {
		AreaID string `json:"area_id"`
		Name   string
	}
	if err := c.command(ctx, map[string]any{"type": "config/area_registry/list"}, &areas); err != nil {
		return "", err
	}
	var known []string
	for _, ar := range areas {
		if ar.AreaID != want && !strings.EqualFold(ar.Name, want) {
			known = append(known, ar.Name)
			continue
		}
		device, err := c.standsFor(ctx, e)
		if err != nil {
			return "", err
		}
		if device == "" {
			p.Update["area_id"] = ar.AreaID
			return c.draft(ctx, p, fmt.Sprintf("„%s“ (%s) gehört dann zum Bereich %s.", e.label(), e.EntityID, ar.Name))
		}
		p.Device, p.Area = e.DeviceID, ar.AreaID
		if e.AreaID == nil {
			p.Update = nil
		}
		return c.draft(ctx, p, fmt.Sprintf("Das Gerät „%s“ (%s) gehört dann zum Bereich %s.", device, e.EntityID, ar.Name))
	}
	return "", fmt.Errorf("Einen Bereich %q gibt es in Home Assistant nicht; es gibt: %s", want, strings.Join(known, ", "))
}

// standsFor is the name of the device e stands for, "" if e has a name of its own or no device.
func (c *client) standsFor(ctx context.Context, e regEntry) (string, error) {
	if e.DeviceID == "" || e.Name != nil && *e.Name != "" {
		return "", nil
	}
	var devices []struct {
		ID, Name string
		ByUser   string `json:"name_by_user"`
	}
	if err := c.command(ctx, map[string]any{"type": "config/device_registry/list"}, &devices); err != nil {
		return "", err
	}
	for _, d := range devices {
		if d.ID == e.DeviceID && (e.OriginalName == nil || *e.OriginalName == "" || *e.OriginalName == d.Name) {
			return cmp.Or(d.ByUser, d.Name, e.EntityID), nil
		}
	}
	return "", nil
}

// assistantDraft drafts deleting the voice assistant called name.
func (c *client) assistantDraft(ctx context.Context, name string) (string, error) {
	var l struct {
		Pipelines []struct{ ID, Name string }
		Preferred string `json:"preferred_pipeline"`
	}
	if err := c.command(ctx, map[string]any{"type": "assist_pipeline/pipeline/list"}, &l); err != nil {
		return "", err
	}
	sts, err := c.states(ctx)
	if err != nil {
		return "", err
	}
	var known []string
	for _, a := range l.Pipelines {
		if a.Name != name {
			known = append(known, a.Name)
			continue
		}
		if a.ID == l.Preferred {
			return "", fmt.Errorf("Nichts vorgemerkt: „%s“ ist der bevorzugte Sprachassistent.", name)
		}
		for _, s := range sts {
			if strings.HasPrefix(s.EntityID, "select.") && s.State == name {
				return "", fmt.Errorf("Nichts vorgemerkt: „%s“ ist bei %s ausgewählt.", name, s.EntityID)
			}
		}
		return c.draft(ctx, pendingChange{Kind: "assistant", ID: a.ID, Alias: name},
			fmt.Sprintf("Der Sprachassistent „%s“ wird gelöscht und lässt sich nicht zurückholen.", name))
	}
	return "", fmt.Errorf("Einen Sprachassistenten %q gibt es in Home Assistant nicht; es gibt: %s", name, strings.Join(known, ", "))
}

// exposeDraft drafts exposing (on) or hiding ids for Assist. Each must be
// an entity HA has now; one that is already as wanted is said, not drafted.
func (c *client) exposeDraft(ctx context.Context, ids []string, on bool) (string, error) {
	if len(ids) == 0 {
		return "", fmt.Errorf("ids fehlt: entity_ids mit Komma, z. B. cover.wohnzimmer")
	}
	sts, err := c.states(ctx)
	if err != nil {
		return "", err
	}
	label := map[string]string{}
	for _, s := range sts {
		n, _ := s.Attributes["friendly_name"].(string)
		label[s.EntityID] = cmp.Or(n, s.EntityID)
	}
	var exposed struct {
		Exposed map[string]map[string]bool `json:"exposed_entities"`
	}
	if err := c.command(ctx, map[string]any{"type": "homeassistant/expose_entity/list"}, &exposed); err != nil {
		return "", err
	}
	var unknown, todo, already, shown []string
	for _, id := range ids {
		switch {
		case !entityRe.MatchString(id) || label[id] == "":
			unknown = append(unknown, id)
		case exposed.Exposed[id]["conversation"] == on:
			already = append(already, label[id])
		default:
			todo = append(todo, id)
			shown = append(shown, label[id])
		}
	}
	if len(unknown) > 0 {
		return "", fmt.Errorf("Nichts vorgemerkt: diese Entitäten kennt Home Assistant nicht: %s (werkstatt automat entitaeten --suche …)", strings.Join(unknown, ", "))
	}
	verb := map[bool]string{true: "für den Sprachassistenten freigegeben", false: "vor dem Sprachassistenten verborgen"}[on]
	if len(todo) == 0 {
		return fmt.Sprintf("Nichts zu tun: %s %s schon %s.", names(already), map[bool]string{true: "ist", false: "sind"}[len(already) > 1], verb), nil
	}
	text := fmt.Sprintf("%s %s %s.", names(shown), map[bool]string{true: "wird", false: "werden"}[len(shown) == 1], verb)
	if len(already) > 0 {
		text += fmt.Sprintf(" (Schon so: %s.)", names(already))
	}
	return c.draft(ctx, pendingChange{Kind: "expose", ID: strings.Join(todo, ","), IDs: todo, On: on}, text)
}

// runSetting makes a confirmed settings change in Home Assistant.
func (c *client) runSetting(ctx context.Context, p pendingChange) (string, error) {
	switch p.Kind {
	case "expose":
		if err := c.command(ctx, map[string]any{"type": "homeassistant/expose_entity", "assistants": []string{"conversation"},
			"entity_ids": p.IDs, "should_expose": p.On}, nil); err != nil {
			return "", err
		}
		return fmt.Sprintf("%s: %s", map[bool]string{true: "für den Sprachassistenten freigegeben", false: "vor dem Sprachassistenten verborgen"}[p.On], strings.Join(p.IDs, ", ")), nil
	case "assistant":
		if err := c.command(ctx, map[string]any{"type": "assist_pipeline/pipeline/delete", "pipeline_id": p.ID}, nil); err != nil {
			return "", err
		}
		return "gelöscht: Sprachassistent " + p.Alias, nil
	case "registry":
		if p.Device != "" {
			if err := c.command(ctx, map[string]any{"type": "config/device_registry/update", "device_id": p.Device, "area_id": p.Area}, nil); err != nil {
				return "", err
			}
			if p.Update == nil {
				return "geändert: das Gerät von " + p.ID, nil
			}
		}
		cmd := map[string]any{"type": "config/entity_registry/update", "entity_id": p.ID}
		for k, v := range p.Update {
			cmd[k] = v
		}
		if err := c.command(ctx, cmd, nil); err != nil {
			return "", err
		}
		return "geändert: " + p.ID, nil
	}
	return "", fmt.Errorf("unbekannter Vorgang")
}
