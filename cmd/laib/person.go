package main

import (
	"cmp"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/mdopp/laib/internal/apply"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/secrets"
	"github.com/mdopp/laib/internal/state"
)

// personTool is the identity template's tool (templates/auth/person.py,
// #360): it knows LLDAP and Authelia; laib runs it in the hooks image with
// that service's secrets. laib-haushalt serves laib person invite and
// pending (#1234); these are their kernel parts, the account and the read
// that need LLDAP's admin password, which the door never hands over.
const personTool = "person.py"

// inviteArgs: the six words, joined by NUL, checked before the tool with LLDAP's
// admin password (#1364): the tool's login pattern, names without control
// characters (NUL is one), an email without blanks, none read as an option.
var inviteArgs = regexp.MustCompile(`^[a-z0-9][a-z0-9._-]{0,31}\x00[^-\p{C}][^\p{C}]{0,63}\x00([^-\p{C}][^\p{C}]{0,63})?\x00[^-@\s\p{Z}\p{C}][^@\s\p{Z}\p{C}]{0,63}@[^@\s\p{Z}\p{C}]{1,190}\.[^@\s\p{Z}\p{C}]{1,63}\x00(family|admins|-)\x00[01]$`)

// runPerson runs service's tool ("": the identity service's) and decodes
// its last output line; a refusal is the tool's German sentence.
func runPerson(ctx context.Context, env *cliEnv, service, tool string, v any, args ...string) error {
	st, err := cli.LoadState(env)
	if err != nil {
		return err
	}
	svc := st.Services[cmp.Or(service, st.Box.Roles.Identity)]
	if svc == nil {
		return errors.New("kein Identitätsdienst (box.yml roles.identity): Personen lädt erst auth ein")
	}
	if _, err := os.Stat(svc.Dir + "/" + tool); err != nil {
		return fmt.Errorf("%s kann keine Personen einladen (kein %s; laib template update %s)", svc.Name, tool, svc.Name)
	}
	sec, err := secrets.Load(env.Paths.Secrets, env.Paths.Key)
	if err != nil {
		return err
	}
	out, runErr := apply.RunTool(ctx, st, svc, env.Paths, sec, tool, args...)
	lines := strings.Split(strings.TrimSpace(out), "\n")
	last := lines[len(lines)-1]
	var refusal struct{ Error string }
	if json.Unmarshal([]byte(last), &refusal) == nil && refusal.Error != "" {
		return errors.New(refusal.Error)
	}
	if err := json.Unmarshal([]byte(last), v); err != nil {
		return fmt.Errorf("%s: keine Antwort (%v): %s", tool, runErr, last)
	}
	return nil
}

// cmdPersonInviteKern: `<user> <first> <last> <email> <family|admins|-> <0|1>`,
// the LLDAP user without a password, or with 1 its link again; the tool's
// answer as it gave it. Admins are invited by a human only, whoever asks
// laib-haushalt: the caller is the Auftrag's.
func cmdPersonInviteKern(ctx context.Context, env *cliEnv, args []string) int {
	if len(args) != 6 || !inviteArgs.MatchString(strings.Join(args, "\x00")) {
		return cli.Refused(env, "Login, Name oder E-Mail lassen sich so nicht einladen: Login aus a-z, 0-9, . _ - (höchstens 32), Namen ohne Steuerzeichen (höchstens 64), eine E-Mail ohne Leerzeichen")
	}
	if args[4] == "admins" && !policy.IsHuman(proposal.Hand(env.Actor)) {
		return cli.Refused(env, "Admins lädt nur ein Mensch an der Konsole ein (laib person invite "+args[0]+" … --group admins): ein Admin-Zugang ist mehr als ein neuer Bewohner")
	}
	st, err := cli.LoadState(env)
	if err != nil {
		return env.Fail(err)
	}
	var inv map[string]any
	if err := runPerson(ctx, env, "", personTool, &inv, append([]string{"invite"}, args...)...); err != nil {
		return env.Fail(err)
	}
	what := map[string]string{"0": "invite", "1": "resend"}[args[5]]
	cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "person", Service: st.Box.Roles.Identity, Result: "info", Detail: fmt.Sprintf("%s %s (mailed %v)", what, args[0], inv["mailed"] == true)})
	return cli.Emit(env, inv)
}

// cmdPersonPendingKern: the invited without a password yet, as the tool lists them.
func cmdPersonPendingKern(ctx context.Context, env *cliEnv, _ []string) int {
	var rows []map[string]any
	if err := runPerson(ctx, env, "", personTool, &rows, "pending"); err != nil {
		return env.Fail(err)
	}
	if rows == nil {
		rows = []map[string]any{}
	}
	return cli.Emit(env, rows)
}

// cmdPersonRemoveKern: `<user>`, what laib-haushalt's card runs once a human
// approved it (owner 2026-12-29): the account goes, then the zugang.py of
// each service with sign-ins of its own ends the person's. Again is harmless.
func cmdPersonRemoveKern(ctx context.Context, env *cliEnv, args []string) int {
	st, err := cli.LoadState(env)
	if err != nil {
		return env.Fail(err)
	}
	var weg struct{ Email, Name string }
	if err := runPerson(ctx, env, "", personTool, &weg, append([]string{"remove"}, args...)...); err != nil {
		return env.Fail(err)
	}
	gone, code := st.Box.People[args[0]] != nil, cli.ExitOK
	if gone { // only now the Bote forgets the number: a refused removal keeps it (#1766)
		box := filepath.Join(env.Paths.State, "box.yml")
		b, err := os.ReadFile(box)
		if err == nil {
			b, err = state.WithPath(b, "box.yml", "people."+args[0], nil)
		}
		if err == nil {
			err = os.WriteFile(box, b, 0o644)
		}
		if err = errors.Join(err, proposal.CommitPath(ctx, env.Paths.State, "box.yml", "the access of "+args[0]+" ended", env.Actor)); err != nil {
			return env.Fail(err)
		}
	}
	var rot []string
	for _, name := range st.ServiceNames() {
		if _, err := os.Stat(st.Services[name].Dir + "/zugang.py"); err == nil && runPerson(ctx, env, name, "zugang.py", &map[string]any{}, args[0], weg.Email, weg.Name) != nil {
			rot = append(rot, proposal.Title(name))
		}
	}
	if gone {
		code = cmdApply(ctx, env, []string{"--reason", "Zugang von " + args[0] + " beendet"})
	}
	if len(rot) > 0 {
		return env.Fail(fmt.Errorf("Das Konto ist weg, aber noch angemeldet bei: %s. Den Zugang noch einmal beenden", strings.Join(rot, ", ")))
	}
	return code
}

// personArgs: `laib person invite|pending|signal|remove …` is the verb person_invite,
// person_pending or person_signal, the names the MCP tools carry (laib_person_invite).
func personArgs(rest []string) []string {
	if len(rest) > 1 && rest[0] == "person" {
		return append([]string{"person_" + rest[1]}, rest[2:]...)
	}
	return rest
}
