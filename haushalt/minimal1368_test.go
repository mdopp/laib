package haushalt

import (
	"bytes"
	"context"
	"go/ast"
	"go/parser"
	"go/token"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"testing"
)

// laib-haushalt stays what it is (#1368, owner 2026-12-04: „Ist nicht jede
// Funktion in Laib ein Risiko, jede Verbindung?“): the verbs behind the door,
// the services it reaches and the secrets it is handed are pinned. A new
// one fails until pinned here with the box change it serves; a relay of
// another service's data for a client that could ask it itself belongs in
// that service (the kernel's pin: cmd/laib/minimal1368_test.go).

// pinnedDoorVerbs are Run's verbs; automat, messen, scan, tell and wish are
// the relays of 2026-12-04, each with its issue to move out.
// (#1358 automat, #1359 messen, #1362 scan, #1360 tell, #1361 wish)
// pr is no verb of the table: only the kernel's approve and reject send it,
// the owner's decision on a new page's card carried to GitHub (#1332).
var pinnedDoorVerbs = []string{"aufgabe", "automat", "calendar", "messen", "module", "net", "person_invite", "person_pending", "person_signal", "pr", "scan", "tell", "wish", "zuhause"}

// pinnedEnv is what the program is handed: its door's key and listen
// address, its way back to laib, and the URL and token of each service it
// reaches — every pair a connection that leaves the box's kernel.
var pinnedEnv = []string{
	"BOTE_AUTOMAT_TOKEN", "BOTE_AUTOMAT_URL", // automat, relay
	"BOTE_NOTIFY_TOKEN", "BOTE_NOTIFY_URL", // tell and automat's code, relay
	"GITHUB_API_URL", "GITHUB_INTAKE_TOKEN", // wish, relay
	"HAUSHALT_KEY", "HAUSHALT_LISTEN", // the door
	"HOMES_MESSEN_TOKEN", "HOMES_MESSEN_URL", // messen, relay
	"LAIB_MCP_URL", "LAIB_TOKEN", // the way back: proposals and kernel parts
	"PR_BOT_TOKEN", // pr: the owner's approve merges a new page's pull request, a no closes it (#1332)
}

// pinnedNet is where the program opens a connection or listens.
var pinnedNet = []string{
	"automat.go http.DefaultClient", "automat.go http.NewRequestWithContext", // the Bote's Automat
	"cmd/laib-haushalt/main.go http.Server",                            // the door, 127.0.0.1
	"laib.go http.DefaultClient", "laib.go http.NewRequestWithContext", // laib's MCP
	"messen.go http.DefaultClient", "messen.go http.NewRequestWithContext", // Homes' /intern/messen
	"netdevices.go net.Dial",                                       // net geraete --wecken: one UDP knock per LAN address
	"pr.go http.DefaultClient", "pr.go http.NewRequestWithContext", // GitHub's API: the owner's decision on a new page's pull request (#1332)
	"tell.go http.DefaultClient", "tell.go http.NewRequestWithContext", // bote-notify
	"wish.go http.DefaultClient", "wish.go http.NewRequestWithContext", // GitHub's API
}

func TestTheDoorVerbsAndWhatTheyReachArePinned(t *testing.T) {
	src, _ := os.ReadFile("haushalt.go")
	var verbs []string
	for _, m := range regexp.MustCompile(`args\[0\] == "([a-z_]+)"`).FindAllStringSubmatch(string(src), -1) {
		verbs = append(verbs, m[1])
	}
	slices.Sort(verbs)
	if verbs = slices.Compact(verbs); !slices.Equal(verbs, pinnedDoorVerbs) {
		t.Errorf("laib-haushalt's verbs are %v, pinned %v: a new verb is pinned with the box change it serves, a relay moves to its service (#1368)", verbs, pinnedDoorVerbs)
	}
	main, _ := os.ReadFile("cmd/laib-haushalt/main.go")
	var env []string
	for _, m := range regexp.MustCompile(`os\.Getenv\("([A-Z_]+)"\)`).FindAllStringSubmatch(string(main), -1) {
		env = append(env, m[1])
	}
	slices.Sort(env)
	if env = slices.Compact(env); !slices.Equal(env, pinnedEnv) {
		t.Errorf("laib-haushalt is handed %v, pinned %v: a new service it reaches is a new connection from Laib (#1368)", env, pinnedEnv)
	}
	var nets []string
	fset := token.NewFileSet()
	filepath.WalkDir(".", func(p string, e os.DirEntry, err error) error {
		if err != nil || e.IsDir() || !strings.HasSuffix(p, ".go") || strings.HasSuffix(p, "_test.go") {
			return err
		}
		f, err := parser.ParseFile(fset, p, nil, 0)
		if err != nil {
			t.Fatal(err)
		}
		ast.Inspect(f, func(n ast.Node) bool {
			if s, ok := n.(*ast.SelectorExpr); ok {
				if x, ok := s.X.(*ast.Ident); ok && (x.Name == "http" || x.Name == "net" || x.Name == "tls" || x.Name == "exec" || x.Name == "syscall") &&
					regexp.MustCompile(`^(Get|Post|PostForm|Head|NewRequest|NewRequestWithContext|DefaultClient|Client|Server|ListenAndServe|Dial|DialTimeout|Dialer|Listen|ListenPacket|Command|CommandContext|Exec)$`).MatchString(s.Sel.Name) {
					nets = append(nets, filepath.ToSlash(p)+" "+x.Name+"."+s.Sel.Name)
				}
			}
			return true
		})
		return nil
	})
	slices.Sort(nets)
	if nets = slices.Compact(nets); !slices.Equal(nets, pinnedNet) {
		t.Errorf("laib-haushalt connects, listens or runs at\n %v\npinned\n %v\n(#1368: laib-haushalt runs no program at all)", nets, pinnedNet)
	}
}

// A scan order's words never become a path: the file's name is the
// program's, the person and the stack are checked, nothing lands outside
// the scan service's orders folder.
func TestAScanOrderStaysInItsFolder(t *testing.T) {
	dir := t.TempDir()
	orders := filepath.Join(dir, "scan", "auftrag")
	st := `{"zustand":"bereit"}`
	for _, args := range [][]string{
		{"scan", "start", "--person", "../../etc"}, {"scan", "start", "--person", "Anna/x"}, {"scan", "redo", "--stapel", "../x"},
		{"scan", "redo", "--stapel", "2026-01-01T00-00-00/../../x"}, {"scan", "start", "--fuer", "../x"}, {"scan", "../start"},
		{"scan", "einrichten", "--geraet", `x" ; id`}, {"scan", "einrichten", "--geraet", "epson:$(id)"},
	} {
		var out, errb bytes.Buffer
		env := &Env{Call: Call{Actor: "homes", Scan: &ScanService{Name: "scan", Status: &st, Orders: orders}}, Out: &out, Err: &errb}
		if code := Run(context.Background(), env, args); code == exitOK {
			t.Errorf("%v: accepted, want refused", args)
		}
	}
	var out, errb bytes.Buffer
	env := &Env{Call: Call{Actor: "homes", Scan: &ScanService{Name: "scan", Status: &st, Orders: orders}}, Out: &out, Err: &errb}
	if code := Run(context.Background(), env, []string{"scan", "start", "--person", "anna"}); code != exitOK {
		t.Fatalf("a plain order: exit %d %s", code, errb.String())
	}
	filepath.WalkDir(dir, func(p string, e os.DirEntry, err error) error {
		if err == nil && !e.IsDir() && (filepath.Dir(p) != orders || !regexp.MustCompile(`^[0-9]+\.json$`).MatchString(e.Name())) {
			t.Errorf("a file outside the orders folder or not named by the program: %s", p)
		}
		return err
	})
}
