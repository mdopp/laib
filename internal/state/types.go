// Package state loads and validates the Laib state repo (docs/STATE.md).
package state

import (
	"cmp"
	"fmt"
	"maps"
	"regexp"
	"slices"
	"strings"

	"gopkg.in/yaml.v3"
)

// Box is box.yml.
type Box struct {
	Domain   string  `yaml:"domain"`
	Timezone string  `yaml:"timezone"`
	Zuhause  Zuhause `yaml:"zuhause"` // the household's address (#561): templates read ZUHAUSE_*
	DataDir  string  `yaml:"dataDir"`
	LanIP    string  `yaml:"lanIp"`
	Roles    Roles   `yaml:"roles"`
	GPU      GPU     `yaml:"gpu"`
	Backup   Backup  `yaml:"backup"`
	DNS      DNS     `yaml:"dns"`
	TLS      string  `yaml:"tls"` // "" = Let's Encrypt (HTTP-01, or DNS-01 with dns.provider); "internal" = Caddy's own CA (a trial box behind another box's port 80)
	Laib     Laib    `yaml:"laib"`
	// HostNetwork is the closed carve-out list (ServiceBay ADR 0007 carried
	// over, #16): only these services may declare hostNetwork: true.
	HostNetwork []string `yaml:"hostNetwork"`
	Notify      Notify   `yaml:"notify"`
	// Watchdog is the outside check (#57): serve pings url every five
	// minutes while laib answers (#857); the outside turns silence into a
	// push. Contact is whom the family calls when the box is down.
	Watchdog   Watchdog   `yaml:"watchdog"`
	Updates    Updates    `yaml:"updates"`
	Registries []Registry `yaml:"registries"`
	// Model is where the LLM is when this box has no model role of its own
	// (a NUC without a GPU): a peer box's llama proxy or a cloud API. The
	// builtins MODEL_URL and MODEL_KEY resolve from here or from the role.
	Model Model `yaml:"model"`
	// Peers are the other boxes of the household (ADR 0018, issue #22).
	Peers map[string]Peer `yaml:"peers"`
	// Operator is the box's admin agent (ADR 0013): a user unit running
	// laib-operator with the ops token from secrets.age.
	Operator OperatorCfg `yaml:"operator"`
	// Intake is where wishes and escalations become tickets (#56): a GitHub
	// repo and the label a wish gets; the token is GITHUB_INTAKE_TOKEN in
	// secrets.age, laib-haushalt's, which files them (#797). Empty = a wish is
	// kept in the journal.
	Intake Intake `yaml:"intake"`
	// Assistant is the name the family talks to, on Signal, in Homes, in
	// the app and through the speakers (ADR 0030): one name, set here only.
	// "Homes" when unset.
	Assistant string `yaml:"assistant"`
	// Wakeword is the model the speakers wake on (ADR 0030, 2026-12-04):
	// one of Wakewords, "okay_nabu" when unset. Nothing is trained.
	Wakeword string `yaml:"wakeword"`
	// People are the household's people and their chat channels (ADR 0022
	// §3), preferred first: "signal:+49…", "telegram:<chat id>". A message
	// for a person goes out on these through the Bote, never to a free target.
	People map[string][]string `yaml:"people"`
	// Sites is the one name the household's small pages share (#1330):
	// a route with path: is <sites.host>.<domain>/<path>/, one Strato
	// record for all of them.
	Sites Sites `yaml:"sites"`
}

// Sites: the host every path route lives under (#1330).
type Sites struct {
	Host string `yaml:"host"` // default "apps" → apps.<domain>
}

// SitesHost is box.yml sites.host, default apps (owner, 2026-12-04).
func (b Box) SitesHost() string { return cmp.Or(b.Sites.Host, "apps") }

// Intake: the ticket queue for wishes and escalations (#56).
type Intake struct {
	Repo  string `yaml:"repo"`  // owner/name
	Label string `yaml:"label"` // the label a wish gets; default wunsch
}

// OperatorCfg configures laib-operator.
type OperatorCfg struct {
	Enabled  bool   `yaml:"enabled"`
	Model    string `yaml:"model"`    // preset alias, default the household preset (qwen3.6-35b-a3b, #285)
	ReportAt string `yaml:"reportAt"` // "07:00"
	Tick     string `yaml:"tick"`     // "10m"
	// ContextWindow overrides the model's window in tokens (#285); 0 = ask
	// llama-server's /props
	ContextWindow int `yaml:"contextWindow"`
}

// Model is a remote OpenAI-compatible endpoint.
type Model struct {
	URL       string `yaml:"url"`       // e.g. http://192.168.1.20:11435/v1 or https://api.example/v1
	KeySecret string `yaml:"keySecret"` // name in secrets.age; empty for a loopback proxy
	Lease     string `yaml:"lease"`     // e.g. http://192.168.1.20:11435/api/model-lease (the proxy's port); empty = no lease
}

// Peer is another box running Laib.
type Peer struct {
	LanIP string `yaml:"lanIp"`
	Laib  string `yaml:"laib"` // its /ready and /routes, e.g. http://192.168.1.20:5900
}

// Registry is a Git repo whose templates/<name>/ folders are installable (#14).
type Registry struct {
	Name string `yaml:"name"`
	URL  string `yaml:"url"`
	Ref  string `yaml:"ref"`  // branch or tag; default main
	Path string `yaml:"path"` // the folder of the template folders inside the repo; default templates (#906)
}

// Updates is the window of laib-images.timer, the nightly image run (#528):
// empty days are every night, an empty time 90 minutes after the backup.
type Updates struct {
	Days []string `yaml:"days"` // Sat, Sun …
	Time string   `yaml:"time"` // "03:00"
	// Laib is Laib's own update in the same night, before the images (#547):
	// auto (the default: the newest release with binaries), off, or the
	// version to hold.
	Laib string `yaml:"laib"`
	// Auto (ADR 0037): a routine new image applies itself; "aus" stops it
	// and every new image is a card again. On by default (owner, 2026-11-28).
	Auto Switch `yaml:"auto"`
}

// Switch is an, aus or unset; box.yml with another value does not load.
type Switch string

func (w *Switch) UnmarshalYAML(n *yaml.Node) error {
	if n.Value != "an" && n.Value != "aus" {
		return fmt.Errorf("updates.auto: %q is neither an nor aus (ADR 0037)", n.Value)
	}
	*w = Switch(n.Value)
	return nil
}

// Notify is the webhook Laib posts red results, proposals and readiness
// changes to (#15). Empty means polling only.
type Notify struct {
	URL    string `yaml:"url"`
	Mail   string `yaml:"mail"`   // the owner's address for laib's mails (#393); empty: the sso service's OPERATOR_EMAIL
	Person string `yaml:"person"` // the owner in people: laib-notify tells them through the Bote first, mail is the fallback (#441)
}

// Watchdog: the outside check and the family's contact (#57).
type Watchdog struct {
	URL     string `yaml:"url"`     // a healthchecks-style ping URL outside the box
	Contact string `yaml:"contact"` // "Martin, 0170 …" — was printed on the family card; kept so a box.yml naming it loads (#798)
}

// Laib is the box page and MCP listener itself (ADR 0012): where it listens,
// and the host Caddy publishes it under for admins.
type Laib struct {
	Host   string `yaml:"host"`   // default "laib" → laib.<domain>
	Port   int    `yaml:"port"`   // default 5900
	Listen string `yaml:"listen"` // default 127.0.0.1; "0.0.0.0" lets pods reach /mcp, the nftables drop keeps the LAN out
	Group  string `yaml:"group"`  // Authelia group for the pages, default "admins"
	// HooksImage is the container template hooks run in (#36): Python, bcrypt,
	// curl, openssl. Default: the one this release pins (render.HooksImage).
	HooksImage string `yaml:"hooksImage"`
	// Enforce: the services whose reach is refused, not only reported (ADR 0042).
	Enforce []string `yaml:"enforce"`
}

// Roles names the service that plays each platform role.
type Roles struct {
	Proxy    string `yaml:"proxy"`
	SSO      string `yaml:"sso"`
	Identity string `yaml:"identity"`
	DNS      string `yaml:"dns"`
	Model    string `yaml:"model"` // the llama-server template (ADR 0011)
}

// GPU declares the box GPU and who holds it.
type GPU struct {
	Present bool   `yaml:"present"`
	Owner   string `yaml:"owner"`
}

// Backup is the restic target.
type Backup struct {
	Repo     string `yaml:"repo"`
	Schedule string `yaml:"schedule"`
	// Offsite is the second repo, off the data disk (#391): after each backup
	// its new snapshots are copied there (restic copy), with the same password.
	Offsite *Backup           `yaml:"offsite,omitempty"`
	Env     map[string]string `yaml:"env,omitempty"`     // the backend's settings (RCLONE_CONFIG_NAS_HOST …)
	Secrets []string          `yaml:"secrets,omitempty"` // secrets.age names handed to restic as environment
	Plain   bool              `yaml:"-"`                 // restic as core, not in podman unshare: a repo-to-repo copy reads no service files
	// ObjectLock: the repo is an S3 bucket with Object Lock (decision K,
	// ADR 0033): the box only adds to it, never forgets or prunes there; the
	// bucket's lock period is the retention, out of a burglar's reach.
	ObjectLock bool `yaml:"objectLock,omitempty"`
	// Keep: data folders backed up with no service declaring them, a removed
	// service's (its data stay until a human deletes them, and so does their
	// backup): ${DATA_DIR}/<folder>, one per line
	Keep []string `yaml:"keep,omitempty"`
}

// DNS is the ACME DNS-01 provider for Caddy (ADR 0007).
type DNS struct {
	Provider  string `yaml:"provider"`  // e.g. "cloudflare"; empty = HTTP-01
	SecretRef string `yaml:"secretRef"` // name in secrets.age
	// ChallengeAlias: where the TXT goes when _acme-challenge.<domain> is a
	// CNAME into the provider's zone (the domain's own DNS has no API, #378)
	ChallengeAlias string `yaml:"challengeAlias"`
}

// Policy is policy.yml.
type Policy struct {
	Tiers     []string            `yaml:"tiers"`
	Hands     map[string]Hand     `yaml:"hands"`
	Approvals map[string]Approval `yaml:"approvals"`
	// Autonomy is the dial (docs/DESIGN.md "Repair"): per proposal class
	// "auto" (laib approves, applies, rolls back on red) or "proposal"
	// (a human decides). converge is "on" or "off" (the ten-minute loop).
	// Classes: values, template-update, new-service, patch, remove.
	Autonomy map[string]string `yaml:"autonomy"`
	// Envelope: snapshot "required" (default) or "optional" — whether a
	// class-2 action may go ahead without a pre-repair snapshot (#35).
	Envelope Envelope `yaml:"envelope"`
	// Skills switches the Operator's skills (ADR 0023): "paused" rests one,
	// "active" (or absent) runs it.
	Skills map[string]string `yaml:"skills"`
	// SkillHands binds a skill to the hand it runs under (ADR 0039 §3): the
	// hand's ceiling and verbs are the most the skill can do, its
	// allowed-tools narrow that. A skill not named here runs under ops.
	SkillHands map[string]string `yaml:"skillHands"`
}

// Envelope tunes the operator's envelope.
type Envelope struct {
	Snapshot string `yaml:"snapshot"`
	// Budget is how many mutating actions (exec, write, restart, start, stop,
	// the Operator's applies) one service takes per hour from all hands
	// together before laib stops them and asks a human; 0 means the default
	// of eight (#35). The owner raised theirs to 20 on 2026-10-29.
	Budget int `yaml:"budget"`
}

// Hand is one agent identity.
type Hand struct {
	Ceiling string   `yaml:"ceiling"`
	TTL     string   `yaml:"ttl"`
	Verbs   []string `yaml:"verbs"`   // when set, the only verbs this hand may use (notify: diag, updates, inbox, note)
	Session string   `yaml:"session"` // the hand this one may get a short token of, one per session: the Werkstatt's claude (#380)
	Paths   []string `yaml:"paths"`   // with a verb list, the only paths it may propose a value at: people.*.signal, services/*/values.yml:KEY (#598)
}

// BoxHand is the hand laib's own timers run as (#444): it snapshots and
// checks the backup, nothing more. laib init writes it; Load supplies it to a
// policy.yml without one, which may narrow it but not miss it.
var BoxHand = defaults.Hands["laib"]

// NotifyHand is laib-notify's (#443): it reads diag and the image updates and
// journals a failed mail (note, tier propose); it proposes and decides nothing.
// Supplied like BoxHand to a policy.yml without one.
var NotifyHand = defaults.Hands["notify"] // inbox: the proposals it announces (#441)

// HaushaltHand and LeaseHand are laib-haushalt's and laib-lease's (ADR
// 0027): their containers call laib back with tokens of these hands.
// Supplied like BoxHand to a policy.yml without them.
// HaushaltHand and LeaseHand are the hands of Laib's own containers (ADR
// 0027), ArbeiterHand the Werkstatt's workers' (#1402). They are fixed in
// code, never written to policy.yml: a policy.yml
// naming their newer verbs (pause, resume) would make a rollback to a laib
// that does not know them refuse the whole policy. Load adds them.
var (
	// laib-haushalt's call back from behind the verb door: proposes, and the dial applies nothing of it; adds the Bote's wish as a Box-Aufgabe (#883);
	// the paths are laib zuhause's, laib person signal's (#677) and laib module's, Homes' switch (#1036); reads the Inbox back for laib wish stand (#1038)
	HaushaltHand = Hand{Ceiling: "propose", Verbs: []string{"propose", "aufgabe", "inbox"}, Paths: []string{"zuhause", "people.*.signal", "services/homes/values.yml:MODULE_AUS", "services/*/values.yml:SCANNER"}}
	// laib-lease in its container: pauses and resumes the services a GPU window stops, notes a long one
	LeaseHand = Hand{Ceiling: "apply", Verbs: []string{"status", "pause", "resume", "note"}}
	// the Auftragsbrett's workers in the Werkstatt (ADR 0038, #1402): the lane qwen's and the Claude
	// lane's. They read cards, repos and (#1400) the web, so they read the box and propose, nothing
	// else: "wer ins Netz schaut, kann höchstens vorschlagen" (owner 2026-12-06); repair is a proposal too, run once a human approves it (#441, #1489); skill and updates --now: the owner, laib#1565
	ArbeiterHand = Hand{Ceiling: "propose", Verbs: []string{"status", "diag", "auslastung", "befunde", "plan", "inspect", "read", "look", "logs", "journal", "context", "state", "planned", "backups", "net", "inbox", "template", "version", "updates", "skill", "propose", "repair"}}
)

// Approval says who may approve a tier.
type Approval struct {
	By       string `yaml:"by"`
	Snapshot string `yaml:"snapshot"`
}

// Contract is services/<name>/laib.yml.
type Contract struct {
	Name         string      `yaml:"name"`
	Title        string      `yaml:"title"`        // the plain German name the Box page shows big (#785): Jellyfin, Netzlaufwerk
	Beschreibung string      `yaml:"beschreibung"` // one short line of what it is: Filme, Serien, Musik
	Template     TemplateRef `yaml:"template"`
	// Kind: "" a service of units; "site" files Caddy serves under a path
	// of box.yml sites.host, no unit, no image (#1333).
	Kind        string      `yaml:"kind"`
	Routes      []Route     `yaml:"routes"`
	Secrets     []Secret    `yaml:"secrets"`
	OIDC        *OIDC       `yaml:"oidc"`
	Data        []DataPath  `yaml:"data"`
	Health      Health      `yaml:"health"`
	Status      *StatusFile `yaml:"status"`
	Ports       []Port      `yaml:"ports"`
	GPU         bool        `yaml:"gpu"`
	HostNetwork bool        `yaml:"hostNetwork"`
	After       []string    `yaml:"after"`    // services restarted and verified before this one (#12)
	Needs       []string    `yaml:"needs"`    // box facilities a container needs: "mcp" = laib.listen 0.0.0.0 (ADR 0012 §4, #46)
	Provides    []string    `yaml:"provides"` // purposes this service serves: photos, media, dns … (one per purpose by default)
	Uses        []string    `yaml:"uses"`     // services it talks to without after: (a box without them still loads it); their planned stops explain its errors (laib planned, #978)
	// When: a unit file exists only while one of the named values is set (#184).
	When map[string][]string `yaml:"when"`
	// Requires: a value that is set needs these set too (#184); a literal is
	// checked at load, a !secret at plan, which knows secrets.
	Requires map[string][]string `yaml:"requires"`
	// Channels: the people platforms this service delivers on, each on while
	// its value is set (ADR 0022 §3, #184).
	Channels map[string]string `yaml:"channels"`
	// Upstream: where the service's upstream lives — repo, release notes,
	// docs; the Operator's web search reads these first (#544)
	Upstream []string `yaml:"upstream"`
	// PerPerson: the template is installed once per person (#986, ADR 0029),
	// `laib add <template> --person <p>`, as the service <template>-<p>.
	PerPerson bool `yaml:"perPerson"`
	// Private: the family's data (ADR 0032). sealed: no verb looks into its
	// containers or files, for no hand; approval: an agent looks only for an
	// hour after a human approved an Einblick, and the journal keeps no output.
	Private Privacy `yaml:"private"`
	// Credentials: the files among its data that hold logins, keys, sessions
	// or tokens (#1313), host paths or globs; an agent's read, look or exec
	// that names one needs an Einblick as approval data does (ADR 0032).
	Credentials []string `yaml:"credentials"`
	// Person and PortOffset make such a service that person's instance;
	// laib add --person writes them, a template never: its units are named
	// after the service, its secrets end in _<PERSON>, its host ports are
	// the template's plus the offset, and its routes share their host with
	// the other instances (Instance).
	Person     string `yaml:"person"`
	PortOffset int    `yaml:"portOffset"`
	// Instances: the persons' instances of a per-person template this
	// service talks to, wired into one of its containers (laib#1016).
	Instances []Reach `yaml:"instances"`
	// Soak: the days a third-party image's new digest waits before it may
	// apply itself (ADR 0037); 0 = three.
	Soak int `yaml:"soak"`
	// Measure (field bug 2026-12-03, ADR 0037 §9): what the service measures
	// of itself before and after an apply restarts it; a part that worked
	// before and not after makes the apply red, and a red approval goes back.
	Measure *Measure `yaml:"measure"`
	// Updates (ADR 0037 §9): how far a new Image of the value named here
	// may apply itself, and the value that installs its extensions.
	Updates ImageRule `yaml:"updates"`
	// Entries (ADR 0041): values.yml keys starting with this prefix hold one
	// JSON object each, an entry the box adds to a list the template ships
	// (llama's presets): checked at load, a change of one a person's card.
	Entries map[string]Entries `yaml:"entries"`
	// Free: the values an agent may change without a person's yes, while the
	// new one is plain text (Plain). Every other value is a person's call.
	Free []string `yaml:"free"`
	// Reaches: the box's ports the service's containers use and no unit or
	// value shows; there, even empty, it puts the service behind the gate
	// between the programs (ADR 0042).
	Reaches []int `yaml:"reaches"`
}

// Entries: Fields an entry may have and their kind (text, name, pfad,
// zahl, ja/nein, a word, or several joined by |), the ones Required, a
// number's Min. The key's rest is the Name field upper-cased, every other
// sign an underscore, so a name is there once; the card calls it Word
// „<the Label field>“.
type Entries struct {
	Name     string             `yaml:"name"`
	Label    string             `yaml:"label"`
	Word     string             `yaml:"word"`
	Note     string             `yaml:"note"` // what the card says an approval brings
	Says     map[string]string  `yaml:"says"` // the card's words for dazu, anders, weg where the defaults are wrong (a removal: „wird gelöscht“)
	Fields   map[string]string  `yaml:"fields"`
	Required []string           `yaml:"required"`
	Min      map[string]float64 `yaml:"min"`
}

// Measure is a oneshot of the template (Unit, without [Install]) that
// writes File under ${DATA_DIR}: {"at", "version", "teile": {"<part>":
// {"name", "gesamt", "kaputt", "fehlgeschlagen", "fehler", "beispiel",
// "version", "quelle", "update"}}} — a part is one integration, its
// entities (gesamt) and how many do not answer (kaputt); an extension of
// the service's own (a custom integration) names its GitHub repository
// (quelle) and the update entity that installs it (update).
type Measure struct {
	Unit string `yaml:"unit"`
	File string `yaml:"file"`
}

// ImageRule: Image names the value (HA_IMAGE); Auto "patch" lets only a
// patch step of it apply itself — the same first two numbers, the last above
// zero (Home Assistant's 2026.12.1, never its monthly 2026.12.0); Extensions
// names the value that installs the extensions, "<update>=<version>,…".
type ImageRule struct {
	Image      string `yaml:"image"`
	Auto       string `yaml:"auto"`
	Extensions string `yaml:"extensions"`
}

// Privacy is Contract.Private: "", sealed or approval (ADR 0032); a laib.yml
// with another value does not load.
type Privacy string

func (p *Privacy) UnmarshalYAML(n *yaml.Node) error {
	if n.Value != "sealed" && n.Value != "approval" {
		return fmt.Errorf("private: %q is neither sealed nor approval (ADR 0032)", n.Value)
	}
	*p = Privacy(n.Value)
	return nil
}

// Reach wires every person's instance of Template into Unit, a .container
// of the service: URL is one Environment= listing "<person>=http://
// host.containers.internal:<port>" separated by blanks, the port the
// instance's first route's; Secret, which the template declares, reaches
// the container as Env_<PERSON>, each instance's under its own name only.
// With Value, Template is a plain one (laib#1037): URL is the one service's
// address, the value of that name when values.yml sets it, else empty.
type Reach struct {
	Template string `yaml:"template"`
	Unit     string `yaml:"unit"`
	URL      string `yaml:"url"`
	Secret   string `yaml:"secret"`
	Env      string `yaml:"env"`
	Value    string `yaml:"value"`
}

// TemplateRef says where a service's files came from.
type TemplateRef struct {
	Registry string `yaml:"registry"`
	Name     string `yaml:"name"`
	Version  int    `yaml:"version"`
}

// Route is one published hostname.
type Route struct {
	Host string `yaml:"host"`
	// Path: the route is <sites.host>.<domain>/<path>/ instead of a host of
	// its own (#1330); Load sets Host to box.yml sites.host. An app there
	// gets ${BASE_PATH}, a site (kind: site) has no port.
	Path     string   `yaml:"path"`
	Port     int      `yaml:"port"`
	Exposure string   `yaml:"exposure"` // internal | public
	Auth     string   `yaml:"auth"`     // none | one_factor | two_factor
	Outside  string   `yaml:"outside"`  // two_factor: what Authelia asks from outside the LAN, where auth is one_factor at home (laib#1131)
	Group    string   `yaml:"group"`
	Caddy    string   `yaml:"caddy"`
	Bypass   []string `yaml:"bypass"` // path prefixes that skip Authelia on this host: a token-only API (/napi/) next to pages
	// LanBypass: on a public route, path prefixes that skip Authelia from
	// the LAN only (Caddy's private_ranges, as @lan); from outside they get
	// the „Nur zu Hause“ page and never reach the service. A link that is
	// its own capability and works only in the house's Wi-Fi: Homes' guest
	// page /gast/ (homes ADR 0007).
	LanBypass []string `yaml:"lanBypass"`
	// PublicPaths: on an internal route, path prefixes served to anyone,
	// from the internet too, without a login: File Browser's share links on
	// a name that is otherwise only at home (laib#1133, decision J)
	PublicPaths []string `yaml:"publicPaths"`
	// ProxySecret names a secret Caddy sends as the header `X-<Name>-Proxy`
	// on the authenticated handler only, so the service trusts Remote-User
	// solely behind the proxy (ADR 0012 §3; Laib's own page does the same).
	ProxySecret string `yaml:"proxySecret"`
	ProxyHeader string `yaml:"proxyHeader"` // the header's name, default X-<Service>-Proxy
	// UserHeader names a secret whose value is the name of the header the app
	// takes the signed-in person from: for one that checks no proxy secret.
	UserHeader string `yaml:"userHeader"`
	// RedirectFrom: names Caddy sends to this route's host, no service behind
	// them (#360: the old entry points dopp.cloud and www. to Homes); "@" is
	// the domain itself.
	RedirectFrom []string `yaml:"redirectFrom"`
	// LoginProbe: on an auth: none route, a path the app refuses without a
	// session (401 or 403); `laib-app check` measures the app's own login
	// there (#774).
	LoginProbe string `yaml:"loginProbe"`
}

// Secret is a declared secret; non-external ones are generated once.
type Secret struct {
	Name     string `yaml:"name"`
	External bool   `yaml:"external"`
	Optional bool   `yaml:"optional"` // external and unset is fine: the unit gets an empty value (Caddy's DNS token without dns.provider)
	Mint     string `yaml:"mint"`     // a Laib token for this hand (policy.yml hands, not human), minted on first add — no manual token mint + secret set
	// DataBound: the app's data was made with it and the app reads it only
	// when it creates that data (a database's password, an admin's first
	// login), and no hook changes it inside the app: `laib secret rotate`
	// refuses it, a new value would lock the app out (#353).
	DataBound bool `yaml:"dataBound"`
	// Rotate: the template's hook changes a dataBound secret inside the app
	// (#665): `laib secret rotate` hands it the new value as
	// LAIB_ROTATE_<NAME> and takes it once the hook hands it back.
	Rotate bool `yaml:"rotate"`
	// Devices: devices on the LAN hold it too (MQTT's, Samba's), so a new
	// value locks them out until each gets it by hand: never a rotate
	// repair, and after a rotation diag offers `laib secret zurueck` (#665).
	Devices bool `yaml:"devices"`
	// Login: the secret is a human's login (#441): the recovery sheet lists
	// it, `laib recovery-sheet --vaultwarden` exports it with its password.
	Login *Login `yaml:"login"`
	// Owner: the owner brings it from outside and sets it on the box page
	// (#696, „Schlüssel hinterlegen“): only these are offered there, with
	// the template's German words. Never on a generated or minted one.
	Owner *OwnerKey `yaml:"owner"`
	// Account: the secret is the password of a service account in the
	// box's directory (the identity role, LLDAP) under this name; ${PERSON}
	// and ${SERVICE} expand. The identity service seeds it and removes it
	// once no service declares it (laib#1009, the archive's Radicale login).
	Account string `yaml:"account"`
	// Shared: the household's one value another template makes or the owner
	// sets (an external one only): a person's instance names it as it is,
	// never with _<PERSON> (#1549: the archive reads Paperless' mailbox
	// password, PAPERLESS_MAIL_PASSWORD, by reference).
	Shared bool `yaml:"shared"`
	// Was: the secret's former name (a renamed service, laib#1021): while
	// this one is missing from secrets.age, apply takes the old one's value
	// before it would generate or mint, once. The old one stays.
	Was string `yaml:"was"`
}

// OwnerKey is what the key page tells the owner about one key: what it is
// (label), what it brings the household (warum), where to get it (hilfe,
// link; ${DOMAIN} in the link is the box's domain).
type OwnerKey struct {
	Label string `yaml:"label"`
	Warum string `yaml:"warum"`
	Hilfe string `yaml:"hilfe"`
	Link  string `yaml:"link"`
}

// Login: user is a literal or ${KEY} of values.yml, host a route host;
// path and note are optional.
type Login struct {
	User string `yaml:"user"`
	Host string `yaml:"host"`
	Path string `yaml:"path"`
	Note string `yaml:"note"`
}

// OIDC is the service's Authelia client.
type OIDC struct {
	ClientID                string   `yaml:"clientId"`
	RedirectURIs            []string `yaml:"redirectUris"`
	Scopes                  []string `yaml:"scopes"`
	TokenEndpointAuthMethod string   `yaml:"tokenEndpointAuthMethod"` // how the app sends its secret: client_secret_basic (default) or client_secret_post (#251)
}

// DataPath is a path to back up (or explicitly not).
type DataPath struct {
	Path   string `yaml:"path"`
	Backup *bool  `yaml:"backup"`
	// Quiesce: the service is stopped while this path is snapshotted (a
	// database copied live is not a backup, #40): stop, snapshot, start.
	Quiesce bool `yaml:"quiesce"`
	// Was: the path's former place (a renamed service, laib#1021): while
	// this one is missing or empty, apply renames the old one here, after
	// the old units stopped and before anything mounts it.
	Was string `yaml:"was"`
}

// Health is what apply verifies.
// StatusFile is what a service says about itself beyond up and down (#309):
// a JSON file it keeps, {"at": RFC3339, "detail": "…", "findings":
// [{"severity", "detail", "fix"}]}. laib reads it fresh on every status,
// /ready and diag, with its age. Check names a oneshot of the service that
// refreshes it: laib starts it, without waiting, when someone looks at diag
// or the Box page and the file is older than Stale (default 5m). A service
// whose own state changes writes the file itself and needs no check.
type StatusFile struct {
	File  string `yaml:"file"`  // under ${DATA_DIR}
	Check string `yaml:"check"` // a .service of the template without [Install]
	Stale string `yaml:"stale"` // a duration, default 5m
	Busy  *Busy  `yaml:"busy"`  // #908: mid-work by its own word, no repair restart
}

// Busy names the status file's field and its values that say the service
// is mid-work (scan: zustand scannt), and how long after the file's at
// that is believed (default 30m): a red waits that long, then is red.
type Busy struct {
	Field  string   `yaml:"field"`
	Values []string `yaml:"values"`
	Grace  string   `yaml:"grace"`
}

type Health struct {
	HTTP string `yaml:"http"`
	// Expect names the codes a probe answers when it is not 2xx/3xx (an
	// API that challenges with 401); set, only these are green (#288).
	Expect []int `yaml:"expect"`
	// None says why there is no probe (MQTT speaks no HTTP …): the unit
	// state is the check. Lint wants one of the two (#46).
	None string `yaml:"none"`
}

// Answers says whether a probe's status code means the service is up:
// 2xx/3xx, or exactly the declared codes. 404 is a wrong path, not a live app.
func (h Health) Answers(code int) bool {
	if len(h.Expect) == 0 {
		return code >= 200 && code < 400
	}
	for _, c := range h.Expect {
		if c == code {
			return true
		}
	}
	return false
}

// Port is a published host port; LAN=false renders an nftables drop.
type Port struct {
	Port int      `yaml:"port"`
	LAN  bool     `yaml:"lan"`
	When []string `yaml:"when"` // the port exists only while one of these values is set (#190), like a unit under Contract.When
	// Devices names a value of LAN addresses (IPv4, blank-separated) that
	// reach this lan: false port anyway; From redirects their connections to
	// that port of the box here: a robot that knows only its cloud's 443,
	// whose DNS answers it with the box (laib#1593).
	Devices string `yaml:"devices"`
	From    int    `yaml:"from"`
}

// DeviceAddrs: the addresses a port's Devices value names, none without one.
func (svc *Service) DeviceAddrs(p Port) []string {
	if p.Devices == "" {
		return nil
	}
	return strings.Fields(svc.Values[p.Devices].Literal)
}

// Value is one entry of values.yml: a literal or a secret reference.
type Value struct {
	Literal string
	Secret  string // set when the value was `!secret NAME`
}

// Set: the value is a non-empty literal. ~, null and blanks load as empty;
// `false` is text and counts; a !secret never does, plan does not know it.
func (svc *Service) Set(name string) bool { return svc.Values[name].Literal != "" }

// Uses: one of the service's units names a value starting with prefix.
func (svc *Service) Uses(prefix string) bool {
	for _, content := range svc.Units {
		if slices.ContainsFunc(Placeholders(content), func(v string) bool { return strings.HasPrefix(v, prefix) }) {
			return true
		}
	}
	return false
}

// Unmet lists what `requires` leaves open: with secrets nil the literal
// values (load), with secrets the !secret ones (plan, render).
func (svc *Service) Unmet(secrets map[string]string) []string {
	var out []string
	for _, v := range slices.Sorted(maps.Keys(svc.Contract.Requires)) {
		if !svc.Set(v) {
			continue
		}
		for _, w := range svc.Contract.Requires[v] {
			switch ref := svc.Values[w].Secret; {
			case secrets == nil && ref == "" && !svc.Set(w):
				out = append(out, fmt.Sprintf("%s is set, so %s must be too", v, w))
			case secrets != nil && ref != "" && secrets[ref] == "":
				out = append(out, fmt.Sprintf("%s is set, so the secret %s must be too (laib secret set %s)", v, ref, ref))
			}
		}
	}
	return out
}

// Service is one services/<name>/ folder.
type Service struct {
	Name     string
	Dir      string
	off      []string // units `when` turned off, and why (#184)
	Contract Contract
	Values   map[string]Value
	Units    map[string]string // file name -> template content with ${VAR}
	Assets   map[string]string // file name -> content copied as is (presets.json …)
	Hooks    map[string]string // pre-start, post-deploy -> content; laib runs them, render hashes them (#496)
	Site     map[string]string // kind: site: the files Caddy serves, name -> content (#1333)
}

// BaseDir (services/<name>/.template) holds each template file as the last
// add or update copied it in (#511): the base of the next update's
// three-way merge. Nothing else reads it, and it is never run.
const BaseDir = ".template"

// State is the whole repo, loaded.
type State struct {
	Dir      string
	Box      Box
	Policy   Policy
	Services map[string]*Service
	Ignore   []string
	// Warnings are findings that do not stop a load but belong in a plan
	// and in a proposal's text: today, two services serving one purpose.
	Warnings []string
	// Off says which units `when` turned off and why; plan prints it (#184).
	Off []string
}

// DefaultPolicy is the policy.yml laib init writes, and the one place the
// built-in hands' verbs are defined (#575): a box from before a release gets
// the verbs its built-in hands lack as a proposal (inbox.ProposeDefaults).
const DefaultPolicy = "tiers: [read, propose, apply, destroy]\nhands:\n  resident: {ceiling: read, verbs: [status]}   # no token is minted for it: is the box up, nothing else (#1365)\n  ops: {ceiling: apply}          # the operator (ADR 0013): observe unbounded, correct inside the envelope\n  laib: {ceiling: propose, verbs: [backup, diag]}   # laib's own timers (#444): the nightly backup, its check, the snapshot before an image update\n  notify: {ceiling: propose, verbs: [diag, updates, inbox, note]}   # laib-notify (#443, #441): tells the owner through the Bote, mail as fallback; reads, journals a failed send\n  pi: {ceiling: propose, verbs: [status, diag, auslastung, befunde, plan, inspect, read, look, logs, journal, context, state, planned, backups, net, inbox, template, version, updates, propose, note, escalate, wish]}   # pi in the Werkstatt (autoloop, pi-web) until ADR 0038 retires it: looks, proposes, notes, escalates, wishes (#1365)\n  bote: {ceiling: propose, verbs: [status, diag, inbox, journal, note, escalate, propose, wish, aufgabe, person_signal, scan]}   # the Bote on Signal (ADR 0016): what its SOUL and plugins call (#1365) — reads the box, proposes, notes, escalates, wishes, walks a person through a Box-Aufgabe, proposes a Signal number, scans a stack (#568); never approves\n  homes: {ceiling: apply, verbs: [status, inbox, restart, person_invite, person_pending, person_signal, calendar, zuhause, scan, note, aufgabe, wish, module, befunde, skill], paths: [zuhause, people.*.signal]}   # the family's pages, Homes (haus#1, ADR 0031: was the hand haus): looks, restarts, invites residents (admins only on the Homes side, #360) and proposes their Signal number (#596, a path grant #598), connects calendars (#495), proposes the address (#561), orders a scan (#568), journals who switched in Home Assistant (#591), keeps the box's to-do list for the admin (#674, haus#115), wishes for a module and reads its state (#1038), proposes which modules stay off (#1036), shows the last diag's findings without running one (befunde, 2026-11-06); the load and the journal are Laib's own page's (#1404, #1406), lists the skills for its Skills area, read only (skill, ADR 0039 §6), decides nothing\n  claude: {ceiling: apply, ttl: 8h}\n  werkstatt: {ceiling: read, verbs: [session], session: claude}   # the Werkstatt (#380): gets a claude token per session, with claude's ttl; nothing else\n  pflicht-lesen: {ceiling: propose, verbs: [status, diag, journal, inbox, note]}   # ADR 0039 §3: the Pflichten that read the box and write a note (morgenbericht); no token is minted for it, the Operator calls with its own and the kernel holds the skill to this hand\n  pflicht-vorschlagen: {ceiling: propose, verbs: [status, diag, logs, journal, inbox, state, planned, updates, note, propose, repair, wish, aufgabe, backup]}   # ADR 0039 §3: the Pflichten that also propose, wish, file a Box-Aufgabe or check the backup — never restart, apply, exec or write\n  human: {ceiling: destroy}\nskillHands:   # ADR 0039 §3: the hand each Pflicht runs under, the owner's decision; one not named runs under ops\n  aktualisierung: pflicht-vorschlagen\n  durchgang: pflicht-vorschlagen\n  durchsicht: pflicht-vorschlagen\n  lehre: pflicht-vorschlagen\n  morgenbericht: pflicht-lesen\n  nutzung: pflicht-vorschlagen\n  routineblick: pflicht-vorschlagen\n  sicherung: pflicht-vorschlagen\n  versionen: pflicht-vorschlagen\n  vorfall: ops   # restarts and applies its own proposal inside the envelope (ADR 0023 §4)\napprovals:\n  destroy: {by: human, snapshot: required}\nautonomy:\n  converge: on            # the ten-minute loop re-applies drift and restarts units\n  values: auto            # laib applies, rolls back on red\n  template-update: proposal\n  patch: proposal\n  new-service: proposal   # adds surface: a human decides\n  # whatever the dial says: a change the content review marks (a script on the box, a public route,\n  # policy.yml, a token, a host folder …) waits for a human (#34)\n  # remove is never auto; a public route is always a human's call\n"

var defaults = func() (p Policy) {
	if err := yaml.Unmarshal([]byte(DefaultPolicy), &p); err != nil {
		panic(err)
	}
	return p
}()

// DefaultAssistant is the assistant's name on a box whose box.yml names
// none (ADR 0030): „Homes“, spoken like Holmes.
const DefaultAssistant = "Homes"

// assistantName: one word of letters, so it reaches a unit's Environment=
// and a sentence as it is (#627: an unquoted space splits the value).
var assistantName = regexp.MustCompile(`^\p{L}{1,32}$`)

// Wakewords are the wake words a box may choose (ADR 0030, 2026-12-04): the
// models both the Voice PE's firmware (microWakeWord) and openWakeWord ship
// built in, by id, with the phrase the device's select offers.
var Wakewords = map[string]string{"okay_nabu": "Okay Nabu", "hey_jarvis": "Hey Jarvis", "hey_mycroft": "Hey Mycroft"}

// defaultAssistant fills in the name and the wake word and refuses a name
// that is not a word or a wake word no speaker ships.
func (b *Box) defaultAssistant() []error {
	b.Assistant, b.Wakeword = cmp.Or(b.Assistant, DefaultAssistant), cmp.Or(b.Wakeword, "okay_nabu")
	if !assistantName.MatchString(b.Assistant) {
		return []error{fmt.Errorf("box.yml assistant: %q is not one word of letters (e.g. Homes)", b.Assistant)}
	}
	if Wakewords[b.Wakeword] == "" {
		return []error{fmt.Errorf("box.yml wakeword: %q is not one of okay_nabu, hey_jarvis, hey_mycroft", b.Wakeword)}
	}
	return nil
}
