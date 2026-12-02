package apply

import (
	"encoding/base64"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/secrets"
)

// laib#1021, ADR 0031: the household's calendar account was haus. The box's
// Müllabfuhr was stored for it (journal 2026-10-24, „subscribe
// haus/muellabfuhr“) and never written again, so converge rewrites it to
// homes once, before it renders: stored, one journal line; a second run
// writes nothing, and the address and the other subscriptions stay.
func TestAHausSubscriptionIsRewrittenToHomesOnce(t *testing.T) {
	home := t.TempDir()
	paths := boxfs.Paths{Home: home, State: filepath.Join(home, "state"), Journal: filepath.Join(home, "journal"), Key: filepath.Join(home, "age.key")}
	paths.Secrets = filepath.Join(paths.State, "secrets.age")
	os.MkdirAll(paths.State, 0o755)
	if _, err := secrets.EnsureKey(paths.Key); err != nil {
		t.Fatal(err)
	}
	stored := `[{"person":"haus","name":"muellabfuhr","kind":"abo","title":"Müllabfuhr","url":"https://example.org/abfuhr.ics","since":"2026-10-24T00:57:01Z"},{"person":"anna","name":"verein","kind":"abo","url":"https://example.org/v.ics"}]`
	sec := map[string]string{"KALENDER_ABOS": base64.RawURLEncoding.EncodeToString([]byte(stored)), "OTHER": "x"}
	if err := secrets.Save(paths.Secrets, paths.Key, sec); err != nil {
		t.Fatal(err)
	}
	env := &cli.Env{Paths: paths, Actor: "laib"}
	for range 2 {
		sec, _ = secrets.Load(paths.Secrets, paths.Key)
		hausAbos1021(env, sec)
	}
	onDisk, _ := secrets.Load(paths.Secrets, paths.Key)
	raw, _ := base64.RawURLEncoding.DecodeString(onDisk["KALENDER_ABOS"])
	if s := string(raw); strings.Contains(s, `"haus"`) || !strings.Contains(s, `"person":"homes"`) || !strings.Contains(s, "abfuhr.ics") || !strings.Contains(s, `"person":"anna"`) || onDisk["OTHER"] != "x" {
		t.Fatalf("stored: %s, %v", s, onDisk["OTHER"])
	}
	if sec["KALENDER_ABOS"] != onDisk["KALENDER_ABOS"] {
		t.Error("the caller's map renders what is stored")
	}
	var lines []string
	es, _, _ := journal.ReadCounted(paths.Journal, time.Now().Add(-time.Hour))
	for _, e := range es {
		lines = append(lines, e.Result+" "+e.Detail)
	}
	if len(lines) != 1 || lines[0] != "info Abos von haus auf homes umgeschrieben (#1021)" {
		t.Errorf("one journal line: %q", lines)
	}
}
