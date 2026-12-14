package automat

import (
	"context"
	"fmt"
	"maps"
	"regexp"
	"slices"
	"strconv"
	"strings"

	"github.com/mdopp/laib/mcpserver"
)

// A device switched directly by the Werkstatt (the owner on laib#1565, „2
// ja“: a worker may switch a light, its colour, a cover, with his Signal
// code per switch, like the Automat's drafts). Only on the Werkstatt's path:
// each switch is a draft whose code goes to the owner, never to the agent,
// and Home Assistant changes only on that code (homes ADR 0004 §3). Only
// lights, switches and covers: no lock, alarm, climate or camera.

// switchable is each domain's actions and Home Assistant's service for them.
var switchable = map[string]map[string]string{
	"light":  {"an": "turn_on", "aus": "turn_off", "umschalten": "toggle"},
	"switch": {"an": "turn_on", "aus": "turn_off", "umschalten": "toggle"},
	"cover":  {"oeffnen": "open_cover", "schliessen": "close_cover", "stopp": "stop_cover", "position": "set_cover_position"},
}

var (
	rgbRe       = regexp.MustCompile(`^(\d{1,3}),(\d{1,3}),(\d{1,3})$`)
	colorNameRe = regexp.MustCompile(`^[a-z]{3,20}$`)
)

func (c *client) switchTools() []mcpserver.Tool {
	if !c.cfg.Werkstatt {
		return nil
	}
	s, n := map[string]any{"type": "string"}, map[string]any{"type": "integer"}
	return []mcpserver.Tool{{Name: "geraet_schalten",
		Description: "Ein Licht, einen Schalter oder ein Rollo direkt schalten (id: entity_id; aktion: an, aus, umschalten — beim Rollo oeffnen, schliessen, stopp, position). " +
			"Licht an: helligkeit 0–100, farbe „r,g,b“ oder ein Farbname (red, warmwhite …) oder kelvin 1500–9000; Rollo position 0–100. Wird erst mit dem Code des Besitzers ausgeführt.",
		Schema: map[string]any{"type": "object", "required": []string{"id", "aktion"},
			"properties": map[string]any{"id": s, "aktion": s, "helligkeit": n, "farbe": s, "kelvin": n, "position": n}},
		Call: c.deviceDraft}}
}

// number is an argument given as a number (JSON) or its digits; ok false when absent.
func number(a map[string]any, k string, lo, hi int) (int, bool, error) {
	v, ok := a[k]
	if !ok || v == nil || v == "" {
		return 0, false, nil
	}
	var x int
	switch t := v.(type) {
	case float64:
		x = int(t)
		if float64(x) != t {
			return 0, true, fmt.Errorf("%s: eine ganze Zahl von %d bis %d", k, lo, hi)
		}
	case string:
		var err error
		if x, err = strconv.Atoi(strings.TrimSpace(t)); err != nil {
			return 0, true, fmt.Errorf("%s: eine ganze Zahl von %d bis %d", k, lo, hi)
		}
	default:
		return 0, true, fmt.Errorf("%s: eine ganze Zahl von %d bis %d", k, lo, hi)
	}
	if x < lo || x > hi {
		return 0, true, fmt.Errorf("%s: %d liegt nicht zwischen %d und %d", k, x, lo, hi)
	}
	return x, true, nil
}

// switchData is the service's data for an action and what it does in words; an argument that does not fit
// the action is an error, never ignored.
func switchData(a map[string]any, domain, action string) (map[string]any, []string, error) {
	data, words := map[string]any{}, []string{}
	str := mcpserver.Str
	bright, hasBright, err := number(a, "helligkeit", 0, 100)
	if err != nil {
		return nil, nil, err
	}
	kelvin, hasKelvin, err := number(a, "kelvin", 1500, 9000)
	if err != nil {
		return nil, nil, err
	}
	pos, hasPos, err := number(a, "position", 0, 100)
	if err != nil {
		return nil, nil, err
	}
	color := strings.ToLower(strings.ReplaceAll(str(a, "farbe"), " ", ""))
	lightOn := domain == "light" && action == "an"
	switch {
	case (hasBright || hasKelvin || color != "") && !lightOn:
		return nil, nil, fmt.Errorf("helligkeit, farbe und kelvin gehen nur mit einem Licht und aktion an")
	case hasPos != (action == "position"):
		return nil, nil, fmt.Errorf("position (0–100) gehört zu aktion position und nur dazu")
	case hasKelvin && color != "":
		return nil, nil, fmt.Errorf("farbe oder kelvin, nicht beides")
	}
	if hasBright {
		data["brightness_pct"] = bright
		words = append(words, fmt.Sprintf("Helligkeit %d %%", bright))
	}
	if hasKelvin {
		data["color_temp_kelvin"] = kelvin
		words = append(words, fmt.Sprintf("Weiß mit %d Kelvin", kelvin))
	}
	if m := rgbRe.FindStringSubmatch(color); m != nil {
		rgb := []int{}
		for _, x := range m[1:] {
			v, _ := strconv.Atoi(x)
			if v > 255 {
				return nil, nil, fmt.Errorf("farbe: jede Zahl von 0 bis 255")
			}
			rgb = append(rgb, v)
		}
		data["rgb_color"] = rgb
		words = append(words, "Farbe "+color)
	} else if color != "" {
		if !colorNameRe.MatchString(color) {
			return nil, nil, fmt.Errorf("farbe: „r,g,b“ (je 0–255) oder ein Farbname wie red oder warmwhite")
		}
		data["color_name"] = color
		words = append(words, "Farbe "+color)
	}
	if hasPos {
		data["position"] = pos
		words = append(words, fmt.Sprintf("auf %d %% offen", pos))
	}
	return data, words, nil
}

// deviceDraft checks a switch and drafts it for the owner's code.
func (c *client) deviceDraft(ctx context.Context, a map[string]any) (string, error) {
	id, action := mcpserver.Str(a, "id"), mcpserver.Str(a, "aktion")
	if !entityRe.MatchString(id) {
		return "", fmt.Errorf("id %q: eine entity_id wie light.flur", id)
	}
	domain := strings.SplitN(id, ".", 2)[0]
	actions, ok := switchable[domain]
	if !ok {
		return "", fmt.Errorf("%s schaltet die Werkstatt nicht: nur Licht, Schalter und Rollos (light, switch, cover)", id)
	}
	service, ok := actions[action]
	if !ok {
		return "", fmt.Errorf("aktion für %s: %s", id, strings.Join(slices.Sorted(maps.Keys(actions)), ", "))
	}
	data, words, err := switchData(a, domain, action)
	if err != nil {
		return "", err
	}
	all, err := c.states(ctx)
	if err != nil {
		return "", err
	}
	i := slices.IndexFunc(all, func(s state) bool { return s.EntityID == id })
	if i < 0 {
		return "", fmt.Errorf("%s gibt es in Home Assistant nicht (werkstatt automat entitaeten --suche …)", id)
	}
	name, _ := all[i].Attributes["friendly_name"].(string)
	if name == "" {
		name = id
	}
	data["entity_id"] = id
	what := map[string]string{"an": "einschalten", "aus": "ausschalten", "umschalten": "umschalten", "oeffnen": "öffnen",
		"schliessen": "schließen", "stopp": "anhalten", "position": "stellen"}[action]
	if len(words) > 0 {
		what += " (" + strings.Join(words, ", ") + ")"
	}
	return c.draft(ctx, pendingChange{Kind: "device", ID: id, Alias: name, Service: domain + "/" + service, Update: data},
		fmt.Sprintf("Vorgemerkt, noch nicht geschaltet: %s (%s) %s, jetzt %s.", name, id, what, all[i].State))
}

// runDevice calls the service a confirmed switch holds.
func (c *client) runDevice(ctx context.Context, p pendingChange) (string, error) {
	if err := c.ok(ctx, "POST", "/api/services/"+p.Service, p.Update); err != nil {
		return "", err
	}
	return fmt.Sprintf("geschaltet: %s (%s), %s", p.Alias, p.ID, p.Service), nil
}
