package haushalt

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"
)

// Homes is Homes' /intern/messen as laib renders it into this program's
// unit (homes ADR 0006): its address on the host and the bearer only
// laib-haushalt holds (HOMES_MESSEN_TOKEN); both empty without Homes.
type Homes struct {
	URL, Token string
}

// messArten are the kinds a phone measures (homes ADR 0006 §2), nothing else.
var messArten = []string{"ping", "tcp", "dns", "mdns", "http", "ipp", "netinfo"}

// messWer is a person's login or a device's id; messZiel one name, address or URL — no list, range or wildcard.
var (
	messWer  = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.@-]{0,63}$`)
	messZiel = regexp.MustCompile(`^[A-Za-z0-9_\[][^\s,*]{0,999}$`)
)

// messung is what Homes answers about one request.
type messung struct {
	ID           string          `json:"id"`
	Status       string          `json:"status"`
	Geraet       string          `json:"geraet,omitempty"`
	Beschreibung string          `json:"beschreibung"`
	Ergebnis     json.RawMessage `json:"ergebnis,omitempty"`
	Grund        string          `json:"grund,omitempty"`
}

// messWarten is how long one read of Homes holds; messDanach how long the
// phone has for its result after the person's yes (Homes' own minute).
var (
	messWarten = 55 * time.Second
	messDanach = 70 * time.Second
)

// cmdMessen: `laib messen <person-oder-geraet> <art> [<ziel>] [--port N]
// [--tls] [--kopf] [--zeit 10m]` (homes ADR 0006, owner 2026-12-03): one
// measurement from one phone, after its person's yes there. Only the
// Werkstatt (claude) and a human at Laib's shell ask (§4). It files the
// request with Homes, waits up to --zeit for the yes and a minute for the
// result, and answers {id, an, status, beschreibung, geraet, ergebnis,
// message}; exit 0 only when the phone measured. The journal keeps the
// request and its one-line outcome, never a body.
func cmdMessen(ctx context.Context, env *Env, args []string) int {
	if hand, _, _ := strings.Cut(env.Actor, ":"); hand != "claude" && hand != "human" {
		return env.refused(fmt.Sprintf("laib messen fragt das Telefon einer Person; das dürfen nur die Werkstatt (claude) und Menschen an Laibs Shell, nicht die Hand %s (homes ADR 0006 §4)", hand))
	}
	q, zeit, err := messenArgs(args)
	var regel messRegel
	switch {
	case errors.As(err, &regel):
		return env.refused(string(regel))
	case err != nil:
		return env.fail(err)
	}
	q["von"] = env.Actor
	wer := q["an"].(string)
	answer := func(m messung, ok bool, msg string) int {
		if env.JSON {
			env.emit(map[string]any{"id": m.ID, "an": wer, "status": m.Status, "beschreibung": m.Beschreibung, "geraet": m.Geraet, "ergebnis": m.Ergebnis, "message": msg})
		} else {
			fmt.Fprintln(env.Out, msg)
			if len(m.Ergebnis) > 0 {
				var b bytes.Buffer
				json.Indent(&b, m.Ergebnis, "", "  ")
				fmt.Fprintln(env.Out, b.String())
			}
		}
		if !ok {
			return 1
		}
		return exitOK
	}
	if env.Homes.URL == "" || env.Homes.Token == "" {
		return answer(messung{}, false, "Auf dieser Box ist kein Homes, das ein Telefon fragen kann.")
	}
	var m messung
	code, err := env.Homes.call(ctx, http.MethodPost, "", q, &m)
	switch {
	case err != nil:
		return answer(m, false, "Homes antwortet nicht; nichts wurde gefragt ("+err.Error()+").")
	case code == http.StatusBadRequest || code == http.StatusNotFound || code == http.StatusTooManyRequests:
		return env.refused(m.Grund)
	case code != http.StatusCreated:
		return answer(m, false, fmt.Sprintf("Homes lehnt ab (HTTP %d): %s", code, m.Grund))
	}
	env.journal("homes", "Messung #"+m.ID+" an "+wer, m.Beschreibung) // Homes' sentence names kind, target and port
	m = env.Homes.warte(ctx, m, time.Now().Add(zeit+messDanach))
	satz := messSatz(m, wer)
	env.journalAs(map[bool]string{true: "info", false: "red"}[m.Status == "gemessen"], "homes", "Messung #"+m.ID+": "+m.Status, satz)
	return answer(m, m.Status == "gemessen", satz)
}

// messRegel is a rule of homes ADR 0006 §2–§3 the call broke: refused, not a usage error.
type messRegel string

func (r messRegel) Error() string { return string(r) }

// messenArgs reads <wer> <art> [<ziel>] and the flags into Homes' request and the time for the yes.
func messenArgs(args []string) (map[string]any, time.Duration, error) {
	q := map[string]any{}
	var pos []string
	zeit := 10 * time.Minute
	for i := 0; i < len(args); i++ {
		a := args[i]
		switch {
		case a == "--tls" || a == "--kopf":
			q[a[2:]] = true
			continue
		case strings.HasPrefix(a, "--") && (a != "--port" && a != "--zeit" || i+1 == len(args)):
			return nil, 0, fmt.Errorf("%s: laib messen kennt --port N, --tls, --kopf, --zeit 10m", a)
		case !strings.HasPrefix(a, "--"):
			pos = append(pos, a)
			continue
		}
		i++
		d, derr := time.ParseDuration(args[i])
		n, nerr := strconv.Atoi(args[i])
		switch {
		case a == "--zeit" && (derr != nil || d < 10*time.Second || d > 10*time.Minute):
			return nil, 0, errors.New("--zeit: wie lange die Person zum Ja hat, 10s bis 10m")
		case a == "--zeit":
			zeit = d
		case nerr != nil || n < 1 || n > 65535:
			return nil, 0, messRegel("--port: genau ein Port, eine Zahl von 1 bis 65535 (homes ADR 0006 §3)")
		default:
			q["port"] = n
		}
	}
	switch {
	case len(pos) < 2 || len(pos) > 3:
		return nil, 0, errors.New("usage: laib messen <person-oder-geraet> <" + strings.Join(messArten, "|") + "> [<ziel>] [--port N] [--tls] [--kopf] [--zeit 10m]")
	case !messWer.MatchString(pos[0]):
		return nil, 0, fmt.Errorf("%q: ein Login aus box.yml people oder die Kennung eines Telefons", pos[0])
	case !slices.Contains(messArten, pos[1]):
		return nil, 0, messRegel(fmt.Sprintf("%q ist keine Messung; es gibt %s (homes ADR 0006 §2)", pos[1], strings.Join(messArten, ", ")))
	case (len(pos) == 3) == (pos[1] == "netinfo"):
		return nil, 0, errors.New("jede Messung außer netinfo braucht genau ein Ziel; netinfo keins")
	case len(pos) == 3 && !messZiel.MatchString(pos[2]):
		return nil, 0, messRegel(fmt.Sprintf("%q: genau ein Ziel, keine Liste, kein Bereich, kein * (homes ADR 0006 §3)", pos[2]))
	}
	q["an"], q["art"], q["sekunden"] = pos[0], pos[1], int(zeit/time.Second)
	if len(pos) == 3 {
		q["ziel"] = pos[2]
	}
	return q, zeit, nil
}

// warte reads the request back until it is final or ende has passed; a
// Homes restarting is asked again, the request being in its file.
func (h Homes) warte(ctx context.Context, m messung, ende time.Time) messung {
	for time.Now().Before(ende) && !slices.Contains([]string{"abgelehnt", "gemessen", "abgelaufen"}, m.Status) {
		var n messung
		if c, err := h.call(ctx, http.MethodGet, "/"+m.ID+"?warten="+strconv.Itoa(int(messWarten/time.Second)), nil, &n); err == nil && c == http.StatusOK {
			m = n
		} else if ctx.Err() != nil {
			break
		} else {
			time.Sleep(2 * time.Second)
		}
	}
	return m
}

// messSatz is the outcome in one German sentence, for the caller and the journal.
func messSatz(m messung, wer string) string {
	var e struct{ Zusammenfassung, Fehler string }
	json.Unmarshal(m.Ergebnis, &e)
	switch m.Status {
	case "abgelehnt":
		return wer + " hat auf dem Telefon abgelehnt; nichts wurde gemessen."
	case "abgelaufen":
		return "Niemand hat auf dem Telefon geantwortet (läuft die Homes-App dort, ist der Bildschirm an?); nichts wurde gemessen."
	case "gemessen":
		return strings.TrimSuffix("Gemessen von "+m.Geraet+": "+e.Zusammenfassung+" "+e.Fehler, " ")
	}
	return "Keine Antwort von Homes in der Zeit; die Messung #" + m.ID + " steht dort noch als " + m.Status + "."
}

// call is one request to Homes' /intern/messen; out gets the JSON answer.
func (h Homes) call(ctx context.Context, method, path string, body, out any) (int, error) {
	ctx, cancel := context.WithTimeout(ctx, messWarten+10*time.Second)
	defer cancel()
	var rd bytes.Reader
	if body != nil {
		b, _ := json.Marshal(body)
		rd.Reset(b)
	}
	req, _ := http.NewRequestWithContext(ctx, method, strings.TrimRight(h.URL, "/")+"/intern/messen"+path, &rd)
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+h.Token)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return 0, err
	}
	defer resp.Body.Close()
	return resp.StatusCode, json.NewDecoder(resp.Body).Decode(out)
}
