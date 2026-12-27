package haushalt

import (
	"cmp"
	"context"
	"errors"
	"fmt"
	"slices"
	"strings"
	"time"
)

// GitHub is this program's way to a new page's pull request (pr.go, #1332):
// the API and PR_BOT_TOKEN, which merges or closes it on the owner's decision.
type GitHub struct{ API, Bot string }

// Wish: `laib wish [--von <login>] "<was das Haus braucht>"` (#56, #797) is a
// Box-Aufgabe for the admins, from whichever hand (#883, #1361: no ticket on
// GitHub any more). Homes' wish for a module (--modul, #1038) is one too, and
// `wish stand` answers its state. The Operator's wish waits for the admin as
// a proposal, in the kernel (ADR 0023 §6).
func Wish(ctx context.Context, env *Env, args []string) int {
	switch {
	case len(args) > 0 && args[0] == "stand":
		return wishStand(ctx, env, args[1:])
	case slices.Contains(args, "--modul"):
		return modulWish(ctx, env, args)
	}
	return aufgabeWish(ctx, env, args)
}

// aufgabeWish is the task, „Wunsch aus dem Boten: …“ from the Bote (owner
// 2026-10-28), with who asked as its von: the family's words stay in the
// house and the owner decides what goes on to the Werkstatt, as with the
// Bote's escalation (#863). laib writes the task.
func aufgabeWish(ctx context.Context, env *Env, args []string) int {
	by, who := env.Actor, cmp.Or(map[string]string{"claude": "Claude in der Werkstatt"}[env.Actor], "eine Person")
	if len(args) > 1 && args[0] == "--von" {
		by, who, args = env.Actor+":"+args[1], args[1], args[2:]
	}
	text := strings.Join(strings.Fields(strings.Join(args, " ")), " ")
	if text == "" {
		return env.fail(errors.New(`usage: laib wish [--von <login>] "<was das Haus braucht>"`))
	}
	first, titel, weg := headline(text), "Wunsch: ", ""
	if hand, _, _ := strings.Cut(env.Actor, ":"); hand == "bote" {
		titel, weg = "Wunsch aus dem Boten: ", "über den Boten "
	}
	warum := text + " — " + who + " hat sich das " + weg + "gewünscht, " + time.Now().Format("02.01.2006 15:04") + ". Du entscheidest, ob daraus ein Auftrag für die Werkstatt wird."
	id, err := env.Laib.Aufgabe(ctx, env.Ceiling, "add", titel+first, "--warum", warum, "--fuer", "admins", "--weg", "laib", "--erinnern", time.Now().AddDate(0, 0, 7).Format(time.DateOnly), "--von", by)
	if err != nil {
		env.journalAs("red", "", first, err.Error())
		return env.fail(err)
	}
	msg := fmt.Sprintf("Der Wunsch liegt beim Admin als Box-Aufgabe #%d; er entscheidet, was daraus wird.", id)
	env.journal("", first, fmt.Sprintf("Box-Aufgabe #%d für die Admins", id))
	return env.answer(map[string]any{"aufgabe": id, "message": msg})
}

// headline is a wish's title: its first sentence, cut after 70 runes.
func headline(text string) string {
	if i := strings.IndexAny(text, ".\n"); i > 0 {
		text = text[:i]
	}
	if r := []rune(text); len(r) > 70 {
		return string(r[:70]) + "…"
	}
	return text
}
