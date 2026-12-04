// Command laib is the one binary: CLI and daemon. It fills the verb table
// (mcp.Verbs: the single source for `laib help`, the MCP tool list, the
// tier check and the verbs policy.yml may name, #800) and holds the small verbs that only parse and delegate: plan
// and apply, journal, note and context, logs, the state repo's init,
// ignore, remove, pause, secret, token, operator and self (#309).
// Everything else lives in internal/.
package main

import (
	"context"
	"fmt"
	"os"
	"os/signal"
	"slices"
	"strings"
	"syscall"
	"time"

	"github.com/mdopp/laib/internal/apply"
	"github.com/mdopp/laib/internal/backup"
	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/diag"
	"github.com/mdopp/laib/internal/envelope"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/pages"
	"github.com/mdopp/laib/internal/policy"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/registry"
	"github.com/mdopp/laib/internal/secrets"
)

// Version is set by the release build.
var Version = "dev"

// cliEnv is what every verb gets (internal/cli).
type cliEnv = cli.Env

func init() {
	cli.Version = Version
	mcp.Verbs = []cli.Verb{
		{Name: "status", Tier: "read", MCP: true, Help: "[service] [--fresh]: one line per service; first line is the readiness state", Run: pages.Status},
		{Name: "diag", Tier: "read", MCP: true, Help: "findings with severity and a fix verb each: units, health, drift, disk", Run: diag.Cmd},
		{Name: "auslastung", Tier: "read", MCP: true, Help: "the box's values now, as JSON: disks (system, data, boot: size, used, free, %), CPU (load 1/5/15, cores, % over a second), RAM and swap, the GPU (%, memory, °C, W, who holds it by the lease), temperatures from hwmon, uptime; kept 4 s; missing says what was not readable; the RAID is diag's (Homes' Box → Auslastung, owner 2026-11-06)", Run: diag.LoadCmd},
		{Name: "befunde", Tier: "read", MCP: true, Help: "the last whole laib diag run's findings and its time, as JSON {at, findings}; measures nothing, closes no Box-Aufgabe (Homes' Box page, owner 2026-11-06)", Run: diag.Stand},
		{Name: "plan", Tier: "read", MCP: true, Help: "render the state and diff it against the box", Run: cmdPlan},
		{Name: "apply", Tier: "apply", MCP: true, Help: "[<service>] [--reason \"<grund>\"] | --proposal <id> (ops): snapshot, write, reload, restart, verify", Flags: []string{"--reason", "--proposal"}, Run: cmdApply},
		{Name: "inspect", Tier: "read", MCP: true, Help: "<service>: units, containers, data files, health, last logs — the first minute of any diagnosis", Run: envelope.Inspect},
		{Name: "read", Tier: "read", MCP: true, Help: "<service> <path>: a file in the service's data paths, secrets redacted; up to 1 MiB, above it truncated: true and the full size", Run: envelope.Read},
		{Name: "write", Tier: "apply", MCP: true, Help: "<service> <path> (stdin): a file in the service's data paths, inside the envelope; at most 8 MiB, above it refused", Flags: []string{}, Run: envelope.Write},
		{Name: "look", Tier: "read", MCP: true, Help: "<service> [--container c] -- <cat|ls|grep|ps|…>: read-only, in the service's own container, unbudgeted", Run: envelope.Look},
		{Name: "exec", Tier: "apply", MCP: true, Help: "<service> [--container c] -- <cmd>: run inside the service's own container, budgeted, snapshot first, output journaled", Flags: []string{"--container"}, Run: envelope.Exec},
		{Name: "restart", Tier: "apply", MCP: true, Help: "<service>: restart its units and verify, inside the envelope", Flags: []string{}, Run: envelope.Restart},
		{Name: "start", Tier: "apply", MCP: true, Help: "<service>: start its units (lifting a stop's pause) and verify, inside the envelope", Flags: []string{}, Run: envelope.Start},
		{Name: "stop", Tier: "apply", MCP: true, Help: "<service> [--until 2h] [\"<grund>\"]: stop its units and pause it (at most a day), inside the envelope", Flags: []string{"--until"}, Run: envelope.Stop},
		{Name: "backups", Tier: "read", MCP: true, Help: "the backups from the journal: last nightly, last green, off-box copy, restore test, with diag's fixes", Run: diag.Backups},
		{Name: "escalate", Tier: "propose", MCP: true, Help: "<service> \"<was ich weiß>\": context bundle + red journal line for the next hand", Run: envelope.Escalate},
		{Name: "note", Tier: "propose", MCP: true, Help: "[--kind report|incident|watch] [--karten N,M] \"<text>\": what a hand concluded; report is the morning report; --karten: on a red run's cards and their follow-ups, as its cause", Run: cmdNote},
		{Name: "repair", Tier: "propose", MCP: true, Help: "<probe> [service]: a diag finding's repair as a proposal; it runs once a human approves (#441)", Run: diag.Repair},
		{Name: "wahl", Tier: "propose", MCP: true, Help: "anlegen --problem \"<was los ist>\" [--ursache \"<Ursache>\"] --empfehlung \"<welcher Weg, warum>\" -- \"<Name>|<was daraus folgt>|<Vorschlag-Nr | nachdenken>\" …: one choice card for one problem with one to three ways that exclude each other, each a proposal, and „Als Aufgabe weitergeben“ (ticket) as the last; a human's approval of one is the choice, the others are rejected (ADR 0036) | nachdenken <karte> | ticket <karte>: what a way's approval runs (humans only)", Flags: []string{"--problem", "--ursache", "--empfehlung"}, Run: inbox.Wahl},
		{Name: "wish", Tier: "propose", MCP: true, Help: "[--von <login>] \"<was das Haus braucht>\": the intake — a GitHub issue with the wunsch label (box.yml intake), kept in the journal without one; laib-haushalt files it behind the door (#797); the Bote's goes to the admin as a Box-Aufgabe „Wunsch aus dem Boten: …“ with who asked (--von), never a ticket (#883); the Operator's waits for the admin as a proposal | --modul <name> [--von <login>] \"<Titel>\": Homes' wish for one of its modules, a Box-Aufgabe „Anfrage aus Homes: …“ with weg /module/<name>, one while one is open (#1038) | stand <modul>=<backend> …: where each module's latest wish stands, as JSON: angefordert, wartet, abgelehnt, eingerichtet or umgesetzt (#1038) | list [--alle] | status [<id> offen|erledigt|verworfen \"<grund>\"] (else one per line on stdin): an approved wish's status in its file, wishes/<id>.md, one commit and one journal line each (ops, claude, humans; #978)", Run: cmdWish, Door: true}, // the kernel's own forms take the lock in cmdWish (#1051)
		{Name: "net", Tier: "read", MCP: true, Help: "[--mermaid] | geraete [--wecken]: every name with its reach, Authelia and target, the direct ports, the host network, the pods' links — from the rendered config (#439); geraete: the LAN's devices from the host's neighbour table (#577)", Run: cmdNet},
		{Name: "updates", Tier: "read", MCP: true, Help: "[--run|--now|--notes|--auto an|aus]: what is behind — a tag's or pin's newer digest, patch and minor releases (#287), a template's extensions and firmware; --notes adds a new digest's versions, its changelog from GitHub and our own image's signature check (ADR 0034); --run is laib-images.timer's nightly run, which pulls nothing since ADR 0034 (#528); --now (tier apply) starts that night's run now, Laib's own update first, without waiting (#578); each new digest says whether it applies itself, waits or is held, and what applied itself in seven days; --auto proposes box.yml updates.auto (ADR 0037)", Run: cmdUpdates},
		{Name: "skill", Tier: "read", MCP: true, Help: "list | enable <name> | pause <name> (humans only): the Operator's skills, active or paused (ADR 0023)", Run: mcp.Skill},
		{Name: "operator", Tier: "apply", Help: "enable [--model alias] [--report-at 07:00] | disable | status (humans only)", Run: cmdOperator},
		{Name: "logs", Tier: "read", MCP: true, Help: "journald for every unit of a service, or of Laib itself (laib, operator, notify, updates, haushalt, updater, backup), secrets redacted (--since 1h, --lines 200, --grep <re2> filters before the cut)", Run: cmdLogs},
		{Name: "rollback", Tier: "apply", MCP: true, Help: "[<commit>]: revert the last (or a given) state commit and apply", Flags: []string{}, Run: inbox.Rollback},
		{Name: "backup", Tier: "propose", MCP: true, Help: "[check]: restic snapshot of state, journal and declared data paths; check tests a restore", Flags: []string{}, Run: backup.Cmd},
		{Name: "restore", Tier: "apply", MCP: true, Help: "<snapshot|latest> <service> | --box <snapshot|latest>: restore declared paths, then apply", Flags: []string{"--box"}, Run: backup.Restore},
		{Name: "converge", Tier: "apply", MCP: true, Help: "[--force]: bring the box back to the state: re-apply drift, restart inactive units, within a budget", Flags: []string{"--force"}, Run: apply.Converge},
		{Name: "state", Tier: "read", MCP: true, Help: "[<path>]: the state repo's files on main, or one as committed — box.yml, policy.yml, services/<s>/values.yml …, to write a --patch against; secrets.age never, secrets redacted (#576)", Run: cmdState},
		{Name: "planned", Tier: "read", MCP: true, Help: "<service>: is a stop planned — the maintenance markers that hold or held it (an action's announcement before it stops or starts services: apply, converge, restart, start, the backup's quiesce, the updates run, Laib's start; its services and their dependents, until when, cleared at its end), what holds it now, what it depends on (after:, uses:, needs: [mcp], oidc:), its findings now (#978)", Run: diag.PlannedCmd},
		{Name: "journal", Tier: "read", MCP: true, Help: "show journal entries (--since 24h) [--limit n] [--verb v] [--kind report|incident|watch]: newest n, filtered", Run: cmdJournal},
		{Name: "context", Tier: "read", MCP: true, Help: "[--since 24h] [--full]: starter bundle for an agent session — the first look (readiness, what is not green, open proposals, the journal short); --full the whole bundle (#579)", Run: cmdContext},
		{Name: "template", Tier: "read", MCP: true, Help: "lint <dir> | list | sync | update <service>", Run: registry.TemplateCmd},
		{Name: "add", Tier: "apply", Help: "<template> [--name n] [--person p] [KEY=VALUE…]: install a template — propose, approve and apply as the human; --person: a per-person template for that person (#986)", Flags: []string{"--name", "--person"}, Run: inbox.Add},
		{Name: "remove", Tier: "apply", Help: "<service>: stop its units, take it out of the state, apply; data stays (humans only)", Flags: []string{}, Run: cmdRemove},
		{Name: "inbox", Tier: "read", MCP: true, Help: "[<id>] [--all [--limit 20]]: open proposals in full; --all adds the decided ones newest first without their cards (--limit 0: all); <id> one in full (#579)", Run: inbox.List},
		{Name: "propose", Tier: "propose", MCP: true, Help: "\"<grund>\" [--set path:KEY=VALUE | --add <template> [--name n] [--person p] [KEY=VALUE…] | --grant <hand> <verb> | --patch] [--finding f --evidence e --undo u] [--source s] [--note <dienst>/<KEY>=<text>] [--wartet vorschlag:N|aufgabe:N|version:X.Y.Z|schluessel:NAME] [--routine normal|sicherheit]: commit the edit to a proposal branch and an inbox entry; a note is an image's changelog summary on the card (ADR 0034); --routine, the Operator's only, lets new images of running services apply themselves (ADR 0037)", Flags: []string{"--patch", "--set", "--path", "--grant", "--add", "--name", "--person", "--finding", "--evidence", "--undo", "--source", "--note", "--wartet", "--routine"}, Run: inbox.Propose},
		{Name: "approve", Tier: "apply", MCP: true, Help: "<id>: merge a proposal and apply it (never your own)", Flags: []string{}, Run: inbox.Approve},
		{Name: "reject", Tier: "apply", MCP: true, Help: "<id> [\"<grund>\"]: drop a proposal", Flags: []string{}, Run: inbox.Reject},
		{Name: "ignore", Tier: "propose", MCP: true, Help: "<unit>: an unmanaged unit, deliberately unmanaged | --log <service> <re2> <grund>: a log shape answered as harmless (#915)", Run: cmdIgnore},
		{Name: "session", Tier: "read", MCP: true, Help: "[<name>]: a token of the hand policy.yml names in your session:, with its ttl, for one session (#380)", Run: cmdSession},
		{Name: "token", Tier: "apply", Help: "mint <hand> [--ttl 8h] [--note n] | list | revoke <id> (humans only)", Flags: []string{"--ttl", "--note"}, Run: cmdToken},
		{Name: "secret", Tier: "apply", Help: "set <NAME> (value on stdin) | list | rotate <NAME> | zurueck <NAME>", Flags: []string{}, Run: cmdSecret},
		{Name: "disk", Tier: "apply", Help: "status | add <device>: the data RAID; add joins the mirror (humans only)", Run: cmdDisk},
		{Name: "init", Tier: "apply", Help: "first setup: key, state repo skeleton", Run: cmdInit},
		{Name: "serve", Tier: "read", Help: "daemon: /ready, the three pages", Run: pages.Serve},
		{Name: "version", Tier: "read", MCP: true, Help: "print the version", Run: cmdVersion},
		{Name: "self", Tier: "apply", Help: "rollback: the previous binaries back and the units restarted (humans only)", Run: cmdSelf},
		{Name: "recovery-sheet", Tier: "destroy", Help: "print the one page that restores the box (age key, restic repo and password, four steps); --confirm once it is stored (humans at the console only)", Run: backup.RecoverySheet},
		{Name: "person_invite", Tier: "apply", MCP: true, Help: "<user> --first F --last L --email E [--group family|admins] [--resend] [--signal +49…]: a new resident in LLDAP without a password; Authelia mails the set-password link, without SMTP the link comes back; --signal proposes the number for box.yml people (`laib person invite`); laib-haushalt serves it behind the door (#1234)", Run: served("haushalt", "person_invite", "apply"), Door: true},
		{Name: "person_invite_kern", Tier: "apply", MCP: true, Behind: "person_invite", Help: "<user> <first> <last> <email> <family|admins|-> <0|1>: person_invite's kernel part, the LLDAP account by the identity template's tool (#1234)", Run: cmdPersonInviteKern},
		{Name: "person_signal", Tier: "propose", MCP: true, Help: "<user> <+49…>: set or change a person's Signal number in box.yml people, as a proposal a human approves (`laib person signal`, #596); laib-haushalt serves it behind the door (#677)", Run: served("haushalt", "person_signal", "propose"), Door: true},
		{Name: "person_pending", Tier: "read", MCP: true, Help: "the invited who have not set their password yet (`laib person pending`); laib-haushalt serves it behind the door (#1234)", Run: served("haushalt", "person_pending", "read"), Door: true},
		{Name: "person_pending_kern", Tier: "read", MCP: true, Behind: "person_pending", Help: "person_pending's kernel part: the identity template's tool lists them (#1234)", Run: cmdPersonPendingKern},
		{Name: "calendar", Tier: "apply", MCP: true, Help: "subscribe <person> <name> google|abo [<title>] (the ICS address on stdin, kept in secrets.age, never answered) | unsubscribe <person> <name> | list: the calendars the kalender template mirrors into Radicale (#495); laib-haushalt serves it behind the door (#1234)", Run: served("haushalt", "calendar", "apply"), Door: true},
		{Name: "calendar_kern", Tier: "apply", MCP: true, Behind: "calendar", Help: "subscribe|every|unsubscribe <person> <name> | list: calendar's kernel part, KALENDER_ABOS in secrets.age and the kalender apply (#1234)", Run: cmdCalendarKern},
		{Name: "zuhause", Tier: "propose", MCP: true, Help: "show | set [--street S] [--postcode P] [--city C] [--country DE] [--latitude N --longitude E] [--elevation M]: the household's address in box.yml; set replaces it as a proposal a human approves (#561); laib-haushalt serves it behind the door (#677)", Run: served("haushalt", "zuhause", "propose"), Door: true},
		{Name: "scan", Tier: "propose", MCP: true, Help: "[status] | start | weiter | abschliessen | verwerfen | redo --stapel <zeit> [--person p]: the scan service's state, or an order for it — a stack from the scanner, after a jam go on, finish or drop, a stack again from its archive (#568)", Run: served("haushalt", "scan", "propose"), Door: true},
		{Name: "module", Tier: "propose", MCP: true, Help: "aus [<modul>,…] [--grund \"<Satz>\"]: the Homes modules to leave off although their backend runs (homes ADR 0001 §5), as a proposal for services/homes/values.yml MODULE_AUS that waits in the Inbox; empty: every module whose backend runs (#1036); laib-haushalt serves it behind the door", Run: served("haushalt", "module", "propose"), Door: true},
		{Name: "tell", Tier: "propose", MCP: true, Help: "<person> \"<text>\": one message to one person of box.yml people through the Bote, on their first reachable channel; answers {sent, message} (#676)", Run: served("haushalt", "tell", "propose"), Door: true},
		{Name: "automat", Tier: "propose", MCP: true, Help: "entitaeten [--domain d] [--suche s] | tags | automationen | lesen|loeschen|wiederherstellen|einschalten|ausschalten --id <id> | schreiben [--id <id>] --yaml <yaml> (or on stdin) | bestaetigen --code <code>: Home Assistant's automations through the Bote's Automat, which keeps its HA token, for the Werkstatt's hands claude and pi and humans (homes ADR 0004 §3). Reading answers at once; every change is drafted and its four-digit code goes to the owner (box.yml notify.person) on their chat channel, never into this answer; it happens only on bestaetigen with the code the owner types in the conversation, so ask for it and never guess one. The phone's triggers, person = the Homes login: a touched NFC tag is HA's tag_scanned {tag_id, person} (trigger: tag on an id from tags; for one person an event trigger on tag_scanned with event_data {tag_id, person}); the charger is the event homes_laden {person, zustand: an|aus, ladeart: kabellos|kabel|usb|\"\"} (on the stand: zustand an, ladeart kabellos); conditions are HA's own. laib-haushalt serves it behind the door", Run: served("haushalt", "automat", "propose"), Door: true},
		{Name: "messen", Tier: "read", MCP: true, Help: "<person|geraet> <ping|tcp|dns|mdns|http|ipp|netinfo> [<ziel>] [--port N] [--tls] [--kopf] [--zeit 10m]: one measurement from one phone after its person's yes there — the LAN, the box or the Internet, one target, 30 per 10 minutes; claude and humans only; answers {id, status, geraet, ergebnis, message} (homes ADR 0006); laib-haushalt serves it behind the door", Run: served("haushalt", "messen", "read"), Door: true},
		{Name: "auftrag", Tier: "propose", MCP: true, Help: "liste | zeige --id <id> | anhang --id <id> --anhang <nr> | neu --titel <t> [--text <t>] | schreibe --id <id> --text <t> | antworte --id <id> --wahl <t> | haenge-an --id <id> --name <n> --typ <mime> (base64 on stdin) | arbeiter --id <id> --auf qwen|claude: the Auftragsbrett (Hermes Kanban, ADR 0038) for Homes' app, claude and humans — its cards with today's Box-Aufgaben and open proposals (linked to Laib, decided there), a card's thread, a line or a file from you, the other lane; JSON, a refusal {fehler}; laib-haushalt serves it behind the door", Run: served("haushalt", "auftrag", "propose"), Door: true},
		{Name: "auftrag_kern", Tier: "propose", MCP: true, Behind: "auftrag", Help: "({argv, datei} on stdin): auftrag's kernel part, hermes kanban on the board in a helper container of the Bote's Hermes image (ADR 0038)", Run: cmdAuftragKern},
		{Name: "aufgabe", Tier: "propose", MCP: true, Help: "list [--alle] [--faellig] | zeigen <id> | add \"<titel>\" [--warum W] [--erinnern JJJJ-MM-TT] [--fertig-wenn \"<probe> [<dienst|thema>]\"] [--fuer admins|alle|person:<login>] [--weg /seite|laib|gespraech] | erledigt <id> | zurueckstellen <id> <JJJJ-MM-TT> | befund <id> \"<probe> [<dienst|thema>]\": the box's to-do list (aufgaben.yml), owner actions no code closes; bookkeeping, no proposal; a fertig_wenn defers its diag finding to the task and is closed by laib when diag measures it gone (#667); Homes and the Bote see a person's own only for that person (--von, #878)", Flags: []string{"--alle", "--faellig", "--warum", "--erinnern", "--fertig-wenn", "--fuer", "--weg", "--von"}, Run: served("haushalt", "aufgabe", "propose"), Door: true}, // laib-haushalt serves it (#1234)
		{Name: "aufgabe_kern", Tier: "propose", MCP: true, Behind: "aufgabe", Help: "list | add (JSON on stdin) | erledigt <id> | zurueckstellen <id> <tag> | befund <id> <befund> [--von <login>]: aufgabe's kernel part, aufgaben.yml in the state repo and who sees and changes which task (#1234)", Run: cmdAufgabeKern},
		{Name: "pause", Tier: "apply", MCP: true, Help: "<service> [--until 2h] [--stop <unit>]… [--restart <unit>]… [\"<grund>\"]: converge leaves the service alone for a while; --stop/--restart act on its own units now, resume brings them back (the GPU lease, ADR 0027)", Flags: []string{"--until", "--stop", "--restart"}, Run: cmdPause},
		{Name: "resume", Tier: "apply", MCP: true, Help: "<service>: lift a pause, start and restart what it stopped and restarted", Flags: []string{}, Run: cmdResume},
	}
	for i := range mcp.Verbs { // --help and unknown flags, for the CLI, MCP and an approved repair alike (#590)
		mcp.Verbs[i] = cli.Guard(mcp.Verbs[i])
	}
	inbox.Present = diag.Present
	inbox.Seen = diag.Seen                  // a routine image is the newest laib updates found, and since when (ADR 0037)
	inbox.ImageVersion = imageVersion       // a digest proposal's card says the version, as laib-updater reads it (#959, ADR 0035)
	inbox.CheckImage = registry.Check       // the digest's form and our own image's signature, the kernel's own check (ADR 0034, 0035)
	inbox.Runs = registry.Runs              // a pin of what runs is no update (ADR 0034)
	registry.Ask = updaterAsk               // the registries, changelogs and signatures, laib-updater's (ADR 0035)
	inbox.Issue = fileIssue                 // escalations and approved wishes, through laib-haushalt (#797)
	proposal.VerbTier = map[string]string{} // the card says whether a granted verb changes or proposes (#616)
	for _, v := range mcp.Verbs {
		proposal.VerbTier[v.Name] = v.Tier
		policy.KnownVerbs[v.Name] = true // policy.yml may name every verb of the table (#800)
	}
	inbox.RunVerb = func(ctx context.Context, env *cli.Env, argv []string) int {
		for _, v := range mcp.Verbs {
			if v.Name == argv[0] {
				return v.Run(ctx, env, argv[1:])
			}
		}
		return cli.ExitRefused
	}
}

func main() {
	os.Exit(runArgs(os.Args[1:]))
}

func runArgs(args []string) int {
	env := &cliEnv{Paths: boxfs.Default(), Actor: os.Getenv("LAIB_ACTOR"), Ceiling: os.Getenv("LAIB_CEILING")}
	if strings.HasPrefix(env.Actor, "human:") {
		env.Wait = 15 * time.Minute // a human at the shell means approve to be applied when it returns (#609)
	}
	if env.Actor == "" {
		env.Actor = "human:" + os.Getenv("USER")
	}
	knowSecrets(env)
	var rest []string
	for _, a := range args {
		if a == "--json" {
			env.JSON = true
			continue
		}
		rest = append(rest, a)
	}
	rest = personArgs(rest)
	if len(rest) == 0 || rest[0] == "help" || rest[0] == "-h" || rest[0] == "--help" {
		usage()
		return 1
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM, syscall.SIGHUP) // an SSH drop ends an apply cleanly, the flock goes with the process
	defer stop()
	for _, v := range mcp.Verbs {
		if v.Name == rest[0] && env.Ceiling != "" && policy.Index(v.Tier) > policy.Index(env.Ceiling) { // a program behind the door (ADR 0026)
			return cli.Refused(env, fmt.Sprintf("%s ist Stufe %s; ein Programm hinter der Tür darf höchstens %s", v.Name, v.Tier, env.Ceiling))
		}
		if v.Name == rest[0] && v.Behind == "" {
			return v.Run(ctx, env, rest[1:])
		}
	}
	fmt.Fprintf(env.Errw(), "laib: unknown verb %q\n\n", rest[0])
	usage()
	return 1
}

// knowSecrets hands the journal the box's secret values: none reaches a
// journal line (#1012).
func knowSecrets(env *cliEnv) {
	journal.Known = func() map[string]string {
		sec, _ := secrets.Load(env.Paths.Secrets, env.Paths.Key)
		return sec
	}
}

func usage() {
	fmt.Fprintln(os.Stderr, "laib — the control plane for one home box\n\nVerbs (tier in brackets):")
	sorted := slices.Clone(mcp.Verbs)
	slices.SortFunc(sorted, func(a, b cli.Verb) int { return strings.Compare(a.Name, b.Name) })
	for _, v := range sorted {
		if v.Behind != "" {
			continue
		}
		fmt.Fprintf(os.Stderr, "  %-10s [%s]  %s\n", v.Name, v.Tier, v.Help)
	}
	fmt.Fprintln(os.Stderr, "\nFlags: --json on every verb. Env: LAIB_HOME, LAIB_STATE, LAIB_QUADLET, LAIB_ACTOR.")
}

func cmdVersion(_ context.Context, env *cliEnv, _ []string) int {
	if env.JSON {
		return cli.Emit(env, map[string]string{"version": Version})
	}
	fmt.Fprintln(env.W(), "laib", Version)
	return 0
}
