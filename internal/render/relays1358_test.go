package render

import (
	"regexp"
	"strings"
	"testing"
)

// laib#1358, #1359, #1360 (owner 2026-12-04: „Laib muss sicher und stabil
// sein“): three relays left Laib. Each client holds its own key to the
// service it calls, and no unit of Laib's holds one of them:
//   - Homes tells a person through bote-notify (HOMES_NOTIFY_*);
//   - the Werkstatt files a phone's measurement at Homes' /intern/messen
//     (WERKSTATT_MESSEN_*), the same bearer Homes checks;
//   - the Werkstatt reads and drafts HA's automations at the Bote's Automat
//     (WERKSTATT_AUTOMAT_*), whose code goes to box.yml notify.person through
//     bote-notify from the Automat itself; the Werkstatt never holds HA's token.
//
// The bote pod publishes bote-notify and the Automat beyond loopback for the
// two containers (lan: false keeps the LAN out, as for 8642 and 8647).
func TestTheRelaysLeftLaibForTheirClients(t *testing.T) {
	st := shippedBox(t)
	st.Box.Notify.Person = "martin"
	sec := map[string]string{"BOTE_NOTIFY_TOKEN": "k-notify", "BOTE_AUTOMAT_TOKEN": "k-automat", "BOTE_AUTOMAT_HA_TOKEN": "k-ha-admin",
		"HOMES_MESSEN_TOKEN": "k-messen", HaushaltToken: "t", HaushaltKey: "k"}
	raw, err := Render(st, sec)
	if err != nil {
		t.Fatal(err)
	}
	out := asContainerSees(st, sec, raw)
	env := func(unit, name string) string {
		m := regexp.MustCompile(`(?m)^Environment="?` + name + `=(.*?)"?$`).FindStringSubmatch(out[unit])
		if m == nil {
			return ""
		}
		return m[1]
	}
	homes, ws, automat := "quadlet/homes/homes.container", "quadlet/werkstatt/werkstatt.container", "quadlet/bote/bote-automat.container"
	for _, c := range []struct{ unit, name, want string }{
		{homes, "HOMES_NOTIFY_URL", "http://host.containers.internal:8645"},
		{homes, "HOMES_NOTIFY_KEY", "k-notify"},
		{homes, "HOMES_MESSEN_TOKEN", "k-messen"},
		{ws, "WERKSTATT_MESSEN_URL", "http://host.containers.internal:8650"},
		{ws, "WERKSTATT_MESSEN_TOKEN", "k-messen"},
		{ws, "WERKSTATT_AUTOMAT_URL", "http://host.containers.internal:8646"},
		{ws, "WERKSTATT_AUTOMAT_TOKEN", "k-automat"},
		{automat, "AUTOMAT_WERKSTATT_LISTEN", "0.0.0.0:8646"},
		{automat, "AUTOMAT_TOKEN", "k-automat"},
		{automat, "AUTOMAT_NOTIFY_URL", "http://127.0.0.1:8645"},
		{automat, "AUTOMAT_NOTIFY_TOKEN", "k-notify"},
		{automat, "AUTOMAT_NOTIFY_PERSON", "martin"},
	} {
		if v := env(c.unit, c.name); v != c.want {
			t.Errorf("%s: %s = %q, want %q", c.unit, c.name, v, c.want)
		}
	}
	// who holds which key: the Werkstatt's two only the Werkstatt and the
	// service; the Automat's HA token never leaves its container
	holders := map[string][]string{"k-messen": {homes, ws}, "k-automat": {automat, ws}, "k-ha-admin": {automat}}
	for unit, text := range out {
		for k, may := range holders {
			if strings.Contains(text, k) && !contains(may, unit) {
				t.Errorf("%s holds %s", unit, k)
			}
		}
		// laib-notify keeps bote-notify for Laib's own messages to the owner (#441); nothing else of Laib's
		if strings.HasPrefix(unit, "quadlet/laib-") && !strings.HasPrefix(unit, "quadlet/laib-notify/") && regexp.MustCompile(`BOTE_|HOMES_|k-notify`).MatchString(text) {
			t.Errorf("%s, a Laib program, holds a key of the Bote or Homes:\n%s", unit, text)
		}
	}
	for _, unit := range []string{"quadlet/werkstatt/werkstatt-autoloop.container", "quadlet/werkstatt/werkstatt-claudelane.container"} {
		if strings.Contains(out[unit], "WERKSTATT_MESSEN") || strings.Contains(out[unit], "WERKSTATT_AUTOMAT") {
			t.Errorf("%s holds the dev container's keys", unit)
		}
	}
	pod := out["quadlet/bote/bote.pod"]
	for _, p := range []string{"PublishPort=8645:8645", "PublishPort=8646:8646"} {
		if !regexp.MustCompile(`(?m)^` + p + `$`).MatchString(pod) {
			t.Errorf("the bote pod lacks %s:\n%s", p, pod)
		}
	}
	for _, p := range []int{8645, 8646} {
		var declared bool
		for _, d := range st.Services["bote"].Contract.Ports {
			declared = declared || d.Port == p && !d.LAN
		}
		if !declared {
			t.Errorf("bote: port %d not declared lan: false", p)
		}
	}
}

func contains(l []string, s string) bool {
	for _, x := range l {
		if x == s {
			return true
		}
	}
	return false
}
