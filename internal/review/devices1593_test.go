package review

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// laib#1593: a port that devices reach past the drop, and a port of theirs
// redirected to it, is the owner's decision like a port opened to the LAN:
// the card says it; an unchanged one says nothing.
func TestReviewSaysWhenDevicesReachAPortAndTheirPortIsRedirected(t *testing.T) {
	g := filepath.Join("..", "..", "testdata", "golden", "basic", "state")
	base, changed := copyTree(t, g), copyTree(t, g)
	b, err := os.ReadFile(filepath.Join(g, "services", "whoami", "laib.yml"))
	if err != nil {
		t.Fatal(err)
	}
	c := strings.Replace(string(b), "{port: 8080, lan: false}", "{port: 8080, lan: false, from: 443, devices: ROBOT_IP}", 1)
	write(t, changed, filepath.Join("services", "whoami", "laib.yml"), c, 0o644)
	v, _ := os.ReadFile(filepath.Join(g, "services", "whoami", "values.yml"))
	write(t, changed, filepath.Join("services", "whoami", "values.yml"), string(v)+"ROBOT_IP: 192.168.178.201\n", 0o644)
	want := "öffnet Port 8080 von whoami für die Geräte 192.168.178.201 und leitet deren Port 443 dorthin"
	if r := Dirs(base, changed); !strings.Contains(strings.Join(r.Human, "\n"), want) {
		t.Errorf("the card does not say %q: %q", want, r.Human)
	}
	if r := Dirs(changed, changed); strings.Contains(strings.Join(r.Human, "\n"), "für die Geräte") {
		t.Errorf("an unchanged port is said again: %q", r.Human)
	}
	// #1605: one more address in values.yml alone opens the port for one more device
	more := copyTree(t, changed)
	write(t, more, filepath.Join("services", "whoami", "values.yml"), string(v)+"ROBOT_IP: 192.168.178.201 192.168.178.50\n", 0o644)
	if r := Dirs(changed, more); !strings.Contains(strings.Join(r.Human, "\n"), "für die Geräte 192.168.178.201, 192.168.178.50") {
		t.Errorf("a new address opened the port without a word: %q", r.Human)
	}
}
