package review

import (
	"slices"
	"strings"
	"testing"
)

// A value goes without a person only where the template leaves it free and
// the new one is plain text (Ablauf L-201); what a container runs, whose
// secret it gets and where its log goes is a person's call in any case.
func TestOnlyAFreePlainValueGoesWithoutAPerson(t *testing.T) {
	const laib, values, unit = "services/whoami/laib.yml", "services/whoami/values.yml", "services/whoami/whoami.container"
	base := copyTree(t, golden)
	edit(t, base, values, "PUBLIC_URL:", "ANDERS: a\nPUBLIC_URL:")
	edit(t, base, unit, "[Container]\n", "[Container]\nEnvironment=GRUSS=${GRUSS}\nEnvironment=ANDERS=${ANDERS}\nExec=--port 80\n")
	edit(t, base, values, "ANDERS:", "GRUSS: moin\nANDERS:")
	for _, c := range []struct{ name, file, old, new, want string }{
		{"free", values, "GRUSS: moin", "GRUSS: Guten Tag, ihr (alle)", ""},
		{"free, emptied", values, "GRUSS: moin", "GRUSS:", ""},
		{"not free", values, "ANDERS: a", "ANDERS: b", "die Einstellung ANDERS von whoami"},
		{"not free, gone", unit, "Environment=ANDERS=${ANDERS}\n", "", ""},
		{"new", values, "ANDERS: a", "ANDERS: a\nNEU: b", "die Einstellung NEU von whoami"},
		{"free, a second assignment", values, "GRUSS: moin", "GRUSS: moin ANDERS=b", "die Einstellung GRUSS von whoami"},
		{"free, an option", values, "GRUSS: moin", "GRUSS: moin --port 81", "die Einstellung GRUSS von whoami"},
		{"free, a specifier", values, "GRUSS: moin", "GRUSS: \"%h\"", "die Einstellung GRUSS von whoami"},
		{"free, a secret", values, "GRUSS: moin", "GRUSS: !secret WHOAMI_TOKEN", "die Einstellung GRUSS von whoami"},
		{"more of them free", laib, "free: [PUBLIC_URL, GRUSS]", "free: [PUBLIC_URL, GRUSS, ANDERS]", "welche Einstellungen von whoami ohne dich gehen"},
		{"its command", unit, "Exec=--port 80", "Exec=--port 81", "Exec=--port 81"},
		{"its entrypoint", unit, "Exec=", "Entrypoint=/bin/sh\nExec=", "Entrypoint=/bin/sh"},
		{"its health command", unit, "Exec=", "HealthCmd=true\nExec=", "HealthCmd=true"},
		{"where its log goes", unit, "Exec=", "LogOpt=path=/x\nExec=", "LogOpt=path=/x"},
		{"another's secret", unit, "Exec=", "Secret=laib.auth.auth-lldap.X,type=env,target=X\nExec=", "Secret=laib.auth.auth-lldap.X"},
		{"its own secret", unit, "Exec=", "Environment=ZWEI=${TOKEN}\nExec=", ""},
	} {
		t.Run(c.name, func(t *testing.T) {
			d := copyTree(t, base)
			edit(t, d, c.file, c.old, c.new)
			r := Dirs(base, d)
			got := slices.Concat(r.Human, r.Settings)
			if c.want == "" && len(got) > 0 || c.want != "" && (len(got) != 1 || !strings.Contains(got[0], c.want)) {
				t.Errorf("a person's reasons: %q, want %q", got, c.want)
			}
		})
	}
}
