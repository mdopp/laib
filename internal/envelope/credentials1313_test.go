package envelope

import (
	"testing"

	"github.com/mdopp/laib/internal/state"
)

// reaches (#1313): a credential is reached by its name, as a container sees
// it; a recursive grep, find's -exec and exec's shell globs count too; a
// word alone only when it looks like a file.
func TestReachesNamesCredentials(t *testing.T) {
	svc := &state.Service{Contract: state.Contract{Credentials: []string{"${DATA_DIR}/a/users.db*", "${DATA_DIR}/a/.storage/auth", "${DATA_DIR}/a/sessions", "${DATA_DIR}/a/certs/*.key"}}}
	for _, c := range []struct {
		verb, what string
		want       bool
	}{
		{"read", "/mnt/data/stacks/a/users.db", true},
		{"read", "/mnt/data/stacks/a/users.db-wal", true},
		{"read", "/mnt/data/stacks/a/config.yml", false},
		{"look", "cat /data/users.db", true},
		{"look", "sha256sum users.db", true},
		{"look", "cat /config/.storage/auth", true},
		{"look", "grep auth /config/home-assistant.log", false},
		{"look", "cat /config/.storage/core.config_entries", false},
		{"look", "ls /data/sessions/x", true},
		{"look", "grep -i sessions /data/log.txt", false},
		{"look", "cat /certs/tls.key", true},
		{"look", "grep -rn x /data", true},
		{"look", "grep -R x /data", true},
		{"look", "grep --recursive x /data", true},
		{"look", "grep -i x /data/log", false},
		{"look", "ls -R /data", false},
		{"look", "-r", false},
		{"look", "grep x -", false},
		{"look", "find /data -name *.yml", false},
		{"look", "find /data -execdir cat {} +", true},
		{"look", "find /data -ok cat {} ;", true},
		{"exec", "sh -c 'cat /data/*.db'", true},
		{"exec", "sh -c \"cat /data/a?b\"", true},
		{"exec", "sh -c cat`/data/users.db`", true},
		{"exec", "rg x /data", true},
		{"exec", "cat /data/rg.txt", false},
		{"look", "egrep -r x /", true},
	} {
		if got := reaches(svc, c.verb, c.what); got != c.want {
			t.Errorf("%s %q: reaches %v, want %v", c.verb, c.what, got, c.want)
		}
	}
	if reaches(&state.Service{}, "look", "cat /data/users.db") {
		t.Error("a service without credentials reached one")
	}
}
