package diag

import (
	"context"
	"fmt"
	"os"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/sysd"
)

// 2026-12-07: werkstatt-sitzungen.service failed once while the Werkstatt
// restarted, and stayed failed while the container measured itself every
// five minutes: laib showed it red as „Werkstatt läuft nicht“, offered
// „laib restart werkstatt“, and that restart failed the next run, all day. A
// failed check is a measurement that failed, not the service down:
//   - a report newer than the failure supersedes it: nothing, failed state cleared;
//   - within CheckGrace of the last report: gelb, measured again, no restart;
//   - past it, or never measured: red, the service's restart;
//   - an unknown failure time never lets an old report win.
//
// Ablauf L-153
func TestAFailedCheckIsMeasuredAgainBeforeItRestartsAnything(t *testing.T) {
	now := time.Now()
	for _, c := range []struct {
		name     string
		at       time.Duration // the report's age; 0: no report
		failed   string        // InactiveEnterTimestamp as systemctl shows it
		sev      string
		reset    bool
		measured bool
	}{
		{"superseded by the container's own pass", 1 * time.Minute, fmt.Sprintf("@%d", now.Add(-3*time.Minute).Unix()), "", true, false},
		{"failed after a fresh report", 2 * time.Minute, fmt.Sprintf("@%d", now.Add(-1*time.Minute).Unix()), "gelb", false, true},
		{"unmeasured past the grace", 7 * time.Minute, fmt.Sprintf("@%d", now.Add(-1*time.Minute).Unix()), "rot", false, false},
		{"never measured", 0, fmt.Sprintf("@%d", now.Add(-1*time.Minute).Unix()), "rot", false, false},
		{"failure time unknown, fresh report", 1 * time.Minute, "", "gelb", false, true},
	} {
		t.Run(c.name, func(t *testing.T) {
			st, svc, p := statusBox(t, "ha-check.service")
			if c.at > 0 {
				os.WriteFile(p, []byte(`{"at":"`+now.Add(-c.at).UTC().Format(time.RFC3339)+`","detail":"2 von 2 erreichbar"}`), 0o644)
			}
			var calls []string
			real := sysd.Run
			t.Cleanup(func() { sysd.Run = real })
			sysd.Run = func(_ context.Context, name string, args ...string) (string, error) {
				calls = append(calls, strings.Join(args, " "))
				switch {
				case slices.Contains(args, "is-active"):
					return "failed", nil
				case slices.Contains(args, "show"):
					return c.failed, nil
				}
				return "", nil
			}
			rep := ReadStatus(st, svc)
			if got := CheckFailed(context.Background(), svc, rep, now); got != c.sev {
				t.Fatalf("CheckFailed = %q, want %q", got, c.sev)
			}
			all := strings.Join(calls, "\n")
			if reset := strings.Contains(all, "reset-failed ha-check.service"); reset != c.reset {
				t.Errorf("reset-failed %v, want %v: %v", reset, c.reset, calls)
			}
			if measured := strings.Contains(all, "start --no-block ha-check.service"); measured != c.measured {
				t.Errorf("measured again %v, want %v: %v", measured, c.measured, calls)
			}
			f := checkFinding(context.Background(), svc, rep)
			switch {
			case c.sev == "" && f != nil:
				t.Fatalf("superseded, yet a finding: %+v", f)
			case c.sev == "gelb" && (f == nil || f.Severity != "gelb" || f.Repair != nil || f.Probe != "messung"):
				t.Fatalf("within the grace: gelb, no repair: %+v", f)
			case c.sev == "rot" && (f == nil || f.Severity != "rot" || !slices.Equal(f.Repair, []string{"restart", "ha"})):
				t.Fatalf("past the grace: red with the restart: %+v", f)
			}
		})
	}
	// a check that did not fail is nothing, and is not run
	st, svc, _ := statusBox(t, "ha-check.service")
	real := sysd.Run
	t.Cleanup(func() { sysd.Run = real })
	sysd.Run = func(_ context.Context, name string, args ...string) (string, error) { return "inactive", nil }
	if got := CheckFailed(context.Background(), svc, ReadStatus(st, svc), now); got != "" {
		t.Fatalf("an inactive check is no finding: %q", got)
	}
}
