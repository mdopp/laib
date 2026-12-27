package main

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"os"
	"slices"
	"sort"
	"strings"
	"time"

	"github.com/mdopp/laib/internal/apply"
	"github.com/mdopp/laib/internal/aufgaben"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/secrets"
	"github.com/mdopp/laib/internal/state"
)

// cmdSecret: `laib secret set <NAME>` reads the value from stdin (one line)
// so it never lands in a shell history; `laib secret list` prints names only.
func cmdSecret(ctx context.Context, env *cliEnv, args []string) int {
	if len(args) == 0 {
		return env.Fail(errors.New("usage: laib secret set <NAME> (value on stdin) | list | rotate <NAME> | zurueck <NAME> | weg <NAME>"))
	}
	st, err := cli.LoadState(env)
	if err != nil {
		return env.Fail(err)
	}
	sec, err := secrets.Load(env.Paths.Secrets, env.Paths.Key)
	if err != nil {
		return env.Fail(err)
	}
	switch args[0] {
	case "list":
		names := make([]string, 0, len(sec))
		for n := range sec {
			names = append(names, n)
		}
		sort.Strings(names)
		if env.JSON {
			return cli.Emit(env, names)
		}
		for _, n := range names {
			fmt.Fprintln(env.W(), n)
		}
		return cli.ExitOK
	case "set":
		if len(args) != 2 {
			return env.Fail(errors.New("usage: laib secret set <NAME>"))
		}
		if !policy.Allowed(st.Policy, proposal.Hand(env.Actor), "apply") {
			return cli.Refused(env, env.Actor+" may not set secrets")
		}
		line, _ := bufio.NewReader(os.Stdin).ReadString('\n')
		val := strings.TrimRight(line, "\r\n")
		if val == "" {
			return env.Fail(errors.New("empty value on stdin"))
		}
		if _, err := secrets.EnsureKey(env.Paths.Key); err != nil {
			return env.Fail(err)
		}
		sec[args[1]] = val
		if err := secrets.Save(env.Paths.Secrets, env.Paths.Key, sec); err != nil {
			return env.Fail(err)
		}
		journal.Append(env.Paths.Journal, journal.Entry{Actor: env.Actor, Verb: "secret", Result: "info", Detail: "set " + args[1]})
		fmt.Fprintln(env.W(), "gesetzt:", args[1])
		return cli.ExitOK
	case "rotate":
		// #17: a new value, applied to every service that references it, so
		// the post-deploy hooks re-seed the apps. Humans only.
		if len(args) != 2 {
			return env.Fail(errors.New("usage: laib secret rotate <NAME>"))
		}
		if proposal.Hand(env.Actor) != "human" {
			return cli.Refused(env, "only a human rotates secrets")
		}
		name := args[1]
		if _, ok := sec[name]; !ok {
			return env.Fail(fmt.Errorf("no secret %s", name))
		}
		owned, bound, inApp := secretDecl(st, name)
		if !owned {
			return env.Fail(fmt.Errorf("%s is external: obtain a new value and use `laib secret set`", name))
		}
		if bound && !inApp { // nothing changes: the old value keeps working (#353)
			return env.Fail(fmt.Errorf("%s is bound to its app's data: the app reads it only when it creates its data, so a new value here locks it out. Change it inside the app first (its admin page, or ALTER ROLE for a database), then `laib secret set %s` with that same value and `laib apply`", name, name))
		}
		why := "secret rotate " + name
		set := func(v string) ([]string, int) { // #665: a data-bound one through its hook, inside the app
			if bound {
				return apply.RotateInApp(ctx, env, st, name, v, why)
			}
			return apply.SetSecret(ctx, env, st, name, v, why)
		}
		old, value := sec[name], secrets.Generate()
		touched, code := set(value)
		now, _ := secrets.Load(env.Paths.Secrets, env.Paths.Key)
		switch {
		case code != cli.ExitOK && now[name] != old: // #665: red after the change rotates back, once
			fmt.Fprintf(env.Errw(), "laib: %s nach der Rotation rot (%s): zurück auf den alten Wert\n", name, strings.Join(touched, ", "))
			why = "secret rotate " + name + ": zurück"
			if _, c := set(old); c != cli.ExitOK {
				fmt.Fprintf(env.Errw(), "laib: auch zurück rot: laib diag, laib logs %s\n", strings.Join(touched, " "))
			}
			return code
		case code != cli.ExitOK:
			fmt.Fprintf(env.Errw(), "laib: %s nicht rotiert, der alte Wert gilt weiter: laib logs %s\n", name, strings.Join(touched, " "))
			return code
		}
		fmt.Fprintf(env.W(), "rotiert: %s · betroffen: %s\n", name, strings.Join(touched, ", "))
		deviceTask(ctx, env, st, name)
		return code
	case "weg":
		return secretWeg(ctx, env, st, args)
	case "zurueck":
		// #665: the value before the last rotation, from the state repo's
		// history, for a secret devices still hold. Humans only.
		if len(args) != 2 {
			return env.Fail(errors.New("usage: laib secret zurueck <NAME>"))
		}
		if proposal.Hand(env.Actor) != "human" {
			return cli.Refused(env, "only a human puts a secret back")
		}
		name := args[1]
		if _, bound, _ := secretDecl(st, name); bound {
			return env.Fail(fmt.Errorf("%s is bound to its app's data: a rotation that went red went back already; otherwise change it in the App and `laib secret set %s`", name, name))
		}
		enc, err := proposal.Before(ctx, env.Paths.State, "secrets.age", "secret rotate "+name)
		was := map[string]string{}
		if err == nil && enc != nil {
			was, err = secrets.Decrypt(enc, env.Paths.Key)
		}
		if err != nil {
			return env.Fail(err)
		}
		if was[name] == "" {
			return env.Fail(fmt.Errorf("%s: keine Rotation im State-Repo, kein alter Wert", name))
		}
		touched, code := apply.SetSecret(ctx, env, st, name, was[name], "secret zurück "+name)
		fmt.Fprintf(env.W(), "zurück: %s hat wieder den Wert vor der Rotation · betroffen: %s\n", name, strings.Join(touched, ", "))
		return code
	}
	return env.Fail(fmt.Errorf("unknown secret subcommand %q", args[0]))
}

// secretDecl: what a secret's own declarations say. An external one is a
// consumer's (#665: music-assistant's of media's JELLYFIN_ADMIN_PASSWORD);
// a secret only consumers name is not laib's to change.
func secretDecl(st *state.State, name string) (owned, bound, inApp bool) {
	for _, d := range render.SecretNames(st) {
		if d.Name == name && !d.External {
			owned, bound, inApp = true, bound || d.DataBound, inApp || d.Rotate
		}
	}
	return owned, bound, inApp
}

// deviceTask (owner 2026-12-11): a secret devices hold, rotated, leaves a
// Box-Aufgabe open until a person has carried the new value to them and
// ticks it off; it covers diag's finding meanwhile. One already open for
// it (fertig_wenn "secret <service>") stays the one.
func deviceTask(ctx context.Context, env *cliEnv, st *state.State, name string) {
	svc, d, _ := inbox.Rotatable(st, name)
	if !d.Devices {
		return
	}
	befund, where := "secret "+svc, "die Geräte im Heimnetz, die es kennen"
	if d.Login != nil && d.Login.Note != "" {
		where += " (" + d.Login.Note + ")"
	}
	err := aufgaben.Update(ctx, st.Dir, "laib", func(list []aufgaben.Aufgabe) ([]aufgaben.Aufgabe, string, error) {
		if slices.ContainsFunc(list, func(a aufgaben.Aufgabe) bool { return a.Open() && a.FertigWenn == befund }) {
			return list, "", nil
		}
		list, a, rejected := aufgaben.Add(list, aufgaben.Aufgabe{Titel: "Neues Passwort " + name + " in den Geräten eintragen", FertigWenn: befund, Weg: &aufgaben.Weg{Laib: true},
			Warum: "Die Box hat " + name + " erneuert. Trag das neue in " + where + " ein; du liest es an der Box mit laib recovery-sheet ab. Hak die Aufgabe ab, wenn alle wieder drin sind."}, "laib", time.Now())
		if rejected != nil { // a person said no to this subject (Ablauf L-220): not asked again
			return list, "", nil
		}
		return list, fmt.Sprintf("aufgabe add #%d: %s erneuert, Geräte nachtragen", a.ID, name), nil
	})
	if err != nil {
		fmt.Fprintf(env.Errw(), "laib: die Box-Aufgabe für die Geräte fehlt: %s\n", err)
	}
}

// secretWeg (owner 2026-12-18): a secret nothing reads leaves secrets.age
// (a removed service's took a value along that masked a word in every
// log). Humans only; a hand files it as a card, laib propose --weg.
func secretWeg(ctx context.Context, env *cliEnv, st *state.State, args []string) int {
	if len(args) != 2 {
		return env.Fail(errors.New("usage: laib secret weg <NAME>"))
	}
	if proposal.Hand(env.Actor) != "human" {
		return cli.Refused(env, "only a human drops a secret")
	}
	unlock, code := apply.TakeLock(env, st, "secret")
	if code != cli.ExitOK {
		return code
	}
	defer unlock()
	sec, err := secrets.Load(env.Paths.Secrets, env.Paths.Key)
	if err == nil {
		err = inbox.Droppable(ctx, env.Paths.State, st, sec, args[1])
	}
	if delete(sec, args[1]); err == nil {
		err = secrets.Save(env.Paths.Secrets, env.Paths.Key, sec)
	}
	if err == nil {
		err = proposal.CommitSecrets(ctx, env.Paths.State, "secret weg "+args[1])
	}
	if err != nil {
		return env.Fail(err)
	}
	journal.Append(env.Paths.Journal, journal.Entry{Actor: env.Actor, Verb: "secret", Result: "info", Detail: "weg " + args[1]})
	fmt.Fprintln(env.W(), "gelöscht:", args[1])
	return cli.ExitOK
}
