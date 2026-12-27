package main

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/apply"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/sysd"
)

// ADR 0037 §9, field bug 2026-12-03 — the whole way: a service that measures
// itself, an approved new image after which its extension answers no more
// (a fake Home Assistant that loses Meross' entities on that image), and
// Laib takes it back on its own: the card says what broke, the journal
// holds the measurement, the image is remembered, and the old one runs.
// Ablauf L-83
func TestAnUpdateThatBreaksAnExtensionGoesBackOnItsOwn(t *testing.T) {
	const (
		good = "docker.io/library/ha:2026.11.3@sha256:1111111111111111111111111111111111111111111111111111111111111111"
		bad  = "docker.io/library/ha:2026.12.0@sha256:2222222222222222222222222222222222222222222222222222222222222222"
	)
	env, dataDir := testBox(t)
	wait, retry := apply.MeasureWait, apply.MeasureRetry
	t.Cleanup(func() { apply.MeasureWait, apply.MeasureRetry = wait, retry })
	apply.MeasureWait, apply.MeasureRetry = 200*time.Millisecond, 10*time.Millisecond
	var patch strings.Builder
	for file, lines := range map[string][]string{
		"laib.yml":             {"name: haus", "title: Haus", "measure: {unit: haus-messung.service, file: \"${DATA_DIR}/haus/messung.json\"}"},
		"values.yml":           {"IMAGE: " + good},
		"haus.container":       {"[Container]", "Image=${IMAGE}", "", "[Install]", "WantedBy=default.target"},
		"haus-messung.service": {"[Service]", "Type=oneshot", "ExecStart=/bin/true"},
	} {
		path := "services/haus/" + file
		fmt.Fprintf(&patch, "diff --git a/%s b/%s\nnew file mode 100644\n--- /dev/null\n+++ b/%s\n@@ -0,0 +1,%d @@\n+%s\n", path, path, path, len(lines), strings.Join(lines, "\n+"))
	}
	add, err := proposal.CreateFromEdit(context.Background(), env.Paths.State, cli.InboxDir(env), "arbeiter", "neuer Dienst haus", proposal.Edit{Patch: patch.String()}, nil)
	if err != nil {
		t.Fatal(err)
	}
	var mu sync.Mutex
	running := ""
	run := sysd.Run
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		mu.Lock()
		defer mu.Unlock()
		switch {
		case name == "systemctl" && slices.Contains(args, "restart") && slices.Contains(args, "haus.service"):
			unit, _ := os.ReadFile(filepath.Join(env.Paths.Quadlet, "haus", "haus.container"))
			running = strings.TrimPrefix(regexpImage(string(unit)), "Image=")
		case name == "systemctl" && slices.Contains(args, "start") && slices.Contains(args, "haus-messung.service"):
			if running == "" {
				return "Unit haus-messung.service not found.", os.ErrNotExist
			}
			meross := apply.Teil{Name: "Meross LAN", Gesamt: 3, Version: "6.0.2", Quelle: "krahabb/meross_lan"}
			if running == bad {
				meross.Kaputt, meross.Beispiel = 3, "AttributeError: module 'homeassistant.helpers.entity' has no attribute 'UNDEFINED'"
			}
			b, _ := json.Marshal(apply.Messung{Teile: map[string]apply.Teil{"meross_lan": meross}})
			os.MkdirAll(filepath.Join(dataDir, "haus"), 0o755)
			return "", os.WriteFile(filepath.Join(dataDir, "haus", "messung.json"), b, 0o644)
		}
		return run(ctx, name, args...)
	}
	do := inboxMux(env)
	do("POST", fmt.Sprintf("/inbox/%d/approve", add.ID), nil)
	until(t, "added", settled(env, add.ID))
	up, err := proposal.CreateFromEdit(context.Background(), env.Paths.State, cli.InboxDir(env), "ops", "Neue Versionen: haus",
		proposal.Edit{Set: map[string]string{"services/haus/values.yml:IMAGE": bad}}, nil)
	if err != nil {
		t.Fatal(err)
	}
	do("POST", fmt.Sprintf("/inbox/%d/approve", up.ID), nil)
	until(t, "taken back", settled(env, up.ID))
	got, _ := proposal.Get(cli.InboxDir(env), up.ID)
	if body := do("GET", "/inbox", nil); got.Outcome != "rolled-back" || !strings.Contains(body, "zurückgenommen, weil Meross LAN danach nicht mehr funktionierte") {
		t.Fatalf("the card does not say what broke: %+v\n%s", got, body)
	}
	mu.Lock()
	back := running
	mu.Unlock()
	if back != good {
		t.Fatalf("the image before does not run again: %q", back)
	}
	if _, ok := apply.Broken(env.Paths.Home)[bad]; !ok {
		t.Fatal("the image that broke it is not remembered")
	}
	es, _, _ := journal.ReadCounted(env.Paths.Journal, time.Now().Add(-time.Hour))
	if !slices.ContainsFunc(es, func(e journal.Entry) bool {
		return e.Verb == "messung" && e.Result == "red" && strings.Contains(e.Detail, "Rückschritt: Meross LAN (meross_lan) 3 von 3 Entitäten nicht erreichbar")
	}) {
		t.Fatalf("the journal holds no measurement of the step back: %+v", es)
	}
}

func regexpImage(unit string) string {
	for _, l := range strings.Split(unit, "\n") {
		if strings.HasPrefix(l, "Image=") {
			return l
		}
	}
	return ""
}
