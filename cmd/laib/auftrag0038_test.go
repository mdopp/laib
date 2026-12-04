package main

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/proposal"
)

const hermesTestImage = "docker.io/nousresearch/hermes-agent:v0.22.2@sha256:36099926da316742423544e055d4734777105ffe6341873af5459b957d0c2919"

// withBote puts a Bote with its pinned Hermes into the state and the board's folder on the data disk.
func withBote(t *testing.T, env *cliEnv, data string, brett bool) {
	t.Helper()
	svc := filepath.Join(env.Paths.State, "services", "bote")
	os.MkdirAll(svc, 0o755)
	os.WriteFile(filepath.Join(svc, "laib.yml"), []byte("name: bote\nprovides: [bote]\n"), 0o644)
	os.WriteFile(filepath.Join(svc, "values.yml"), []byte("HERMES_IMAGE: "+hermesTestImage+"\n"), 0o644)
	os.WriteFile(filepath.Join(svc, "bote-hermes.container"), []byte("[Container]\nImage=${HERMES_IMAGE}\n"), 0o644)
	if err := proposal.CommitDirty(context.Background(), env.Paths.State, "human:test"); err != nil {
		t.Fatal(err)
	}
	if brett {
		os.MkdirAll(filepath.Join(data, "auftragsbrett"), 0o755)
	}
}

// fakePodman is podman running `hermes kanban` in the helper (v0.22.2's
// answers): it records each run and answers from the board in memory.
func fakePodman(t *testing.T, runs *[][]string, datei *[]string) {
	t.Helper()
	real := auftragHelper
	t.Cleanup(func() { auftragHelper = real })
	auftragHelper = func(_ context.Context, args []string) (string, string, int) {
		*runs = append(*runs, args)
		for j, a := range args { // the file attach reads, while the helper runs
			if dir, ok := strings.CutSuffix(append(args, "")[j+1], ":/anhang:ro,z"); a == "-v" && ok {
				b, _ := os.ReadFile(filepath.Join(dir, "datei"))
				*datei = append(*datei, string(b))
			}
		}
		kanban := args[slices.Index(args, hermesTestImage)+1:]
		switch {
		case kanban[0] == "base64":
			return "[stage2] ready\n" + base64.StdEncoding.EncodeToString([]byte("%PDF")) + "\n", "", 0
		case slices.Contains(kanban, "list"):
			return "[stage2] ready\n" + `[{"id": "t_a1", "title": "Weltraumspiel", "status": "running", "assignee": "qwen", "created_at": 1796371200}]` + "\n", "s6-rc: info: service legacy-cont-init successfully started\n", 0
		case slices.Contains(kanban, "attach"):
			return "Attached plan.pdf to t_a1 (attachment 3, 4 bytes)\n", "", 0
		}
		return "", "no such task: " + kanban[len(kanban)-1], 1
	}
}

// Ablauf L-91 (ADR 0038): Homes' hand reaches the Auftragsbrett through
// laib's door — laib-haushalt words it, the kernel's part runs hermes
// kanban in a helper container of the Bote's pinned image with the board
// mounted and no network — and gets the contract's JSON; a refusal is a
// sentence; laib_auftrag_kern is no tool of its own.
func TestHomesReachesTheAuftragsbrettThroughTheDoor(t *testing.T) {
	env, data := testBox(t)
	withBote(t, env, data, true)
	var runs [][]string
	var datei []string
	fakePodman(t, &runs, &datei)
	withHaushalt(t, env)
	st, err := cli.LoadState(env)
	if err != nil {
		t.Fatal(err)
	}
	tools := func(hand string) (auftrag, kern bool) {
		for _, tl := range mcp.Tools(st, hand) {
			auftrag, kern = auftrag || tl["name"] == "laib_auftrag", kern || tl["name"] == "laib_auftrag_kern"
		}
		return
	}
	if a, k := tools("homes"); !a || k {
		t.Fatalf("homes' tools: laib_auftrag %v, laib_auftrag_kern %v", a, k)
	}
	if a, _ := tools("resident"); a {
		t.Fatal("a resident's hand sees the board")
	}
	out, code := mcp.Call(context.Background(), env, st, "homes", "laib_auftrag", map[string]any{"action": "liste"})
	var liste struct {
		Karten []map[string]any `json:"karten"`
	}
	if json.Unmarshal([]byte(out), &liste) != nil || code != cli.ExitOK || len(liste.Karten) != 1 || liste.Karten[0]["stand"] != "laeuft" || liste.Karten[0]["arbeiter"] != "qwen" {
		t.Fatalf("liste: exit %d: %s", code, out)
	}
	want := []string{"run", "--rm", "--network", "none", "-e", "S6_VERBOSITY=0", "-e", "HERMES_KANBAN_HOME=/auftragsbrett", "-v", filepath.Join(data, "auftragsbrett") + ":/auftragsbrett:z", hermesTestImage, "kanban", "--board", "haus", "list", "--json"}
	if !slices.Equal(runs[0], want) {
		t.Fatalf("the helper ran\n%v\nwant\n%v", runs[0], want)
	}
	pdf := base64.StdEncoding.EncodeToString([]byte("%PDF"))
	out, code = mcp.Call(context.Background(), env, st, "homes", "laib_auftrag", map[string]any{"action": "haenge-an", "id": "t_a1", "name": "plan.pdf", "typ": "application/pdf", "stdin": pdf})
	if code != cli.ExitOK || !strings.Contains(out, `"id": "3"`) || !slices.Equal(datei, []string{"%PDF"}) {
		t.Fatalf("haenge-an: exit %d: %s; the helper read %q", code, out, datei)
	}
	if r := runs[len(runs)-1]; !slices.Contains(r, "/anhang/datei") || !slices.Contains(r, "--author=du") {
		t.Fatalf("attach ran as %v", r)
	}
	out, code = mcp.Call(context.Background(), env, st, "homes", "laib_auftrag", map[string]any{"action": "zeige", "id": "t_zz"})
	if code == cli.ExitOK || !strings.Contains(out, `"fehler"`) || !strings.Contains(out, "lade die Liste neu") || strings.Contains(out, "no such task") {
		t.Fatalf("an unknown card: exit %d: %s", code, out)
	}
	if out, code := mcp.Call(context.Background(), env, st, "homes", "laib_auftrag_kern", map[string]any{"args": "", "stdin": `{"argv": ["list"]}`}); code == cli.ExitOK || !strings.Contains(out, "Auftrag der Tür") {
		t.Fatalf("the kernel part answered without the door's Auftrag: exit %d: %s", code, out)
	}
}

// The kernel part runs only the board's commands, reads only the board's
// files, and says in words why the board is not there.
func TestAuftragKernRunsOnlyTheBoard(t *testing.T) {
	env, data := testBox(t)
	var runs [][]string
	var datei []string
	fakePodman(t, &runs, &datei)
	kern := func(stdin string) (string, int) {
		var out strings.Builder
		e := *env
		e.Out, e.ErrOut, e.In, e.JSON = &out, &out, strings.NewReader(stdin), true
		code := cmdAuftragKern(context.Background(), &e, nil)
		return out.String(), code
	}
	if out, code := kern(`{"argv": ["list"]}`); code != cli.ExitRefused || !strings.Contains(out, "kein Bote") {
		t.Fatalf("without a Bote: exit %d: %s", code, out)
	}
	withBote(t, env, data, false)
	if out, code := kern(`{"argv": ["list"]}`); code != cli.ExitRefused || !strings.Contains(out, "noch nicht eingerichtet") {
		t.Fatalf("without the board's folder: exit %d: %s", code, out)
	}
	withBote(t, env, data, true)
	for _, bad := range []string{`{"argv": ["gc"]}`, `{"argv": ["boards", "rm", "haus"]}`, `{"argv": ["cat", "/etc/passwd"]}`, `{"argv": ["cat", "/auftragsbrett/../etc/passwd"]}`, `{"argv": ["cat"]}`, `{"argv": []}`} {
		if out, code := kern(bad); code == cli.ExitOK {
			t.Errorf("%s ran: %s", bad, out)
		}
	}
	if len(runs) != 0 {
		t.Fatalf("the helper ran for a refused call: %v", runs)
	}
	out, code := kern(`{"argv": ["cat", "/auftragsbrett/kanban/boards/haus/attachments/t_a1/plan.pdf"]}`)
	var r map[string]any
	if json.Unmarshal([]byte(out), &r) != nil || code != cli.ExitOK || r["aus"] != base64.StdEncoding.EncodeToString([]byte("%PDF")) {
		t.Fatalf("cat: exit %d: %s", code, out)
	}
	if got := runs[0][len(runs[0])-4:]; !slices.Equal(got, []string{hermesTestImage, "base64", "-w0", "/auftragsbrett/kanban/boards/haus/attachments/t_a1/plan.pdf"}) {
		t.Fatalf("cat ran as %v", got)
	}
}
