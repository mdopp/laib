package automat

import (
	"cmp"
	"context"
	"encoding/json"
	"fmt"
	"math"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"

	"github.com/mdopp/laib/mcpserver"
)

// verlauf is the recorded history of named entities, numbers only (owner
// 2026-12-08: the blinds' energy, how far back, when it changed). HA's
// long-term statistics cover the whole range, its recorder's history the
// last days in detail; nothing of a person's whereabouts (docs/DATA.md).

// verlaufDomains are the domains whose history may be read.
var verlaufDomains = map[string]bool{"sensor": true, "cover": true, "light": true, "switch": true, "climate": true, "binary_sensor": true}

// ortRe is an id that names a place or a way: refused whatever its domain.
var ortRe = regexp.MustCompile(`location|geocod|gps|latitude|longitude|proximity|distance|direction|travel|ssid|bssid|zone|standort|entfernung`)

const (
	verlaufMax  = 8   // entities per call
	detailTage  = 30  // the recorder's history is looked at this far back at most
	detailPunkt = 500 // detailed points per entity returned, beyond that only their number
)

// raster is a period of HA's statistics, the span one call may cover and the default span.
var raster = map[string]struct {
	period           string
	maxTage, stdTage int
}{"stunde": {"hour", 31, 7}, "tag": {"day", 731, 365}, "monat": {"month", 3660, 3660}}

var statSpalten = []string{"mean", "min", "max", "sum", "state", "change"}

type verlaufEntitaet struct {
	ID           string   `json:"id"`
	Name         string   `json:"name,omitempty"`
	Einheit      string   `json:"einheit,omitempty"`
	StatistikAb  string   `json:"statistik_ab,omitempty"` // the earliest long-term point HA has
	DetailAb     string   `json:"detail_ab,omitempty"`    // the earliest detailed point within detailTage
	DetailPunkte int      `json:"detail_punkte"`
	DetailFehler string   `json:"detail_fehler,omitempty"`
	Spalten      []string `json:"spalten"`
	Werte        [][]any  `json:"werte"`
	Detail       [][]any  `json:"detail,omitempty"` // [zeit, wert] in von…bis, at most detailPunkt
}

// ortlich says why an entity's history is not read: a place, a way, a person.
func ortlich(s state) string {
	dom, _, _ := strings.Cut(s.EntityID, ".")
	dc, _ := s.Attributes["device_class"].(string)
	unit, _ := s.Attributes["unit_of_measurement"].(string)
	_, lat := s.Attributes["latitude"]
	_, gps := s.Attributes["gps_accuracy"]
	switch {
	case !verlaufDomains[dom]:
		return "nur sensor, cover, light, switch, climate, binary_sensor"
	case ortRe.MatchString(s.EntityID), lat, gps, dc == "distance", dc == "speed":
		return "sagt, wo jemand ist oder war"
	case map[string]bool{"m": true, "km": true, "mi": true, "ft": true, "yd": true}[unit]:
		return "misst eine Entfernung"
	}
	return ""
}

func (c *client) verlauf(ctx context.Context, a map[string]any) (string, error) {
	r, ok := raster[cmp.Or(mcpserver.Str(a, "raster"), "tag")]
	if !ok {
		return "", fmt.Errorf("raster: stunde, tag oder monat")
	}
	ids := strings.FieldsFunc(mcpserver.Str(a, "id"), func(r rune) bool { return r == ',' || r == ' ' })
	if len(ids) == 0 || len(ids) > verlaufMax {
		return "", fmt.Errorf("id: eine bis %d Entitäten, mit Komma getrennt", verlaufMax)
	}
	bis, err := tag(mcpserver.Str(a, "bis"), time.Now().UTC().Truncate(24*time.Hour))
	if err != nil {
		return "", err
	}
	bis = bis.Add(24 * time.Hour) // bis is the day itself, inclusive
	von, err := tag(mcpserver.Str(a, "von"), bis.AddDate(0, 0, -r.stdTage))
	if err != nil {
		return "", err
	}
	if !von.Before(bis) || bis.Sub(von) > time.Duration(r.maxTage)*24*time.Hour {
		return "", fmt.Errorf("von vor bis, und höchstens %d Tage im Raster %s", r.maxTage, cmp.Or(mcpserver.Str(a, "raster"), "tag"))
	}
	sts, err := c.states(ctx)
	if err != nil {
		return "", err
	}
	byID := map[string]state{}
	for _, s := range sts {
		byID[s.EntityID] = s
	}
	out := make([]verlaufEntitaet, len(ids))
	for i, id := range ids {
		s, ok := byID[id]
		if !ok {
			return "", fmt.Errorf("keine Entität %s (werkstatt automat entitaeten --suche …)", id)
		}
		if why := ortlich(s); why != "" {
			return "", fmt.Errorf("%s wird nicht gelesen: %s; nichts gelesen", id, why)
		}
		name, _ := s.Attributes["friendly_name"].(string)
		unit, _ := s.Attributes["unit_of_measurement"].(string)
		out[i] = verlaufEntitaet{ID: id, Name: name, Einheit: unit}
	}
	stat := func(start, end time.Time, period string) (map[string][]map[string]any, error) {
		var res map[string][]map[string]any
		err := c.command(ctx, map[string]any{"type": "recorder/statistics_during_period", "start_time": start.Format(time.RFC3339), "end_time": end.Format(time.RFC3339),
			"statistic_ids": ids, "period": period, "types": statSpalten}, &res)
		return res, err
	}
	first, err := stat(time.Date(2000, 1, 1, 0, 0, 0, 0, time.UTC), bis, "month")
	if err != nil {
		return "", err
	}
	rows, err := stat(von, bis, r.period)
	if err != nil {
		return "", err
	}
	for i := range out {
		e := &out[i]
		if _, f := tabelle(first[e.ID]); len(f) > 0 {
			e.StatistikAb = f[0][0].(string)
		}
		e.Spalten, e.Werte = tabelle(rows[e.ID])
		c.detail(ctx, e, von, bis)
	}
	b, _ := json.Marshal(map[string]any{"raster": cmp.Or(mcpserver.Str(a, "raster"), "tag"), "von": von.Format("2006-01-02"), "bis": bis.Add(-time.Hour).Format("2006-01-02"), "zeit": "UTC", "entitaeten": out})
	return string(b), nil
}

// detail reads the recorder's own rows of one entity over the last detailTage.
func (c *client) detail(ctx context.Context, e *verlaufEntitaet, von, bis time.Time) {
	var res map[string][]struct {
		S  string  `json:"s"`
		LU float64 `json:"lu"`
	}
	err := c.command(ctx, map[string]any{"type": "history/history_during_period", "start_time": bis.AddDate(0, 0, -detailTage).Format(time.RFC3339), "end_time": bis.Format(time.RFC3339),
		"entity_ids": []string{e.ID}, "minimal_response": true, "no_attributes": true, "significant_changes_only": false, "include_start_time_state": false}, &res)
	if err != nil {
		e.DetailFehler = err.Error()
		return
	}
	var pts [][]any
	for _, p := range res[e.ID] {
		v, ok := zahl(p.S)
		if !ok {
			continue
		}
		t := time.UnixMilli(int64(p.LU * 1000)).UTC()
		if e.DetailPunkte++; e.DetailAb == "" {
			e.DetailAb = t.Format("2006-01-02T15:04")
		}
		if !t.Before(von) {
			pts = append(pts, []any{t.Format("2006-01-02T15:04:05"), v})
		}
	}
	if len(pts) <= detailPunkt {
		e.Detail = pts
	}
}

// tabelle is HA's statistic rows as [start, columns…], only the columns HA filled.
func tabelle(rows []map[string]any) ([]string, [][]any) {
	var cols []string
	for _, k := range statSpalten {
		for _, r := range rows {
			if f, ok := r[k].(float64); ok && !math.IsNaN(f) {
				cols = append(cols, k)
				break
			}
		}
	}
	werte := [][]any{}
	for _, r := range rows {
		row := []any{zeit(r["start"])}
		for _, k := range cols {
			f, ok := r[k].(float64)
			row = append(row, map[bool]any{true: math.Round(f*1000) / 1000, false: nil}[ok])
		}
		werte = append(werte, row)
	}
	sort.Slice(werte, func(i, j int) bool { return werte[i][0].(string) < werte[j][0].(string) })
	return append([]string{"start"}, cols...), werte
}

// zahl is a state as a number: on/open 1, off/closed 0, unknown and the rest none.
func zahl(s string) (float64, bool) {
	if v, ok := map[string]float64{"on": 1, "open": 1, "off": 0, "closed": 0}[s]; ok {
		return v, true
	}
	f, err := strconv.ParseFloat(s, 64)
	return f, err == nil && !math.IsNaN(f) && !math.IsInf(f, 0)
}

// zeit is HA's start (ms since 1970, or an ISO string in older HA) as UTC minutes.
func zeit(v any) string {
	switch x := v.(type) {
	case float64:
		return time.UnixMilli(int64(x)).UTC().Format("2006-01-02T15:04")
	case string:
		if t, err := time.Parse(time.RFC3339, x); err == nil {
			return t.UTC().Format("2006-01-02T15:04")
		}
	}
	return fmt.Sprint(v)
}

func tag(s string, std time.Time) (time.Time, error) {
	if s == "" {
		return std, nil
	}
	t, err := time.Parse("2006-01-02", s)
	if err != nil {
		return t, fmt.Errorf("Datum %q: JJJJ-MM-TT", s)
	}
	return t, nil
}
