package render

import (
	"regexp"
	"strings"
	"testing"
)

// homes ADR 0006: laib messen reaches Homes' /intern/messen from
// laib-haushalt. With Homes on the box its unit carries Homes' host port
// and HOMES_MESSEN_TOKEN as a podman secret, the same value Homes reads as
// HOMES_MESSEN_TOKEN; no other unit holds it; without Homes it carries
// neither.
func TestHaushaltReachesHomesForMeasurements(t *testing.T) {
	st := shippedBox(t)
	sec := map[string]string{"HOMES_MESSEN_TOKEN": "k-messen", HaushaltToken: "t", HaushaltKey: "k"}
	out, err := Render(st, sec)
	if err != nil {
		t.Fatal(err)
	}
	out = asContainerSees(st, sec, out)
	env := func(unit, name string) string {
		m := regexp.MustCompile(`(?m)^Environment="?` + name + `=(.*?)"?$`).FindStringSubmatch(out[unit])
		if m == nil {
			return ""
		}
		return m[1]
	}
	h := "quadlet/laib-haushalt/laib-haushalt.container"
	if v := env(h, "HOMES_MESSEN_URL"); v != "http://127.0.0.1:8650" {
		t.Errorf("laib-haushalt: HOMES_MESSEN_URL = %q, want Homes on its host port:\n%s", v, out[h])
	}
	if v := env(h, "HOMES_MESSEN_TOKEN"); v != "k-messen" {
		t.Errorf("laib-haushalt: HOMES_MESSEN_TOKEN = %q, want the bearer as a podman secret:\n%s", v, out[h])
	}
	if v := env("quadlet/homes/homes.container", "HOMES_MESSEN_TOKEN"); v != "k-messen" {
		t.Errorf("homes: HOMES_MESSEN_TOKEN = %q, want the same bearer", v)
	}
	for unit, text := range out {
		if strings.Contains(text, "k-messen") && unit != h && unit != "quadlet/homes/homes.container" {
			t.Errorf("%s holds Homes' measuring bearer", unit)
		}
	}
	delete(st.Services, "homes")
	out, err = Render(st, sec)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(out[h], "HOMES_MESSEN") {
		t.Errorf("without Homes laib-haushalt names it:\n%s", out[h])
	}
}
