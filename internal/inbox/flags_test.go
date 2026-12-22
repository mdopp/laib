package inbox

import (
	"context"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/state"
)

// What a proposal answers comes from its flags, each its own: the finding,
// what shows it, how it is undone, an image's note, a source, what it waits
// for (#544, ADR 0034, #1194).
func TestEachFlagOfAProposalLandsInItsPlace(t *testing.T) {
	ctx := context.Background()
	env, _, _, _ := wahlBox(t)
	real := Present
	t.Cleanup(func() { Present = real })
	asked := ""
	Present = func(_ context.Context, _ *cli.Env, _ *state.State, f string) bool { asked = f; return true }
	if code := Propose(ctx, env, []string{"--set", "services/whoami/values.yml:GRUSS=moin", "--probe", "--finding", " health   whoami ", "--evidence", "503", "--undo", "zurück",
		"--note", "whoami/IMAGE=neu  und schnell", "--note", "whoami/LANG=" + strings.Repeat("ü", 400), "--note", "whoami/ZU=" + strings.Repeat("ü", 401), "--source", "https://a.example", "--source", "https://b.example", "--wartet", "version:9.9.9", "Gruß"}); code != cli.ExitOK {
		t.Fatalf("propose: %d", code)
	}
	p := get(t, env, 1)
	if asked != "health whoami" || p.Finding != "health whoami" || p.Evidence != "503" || p.Undo != "zurück" || p.Notes["whoami/IMAGE"] != "neu und schnell" ||
		p.Notes["whoami/LANG"] != strings.Repeat("ü", 400) || p.Notes["whoami/ZU"] != strings.Repeat("ü", 400)+" …" ||
		!slices.Equal(p.Sources, []string{"https://a.example", "https://b.example"}) || !slices.Equal(p.WartetAuf, []string{"version:9.9.9"}) || p.Reason != "Gruß" {
		t.Errorf("asked diag for %q, the card: %+v", asked, p)
	}
	for _, flag := range []string{"--finding", "--note", "--source", "--wartet", "--set", "--path", "--grant"} {
		if code := Propose(ctx, env, []string{"Gruß", flag}); code == cli.ExitOK {
			t.Errorf("%s without its value was taken", flag)
		}
	}
	if code := Propose(ctx, env, []string{"Gruß", "--grant", "bote"}); code == cli.ExitOK {
		t.Error("--grant without its verb was taken")
	}
	if code := Propose(ctx, env, []string{"--set", "services/whoami/values.yml:GRUSS=servus", "--wartet", "irgendwas", "Gruß"}); code == cli.ExitOK {
		t.Error("a wait laib cannot measure was taken")
	}
}
