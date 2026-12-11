package diag

import (
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/state"
)

// #665: the Inbox rotated MQTT_PASSWORD, which the door lock holds. A
// secret the template marks `devices: true` is never offered by diag as a
// rotate repair; once rotated, diag offers putting the old value back.
// #1548 (owner 2026-12-11): a hand may still propose its rotation on
// purpose, a card that names the devices (cmd/laib rotate1548_test.go).
func TestADeviceHeldSecretIsNeverARotateRepairAndOffersZurueck(t *testing.T) {
	st := &state.State{Services: map[string]*state.Service{
		"mosquitto": {Name: "mosquitto", Contract: state.Contract{Secrets: []state.Secret{{Name: "MQTT_PASSWORD", Devices: true}}}},
		"ha":        {Name: "ha", Contract: state.Contract{Secrets: []state.Secret{{Name: "MQTT_PASSWORD", External: true}}}},
	}}
	env := &cli.Env{Paths: boxfs.Paths{Journal: t.TempDir()}}
	if !inbox.Repairable(st, []string{"secret", "rotate", "MQTT_PASSWORD"}) || inbox.Repairable(st, []string{"secret", "rotate", "NOPE"}) {
		t.Fatal("a rotation card runs for a secret laib makes, and only for one")
	}
	if fs := deviceFindings(env, st); len(fs) != 0 {
		t.Fatalf("not rotated, no finding: %+v", fs)
	}
	journal.Append(env.Paths.Journal, journal.Entry{Actor: "human:owner", Verb: "secret", Result: "info", Detail: "secret rotate MQTT_PASSWORD"})
	fs := deviceFindings(env, st)
	want := []string{"secret", "zurueck", "MQTT_PASSWORD"}
	if len(fs) != 1 || fs[0].Service != "mosquitto" || fs[0].Severity != "gelb" || !slices.Equal(fs[0].Repair, want) ||
		!strings.Contains(fs[0].Detail, "MQTT_PASSWORD wurde erneuert, aber Geräte kennen das alte") {
		t.Fatalf("a rotated device-held secret offers zurück, never a rotation: %+v", fs)
	}
	if !inbox.Repairable(st, want) || inbox.Repairable(st, []string{"secret", "zurueck", "NOPE"}) {
		t.Fatal("zurück is repairable for a declared secret only")
	}
	journal.Append(env.Paths.Journal, journal.Entry{Actor: "human:owner", Verb: "secret", Result: "info", Detail: "secret zurück MQTT_PASSWORD"})
	if fs := deviceFindings(env, st); len(fs) != 0 {
		t.Fatalf("put back, no finding: %+v", fs)
	}
}
