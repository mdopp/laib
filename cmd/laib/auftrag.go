package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"

	"github.com/mdopp/laib/internal/cli"
)

// auftragKanban are the commands of `hermes kanban` laib auftrag uses
// (ADR 0038): its kernel part runs no other.
var auftragKanban = []string{"list", "show", "attachments", "create", "comment", "unblock", "attach", "reassign"}

// auftragHelper runs podman; swapped in tests. It answers stdout, stderr
// and the exit code apart: the image's start may write to either.
var auftragHelper = func(ctx context.Context, args []string) (string, string, int) {
	var out, errOut bytes.Buffer
	cmd := exec.CommandContext(ctx, "podman", args...)
	cmd.Stdout, cmd.Stderr = &out, &errOut
	err := cmd.Run()
	code := cmd.ProcessState.ExitCode()
	if err != nil && code <= 0 {
		code = 1
		errOut.WriteString(err.Error())
	}
	return out.String(), errOut.String(), code
}

// cmdAuftragKern is laib auftrag's kernel part (ADR 0038): laib-haushalt
// checks and words the verb; the board, ${DATA_DIR}/auftragsbrett, is
// Hermes Kanban's, and only the Hermes the Bote pins reads its schema. So
// the kernel runs `hermes kanban --board haus <argv>` in a helper container
// of that image per call: the board mounted, no network, removed after.
// Stdin {"argv": [...], "datei": base64}: argv a command of auftragKanban,
// or cat <a file of the board> (an attachment, answered base64); datei the
// bytes attach reads at /anhang/datei. It answers {code, aus, fehler}.
func cmdAuftragKern(ctx context.Context, env *cliEnv, args []string) int {
	var in struct {
		Argv  []string `json:"argv"`
		Datei []byte   `json:"datei"`
	}
	if err := json.NewDecoder(env.Stdin()).Decode(&in); err != nil || len(args) > 0 || len(in.Argv) == 0 {
		return env.Fail(errors.New(`usage: laib auftrag_kern ({"argv": […], "datei": base64} on stdin)`))
	}
	st, err := cli.LoadState(env)
	if err != nil {
		return env.Fail(err)
	}
	image, brett := "", filepath.Join(st.Box.DataDir, "auftragsbrett")
	for _, n := range st.ServiceNames() {
		if slices.Contains(st.Services[n].Contract.Provides, "bote") {
			image = st.Services[n].Values["HERMES_IMAGE"].Literal
		}
	}
	cat := in.Argv[0] == "cat" && len(in.Argv) == 2 && strings.HasPrefix(in.Argv[1], "/auftragsbrett/") && !strings.Contains(in.Argv[1], "..")
	switch _, err := os.Stat(brett); {
	case !cat && !slices.Contains(auftragKanban, in.Argv[0]):
		return cli.Refused(env, "Das kann das Auftragsbrett nicht: "+in.Argv[0])
	case image == "":
		return cli.Refused(env, "Das Auftragsbrett braucht den Boten: sein Hermes liest das Brett, und auf dieser Box läuft kein Bote.")
	case err != nil:
		return cli.Refused(env, "Das Auftragsbrett ist noch nicht eingerichtet ("+brett+" fehlt): die Werkstatt legt es an (ADR 0038).")
	case len(in.Datei) > 25<<20:
		return cli.Refused(env, "Die Datei ist zu groß: höchstens 25 MB je Anhang.")
	}
	run := []string{"run", "--rm", "--network", "none", "-e", "S6_VERBOSITY=0", "-e", "HERMES_KANBAN_HOME=/auftragsbrett", "-v", brett + ":/auftragsbrett:z"}
	if len(in.Datei) > 0 {
		dir, err := os.MkdirTemp("", "laib-anhang-")
		if err != nil {
			return env.Fail(err)
		}
		defer os.RemoveAll(dir)
		os.Chmod(dir, 0o755) // the image's user reads it
		if err := os.WriteFile(filepath.Join(dir, "datei"), in.Datei, 0o644); err != nil {
			return env.Fail(err)
		}
		run = append(run, "-v", dir+":/anhang:ro,z")
	}
	if cat {
		run = append(run, image, "base64", "-w0", in.Argv[1])
	} else {
		run = append(append(run, image, "kanban", "--board", "haus"), in.Argv...)
	}
	out, errOut, code := auftragHelper(ctx, run)
	if cat { // the image's start may print a line of its own before
		lines := strings.Split(strings.TrimSpace(out), "\n")
		out = strings.TrimSpace(lines[len(lines)-1])
	}
	return cli.Emit(env, map[string]any{"code": code, "aus": out, "fehler": errOut})
}
