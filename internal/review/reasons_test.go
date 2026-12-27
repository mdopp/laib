package review

import (
	"reflect"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/state"
)

// Each door a new route opens is a reason of its own, and what it does not
// open is none: said exactly, so neither goes missing nor comes too much.
func TestEachDoorOfANewRouteIsItsOwnReason(t *testing.T) {
	const laib = "services/whoami/laib.yml"
	for _, c := range []struct {
		name, route string
		want        []string
	}{
		{"at home, signed in", "exposure: internal\n    auth: one_factor", nil},
		{"for the internet", "exposure: public\n    auth: one_factor", []string{"macht whoami aus dem Internet erreichbar (neu)"}},
		{"without a login", "exposure: internal\n    auth: none", []string{"whoami ist ohne Anmeldung erreichbar (neu)"}},
		{"paths past the login", "exposure: internal\n    auth: one_factor\n    bypass: [/napi/]", []string{"neu hat Pfade ohne Anmeldung: /napi/"}},
		{"paths for the internet", "exposure: internal\n    auth: one_factor\n    publicPaths: [/share/]", []string{"macht auf neu Pfade aus dem Internet erreichbar, ohne Anmeldung: /share/"}},
		{"its own caddy lines", "exposure: internal\n    auth: one_factor\n    caddy: encode gzip", []string{"neu bringt eigene Caddy-Konfiguration mit"}},
	} {
		base, changed := copyTree(t, golden), copyTree(t, golden)
		edit(t, changed, laib, "secrets:\n", "  - host: neu\n    port: 8080\n    "+c.route+"\nsecrets:\n")
		want := append([]string{"veröffentlicht eine neue Adresse für whoami: neu"}, c.want...)
		got := slices.DeleteFunc(Dirs(base, changed).Human, func(s string) bool { return strings.HasSuffix(s, "ohne dass Laib den Grund erkennt") }) // the rendered files it changes
		slices.Sort(got)
		slices.Sort(want)
		if !slices.Equal(got, want) {
			t.Errorf("%s:\n%q\nwant\n%q", c.name, got, want)
		}
	}
}

// The login over OIDC, a secret reference kept or the model's, and a
// service with a database: each said once, or not at all.
func TestTheLoginASecretAndADatabaseEachSayTheirs(t *testing.T) {
	const laib, values = "services/whoami/laib.yml", "services/whoami/values.yml"
	with := func(file, old, new string) string {
		d := copyTree(t, golden)
		edit(t, d, file, old, new)
		return d
	}
	plain := copyTree(t, golden)
	oidc := "oidc:\n  clientId: whoami\n  redirectUris: [\"https://whoami.${DOMAIN}/callback\"]\n"
	none := with(laib, oidc, "")
	const said = "ändert die Anmeldung über OIDC für whoami"
	for name, c := range map[string][2]string{"taken away": {plain, none}, "added": {none, plain}} {
		if r := Dirs(c[0], c[1]); !slices.Contains(r.Human, said) {
			t.Errorf("OIDC %s: %q", name, r.Human)
		}
	}
	if r := Dirs(none, none); len(r.Human) > 0 {
		t.Errorf("no OIDC before or after: %q", r.Human)
	}

	db := with(laib, "data: []", "data:\n  - path: ${DATA_DIR}/whoami\n    quiesce: true")
	set, image := copyTree(t, db), copyTree(t, db)
	edit(t, set, values, "PUBLIC_URL: https://whoami.${DOMAIN}/", "PUBLIC_URL: https://who.${DOMAIN}/")
	edit(t, image, values, "whoami:v1.10", "whoami:v1.11")
	const vorher = ": vorher sichert Laib whoami; Zurücknehmen mit laib rollback, die Daten von vorher mit laib restore"
	r := Dirs(db, set)
	if want := []string{"ändert die Werte (ein Image, eine Einstellung) von whoami, einem Dienst mit Datenbank" + vorher}; !reflect.DeepEqual(r.Ask, want) || !reflect.DeepEqual(r.Snapshot, []string{"whoami"}) {
		t.Errorf("a setting of a service with a database: %q %q", r.Ask, r.Snapshot)
	}
	if r = Dirs(db, image); len(r.Ask) != 1 || len(r.Snapshot) != 1 || len(r.Human) != 1 {
		t.Errorf("a new image of one: ask %q snapshot %q human %q", r.Ask, r.Snapshot, r.Human)
	}
	if r = Dirs(db, db); len(r.Ask) > 0 {
		t.Errorf("nothing changed: %q", r.Ask)
	}
}

// A unit's lines count as often as they stand there: a second of the same
// kind is new, one of two gone is gone.
func TestALineCountsAsOftenAsItStands(t *testing.T) {
	one, two := parseUnit("[Container]\nTmpfs=/a\n"), parseUnit("[Container]\nTmpfs=/a\nTmpfs=/a\n")
	if added, removed := diffUnits(one, two); len(added) != 1 || len(removed) != 0 {
		t.Errorf("a second line: added %v removed %v", added, removed)
	}
	if added, removed := diffUnits(two, one); len(added) != 0 || len(removed) != 1 {
		t.Errorf("one of two gone: added %v removed %v", added, removed)
	}
	if added, removed := diffUnits(two, two); len(added)+len(removed) != 0 {
		t.Errorf("the same: added %v removed %v", added, removed)
	}
	for ref, want := range map[string]string{"localhost:5000/a": "localhost:5000/a", "localhost:5000/a:1": "localhost:5000/a", "a:1@sha256:0": "a", "a": "a"} {
		if got := imageRepo(ref); got != want {
			t.Errorf("%s → %s, want %s", ref, got, want)
		}
	}
}

// The rules a change of policy.yml makes stand on the card before → after,
// and a skill under a hand that may do more than propose says so.
func TestAChangeOfTheRulesIsShownBeforeAndAfter(t *testing.T) {
	hand := func(ceiling string) state.Hand { return state.Hand{Ceiling: ceiling} }
	b := state.Policy{Hands: map[string]state.Hand{"arbeiter": hand("propose"), "ops": hand("apply")}, Autonomy: map[string]string{"values": "auto"}, SkillHands: map[string]string{"alt": "arbeiter"}}
	a := state.Policy{Hands: map[string]state.Hand{"arbeiter": hand("apply"), "ops": hand("apply")}, Autonomy: map[string]string{"values": "proposal"}, SkillHands: map[string]string{"alt": "arbeiter", "blick": "ops", "lese": "leser"}}
	a.Hands["leser"] = hand("propose")
	var got []string
	for _, c := range policyChanges(b, a) {
		got = append(got, c.Op+" "+c.Hand+" "+c.Key+" "+c.Old+">"+c.New)
	}
	if want := []string{"~ arbeiter ceiling propose>apply", "+ leser ceiling >propose", "~  autonomy.values auto>proposal"}; !slices.Equal(got, want) {
		t.Errorf("changes %q, want %q", got, want)
	}
	lines := bindings(b, a)
	if len(lines) != 2 || !strings.Contains(lines[0], "blick unter der Hand ops laufen (Decke apply): sie darf mehr als vorschlagen") || !strings.HasSuffix(lines[1], "lese unter der Hand leser laufen (Decke propose)") {
		t.Errorf("bindings %q", lines)
	}
}

// A route on the pages' shared name is named with its path, and a new
// service there says where it is (#1330).
func TestAPathIsPartOfTheAddress(t *testing.T) {
	app, host := state.Route{Host: "apps", Path: "spiel"}, state.Route{Host: "vault"}
	if label(app) != "apps/spiel/" || address(app, "x.home") != "apps.x.home/spiel/" || label(host) != "vault" || address(host, "x.home") != "vault.x.home" {
		t.Errorf("%s %s %s %s", label(app), address(app, "x.home"), label(host), address(host, "x.home"))
	}
}
