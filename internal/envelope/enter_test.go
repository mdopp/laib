package envelope

import (
	"context"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/aufgaben"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/sysd"
)

type run func(context.Context, *cli.Env, []string) int

// fakeBox answers every command of the host's with say.
func fakeBox(t *testing.T, say string) {
	t.Helper()
	real := sysd.Run
	t.Cleanup(func() { sysd.Run = real })
	sysd.Run = func(_ context.Context, name string, args ...string) (string, error) {
		if name == "systemctl" {
			return "active", nil
		}
		return say, nil
	}
}

// Every verb on a service is entered one way: its arguments, a service the
// box has, a hand whose ceiling reaches it. Refused, it does nothing.
func TestEveryVerbOnAServiceIsEnteredOneWay(t *testing.T) {
	fakeBox(t, "")
	paths, data, _ := writeBox(t, "")
	file := filepath.Join(data, "whoami", "x")
	os.WriteFile(file, []byte("eigen"), 0o644)
	for _, c := range []struct {
		name  string
		verb  run
		args  []string // the least it takes
		short int      // so many are too few
		low   string   // a hand below it
		usage string
	}{
		{"inspect", Inspect, []string{"whoami"}, 0, "niemand", "usage: laib inspect <service>"},
		{"read", Read, []string{"whoami", file}, 1, "niemand", "usage: laib read <service> <path>"},
		{"write", Write, []string{"whoami", file}, 1, "bote", "usage: laib write <service> <path>"},
		{"exec", Exec, []string{"whoami", "--", "id"}, 0, "bote", "usage: laib exec <service>"},
		{"restart", Restart, []string{"whoami"}, 0, "bote", "usage: laib restart <service>"},
		{"start", Start, []string{"whoami"}, 0, "bote", "usage: laib start <service>"},
		{"stop", Stop, []string{"whoami"}, 0, "bote", "usage: laib stop <service>"},
		{"look", Look, []string{"whoami", "--", "id"}, 0, "niemand", "usage: laib look <service>"},
		{"escalate", Escalate, []string{"whoami", "kaputt"}, 1, "resident", "usage: laib escalate <service>"},
	} {
		call := func(hand string, args ...string) (int, string) {
			var out strings.Builder
			code := c.verb(context.Background(), &cli.Env{Actor: hand, Paths: paths, In: strings.NewReader("neu"), Out: &out, ErrOut: &out}, args)
			return code, out.String()
		}
		if code, out := call("claude", c.args[:c.short]...); code != cli.ExitUsage || !strings.Contains(out, c.usage) {
			t.Errorf("%s with %d arguments: %d %s", c.name, c.short, code, out)
		}
		if code, out := call("claude", append([]string{"fremd"}, c.args[1:]...)...); code != cli.ExitUsage || !strings.Contains(out, `unknown service "fremd"`) {
			t.Errorf("%s on no service: %d %s", c.name, code, out)
		}
		if code, out := call(c.low, c.args...); code != cli.ExitRefused || !strings.Contains(out, c.low+" darf das nicht (Stufe ") {
			t.Errorf("%s as %s: %d %s", c.name, c.low, code, out)
		}
		if b, _ := os.ReadFile(file); string(b) != "eigen" {
			t.Fatalf("%s wrote though refused: %s", c.name, b)
		}
	}
}

// What a container prints or answers reaches a hand scrubbed: exec's and
// look's answer, inspect's log and health.
func TestWhatAHandReadsOfAContainerIsScrubbed(t *testing.T) {
	token := "sb_" + strings.Repeat("a1B2", 8)
	fakeBox(t, "lebt "+token)
	paths, _, _ := writeBox(t, "envelope: {snapshot: optional}\n")
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { io.WriteString(w, "lebt "+token) }))
	defer srv.Close()
	p := filepath.Join(paths.State, "services", "whoami", "laib.yml")
	b, _ := os.ReadFile(p)
	os.WriteFile(p, append(b, []byte("health: {http: \""+srv.URL+"\"}\n")...), 0o644)
	for _, c := range []struct {
		name string
		verb run
		args []string
		want string
	}{
		{"exec", Exec, []string{"whoami", "--", "cat", "/x"}, `"output": "lebt [geschwärzt]"`},
		{"look", Look, []string{"whoami", "--", "cat", "/x"}, `"output": "lebt [geschwärzt]"`},
		{"inspect", Inspect, []string{"whoami"}, `"health": "200 OK lebt [geschwärzt]"`},
		{"inspect", Inspect, []string{"whoami"}, `"whoami.service": "lebt [geschwärzt]"`},
	} {
		var out strings.Builder
		code := c.verb(context.Background(), &cli.Env{Actor: "claude", Paths: paths, JSON: true, Out: &out, ErrOut: &out}, c.args)
		if got := out.String(); code != cli.ExitOK || !strings.Contains(got, c.want) {
			t.Errorf("%s: exit %d, want %s in\n%s", c.name, code, c.want, got)
		}
	}
}

// laib read keeps to the service's data as laib write does: a link a
// container laid there leads nowhere else.
func TestReadThroughASymlinkIsRefused(t *testing.T) {
	paths, data, _ := writeBox(t, "")
	outside := t.TempDir()
	os.WriteFile(filepath.Join(outside, "x"), []byte("fremd"), 0o644)
	own := filepath.Join(data, "whoami")
	os.Symlink(outside, filepath.Join(own, "dir"))
	os.Symlink(filepath.Join(outside, "x"), filepath.Join(own, "file"))
	os.WriteFile(filepath.Join(own, "own"), []byte("eigen"), 0o644)
	for name, want := range map[string]string{"dir/x": "", "dir": "", "file": "", "own": "eigen", "../../x": ""} {
		var out strings.Builder
		code := Read(context.Background(), &cli.Env{Actor: "claude", Paths: paths, Out: &out, ErrOut: io.Discard}, []string{"whoami", own + "/" + name})
		if got := out.String(); got != want || (code == cli.ExitOK) != (want != "") {
			t.Errorf("read %s: exit %d %q, want %q", name, code, got, want)
		}
	}
}

// exec and look say whether the command went well, and the journal keeps
// what came out, but of a credential its size alone (#1313).
func TestExecAndLookSayHowItWentAndTheJournalKeepsNoCredential(t *testing.T) {
	fakeBox(t, "lebt")
	paths, _, _ := writeBox(t, "envelope: {snapshot: optional}\n")
	call := func(verb run, args ...string) (int, string) {
		var out strings.Builder
		code := verb(context.Background(), &cli.Env{Actor: "human:test", Paths: paths, JSON: true, Out: &out, ErrOut: &out}, append([]string{"whoami"}, args...))
		return code, out.String()
	}
	last := func() journal.Entry {
		es, err := journal.Read(paths.Journal, time.Time{})
		if err != nil || len(es) == 0 {
			t.Fatalf("journal: %v %v", es, err)
		}
		return es[len(es)-1]
	}
	for name, verb := range map[string]run{"exec": Exec, "look": Look} {
		if code, out := call(verb, "--container", "systemd-whoami"); code != cli.ExitUsage || !strings.Contains(out, "no command after --") {
			t.Errorf("%s without a command: %d %s", name, code, out)
		}
		if code, out := call(verb, "--container", "systemd-whoami", "--", "cat", "/x"); code != cli.ExitOK || !strings.Contains(out, `"ok": true`) || last().Detail != "lebt" {
			t.Errorf("%s: %d %s, journal %q", name, code, out, last().Detail)
		}
		if _, out := call(verb, "--", "cat", "/data/users.db"); !strings.Contains(out, "lebt") || last().Detail != "0,0 KB Ausgabe" {
			t.Errorf("%s of a credential: %s, journal %q", name, out, last().Detail)
		}
	}
	real := sysd.Run
	sysd.Run = func(context.Context, string, ...string) (string, error) {
		return "kaputt", errors.New("exit status 1")
	}
	defer func() { sysd.Run = real }()
	for name, verb := range map[string]run{"exec": Exec, "look": Look} {
		if _, out := call(verb, "--", "cat", "/x"); !strings.Contains(out, `"ok": false`) || last().Result != "red" {
			t.Errorf("%s of a red command: %s, journal %+v", name, out, last())
		}
	}
}

// A service that takes the health question and never answers holds inspect
// for five seconds, not for good.
func TestInspectWaitsForHealthFiveSeconds(t *testing.T) {
	fakeBox(t, "")
	paths, _, call := writeBox(t, "")
	done := make(chan struct{})
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		select {
		case <-done:
		case <-time.After(8 * time.Second):
		}
	}))
	defer srv.Close()
	defer close(done)
	p := filepath.Join(paths.State, "services", "whoami", "laib.yml")
	b, _ := os.ReadFile(p)
	os.WriteFile(p, append(b, []byte("health: {http: \""+srv.URL+"\"}\n")...), 0o644)
	if code, out := call(Inspect, ""); code != cli.ExitOK || !strings.Contains(out, "Client.Timeout") {
		t.Errorf("exit %d: %s", code, out)
	}
}

// #863, #1300: the Bote's question becomes one Box-Aufgabe for the admins:
// what it was about, where the bundle lies, a way and the day it asks again.
func TestTheBotesQuestionHasAWayAndAnEnd(t *testing.T) {
	env, _, _, _ := privateEnv(t)
	for ago, was := range map[time.Duration]string{23 * time.Hour: "gestern noch", 25 * time.Hour: "zu lange her"} {
		journal.Append(env.Paths.Journal, journal.Entry{T: time.Now().Add(-ago), Actor: "laib", Verb: "note", Service: "whoami", Detail: was})
	}
	journal.Append(env.Paths.Journal, journal.Entry{T: time.Now(), Actor: "laib", Verb: "note", Service: "auth", Detail: "ein anderer Dienst"})
	if code := Escalate(context.Background(), as(env, "bote:anna"), []string{"whoami", "Wie", "stelle ich das um?"}); code != cli.ExitOK {
		t.Fatalf("exit %d", code)
	}
	list, err := aufgaben.Load(env.Paths.State)
	if err != nil || len(list) != 1 {
		t.Fatalf("want one task: %+v %v", list, err)
	}
	a, week := list[0], time.Now().AddDate(0, 0, 7).Format(time.DateOnly)
	files, _ := filepath.Glob(filepath.Join(env.Paths.Home, "escalations", "*-whoami.md"))
	if len(files) != 1 || a.Titel != "Frage aus dem Boten: Wie stelle ich das um?" ||
		a.Warum != "Der Bote kam bei whoami nicht weiter; was er wusste und der Stand liegen in "+files[0] {
		t.Errorf("the task: %q, %q; the bundle: %v", a.Titel, a.Warum, files)
	}
	if b, _ := os.ReadFile(files[0]); !strings.Contains(string(b), "gestern noch") || strings.Contains(string(b), "zu lange her") || strings.Contains(string(b), "ein anderer Dienst") {
		t.Errorf("the bundle holds the service's last 24 hours:\n%s", b)
	}
	for n, cut := range map[int]bool{150: false, 151: true} {
		if got := firstLine(strings.Repeat("ä", n), 150); strings.HasSuffix(got, "…") != cut {
			t.Errorf("a title of %d runes: %q", n, got)
		}
	}
	if a.Weg == nil || !a.Weg.Laib || a.Erinnern != week {
		t.Errorf("a way and an end: %+v, %s", a.Weg, a.Erinnern)
	}
}
