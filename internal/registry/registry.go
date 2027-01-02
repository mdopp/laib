// Package registry is the templates and images from outside (#309): the
// box.yml registries (sync, the available templates, a template update as
// a proposal) and `laib updates`, the newer releases of every pinned image.
// A box chore: it reads and proposes, it never applies on its own.
package registry

import (
	"cmp"
	"context"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"slices"
	"sort"
	"strings"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
	"github.com/mdopp/laib/templates"
)

func registriesDir(env *cli.Env) string { return filepath.Join(env.Paths.Home, "registries") }

// Sync clones or fetches every box.yml registry into
// /mnt/data/laib/registries/<name> at its ref (#14).
func Sync(ctx context.Context, env *cli.Env, st *state.State) ([]string, error) {
	var lines []string
	for _, r := range st.Box.Registries {
		if r.Name == "" || r.URL == "" {
			return lines, errors.New("box.yml registries: name and url are required")
		}
		ref := cmp.Or(r.Ref, "main")
		dir := filepath.Join(registriesDir(env), r.Name)
		var out string
		var err error
		if _, statErr := os.Stat(filepath.Join(dir, ".git")); statErr != nil {
			os.MkdirAll(registriesDir(env), 0o755)
			out, err = sysd.Run(ctx, "git", "clone", "-q", "--depth", "1", "--branch", ref, r.URL, dir)
		} else {
			if out, err = sysd.Run(ctx, "git", "-C", dir, "fetch", "-q", "--depth", "1", "origin", ref); err == nil {
				out, err = sysd.Run(ctx, "git", "-C", dir, "reset", "-q", "--hard", "FETCH_HEAD")
			}
		}
		if err != nil {
			return lines, fmt.Errorf("registry %s: %s", r.Name, out)
		}
		// #906: path names where the template folders sit; every lookup reads <clone>/templates
		if p := filepath.Clean(r.Path); r.Path != "" && p != "templates" {
			link := filepath.Join(dir, "templates")
			_, missing := os.Stat(filepath.Join(dir, p))
			if fi, err := os.Lstat(link); !filepath.IsLocal(p) || missing != nil || err == nil && fi.Mode()&os.ModeSymlink == 0 {
				return lines, fmt.Errorf("registry %s: path %s is not a folder of the repo, or the repo has its own templates/", r.Name, r.Path)
			}
			os.Remove(link)
			if err := os.Symlink(p, link); err != nil {
				return lines, fmt.Errorf("registry %s: %w", r.Name, err)
			}
		}
		head, _ := sysd.Run(ctx, "git", "-C", dir, "rev-parse", "--short", "HEAD")
		lines = append(lines, r.Name+" @ "+head)
	}
	return lines, nil
}

// Available lists built-ins and every registry template, with the
// registry name ("builtin" for embedded ones).
func Available(env *cli.Env) map[string][]string {
	out := map[string][]string{}
	if entries, err := fs.ReadDir(templates.FS, "."); err == nil {
		for _, e := range entries {
			if e.IsDir() {
				out[e.Name()] = append(out[e.Name()], "builtin")
			}
		}
	}
	regs, _ := filepath.Glob(filepath.Join(registriesDir(env), "*", "templates", "*", "laib.yml"))
	sites, _ := filepath.Glob(filepath.Join(registriesDir(env), "*", "sites", "*", "laib.yml")) // a site is its own folder (#1333)
	for _, p := range append(regs, sites...) {
		parts := strings.Split(filepath.ToSlash(p), "/")
		name, reg := parts[len(parts)-2], parts[len(parts)-4]
		out[name] = append(out[name], reg)
	}
	return out
}

// Update proposes refreshing a service from its template's current
// files; the diff lands in the Inbox like any other proposal.
func Update(ctx context.Context, env *cli.Env, st *state.State, svcName string) int {
	svc, ok := st.Services[svcName]
	if !ok {
		return env.Fail(fmt.Errorf("unknown service %q", svcName))
	}
	tplName := cmp.Or(svc.Contract.Template.Name, svcName)
	tpl, err := inbox.TemplateFS(env, tplName)
	if err != nil {
		return env.Fail(err)
	}
	// one open update per service, whoever filed it: the sync runs after every update (#604), the owner decides it once
	tplDir := "services/" + svcName + "/.template/"
	if open, _ := proposal.List(cli.InboxDir(env), true); slices.ContainsFunc(open, func(o *proposal.Proposal) bool { return strings.Contains(strings.Join(o.Files, " "), tplDir) }) {
		return cli.ExitUsage
	}
	p, err := proposal.CreateFromEdit(ctx, env.Paths.State, cli.InboxDir(env), env.Actor, "template update "+svcName,
		proposal.Edit{Update: &proposal.UpdateService{Name: svcName, From: tplName, Template: tpl}}, inbox.JudgeFor(st, env.Actor))
	if err != nil {
		if errors.Is(err, proposal.ErrInert) {
			inbox.Inert(env, svcName)
		}
		if strings.Contains(err.Error(), "nothing to propose") {
			return cli.ExitUsage // up to date; the caller's loop skips it
		}
		return env.Fail(err)
	}
	inbox.OnCard(env, p)
	cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "propose", Reason: p.Reason, Result: "info", Detail: fmt.Sprintf("#%d %s (%s)", p.ID, strings.Join(p.Files, " "), p.Class)})
	if policy.Auto(st.Policy, p.Class) && len(p.Warnings) == 0 && proposal.Hand(env.Actor) != "human" { // Auto is never true for human or remove; approvals[tier] binds hands, not laib's own delegation
		return inbox.AutoApprove(ctx, env, p)
	}
	if env.JSON {
		return cli.Emit(env, p)
	}
	fmt.Fprintf(env.W(), "Vorschlag #%d: %s aus Template %s aktualisieren (%s)\n", p.ID, svcName, tplName, strings.Join(p.Files, ", "))
	return cli.ExitOK
}

func SortedKeys(m map[string][]string) []string {
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	return keys
}
