package render

import (
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

// The blast radius of a taken-over program (#1166): every container a
// template ships is held (all capabilities dropped but those it names, no
// new privileges, a limit on its processes), or it stands in this list. The
// list only shrinks: a unit that is held now must leave it, a new one that
// is not does not get in. (The host network and labelling off have theirs in
// templates/hostnet.yml.)
var unheld = map[string][]string{
	"the image's own init or a database changes users at its start, proven by no test yet": {
		"beets", "bote-signal", "immich-db", "immich-redis", "mosquitto", "paperless", "paperless-db", "paperless-redis",
		"reitti", "reitti-db", "reitti-redis", "reitti-tiles", "scan-mqtt"},
	"our own image or Hermes, no test starts the unit": {
		"archiv", "bote-automat", "bote-brett", "bote-directory", "bote-hermes", "bote-notify", "frage", "homes-qmd"},
	"no test starts it with its data":  {"frage-searx", "immich", "immich-ml", "vaultwarden"},
	"a person or an agent works in it": {"werkstatt", "werkstatt-claudelane"},
	"the demo":                         {"whoami"},
	"the box's own network, a device or the GPU": {
		"adguard", "druck", "esphome", "file-share-samba", "file-share-samba-members", "file-share-syncthing", "home-assistant", "home-assistant-matter",
		"home-assistant-zwave", "llama", "llama-embed", "music-assistant", "scan", "stimme-piper", "stimme-wakes", "stimme-openwakeword", "stimme-whisper"},
}

func TestContainersAreHeldAndTheExceptionsOnlyShrink(t *testing.T) {
	units, _ := filepath.Glob("../../templates/*/*.container")
	if len(units) < 40 {
		t.Fatalf("only %d units found", len(units))
	}
	var want, got []string
	for _, names := range unheld {
		want = append(want, names...)
	}
	for _, f := range units {
		b, err := os.ReadFile(f)
		if err != nil {
			t.Fatal(err)
		}
		has := func(line string) bool { return strings.Contains(strings.ToLower(string(b)), "\n"+line) }
		if !has("dropcapability=all\n") || !has("nonewprivileges=true\n") || !has("pidslimit=") {
			got = append(got, strings.TrimSuffix(filepath.Base(f), ".container"))
		}
	}
	slices.Sort(want)
	slices.Sort(got)
	for _, u := range got {
		if !slices.Contains(want, u) {
			t.Errorf("%s is not held: DropCapability=all (AddCapability= what it needs), NoNewPrivileges=true, PidsLimit=", u)
		}
	}
	for _, u := range want {
		if !slices.Contains(got, u) {
			t.Errorf("%s is held now, or gone: take it off the list", u)
		}
	}
}
