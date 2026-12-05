package render

import (
	"regexp"
	"testing"
)

// #676 (haus#123): Homes subscribes podcasts by link and tells only the
// subscriber of a new episode. Homes gets Audiobookshelf as its pod reaches
// it and the key audiobookshelf's post-deploy mints for ABS's user homes,
// declared on both sides as music-assistant's ABS_MA_TOKEN is (#646).
// The message goes to bote-notify from Homes itself (laib#1360): that
// pin is TestTheRelaysLeftLaibForTheirClients (relays1358_test.go).
func TestHomesGetsAudiobookshelf(t *testing.T) {
	st := shippedBox(t)
	for _, svc := range []string{"audiobookshelf", "homes"} {
		found := false
		for _, s := range st.Services[svc].Contract.Secrets {
			found = found || s.Name == "HOMES_ABS_TOKEN" && s.External && s.Optional
		}
		if !found {
			t.Errorf("%s does not declare HOMES_ABS_TOKEN as external and optional", svc)
		}
	}
	sec := map[string]string{"HOMES_ABS_TOKEN": "k-homes-abs", HaushaltToken: "t", HaushaltKey: "k"}
	out, err := Render(st, sec)
	if err != nil {
		t.Fatal(err)
	}
	out = asContainerSees(st, sec, out)
	env := func(unit, name string) (string, bool) {
		m := regexp.MustCompile(`(?m)^Environment="?` + name + `=(.*?)"?$`).FindStringSubmatch(out[unit])
		if m == nil {
			return "", false
		}
		return m[1], true
	}
	if v, _ := env("quadlet/homes/homes.container", "HOMES_ABS_URL"); v != "http://host.containers.internal:13378" {
		t.Errorf("HOMES_ABS_URL = %q, want Audiobookshelf as the homes pod reaches it", v)
	}
	if v, _ := env("quadlet/homes/homes.container", "HOMES_ABS_TOKEN"); v != "k-homes-abs" {
		t.Errorf("HOMES_ABS_TOKEN = %q, want the key audiobookshelf minted", v)
	}
}
