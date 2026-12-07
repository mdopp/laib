package pages

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

// 2026-12-07: werkstatt-sitzungen.service failed once while the Werkstatt
// restarted and stayed failed while the container measured itself, so the
// status page was red and laib updates --now refused („laib ist nicht grün“).
// The page reads a failed check as diag does: superseded by a newer report it
// is no red, within CheckGrace gelb, past it red.
// Ablauf L-153
func TestTheStatusPageReadsAFailedCheckAsDiagDoes(t *testing.T) {
	for _, c := range []struct {
		name   string
		at     time.Duration // the report's age
		failed time.Duration // the failed run's age
		want   string
	}{
		{"superseded", time.Minute, 3 * time.Minute, "grün"},
		{"within the grace", 2 * time.Minute, time.Minute, "gelb"},
		{"past the grace", 7 * time.Minute, time.Minute, "rot"},
	} {
		t.Run(c.name, func(t *testing.T) {
			env := fixture856(t)
			dir := filepath.Join(env.Paths.State, "services", "usage-metrics")
			os.WriteFile(filepath.Join(dir, "usage-metrics-check.service"), []byte("[Unit]\nDescription=check\n\n[Service]\nType=oneshot\nExecStart=/bin/true\n"), 0o644)
			yml, _ := os.ReadFile(filepath.Join(dir, "laib.yml"))
			os.WriteFile(filepath.Join(dir, "laib.yml"), append(yml, []byte("status:\n  file: ${DATA_DIR}/usage-metrics/s.json\n  check: usage-metrics-check.service\n  stale: 15m\n")...), 0o644)
			box := filepath.Join(env.Paths.State, "box.yml")
			b, _ := os.ReadFile(box)
			os.WriteFile(box, bytes.Replace(b, []byte("dataDir: /mnt/data/stacks"), []byte("dataDir: "+t.TempDir()), 1), 0o644)
			st, err := cli.LoadState(env)
			if err != nil {
				t.Fatal(err)
			}
			p := state.StatusPath(st, st.Services["usage-metrics"])
			os.MkdirAll(filepath.Dir(p), 0o755)
			now := time.Now()
			os.WriteFile(p, []byte(`{"at":"`+now.Add(-c.at).UTC().Format(time.RFC3339)+`","detail":"gezählt"}`), 0o644)
			real := sysd.Run
			t.Cleanup(func() { sysd.Run = real })
			sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
				switch {
				case name == "systemctl" && slices.Contains(args, "is-active") && slices.Contains(args, "usage-metrics-check.service"):
					return "failed", nil
				case name == "systemctl" && slices.Contains(args, "InactiveEnterTimestamp"):
					return fmt.Sprintf("@%d", now.Add(-c.failed).Unix()), nil
				case name == "systemctl" && (slices.Contains(args, "reset-failed") || slices.Contains(args, "start")):
					return "", nil
				}
				return real(ctx, name, args...)
			}
			var out bytes.Buffer
			if code := Status(context.Background(), &cli.Env{Paths: env.Paths, JSON: true, Out: &out}, nil); code != cli.ExitOK {
				t.Fatalf("laib status --json: exit %d", code)
			}
			var status struct {
				Services []ServiceStatus `json:"services"`
			}
			json.Unmarshal(out.Bytes(), &status)
			i := slices.IndexFunc(status.Services, func(s ServiceStatus) bool { return s.Name == "usage-metrics" })
			if i < 0 || status.Services[i].State != c.want {
				t.Fatalf("usage-metrics is %+v, want %s", status.Services[max(i, 0)], c.want)
			}
		})
	}
}
