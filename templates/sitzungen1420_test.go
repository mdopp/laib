package templates

import (
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

// 2026-12-07: werkstatt-sitzungen.service ran while the Werkstatt restarted,
// failed, and its red brought the Operator's „laib restart werkstatt“, whose
// restart failed the next run — a loop all day. The unit's script runs here
// against a fake systemctl and podman: a container that is not running, or
// restarts under the exec, is tried again and then left unmeasured (exit 0);
// a container that runs and cannot measure still fails the unit.
func sitzungenScript(t *testing.T) string {
	t.Helper()
	b, err := os.ReadFile(filepath.Join("werkstatt", "werkstatt-sitzungen.service"))
	if err != nil {
		t.Fatal(err)
	}
	unit := strings.ReplaceAll(string(b), "\\\n", "\n")
	m := regexp.MustCompile(`(?s)ExecStart=/bin/sh -c '(.*?)'\n`).FindStringSubmatch(unit)
	if m == nil {
		t.Fatal("no ExecStart=/bin/sh -c '…' in werkstatt-sitzungen.service")
	}
	return strings.ReplaceAll(m[1], "$$", "$") // systemd's escape
}

// box is a fake: active says whether werkstatt.service runs, id its
// InvocationID; podman run n does what podman.<n> says (a line of shell),
// else exits with rc; a sleep with wake set starts the Werkstatt.
func sitzungenRun(t *testing.T, files map[string]string) (int, string, int) {
	t.Helper()
	dir := t.TempDir()
	write := func(name, s string, mode os.FileMode) {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(s), mode); err != nil {
			t.Fatal(err)
		}
	}
	defaults := map[string]string{"active": "yes", "id": "a1", "rc": "0", "n": "0"}
	for k, v := range defaults {
		write(k, v, 0o644)
	}
	for k, v := range files {
		write(k, v, 0o644)
	}
	write("systemctl", `#!/bin/sh
D=$(dirname "$0")
case "$*" in
*is-active*) [ "$(cat "$D/active")" = yes ];;
*InvocationID*) cat "$D/id";;
*) exit 2;;
esac
`, 0o755)
	write("podman", `#!/bin/sh
D=$(dirname "$0")
n=$(( $(cat "$D/n") + 1 )); echo $n > "$D/n"
[ "$*" = "exec --user dev -e HOME=/home/dev systemd-werkstatt werkstatt-sitzungen stand" ] || { echo "argv $*"; exit 99; }
[ -f "$D/podman.$n" ] && . "$D/podman.$n"
exit $(cat "$D/rc")
`, 0o755)
	write("sleep", `#!/bin/sh
D=$(dirname "$0")
echo x >> "$D/slept"
[ -f "$D/wake" ] && [ "$(wc -l < "$D/slept")" -ge "$(cat "$D/wake")" ] && echo yes > "$D/active"
exit 0
`, 0o755)
	script := strings.ReplaceAll(sitzungenScript(t), "/usr/bin/podman", filepath.Join(dir, "podman"))
	cmd := exec.Command("/bin/sh", "-c", script)
	cmd.Env = append(os.Environ(), "PATH="+dir+":"+os.Getenv("PATH"))
	out, _ := cmd.CombinedOutput()
	n, _ := os.ReadFile(filepath.Join(dir, "n"))
	calls := 0
	for _, c := range strings.TrimSpace(string(n)) {
		calls = calls*10 + int(c-'0')
	}
	return cmd.ProcessState.ExitCode(), string(out), calls
}

func TestTheSessionsMeasurementWaitsForARestartingWerkstatt(t *testing.T) {
	for _, c := range []struct {
		name  string
		files map[string]string
		code  int
		calls int
		says  string
	}{
		{"it runs and measures", nil, 0, 1, ""},
		// the side that must stay red: up, same container, the measurement fails
		{"it runs and cannot measure", map[string]string{"rc": "3"}, 3, 1, ""},
		{"it is down the whole time", map[string]string{"active": "no"}, 0, 0, "nicht gemessen (unbekannt)"},
		{"it starts after two waits", map[string]string{"active": "no", "wake": "2"}, 0, 1, "Messung 2 wartet"},
		{"it restarts under the exec", map[string]string{"podman.1": "echo b2 > \"$D/id\"; exit 137"}, 0, 2, "Messung 1 wartet"},
		{"it stops under the exec", map[string]string{"podman.1": "echo no > \"$D/active\"; exit 255", "wake": "3"}, 0, 2, "Messung 3 wartet"},
		{"it stops for good under the exec", map[string]string{"podman.1": "echo no > \"$D/active\"; exit 255"}, 0, 1, "nicht gemessen"},
	} {
		t.Run(c.name, func(t *testing.T) {
			code, out, calls := sitzungenRun(t, c.files)
			if code != c.code || calls != c.calls || !strings.Contains(out, c.says) {
				t.Fatalf("exit %d after %d measurements, want %d after %d; out %q (want %q)", code, calls, c.code, c.calls, out, c.says)
			}
		})
	}
}
