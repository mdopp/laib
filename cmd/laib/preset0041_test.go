package main

import (
	"bytes"
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/proposal"
)

// ADR 0041: a new model is one card, not a Laib release. A preset of the
// box is a values.yml key the template's entries describe: a wrong one is
// refused when it is proposed, with the reason in German; a right one is a
// card only a person approves, saying what it is, even for a hand the dial
// would let apply a value itself.
// Ablauf L-165
func TestABoxPresetIsOneCardAndAWrongOneIsRefusedInGerman(t *testing.T) {
	ctx := context.Background()
	env, _ := testBox(t)
	contract := filepath.Join(env.Paths.State, "services", "whoami", "laib.yml")
	b, _ := os.ReadFile(contract)
	os.WriteFile(contract, append(b, []byte(`entries:
  PRESET_:
    name: alias
    label: label
    word: Modell
    note: Die Box lädt die Gewichte im Hintergrund herunter.
    required: [alias, label, repo, file, ctx]
    min: {ctx: 64000}
    fields: {alias: name, label: text, repo: pfad, file: pfad, ctx: zahl, flashAttn: ja/nein|auto}
`)...), 0o644)
	if err := proposal.CommitDirty(ctx, env.Paths.State, "human:test"); err != nil {
		t.Fatal(err)
	}
	env.Actor = "claude"
	set := func(key, value string) (int, string) {
		var errOut bytes.Buffer
		env.ErrOut = &errOut
		code := inbox.Propose(ctx, env, []string{"Qwen 5 zum Testen", "--set", "services/whoami/values.yml:" + key + "=" + value})
		return code, errOut.String()
	}
	for value, want := range map[string]string{
		`{"alias":"qwen5-27b","label":"Qwen 5","repo":"u/Q","file":"q.gguf","ctx":32768}`:                  "ctx ist 32768, mindestens 64000",
		`{"alias":"qwen5-27b","label":"Qwen 5","repo":"u/Q","file":"q.gguf","ctx":98304,"turbo":true}`:     "das Feld turbo kennt die Vorlage nicht",
		`{"alias":"qwen5-27b","label":"Qwen 5","repo":"u/Q","ctx":98304}`:                                  "es fehlt file",
		`{"alias":"qwen5-27b","label":"Qwen 5","repo":"u/Q","file":"../../etc/x","ctx":98304}`:             "file muss pfad sein",
		`{"alias":"qwen5-27b","label":"Qwen 5","repo":"u/Q","file":"q.gguf","ctx":98304,"flashAttn":"ja"}`: "flashAttn muss ja/nein|auto sein",
		`{"alias":"andere","label":"Qwen 5","repo":"u/Q","file":"q.gguf","ctx":98304}`:                     "alias andere gehört unter den Schlüssel PRESET_ANDERE",
		`alias: qwen5-27b`: "ist kein JSON-Objekt",
	} {
		if code, out := set("PRESET_QWEN5_27B", value); code == cli.ExitOK || !strings.Contains(out, want) {
			t.Errorf("%s: exit %d, want the reason %q in:\n%s", value, code, want, out)
		}
	}
	if open, _ := proposal.List(cli.InboxDir(env), true); len(open) != 0 {
		t.Fatalf("a refused preset left a proposal: %+v", open)
	}

	good := `{"alias":"qwen5-27b","label":"Qwen 5 27B (Test)","repo":"unsloth/Qwen5-27B-GGUF","file":"Qwen5-27B-Q4_K_M.gguf","ctx":98304,"flashAttn":true}`
	if code, out := set("PRESET_QWEN5_27B", good); code != cli.ExitOK {
		t.Fatalf("a right preset: exit %d\n%s", code, out)
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	if len(open) != 1 || open[0].Class != "human" || open[0].Status != "open" {
		t.Fatalf("want one open card for a person, not the dial's: %+v", open)
	}
	c := proposal.Card(open[0], "box.test")
	all := func(ls []proposal.Line) (s string) {
		for _, l := range ls {
			s += l.Op + " " + l.Text + "\n"
		}
		return s
	}
	if lines := all(c.Changes); !strings.Contains(lines, "Modell „Qwen 5 27B (Test)“ kommt dazu") || strings.Contains(lines, "{") {
		t.Errorf("the card says what changes in words, the JSON only under Details:\n%s", lines)
	}
	impact := strings.Join(c.Impact, "\n")
	for _, w := range []string{"Die Box lädt die Gewichte im Hintergrund herunter.", "nur auf deinen Tipp"} {
		if !strings.Contains(impact, w) {
			t.Errorf("impact lacks %q:\n%s", w, impact)
		}
	}
	if c.Summary != "Testseite: Modell „Qwen 5 27B (Test)“ kommt dazu" || c.Decider == "" || !strings.Contains(c.Details, "Qwen5-27B-Q4_K_M.gguf") {
		t.Errorf("card: %+v", c)
	}
	if b, _ := json.Marshal(open[0].Changes); !strings.Contains(string(b), `"says"`) {
		t.Errorf("the change keeps its words for the Inbox's JSON: %s", b)
	}
}

// ADR 0041: the Werkstatt's laib sends a JSON value inside the args string;
// \" is a quote inside a word.
func TestSplitArgsKeepsAQuotedJSONValue(t *testing.T) {
	got := mcp.SplitArgs(`"Qwen 5" --set "services/llama/values.yml:PRESET_Q={\"alias\":\"q\",\"label\":\"Q 5 (Test)\"}"`)
	want := []string{"Qwen 5", "--set", `services/llama/values.yml:PRESET_Q={"alias":"q","label":"Q 5 (Test)"}`}
	if strings.Join(got, "\n") != strings.Join(want, "\n") {
		t.Errorf("%q", got)
	}
}

// ADR 0041, owner 2026-12-11: „Und Modell löschen sollte auch noch möglich
// sein.“ A removal is an entry of its own prefix (llama's ENTFERNT_), said
// in the template's words: a person's card, and taking it back says so.
// Ablauf L-169
func TestARemovalEntrySaysItsOwnWordsOnAPersonsCard(t *testing.T) {
	ctx := context.Background()
	env, _ := testBox(t)
	contract := filepath.Join(env.Paths.State, "services", "whoami", "laib.yml")
	b, _ := os.ReadFile(contract)
	os.WriteFile(contract, append(b, []byte(`entries:
  ENTFERNT_:
    name: alias
    label: label
    word: Modell
    says: {dazu: wird von der Box gelöscht, weg: kommt zurück}
    note: Die Box löscht die Gewichte, die kein anderes Modell braucht.
    required: [alias, label]
    fields: {alias: name, label: text}
`)...), 0o644)
	if err := proposal.CommitDirty(ctx, env.Paths.State, "human:test"); err != nil {
		t.Fatal(err)
	}
	env.Actor = "claude"
	var errOut bytes.Buffer
	env.ErrOut = &errOut
	if code := inbox.Propose(ctx, env, []string{"Qwen 4 Q3 löschen", "--set", `services/whoami/values.yml:ENTFERNT_QWEN4_Q3={"alias":"qwen4-q3","label":"Qwen 4 Q3"}`}); code != cli.ExitOK {
		t.Fatalf("exit %d\n%s", code, errOut.String())
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	if len(open) != 1 || open[0].Class != "human" {
		t.Fatalf("want one card for a person: %+v", open)
	}
	c := proposal.Card(open[0], "box.test")
	if c.Summary != "Testseite: Modell „Qwen 4 Q3“ wird von der Box gelöscht" || !strings.Contains(strings.Join(c.Impact, "\n"), "Gewichte, die kein anderes Modell braucht") {
		t.Errorf("card: %q %q", c.Summary, c.Impact)
	}
	if code := inbox.Propose(ctx, env, []string{"x", "--set", `services/whoami/values.yml:ENTFERNT_QWEN4_Q3={"alias":"qwen4-q3"}`}); code == cli.ExitOK || !strings.Contains(errOut.String(), "es fehlt label") {
		t.Errorf("a removal without its label: exit %d\n%s", code, errOut.String())
	}
}
