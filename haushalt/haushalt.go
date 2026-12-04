// Package haushalt is the program laib-haushalt (ADR 0026, #598): the
// household verbs that read what the door hands over, leave an order for a
// service, file a proposal, tell one person something or file a wish —
// scan, net geraete, tell, zuhause, person signal (#677), wish (#797),
// module (#1036), automat (homes ADR 0004 §3) and messen (homes ADR 0006), and since #1234 person invite and pending, calendar and
// aufgabe, whose one write the kernel's part does on the door's Auftrag; an
// image's changelog is laib-updater's (ADR 0035). It runs in its own
// container (ADR 0027): the kernel checks hand, tier and verb, then hands
// each call over HTTP on 127.0.0.1 with the caller's actor, the verb's
// ceiling and the facts the verbs need. A proposal goes back to laib over
// MCP with the program's own token, the haushalt hand's, which only
// proposes. It imports nothing of the kernel and reads none of its files.
package haushalt

import (
	"bytes"
	"context"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strings"
)

// Exit codes, as the kernel's (docs/INTERFACE.md).
const (
	exitOK      = 0
	exitRefused = 3
)

// Call is one verb the door hands over (cmd/laib/door.go doorCall).
type Call struct {
	Argv    []string     `json:"argv"`
	JSON    bool         `json:"json"`
	Actor   string       `json:"actor"`
	Ceiling string       `json:"ceiling"`
	LanIP   string       `json:"lanIp"`
	TZ      string       `json:"tz,omitempty"`      // box.yml timezone (#1234)
	Auftrag string       `json:"auftrag,omitempty"` // the way to the verb's kernel part, as the caller (#1234)
	Stdin   string       `json:"stdin,omitempty"`   // laib calendar subscribe's address, one line (#1234)
	Person  string       `json:"person,omitempty"`  // box.yml notify.person: whom laib automat sends its code to (laib#1284)
	LaibURL string       `json:"laib,omitempty"`    // https://<laib's host>, laib auftrag's links to the Inbox (ADR 0038)
	Scan    *ScanService `json:"scan,omitempty"`
	Zuhause *Zuhause     `json:"zuhause,omitempty"` // box.yml zuhause, for laib zuhause (#677)
	Intake  *Intake      `json:"intake,omitempty"`  // box.yml intake, for laib wish (#797)
}

// ScanService is the service that provides scan, as laib reads it from its state:
// its status file's content (nil while it wrote none) and its orders
// folder, mounted into this container at the same path ("" without a
// status file: not set up).
type ScanService struct {
	Name   string  `json:"name"`
	Status *string `json:"status"`
	Orders string  `json:"orders"`
}

// Laib is the way back as the haushalt hand, under a ceiling: a proposal,
// a Box-Aufgabe for the admins (the Bote's wish, #883; Homes' wish for a
// module, #1038), or a read of one of laib's tools into out (the
// Box-Aufgaben and the Inbox, for laib wish stand, #1038).
type Laib interface {
	Propose(ctx context.Context, ceiling string, args ...string) (id int, class string, err error)
	Aufgabe(ctx context.Context, ceiling string, args ...string) (id int, err error)
	Read(ctx context.Context, ceiling, tool string, out any, args ...string) error
	// Kern: a verb's kernel part, on the door's Auftrag, as the caller (#1234)
	Kern(ctx context.Context, auftrag, tool, stdin string, out any, args ...string) error
}

// Env is one call's world.
type Env struct {
	Call
	Laib   Laib
	Bote   Bote   // tell's way to a person (#676)
	GitHub GitHub // wish's way to the intake (#797)
	Homes  Homes  // messen's way to the phones (homes ADR 0006)
	Out    io.Writer
	Err    io.Writer
	// Journal gets one line per entry; the kernel writes each as the caller
	Journal io.Writer
}

// Run is one verb: scan …, net geraete …, tell …, zuhause …, person_* …, calendar …, aufgabe …, wish …, module …, automat …, messen … or auftrag ….
func Run(ctx context.Context, env *Env, args []string) int {
	switch {
	case len(args) > 0 && args[0] == "scan":
		return Scan(ctx, env, args[1:])
	case len(args) > 1 && args[0] == "net" && args[1] == "geraete":
		return NetDevices(env, args[2:])
	case len(args) > 0 && args[0] == "tell":
		return Tell(ctx, env, args[1:])
	case len(args) > 0 && args[0] == "zuhause":
		return cmdZuhause(ctx, env, args[1:])
	case len(args) > 0 && args[0] == "person_signal":
		return cmdPersonSignal(ctx, env, args[1:])
	case len(args) > 0 && args[0] == "person_invite":
		return cmdPersonInvite(ctx, env, args[1:])
	case len(args) > 0 && args[0] == "person_pending":
		return cmdPersonPending(ctx, env, args[1:])
	case len(args) > 0 && args[0] == "calendar":
		return cmdCalendar(ctx, env, args[1:])
	case len(args) > 0 && args[0] == "aufgabe":
		return cmdAufgabe(ctx, env, args[1:])
	case len(args) > 0 && args[0] == "wish":
		return Wish(ctx, env, args[1:])
	case len(args) > 0 && args[0] == "module":
		return cmdModule(ctx, env, args[1:])
	case len(args) > 0 && args[0] == "automat":
		return cmdAutomat(ctx, env, args[1:])
	case len(args) > 0 && args[0] == "messen":
		return cmdMessen(ctx, env, args[1:])
	case len(args) > 0 && args[0] == "auftrag":
		return cmdAuftrag(ctx, env, args[1:])
	}
	return env.fail(errors.New("usage: scan … | net geraete … | tell … | zuhause … | person_signal|person_invite|person_pending … | calendar … | aufgabe … | wish … | module … | automat … | messen … | auftrag … (the kernel serves them as laib scan, laib net geraete, laib tell, laib zuhause, laib person …, laib calendar, laib aufgabe, laib wish, laib module, laib automat, laib messen, laib auftrag)"))
}

// Handler serves the door: POST /call with the door's key, GET /health.
func Handler(key string, laib Laib, bote Bote, gh GitHub, homes Homes) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) {
		json.NewEncoder(w).Encode(map[string]string{"haushalt": "bereit"})
	})
	mux.HandleFunc("POST /call", func(w http.ResponseWriter, r *http.Request) {
		tok, _ := strings.CutPrefix(r.Header.Get("Authorization"), "Bearer ")
		if key == "" || subtle.ConstantTimeCompare([]byte(tok), []byte(key)) != 1 {
			http.Error(w, "unauthorized: only laib's verb door calls laib-haushalt", http.StatusUnauthorized)
			return
		}
		var c Call // up to 40 MiB: laib auftrag haenge-an's 25 MB, base64 (ADR 0038)
		if err := json.NewDecoder(io.LimitReader(r.Body, 40<<20)).Decode(&c); err != nil {
			http.Error(w, err.Error(), http.StatusBadRequest)
			return
		}
		var out, errb, jr bytes.Buffer
		code := Run(r.Context(), &Env{Call: c, Laib: laib, Bote: bote, GitHub: gh, Homes: homes, Out: &out, Err: &errb, Journal: &jr}, c.Argv)
		lines := []json.RawMessage{}
		for _, l := range bytes.Split(bytes.TrimSpace(jr.Bytes()), []byte("\n")) {
			if json.Valid(l) {
				lines = append(lines, l)
			}
		}
		json.NewEncoder(w).Encode(map[string]any{"out": out.String(), "err": errb.String(), "code": code, "journal": lines})
	})
	return mux
}

func (e *Env) fail(err error) int {
	fmt.Fprintln(e.Err, "laib:", strings.TrimSpace(err.Error()))
	return 1
}

// kernFailed: the kernel part said no; its sentence is the verb's (#1234).
func (e *Env) kernFailed(err error) int {
	return e.refused(strings.TrimSpace(strings.TrimPrefix(strings.TrimSpace(err.Error()), "laib:")))
}

func (e *Env) stdin() io.Reader { return strings.NewReader(e.Stdin) }

func (e *Env) refused(msg string) int {
	fmt.Fprintln(e.Err, "laib:", msg)
	return exitRefused
}

func (e *Env) emit(v any) int {
	enc := json.NewEncoder(e.Out)
	enc.SetIndent("", "  ")
	if err := enc.Encode(v); err != nil {
		return e.fail(err)
	}
	return exitOK
}

// journal hands one line to the kernel; it sets actor and verb itself.
func (e *Env) journal(service, reason, detail string) { e.journalAs("info", service, reason, detail) }

func (e *Env) journalAs(result, service, reason, detail string) {
	if e.Journal != nil {
		b, _ := json.Marshal(map[string]string{"service": service, "reason": reason, "result": result, "detail": detail})
		e.Journal.Write(append(b, '\n'))
	}
}
