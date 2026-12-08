package automat

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

// fakeRecorder is HA with /api/states (the entities and their classes) and
// /api/websocket answering the recorder's two commands from stats and hist.
func fakeRecorder(t *testing.T, stats map[string][]map[string]any, hist map[string][]map[string]any) (*httptest.Server, *[]map[string]any) {
	var asked []map[string]any
	ws := fakeWS(t, "tok", func(cmd map[string]any) any {
		asked = append(asked, cmd)
		switch cmd["type"] {
		case "recorder/statistics_during_period":
			return stats
		case "history/history_during_period":
			id := cmd["entity_ids"].([]any)[0].(string)
			return map[string]any{id: hist[id]}
		}
		return nil
	})
	t.Cleanup(ws.Close)
	mux := http.NewServeMux()
	mux.Handle("/api/websocket", ws.Config.Handler)
	mux.HandleFunc("/api/states", func(w http.ResponseWriter, r *http.Request) {
		json.NewEncoder(w).Encode([]map[string]any{
			{"entity_id": "sensor.roller_shutter_2_electric_consumption_kwh_2", "state": "1.25", "attributes": map[string]any{"friendly_name": "Rollo Esszimmer Energie", "unit_of_measurement": "kWh", "device_class": "energy"}},
			{"entity_id": "sensor.roller_shutter_2_electric_consumption_w_2", "state": "0", "attributes": map[string]any{"unit_of_measurement": "W", "device_class": "power"}},
			{"entity_id": "cover.esszimmer", "state": "open", "attributes": map[string]any{}},
			{"entity_id": "person.anna", "state": "home", "attributes": map[string]any{"latitude": 52.5}},
			{"entity_id": "device_tracker.annas_telefon", "state": "home", "attributes": map[string]any{}},
			{"entity_id": "sensor.annas_telefon_geocoded_location", "state": "Hauptstr. 1", "attributes": map[string]any{}},
			{"entity_id": "sensor.home_nearest_distance", "state": "3", "attributes": map[string]any{"device_class": "distance", "unit_of_measurement": "km"}},
			{"entity_id": "sensor.weg", "state": "3", "attributes": map[string]any{"unit_of_measurement": "km"}},
			{"entity_id": "sensor.ort", "state": "x", "attributes": map[string]any{"latitude": 1.0, "longitude": 2.0}},
		})
	})
	s := httptest.NewServer(mux)
	t.Cleanup(s.Close)
	return s, &asked
}

func verlaufCall(t *testing.T, url string, args map[string]any) (string, bool) {
	t.Helper()
	return text(call(t, Server(Config{HAURL: url, Token: "tok"}, "test").Handler(), "tools/call", map[string]any{"name": "verlauf", "arguments": args}))
}

// Ablauf L-163: the blinds' energy over a year by day, how far back the
// statistics and the detailed rows go, numbers only.
func TestVerlaufReadsStatisticsAndDetailNumbersOnly(t *testing.T) {
	kwh, w := "sensor.roller_shutter_2_electric_consumption_kwh_2", "sensor.roller_shutter_2_electric_consumption_w_2"
	stats := map[string][]map[string]any{
		kwh: {{"start": 1733011200000.0, "end": 1733097600000.0, "sum": 1.2345678, "state": 1.25, "change": 0.01}, {"start": 1732924800000.0, "sum": 1.22, "state": 1.24, "change": 0.02}},
		w:   {{"start": 1733011200000.0, "mean": 0.4, "min": 0.0, "max": 41.5}},
	}
	hist := map[string][]map[string]any{
		w: {{"s": "unavailable", "lu": 1764000000.0}, {"s": "0", "lu": 1764500000.0}, {"s": "41.5", "lu": 1765000000.5}},
	}
	ha, asked := fakeRecorder(t, stats, hist)
	out, isErr := verlaufCall(t, ha.URL, map[string]any{"id": kwh + ", " + w, "von": "2024-11-01", "bis": "2026-01-01", "raster": "tag"})
	if isErr {
		t.Fatalf("verlauf: %s", out)
	}
	var got struct {
		Raster, Von, Bis string
		Entitaeten       []verlaufEntitaet
	}
	if err := json.Unmarshal([]byte(out), &got); err != nil || len(got.Entitaeten) != 2 {
		t.Fatalf("not the compact JSON: %v %s", err, out)
	}
	e := got.Entitaeten[0]
	if got.Raster != "tag" || got.Von != "2024-11-01" || got.Bis != "2026-01-01" || e.Einheit != "kWh" || e.Name != "Rollo Esszimmer Energie" {
		t.Errorf("head: %s", out)
	}
	if strings.Join(e.Spalten, ",") != "start,sum,state,change" || len(e.Werte) != 2 || e.Werte[0][0] != "2024-11-30T00:00" || e.Werte[1][1] != 1.235 || e.StatistikAb != "2024-11-30T00:00" {
		t.Errorf("the energy's rows, sorted, only filled columns, rounded: %+v", e)
	}
	p := got.Entitaeten[1]
	if strings.Join(p.Spalten, ",") != "start,mean,min,max" || p.DetailPunkte != 2 || p.DetailAb != "2025-11-30T10:53" || len(p.Detail) != 2 || p.Detail[1][1] != 41.5 {
		t.Errorf("the power's detail: numbers only, unavailable skipped: %+v", p)
	}
	var periods []string
	for _, c := range *asked {
		if c["type"] == "recorder/statistics_during_period" {
			periods = append(periods, c["period"].(string))
		}
	}
	if strings.Join(periods, ",") != "month,day" || (*asked)[0]["start_time"] != "2000-01-01T00:00:00Z" || (*asked)[1]["end_time"] != "2026-01-02T00:00:00Z" {
		t.Errorf("first the earliest point by month, then the range by day, bis inclusive: %v", *asked)
	}
}

// An empty range is an answer, not an error: no rows, no detail.
func TestVerlaufEmptyRange(t *testing.T) {
	ha, _ := fakeRecorder(t, map[string][]map[string]any{}, nil)
	out, isErr := verlaufCall(t, ha.URL, map[string]any{"id": "cover.esszimmer", "von": "2026-12-01", "bis": "2026-12-02", "raster": "stunde"})
	if isErr || !strings.Contains(out, `"werte":[]`) || !strings.Contains(out, `"detail_punkte":0`) || strings.Contains(out, "statistik_ab") {
		t.Errorf("empty range: %q %v", out, isErr)
	}
}

// docs/DATA.md: no person, tracker, zone or place; at most 8 entities, a
// bounded span; nothing is read from the recorder when one is refused.
func TestVerlaufRefusesPlacesTheCapAndLongSpans(t *testing.T) {
	ha, asked := fakeRecorder(t, nil, nil)
	for _, c := range []struct {
		args map[string]any
		want string
	}{
		{map[string]any{"id": "person.anna"}, "nur sensor"},
		{map[string]any{"id": "device_tracker.annas_telefon"}, "nur sensor"},
		{map[string]any{"id": "zone.home"}, "keine Entität"},
		{map[string]any{"id": "cover.esszimmer,sensor.annas_telefon_geocoded_location"}, "wo jemand ist"},
		{map[string]any{"id": "sensor.home_nearest_distance"}, "wo jemand ist"},
		{map[string]any{"id": "sensor.ort"}, "wo jemand ist"},
		{map[string]any{"id": "sensor.weg"}, "Entfernung"},
		{map[string]any{"id": "a.1,a.2,a.3,a.4,a.5,a.6,a.7,a.8,a.9"}, "bis 8"},
		{map[string]any{"id": ""}, "bis 8"},
		{map[string]any{"id": "cover.esszimmer", "raster": "stunde", "von": "2026-01-01", "bis": "2026-03-01"}, "höchstens 31 Tage"},
		{map[string]any{"id": "cover.esszimmer", "von": "2026-03-01", "bis": "2026-01-01"}, "von vor bis"},
		{map[string]any{"id": "cover.esszimmer", "von": "gestern"}, "JJJJ-MM-TT"},
		{map[string]any{"id": "cover.esszimmer", "raster": "woche"}, "raster"},
	} {
		if out, isErr := verlaufCall(t, ha.URL, c.args); !isErr || !strings.Contains(out, c.want) {
			t.Errorf("%v: want a refusal with %q, got %q %v", c.args, c.want, out, isErr)
		}
	}
	if len(*asked) != 0 {
		t.Errorf("a refused call read the recorder: %v", *asked)
	}
}
