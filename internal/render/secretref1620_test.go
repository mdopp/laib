package render

import (
	"regexp"
	"testing"
)

// laib#1620: a unit that names a podman secret no template declares fails at
// start („no such secret“). Every shipped template, rendered with every
// declared secret set: each Secret= line of every unit names a podman secret
// the same render creates. (The box's failure of 2026-12-19 was no such
// line: it was the old Werkstatt container, still running with pi's secret
// after apply had removed it; internal/apply's
// TestASecretAChangedUnitDropsGoesAfterTheRestart holds that.)
func TestEveryRenderedSecretLineNamesADeclaredSecret(t *testing.T) {
	st := shippedBox(t)
	secrets := map[string]string{}
	for _, s := range SecretNames(st) {
		secrets[s.Name] = "fake-" + s.Name
	}
	out, err := Render(st, secrets)
	if err != nil {
		t.Fatal(err)
	}
	podman := PodmanSecrets(st, secrets)
	line := regexp.MustCompile(`(?m)^Secret=([^,\s]+)`)
	seen := 0
	for file, text := range out {
		for _, m := range line.FindAllStringSubmatch(text, -1) {
			seen++
			if _, ok := podman[m[1]]; !ok {
				t.Errorf("%s names the podman secret %s, which no template declares", file, m[1])
			}
		}
	}
	if seen < 20 {
		t.Fatalf("only %d Secret= lines in the shipped box: this test would see nothing", seen)
	}
}
