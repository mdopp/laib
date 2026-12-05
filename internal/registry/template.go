package registry

import (
	"context"
	"errors"
	"fmt"
	"path/filepath"
	"strings"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/proposal"
)

// TemplateCmd is laib template, tier read for lint and list; sync and update reach the net and
// file proposals the dial may apply itself, so they need the propose tier (#1367).
func TemplateCmd(ctx context.Context, env *cli.Env, args []string) int {
	if len(args) == 0 || args[0] != "list" && len(args) < 2 && args[0] != "sync" {
		return env.Fail(errors.New("usage: laib template lint <dir> | list | sync [--propose] | update <service>"))
	}
	if args[0] == "lint" { // over MCP only a registry's clone: the shell lints any folder, a hand no host folder (#1367)
		root, _ := filepath.EvalSymlinks(registriesDir(env))
		if dir, err := filepath.EvalSymlinks(args[1]); env.MCP && (err != nil || root == "" || !strings.HasPrefix(dir, root+string(filepath.Separator))) {
			return cli.Refused(env, "laib template lint über MCP prüft nur einen Ordner unter "+registriesDir(env)+"; einen anderen Ordner prüft laib template lint in der Werkstatt oder an der Shell")
		}
		return LintTemplate(env, args[1])
	}
	st, err := cli.LoadState(env)
	if err != nil {
		return env.Fail(err)
	}
	if (args[0] == "sync" || args[0] == "update") && !policy.Allowed(st.Policy, proposal.Hand(env.Actor), "propose") {
		return cli.Refused(env, env.Actor+" darf laib template "+args[0]+" nicht (Stufe propose): es holt die Register aus dem Netz und schlägt Updates vor")
	}
	switch args[0] {
	case "list":
		avail := Available(env)
		if env.JSON {
			return cli.Emit(env, map[string]any{"available": avail, "installed": st.ServiceNames()})
		}
		fmt.Fprintln(env.W(), "installiert:")
		for _, name := range st.ServiceNames() {
			t := st.Services[name].Contract.Template
			fmt.Fprintf(env.W(), "  %-20s %s/%s v%d\n", name, t.Registry, t.Name, t.Version)
		}
		fmt.Fprintln(env.W(), "verfügbar:")
		for _, name := range SortedKeys(avail) {
			fmt.Fprintf(env.W(), "  %-20s %s\n", name, strings.Join(avail[name], ", "))
		}
		return cli.ExitOK
	case "sync":
		lines, err := Sync(ctx, env, st)
		for _, l := range lines {
			fmt.Fprintln(env.W(), "registry:", l)
		}
		if err != nil {
			return env.Fail(err)
		}
		journal.Append(env.Paths.Journal, journal.Entry{Actor: env.Actor, Verb: "template", Result: "info", Detail: "sync " + strings.Join(lines, "; ")})
		if len(args) > 1 && args[1] == "--propose" {
			// Every installed service whose template changed gets an update
			// proposal; the dial decides whether laib applies it itself.
			code := cli.ExitOK
			for _, name := range st.ServiceNames() {
				if c := Update(ctx, env, st, name); c != cli.ExitOK && c != cli.ExitUsage {
					code = c
				}
			}
			return code
		}
		return cli.ExitOK
	case "update":
		// #906: the registries first, so a template fix on main needs no timer; offline the last clone or the built-in stays
		if _, err := Sync(ctx, env, st); err != nil {
			fmt.Fprintln(env.Errw(), "registry:", err)
		}
		return Update(ctx, env, st, args[1])
	}
	return env.Fail(fmt.Errorf("unknown template subcommand %q", args[0]))
}
