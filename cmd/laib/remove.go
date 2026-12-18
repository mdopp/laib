package main

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/mdopp/laib/internal/apply"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/envelope"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

// cmdRemove takes a service out of the state and off the box: its units are
// stopped, its folder leaves the state repo (a commit — `laib rollback`
// brings it back), the apply removes the rendered files. Data paths stay:
// deleting data is the human's own, separate act, and Laib says where it is.
func cmdRemove(ctx context.Context, env *cliEnv, args []string) int {
	if len(args) != 1 {
		return env.Fail(errors.New("usage: laib remove <service>"))
	}
	name := args[0]
	st, svc, err := envelope.LoadSvc(env, name)
	if err != nil {
		return env.Fail(err)
	}
	// nobody may need it (#50): a dependant left behind makes the state
	// unloadable, and the refusal comes before anything is stopped or deleted
	for _, other := range st.ServiceNames() {
		for _, dep := range st.Services[other].Contract.After {
			if dep == name {
				return env.Fail(fmt.Errorf("%s braucht %s (after:) — erst dort entfernen", other, name))
			}
		}
	}
	for role, holder := range map[string]string{"proxy": st.Box.Roles.Proxy, "sso": st.Box.Roles.SSO, "identity": st.Box.Roles.Identity, "dns": st.Box.Roles.DNS, "model": st.Box.Roles.Model} {
		if holder == name {
			return env.Fail(fmt.Errorf("%s holds the %s role: point box.yml roles.%s elsewhere first", name, role, role))
		}
	}
	unlock, code := apply.TakeLock(env, st, "remove")
	if code != cli.ExitOK {
		return code
	}
	defer unlock()
	for _, unit := range svc.UnitNames() {
		sysd.Stop(ctx, unit)
		sysd.ResetFailed(ctx, unit) // its file goes: a failed unit would stay listed as failed (#551)
	}
	kept := state.DataPaths(st, svc)
	if err := os.RemoveAll(filepath.Join(env.Paths.State, "services", name)); err != nil {
		return env.Fail(err)
	}
	// the service's Quadlet folder and its rendered files go with it: plan only
	// scans folders of services the state still has (an unknown folder is
	// "unmanaged", never deleted on its own)
	os.RemoveAll(filepath.Join(env.Paths.Quadlet, name))
	os.RemoveAll(filepath.Join(env.Paths.Render, name))
	st2, err := cli.LoadState(env)
	if err != nil {
		return env.Fail(fmt.Errorf("state without %s does not load: %w (git checkout -- services/%s restores it)", name, err, name))
	}
	if err := inbox.DropGone(ctx, env, st, "remove "+name); err != nil { // owner 2026-12-18: its secrets go with it
		return env.Fail(err)
	}
	code = apply.ApplyHeld(ctx, env, st2, "", "remove "+name)
	if len(kept) > 0 {
		fmt.Fprintf(env.W(), "Daten bleiben: %s  (löschen ist dein Schritt; laib rollback holt den Dienst zurück; gesichert nur, wenn box.yml backup.keep sie nennt)\n", strings.Join(kept, ", "))
	}
	return code
}
