package main

import (
	"context"
	"go/ast"
	"go/parser"
	"go/printer"
	"go/token"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"testing"

	"gopkg.in/yaml.v3"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/envelope"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/registry"
	"github.com/mdopp/laib/internal/state"
)

// Laib stays minimal (owner 2026-12-04, #1368): „Ist nicht jede Funktion
// in Laib ein Risiko, jede Verbindung? Das läuft doch direkt auf dem Server
// und sollte daher so einfach wie möglich sein … Laib muss sicher und stabil
// sein.“ Every verb, every built-in hand's reach, every program the kernel
// runs and every connection it opens is pinned here with the box change it
// serves. Adding one fails until its row is added in the same PR, with its
// reason — as for a line cap. A relay (a service's data passed through for a
// client that could ask that service itself) is not a reason: the relays
// below are the ones there were on 2026-12-04, each with its issue to move
// out, and their list only shrinks. The Werkstatt's judgment on a change is
// the skill werkstatt/guide/skills/does-this-belong-in-laib.

// verbRow is one verb as the table must have it: tier, on MCP, served
// behind the door, whose kernel part, and why Laib has it.
type verbRow struct {
	tier      string
	mcp, door bool
	behind    string
	why       string // "box: …" changes the box, "observe: …" looks at it for that, "relay #n: …" goes
}

var pinnedVerbs = map[string]verbRow{
	"status":              {"read", true, false, "", "observe: the services' units and health"},
	"diag":                {"read", true, false, "", "observe: findings, each with its fix verb"},
	"auslastung":          {"read", true, false, "", "observe: disks, CPU, RAM, GPU"},
	"befunde":             {"read", true, false, "", "observe: the last diag's findings"},
	"plan":                {"read", true, false, "", "observe: the state against the box"},
	"apply":               {"apply", true, false, "", "box: render, write, restart, verify"},
	"inspect":             {"read", true, false, "", "observe: a service's units, files, health"},
	"read":                {"read", true, false, "", "observe: a file in a service's data paths"},
	"write":               {"apply", true, false, "", "box: a file in a service's data paths, in the envelope"},
	"look":                {"read", true, false, "", "observe: a read-only command in a service's container"},
	"exec":                {"apply", true, false, "", "box: a repair inside a service's container, in the envelope"},
	"restart":             {"apply", true, false, "", "box: a service's units"},
	"start":               {"apply", true, false, "", "box: a service's units"},
	"stop":                {"apply", true, false, "", "box: a service's units"},
	"backups":             {"read", true, false, "", "observe: the backups from the journal"},
	"escalate":            {"propose", true, false, "", "box: hands a red service to the next hand"},
	"note":                {"propose", true, false, "", "box: a hand's conclusion into the journal"},
	"repair":              {"propose", true, false, "", "box: a finding's fix as a proposal"},
	"wahl":                {"propose", true, false, "", "box: a choice of proposals on one card"},
	"wish":                {"propose", true, true, "", "relay #1361: a GitHub issue for the intake"},
	"net":                 {"read", true, false, "", "observe: names, routes and ports from the rendered config; the LAN's devices"},
	"updates":             {"read", true, false, "", "observe: newer images; --now starts the update run at apply"},
	"skill":               {"read", true, false, "", "box: the Operator's skills on or off (humans)"},
	"operator":            {"apply", false, false, "", "box: the Operator's unit"},
	"logs":                {"read", true, false, "", "observe: journald of a service"},
	"rollback":            {"apply", true, false, "", "box: the state back one commit"},
	"backup":              {"propose", true, false, "", "box: a restic snapshot"},
	"restore":             {"apply", true, false, "", "box: data back from a snapshot"},
	"converge":            {"apply", true, false, "", "box: drift re-applied"},
	"state":               {"read", true, false, "", "observe: the state repo's files"},
	"planned":             {"read", true, false, "", "observe: the maintenance markers"},
	"journal":             {"read", true, false, "", "observe: the journal"},
	"context":             {"read", true, false, "", "observe: an agent's first look"},
	"template":            {"read", true, false, "", "box: the registries (sync, update at propose, #1367); lint (a registry's clone over MCP) and list observe"},
	"add":                 {"apply", false, false, "", "box: a new service (humans)"},
	"remove":              {"apply", false, false, "", "box: a service out (humans)"},
	"inbox":               {"read", true, false, "", "observe: the proposals"},
	"propose":             {"propose", true, false, "", "box: a change of the state as a proposal"},
	"approve":             {"apply", true, false, "", "box: a proposal merged and applied"},
	"reject":              {"apply", true, false, "", "box: a proposal dropped"},
	"ignore":              {"propose", true, false, "", "box: an unmanaged unit or a log shape answered"},
	"session":             {"read", true, false, "", "box: a session token of a hand (secrets)"},
	"token":               {"apply", false, false, "", "box: hand tokens (humans)"},
	"secret":              {"apply", false, false, "", "box: secrets.age (humans)"},
	"disk":                {"apply", false, false, "", "box: the data RAID (humans)"},
	"init":                {"apply", false, false, "", "box: first setup"},
	"serve":               {"read", false, false, "", "box: the daemon, the pages and MCP"},
	"version":             {"read", true, false, "", "observe: the binary's version"},
	"self":                {"apply", false, false, "", "box: laib's own binaries back (humans)"},
	"recovery-sheet":      {"destroy", false, false, "", "box: the key and the restore steps (humans at the console)"},
	"person_invite":       {"apply", true, true, "", "box: a resident's account (users)"},
	"person_invite_kern":  {"apply", true, false, "person_invite", "box: the LLDAP account, with LLDAP's admin password"},
	"person_signal":       {"propose", true, true, "", "box: box.yml people, as a proposal"},
	"person_pending":      {"read", true, true, "", "observe: the invited without a password (users)"},
	"person_pending_kern": {"read", true, false, "person_pending", "observe: LLDAP, with its admin password"},
	"calendar":            {"apply", true, true, "", "box: a calendar address in secrets.age, kalender applied"},
	"calendar_kern":       {"apply", true, false, "calendar", "box: KALENDER_ABOS in secrets.age, kalender applied"},
	"zuhause":             {"propose", true, true, "", "box: box.yml zuhause, as a proposal"},
	"scan":                {"propose", true, true, "", "relay #1362: orders into and the status out of the scan service's folder; einrichten is a proposal"},
	"module":              {"propose", true, true, "", "box: services/homes/values.yml MODULE_AUS, as a proposal"},
	"tell":                {"propose", true, true, "", "relay #1360: one message through bote-notify"},
	"automat":             {"propose", true, true, "", "relay #1358: Home Assistant's automations through the Bote's Automat"},
	"messen":              {"read", true, true, "", "relay #1359: a phone's measurement through Homes"},
	"aufgabe":             {"propose", true, true, "", "box: the Box-Aufgaben in the state repo"},
	"aufgabe_kern":        {"propose", true, false, "aufgabe", "box: aufgaben.yml in the state repo"},
	"pause":               {"apply", true, false, "", "box: converge leaves a service alone"},
	"resume":              {"apply", true, false, "", "box: a pause lifted"},
}

// pinnedVerbHands are the verbs only some hands reach (cli.Verb.Hands, #1366):
// held by the kernel in the tool list, mcp.Call and the shell, never by the
// program behind the door.
var pinnedVerbHands = map[string]string{
	"automat":  "claude pi human", // the Werkstatt's and the owner's; the Bote has the Automat itself (homes ADR 0004 §3)
	"messen":   "claude human",    // a person's phone: the Werkstatt and a human only (homes ADR 0006 §4)
	"add":      "human",           // the shell's install; agents propose --add
	"remove":   "human",           // a service out
	"operator": "human",           // the Operator's unit and its ops token
	"token":    "human",           // the hands' tokens
	"self":     "human",           // laib's own binaries back
}

// pinnedRelays are the relays of 2026-12-04, each with its issue; the list
// only shrinks. A new one belongs in the service it relays, which its
// client calls itself (as Homes calls Home Assistant, Radicale, Paperless).
var pinnedRelays = []string{"automat", "messen", "scan", "tell", "wish"}

func TestEveryVerbIsPinnedWithTheBoxChangeItServes(t *testing.T) {
	seen := map[string]bool{}
	var relays []string
	for _, v := range mcp.Verbs {
		seen[v.Name] = true
		pin, ok := pinnedVerbs[v.Name]
		got := verbRow{v.Tier, v.MCP, v.Door, v.Behind, pin.why}
		switch {
		case !ok:
			t.Errorf("verb %q is new: add its row to pinnedVerbs with the box change it serves (box:/observe:), or leave it out of Laib (#1368)", v.Name)
			continue
		case got != pin:
			t.Errorf("verb %q changed: the table says %+v, the pin %+v; change the pin in the same PR, with its reason (#1368)", v.Name, got, pin)
		}
		if hands := strings.Join(v.Hands, " "); hands != pinnedVerbHands[v.Name] {
			t.Errorf("verb %q is for the hands %q, pinned %q: change the pin in the same PR, with its reason (#1366)", v.Name, hands, pinnedVerbHands[v.Name])
		}
		class, _, _ := strings.Cut(pin.why, ":")
		switch {
		case class == "box" || class == "observe":
		case strings.HasPrefix(class, "relay #"):
			relays = append(relays, v.Name)
		default:
			t.Errorf("verb %q: its reason %q says neither box: nor observe:", v.Name, pin.why)
		}
	}
	for name := range pinnedVerbs {
		if !seen[name] {
			t.Errorf("verb %q is gone from the table: take its pin out too (#1368)", name)
		}
	}
	slices.Sort(relays)
	if !slices.Equal(relays, pinnedRelays) {
		t.Errorf("the relays are %v, pinned %v: a relay does not join Laib, it moves to the service it relays; one that left goes from pinnedRelays (#1368)", relays, pinnedRelays)
	}
}

// pinnedHands is what each built-in hand of state.DefaultPolicy reaches:
// its ceiling, its verb list, its path grants. A hand with a verb list
// reaches nothing else; widening one is the owner's, with its reason.
var pinnedHands = map[string]state.Hand{
	"resident":  {Ceiling: "read", Verbs: []string{"status"}},
	"ops":       {Ceiling: "apply"},
	"laib":      {Ceiling: "propose", Verbs: []string{"backup", "diag"}},
	"notify":    {Ceiling: "propose", Verbs: []string{"diag", "updates", "inbox", "note"}},
	"pi":        {Ceiling: "propose", Verbs: []string{"status", "diag", "auslastung", "befunde", "plan", "inspect", "read", "look", "logs", "journal", "context", "state", "planned", "backups", "net", "inbox", "template", "version", "updates", "propose", "note", "escalate", "wish", "automat"}},
	"bote":      {Ceiling: "propose", Verbs: []string{"status", "diag", "inbox", "journal", "note", "escalate", "propose", "wish", "aufgabe", "person_signal", "scan"}},
	"homes":     {Ceiling: "apply", Verbs: []string{"status", "inbox", "journal", "restart", "person_invite", "person_pending", "person_signal", "calendar", "zuhause", "scan", "note", "tell", "aufgabe", "wish", "module", "auslastung", "befunde"}, Paths: []string{"zuhause", "people.*.signal"}},
	"claude":    {Ceiling: "apply", TTL: "8h"},
	"werkstatt": {Ceiling: "read", Verbs: []string{"session"}, Session: "claude"},
	"human":     {Ceiling: "destroy"},
}

func defaultPolicy(t *testing.T) *state.State {
	t.Helper()
	var p state.Policy
	if err := yaml.Unmarshal([]byte(state.DefaultPolicy), &p); err != nil {
		t.Fatal(err)
	}
	return &state.State{Policy: p}
}

func TestTheBuiltInHandsReachOnlyWhatIsPinned(t *testing.T) {
	st := defaultPolicy(t)
	for name, h := range st.Policy.Hands {
		pin, ok := pinnedHands[name]
		if !ok {
			t.Errorf("built-in hand %q is new: pin it in pinnedHands with what it reaches (#1368)", name)
			continue
		}
		if h.Ceiling != pin.Ceiling || h.TTL != pin.TTL || h.Session != pin.Session || !slices.Equal(h.Verbs, pin.Verbs) || !slices.Equal(h.Paths, pin.Paths) {
			t.Errorf("hand %q reaches more or other than pinned:\n policy %+v\n pin    %+v", name, h, pin)
		}
	}
	for name := range pinnedHands {
		if _, ok := st.Policy.Hands[name]; !ok {
			t.Errorf("built-in hand %q is gone: take its pin out too", name)
		}
	}
}

// Per hand with a verb list, every MCP verb outside it is refused by
// mcp.Call before it runs, and so is every verb above a hand's ceiling;
// a door verb's kernel part is refused to everyone without the door's Auftrag.
func TestEveryHandIsRefusedWhatItMayNotCall(t *testing.T) {
	st := defaultPolicy(t)
	ctx := context.Background()
	env := &cli.Env{Paths: newCbox(t).env.Paths}
	for hand, h := range st.Policy.Hands {
		var tools []string
		for _, tool := range mcp.Tools(st, hand) {
			tools = append(tools, strings.TrimPrefix(tool["name"].(string), "laib_"))
		}
		for _, v := range mcp.Verbs {
			if !v.MCP {
				continue
			}
			may := v.Behind == "" && v.For(hand) && policy.Index(v.Tier) <= policy.Index(h.Ceiling) && (len(h.Verbs) == 0 || slices.Contains(h.Verbs, v.Name))
			if slices.Contains(tools, v.Name) != may {
				t.Errorf("hand %s: laib_%s listed %v, want %v", hand, v.Name, !may, may)
			}
			if may {
				continue
			}
			out, code := mcp.Call(ctx, env, st, hand, "laib_"+v.Name, map[string]any{"args": ""})
			if code != cli.ExitRefused {
				t.Errorf("hand %s calling laib_%s: exit %d (%s), want refused", hand, v.Name, code, out)
			}
		}
	}
	// the hands outside Laib's room reach no change of a service's inside
	for _, hand := range []string{"homes", "werkstatt", "notify", "laib", "resident"} {
		for _, verb := range []string{"exec", "write", "apply", "approve", "restore", "rollback", "converge", "propose", "automat", "messen", "calendar_kern", "person_invite_kern"} {
			if out, code := mcp.Call(ctx, env, st, hand, "laib_"+verb, map[string]any{"args": "whoami -- id"}); code != cli.ExitRefused {
				t.Errorf("hand %s calling laib_%s: exit %d (%s), want refused", hand, verb, code, out)
			}
		}
	}
	// an automation and a person's phone are the Werkstatt's and a human's
	// (#1366): the kernel refuses every other hand, whatever its ceiling, over
	// MCP and at the shell, before the door is opened
	for _, hand := range []string{"bote", "bote:signal", "ops", "homes", "homes:anna", "notify", "laib", "resident", "werkstatt", "haushalt", "claudex"} {
		for _, args := range [][]string{{"automat", "automationen"}, {"automat", "bestaetigen", "--code", "4711"}, {"messen", "anna", "netinfo"}} {
			if out, code := mcp.Call(ctx, env, st, proposal.Hand(hand), "laib_"+args[0], map[string]any{"args": strings.Join(args[1:], " ")}); code != cli.ExitRefused || !strings.Contains(out, "nur für") {
				t.Errorf("hand %s calling laib_%s: exit %d (%s), want refused", hand, args[0], code, out)
			}
			t.Setenv("LAIB_ACTOR", hand)
			if code := runArgs(args); code != cli.ExitRefused {
				t.Errorf("LAIB_ACTOR=%s laib %v: exit %d, want refused", hand, args, code)
			}
		}
	}
	// a verb for some hands is refused to every other at the shell and in an
	// approved repair, before it runs (the humans' verbs: their sentence was in each verb)
	for _, v := range mcp.Verbs {
		for _, hand := range []string{"ops", "claude", "laib"} {
			if v.For(hand) {
				continue
			}
			t.Setenv("LAIB_ACTOR", hand+":x")
			if code := runArgs([]string{v.Name, "x"}); code != cli.ExitRefused {
				t.Errorf("LAIB_ACTOR=%s laib %s: exit %d, want refused", hand, v.Name, code)
			}
			if code := inbox.RunVerb(ctx, &cliEnv{Actor: hand, Paths: env.Paths, Out: io.Discard, ErrOut: io.Discard}, []string{v.Name, "x"}); code != cli.ExitRefused {
				t.Errorf("%s's approved repair laib %s: exit %d, want refused", hand, v.Name, code)
			}
		}
	}
}

// systemctl and git are the kernel's own tools (the units, the state repo):
// pinned by name, wherever they run.
var anywhere = []string{"systemctl", "git"}

// pinnedExec is every other place the kernel starts a program: file, program and
// its first word (podman's and sudo's subcommand). "podman run" is the
// kernel running an image: the hooks image (a template's hooks and tools),
// Caddy's validate and cosign's verify; nothing else runs a container.
// A new program, subcommand or place fails until pinned here with its
// reason; another service's CLI in a throwaway container is not one (#1350).
var pinnedExec = []string{
	"cmd/laib/disk.go <diag.DiskBin()> *",             // laib-disk, the RAID (humans)
	"cmd/laib/logs.go journalctl *",                   // logs
	"cmd/laib/self.go env *",                          // self rollback's converge
	"cmd/laib/self.go sudo mv",                        // self rollback's binaries
	"internal/apply/apply.go podman *",                // RunHook: the hooks image
	"internal/apply/apply.go podman exec",             // a hook's laib-exec, in the service's own container
	"internal/apply/apply.go podman image",            // a pull's fallback
	"internal/apply/apply.go podman pull",             // apply
	"internal/apply/apply.go podman run",              // Caddy's validate
	"internal/apply/apply.go sudo nft",                // the firewall
	"internal/apply/firewall.go sudo nft",             // the firewall
	"internal/apply/prune.go podman rmi",              // prune
	"internal/apply/prune.go podman image",            // prune
	"internal/apply/prune.go podman images",           // prune
	"internal/apply/prune.go podman info",             // prune
	"internal/apply/prune.go podman ps",               // prune
	"internal/backup/backup.go <name> *",              // restic and rclone
	"internal/backup/probe.go sqlite3 *",              // the restore test's integrity check
	"internal/diag/auslastung.go <DiskBin()> *",       // laib-disk status
	"internal/diag/diag.go <DiskBin()> *",             // laib-disk status
	"internal/diag/diag.go journalctl --user",         // diag
	"internal/diag/osupdate.go rpm-ostree status",     // diag
	"internal/envelope/envelope.go journalctl --user", // inspect
	"internal/envelope/envelope.go ls -lnA",           // inspect
	"internal/envelope/envelope.go podman exec",       // look and exec, in the service's own container
	"internal/envelope/envelope.go podman inspect",    // inspect
	"internal/plan/plan.go diff -u",                   // plan
	"internal/plan/plan.go podman secret",             // plan
	"internal/registry/notes.go podman image",         // a digest's labels
	"internal/registry/notes.go podman run",           // cosign verify
	"internal/registry/updates.go podman image",       // updates
	"internal/sysd/sysd.go <name> *",                  // the seam itself
}

// pinnedNet is every place the kernel opens a connection or listens.
var pinnedNet = []string{
	"cmd/laib/door.go http.DefaultClient", // the verb door to laib-haushalt and laib-updater, 127.0.0.1
	"cmd/laib/door.go http.NewRequestWithContext",
	"internal/apply/apply.go http.Client", // a service's health URL from its contract
	"internal/apply/apply.go http.NewRequestWithContext",
	"internal/cli/cli.go http.Client",      // box.yml notify's webhook
	"internal/diag/diag.go net.Dialer",     // a public resolver, diag's DNS probe
	"internal/diag/gast.go net.Dialer",     // the guest names' probe
	"internal/diag/opstate.go http.Client", // the Operator's /ready, 127.0.0.1
	"internal/diag/verdict.go http.Client", // a service's health URL
	"internal/diag/verdict.go http.NewRequestWithContext",
	"internal/envelope/envelope.go http.Client", // inspect's health URL
	"internal/pages/serve.go http.Server",       // laib serve: the pages and MCP
	"internal/pages/serve.go net.Listen",
}

func TestTheKernelRunsAndReachesOnlyWhatIsPinned(t *testing.T) {
	execs, nets := kernelSites(t, "../..", "cmd/laib", "internal")
	for _, s := range execs {
		if !slices.Contains(pinnedExec, s) {
			t.Errorf("the kernel starts a program in a new way: %q — pin it in pinnedExec with the box change it serves, or leave it out of Laib (#1368)", s)
		}
	}
	for _, s := range pinnedExec {
		if !slices.Contains(execs, s) {
			t.Errorf("pinnedExec has %q, which the kernel no longer does: take it out", s)
		}
	}
	for _, s := range nets {
		if !slices.Contains(pinnedNet, s) {
			t.Errorf("the kernel opens a connection or a listener in a new place: %q — pin it in pinnedNet with its reason (#1368)", s)
		}
	}
	for _, s := range pinnedNet {
		if !slices.Contains(nets, s) {
			t.Errorf("pinnedNet has %q, which the kernel no longer does: take it out", s)
		}
	}
}

// netKinds are the calls and types that open a connection or listen.
var netKinds = []string{"http.Get", "http.Post", "http.PostForm", "http.Head", "http.NewRequest", "http.NewRequestWithContext", "http.DefaultClient",
	"http.Client", "http.Server", "http.ListenAndServe", "http.ListenAndServeTLS", "net.Dial", "net.DialTimeout", "net.Dialer", "net.Listen",
	"net.ListenPacket", "net.ListenTCP", "net.ListenUDP", "net.DialTCP", "net.DialUDP", "tls.Dial", "websocket.Dial", "smtp.Dial", "smtp.SendMail"}

// kernelSites parses every production file under dirs (relative to root)
// and names each program start (sysd.Run, exec.Command[Context],
// os.StartProcess, syscall.Exec) as "file program first-word" and each
// connection or listener as "file kind", sorted and unique.
func kernelSites(t *testing.T, root string, dirs ...string) (execs, nets []string) {
	t.Helper()
	fset := token.NewFileSet()
	for _, d := range dirs {
		filepath.WalkDir(filepath.Join(root, d), func(p string, e os.DirEntry, err error) error {
			if err != nil || e.IsDir() || !strings.HasSuffix(p, ".go") || strings.HasSuffix(p, "_test.go") {
				return err
			}
			f, err := parser.ParseFile(fset, p, nil, 0)
			if err != nil {
				t.Fatal(err)
			}
			rel, _ := filepath.Rel(root, p)
			rel = filepath.ToSlash(rel)
			ast.Inspect(f, func(n ast.Node) bool {
				switch n := n.(type) {
				case *ast.SelectorExpr:
					if x, ok := n.X.(*ast.Ident); ok && slices.Contains(netKinds, x.Name+"."+n.Sel.Name) {
						nets = append(nets, rel+" "+x.Name+"."+n.Sel.Name)
					}
				case *ast.CallExpr:
					sel, ok := n.Fun.(*ast.SelectorExpr)
					if !ok {
						return true
					}
					x, _ := sel.X.(*ast.Ident)
					if x == nil {
						return true
					}
					at := map[string]int{"sysd.Run": 1, "exec.Command": 0, "exec.CommandContext": 1, "os.StartProcess": 0, "syscall.Exec": 0}
					i, ok := at[x.Name+"."+sel.Sel.Name]
					if !ok || len(n.Args) <= i {
						return true
					}
					if x.Name+"."+sel.Sel.Name == "sysd.Run" && strings.HasSuffix(rel, "internal/sysd/sysd.go") {
						return true
					}
					if prog := word(fset, n.Args[i]); !slices.Contains(anywhere, prog) {
						execs = append(execs, rel+" "+prog+" "+firstWord(n.Args[i+1:]))
					}
				}
				return true
			})
			return nil
		})
	}
	slices.Sort(execs)
	slices.Sort(nets)
	return slices.Compact(execs), slices.Compact(nets)
}

// word is a literal's value, else the expression in angle brackets.
func word(fset *token.FileSet, e ast.Expr) string {
	if lit, ok := e.(*ast.BasicLit); ok && lit.Kind == token.STRING {
		s, _ := strconv.Unquote(lit.Value)
		return s
	}
	var b strings.Builder
	printer.Fprint(&b, fset, e)
	return "<" + b.String() + ">"
}

// firstWord is the first argument after the program when it is a literal,
// or the first element of an append([]string{"…", …}, …); else "*".
func firstWord(args []ast.Expr) string {
	if len(args) == 0 {
		return "*"
	}
	switch a := args[0].(type) {
	case *ast.BasicLit:
		s, _ := strconv.Unquote(a.Value)
		return s
	case *ast.CallExpr:
		if id, ok := a.Fun.(*ast.Ident); ok && id.Name == "append" && len(a.Args) > 0 {
			if cl, ok := a.Args[0].(*ast.CompositeLit); ok && len(cl.Elts) > 0 {
				if lit, ok := cl.Elts[0].(*ast.BasicLit); ok {
					s, _ := strconv.Unquote(lit.Value)
					return s
				}
			}
		}
	}
	return "*"
}

// Wherever a caller's words reach a program, a file or a container, they
// stay in their place (#1368): no shell, no program outside look's list,
// no container of another service, no path outside the service's data, no
// state file outside main's list, no calendar name that is a path.
func TestCallerInputStaysInItsPlace(t *testing.T) {
	env, data, calls := envBox(t)
	ctx := context.Background()
	as := func(actor string) *cliEnv { return quiet(env, actor) }
	for _, cmd := range [][]string{
		{"cat", "/x;id"}, {"cat", "$(id)"}, {"cat", "`id`"}, {"grep", "x", "|", "sh"}, {"cat", "a&&id"}, {"ls", ">", "/data/x"},
		{"sh", "-c", "id"}, {"bash"}, {"rm", "-rf", "/data"}, {"python3", "-c", "1"}, {"/bin/sh"}, {"curl", "http://x"}, {"podman", "ps"},
	} {
		if code := envelope.Look(ctx, as("ops"), append([]string{"whoami", "--"}, cmd...)); code != cli.ExitRefused {
			t.Errorf("look %v: exit %d, want refused", cmd, code)
		}
	}
	for _, args := range [][]string{
		{"whoami", "--container", "systemd-caddy", "--", "cat", "/x"}, {"whoami", "--container", "systemd-whoami;id", "--", "cat", "/x"},
		{"../whoami", "--", "cat", "/x"}, {"caddy/../whoami", "--", "cat", "/x"},
	} {
		if code := envelope.Look(ctx, as("ops"), args); code == cli.ExitOK {
			t.Errorf("look %v: ran, want refused", args)
		}
		if code := envelope.Exec(ctx, as("ops"), args); code == cli.ExitOK {
			t.Errorf("exec %v: ran, want refused", args)
		}
	}
	if n := podmanExecs(*calls); n != 0 {
		t.Fatalf("podman exec ran %d times on input that should never reach it: %v", n, *calls)
	}
	key, _ := os.ReadFile(env.Paths.Key)
	os.Symlink(env.Paths.Home, filepath.Join(data, "whoami", "cfg", "heim"))
	for _, p := range []string{"/etc/passwd", env.Paths.Key, env.Paths.Secrets, filepath.Join(data, "whoami", "..", "..", "home", "age.key"),
		filepath.Join(data, "whoami", "cfg", "heim", "age.key"), filepath.Join(env.Paths.State, "policy.yml"), filepath.Join(data, "caddy", "x")} {
		var out strings.Builder
		e := as("ops")
		e.Out = &out
		if code := envelope.Read(ctx, e, []string{"whoami", p}); code == cli.ExitOK || len(key) > 0 && strings.Contains(out.String(), strings.TrimSpace(string(key))) {
			t.Errorf("read of %s: exit %d, want refused", p, code)
		}
		w := as("ops")
		w.In = strings.NewReader("x")
		if code := envelope.Write(ctx, w, []string{"whoami", p}); code == cli.ExitOK {
			t.Errorf("write of %s: exit %d, want refused", p, code)
		}
	}
	if b, _ := os.ReadFile(env.Paths.Key); string(b) != string(key) {
		t.Fatal("the age key was written through a service's data path")
	}
	for _, p := range []string{"secrets.age", "../secrets.age", "/etc/passwd", "--output=/tmp/x", "main:box.yml", "HEAD"} {
		if code := cmdState(ctx, as("ops"), []string{p}); code == cli.ExitOK {
			t.Errorf("laib state %q: shown, want refused", p)
		}
	}
	before, _ := os.ReadFile(env.Paths.Secrets)
	for _, c := range []struct {
		args []string
		url  string
	}{
		{[]string{"subscribe", "../anna", "x"}, "https://x.test/a.ics"}, {[]string{"subscribe", "anna/b", "x"}, "https://x.test/a.ics"},
		{[]string{"subscribe", "anna", "../../etc"}, "https://x.test/a.ics"}, {[]string{"subscribe", "anna", "x y"}, "https://x.test/a.ics"},
		{[]string{"subscribe", "anna", "-x"}, "https://x.test/a.ics"}, {[]string{"subscribe", "anna", "x"}, "file:///etc/passwd"},
		{[]string{"subscribe", "anna", "x"}, "http://x.test/a.ics"}, {[]string{"subscribe", "anna", "x"}, "https://"},
		{[]string{"every", "anna", "x", "1s;id"}, ""}, {[]string{"unsubscribe", "..", "x"}, ""},
	} {
		e := as("homes")
		e.In = strings.NewReader(`{"kind":"abo","url":` + strconv.Quote(c.url) + `}`)
		if code := cmdCalendarKern(ctx, e, c.args); code == cli.ExitOK {
			t.Errorf("calendar_kern %v %s: accepted, want refused", c.args, c.url)
		}
	}
	if after, _ := os.ReadFile(env.Paths.Secrets); string(after) != string(before) {
		t.Fatal("a refused calendar call changed secrets.age")
	}
	// and the same verbs do run on what is theirs: the refusals above are not a broken box
	os.WriteFile(filepath.Join(data, "whoami", "cfg", "a.txt"), []byte("a"), 0o644)
	if code := envelope.Read(ctx, as("ops"), []string{"whoami", filepath.Join(data, "whoami", "cfg", "a.txt")}); code != cli.ExitOK {
		t.Errorf("read of the service's own file: exit %d", code)
	}
	if code := envelope.Look(ctx, as("ops"), []string{"whoami", "--", "cat", "/x"}); code != cli.ExitOK || podmanExecs(*calls) != 1 {
		t.Errorf("look cat in the service's own container: exit %d, %d podman exec", code, podmanExecs(*calls))
	}
	if code := cmdState(ctx, as("ops"), []string{"box.yml"}); code != cli.ExitOK {
		t.Errorf("laib state box.yml: exit %d", code)
	}
	// laib template: sync and update reach the net and the Inbox, so a read
	// hand is refused them; over MCP lint reads only a registry's clone (#1367)
	box := filepath.Join(env.Paths.State, "box.yml")
	b, _ := os.ReadFile(box)
	os.WriteFile(box, append(b, "registries: [{name: eigen, url: \"file:///nirgends\"}]\n"...), 0o644)
	proposal.CommitDirty(ctx, env.Paths.State, "human:test")
	st, err := cli.LoadState(env)
	if err != nil || len(st.Box.Registries) != 1 {
		t.Fatalf("a box with a registry: %v", err)
	}
	for _, args := range [][]string{{"sync"}, {"sync", "--propose"}, {"update", "whoami"}} {
		if code := registry.TemplateCmd(ctx, as("resident"), args); code != cli.ExitRefused {
			t.Errorf("a read hand's laib template %v: exit %d, want refused", args, code)
		}
	}
	regs := filepath.Join(env.Paths.Home, "registries")
	os.MkdirAll(filepath.Join(regs, "eigen", "templates", "whoami"), 0o755)
	os.Symlink("/etc", filepath.Join(regs, "eigen", "templates", "etc"))
	for _, dir := range []string{"/etc", data, env.Paths.State, filepath.Join(regs, "..", "state"), filepath.Join(regs, "eigen", "templates", "etc"), regs, "templates/whoami", ""} {
		if out, code := mcp.Call(ctx, env, st, "ops", "laib_template", map[string]any{"args": "lint " + strconv.Quote(dir)}); code != cli.ExitRefused {
			t.Errorf("laib_template lint %q: exit %d (%s), want refused", dir, code, out)
		}
	}
	if out, code := mcp.Call(ctx, env, st, "ops", "laib_template", map[string]any{"args": "lint " + filepath.Join(regs, "eigen", "templates", "whoami")}); code == cli.ExitRefused {
		t.Errorf("laib_template lint of a registry's template: refused (%s)", out)
	}
	for _, c := range *calls {
		if strings.Contains(c, "clone") || strings.Contains(c, "fetch") {
			t.Errorf("a refused laib template reached the net: %s", c)
		}
	}
	// a resident's invitation reaches the tool with LLDAP's admin password only
	// in the words the tool's own patterns take, checked in the kernel (#1364)
	penv, tool := personBox(t, `{"user":"anna","mailed":true}`)
	ok := []string{"anna", "Anna", "Muster", "anna@box.test", "family", "0"}
	for i, bad := range [][]string{
		{"Anna"}, {"-anna"}, {"../anna"}, {"anna;id"}, {"anna x"}, {strings.Repeat("a", 33)}, {""},
		{1: ""}, {1: "-x"}, {1: "An\nna"}, {1: "An\x00na"}, {1: "A\u202ena"}, {1: strings.Repeat("a", 65)}, {2: "-x"}, {2: "Mu\rster"},
		{3: "a b@box.test"}, {3: "-a@box.test"}, {3: "anna"}, {3: "anna@box"}, {3: "a@b@box.test"}, {3: "a@box.test\nx"},
		{4: "root"}, {4: "-x"}, {5: "2"}, {5: "-1"},
	} {
		args := slices.Clone(ok)
		for j, w := range bad {
			if w != "" || j == len(bad)-1 {
				args[j] = w
			}
		}
		if code := cmdPersonInviteKern(ctx, quiet(penv, "homes"), args); code == cli.ExitOK || len(*tool) > 0 {
			t.Errorf("person_invite_kern %d %q: exit %d, the tool ran %d times; want refused before it", i, args, code, len(*tool))
		}
	}
	for _, args := range [][]string{ok[:5], append(slices.Clone(ok), "x"), {"anna", "A", "B", "a@box.test\x00family", "0"}} {
		if code := cmdPersonInviteKern(ctx, quiet(penv, "homes"), args); code == cli.ExitOK || len(*tool) > 0 {
			t.Errorf("person_invite_kern %q: exit %d, want refused before the tool", args, code)
		}
	}
	if code := cmdPersonInviteKern(ctx, quiet(penv, "homes"), []string{"anna.m-2", "Änne", "", "anna+x@box.test", "-", "1"}); code != cli.ExitOK || len(*tool) != 1 {
		t.Errorf("a plain invitation: exit %d, the tool ran %d times", code, len(*tool))
	}
}
