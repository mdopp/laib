package state

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// A value is one line: with a line break or another control character it
// would go on as a line of its own in a unit or a hook's environment.
func TestAValueIsOneLineOfText(t *testing.T) {
	for text, bad := range map[string]bool{
		`GRUSS: "moin, ihr"`:      false,
		`GRUSS: ""`:               false,
		"GRUSS: >-\n  moin\n  du": false, // folded: one line
		"GRUSS: |-\n  a\n  b":     true,
		`GRUSS: "a\rb"`:           true,
		`GRUSS: "a\tb"`:           true,
		`"GRU\nSS": a`:            true,
		`GRUSS: !secret "A\nB"`:   true,
	} {
		dir := filepath.Join(t.TempDir(), "whoami")
		os.MkdirAll(dir, 0o755)
		os.WriteFile(filepath.Join(dir, "laib.yml"), []byte("name: whoami\n"), 0o644)
		os.WriteFile(filepath.Join(dir, "values.yml"), []byte(text+"\n"), 0o644)
		_, err := loadService(dir)
		if got := err != nil && strings.Contains(err.Error(), "not one line"); got != bad {
			t.Errorf("%s: %v", text, err)
		}
	}
}
