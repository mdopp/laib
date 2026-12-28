// Package render turns a loaded state into the files that go on the box.
// Pure: state in, files out. Golden-tested (docs/TESTING.md).
package render

import (
	"cmp"
	"crypto/sha256"
	"crypto/sha512"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"maps"
	"net/url"
	"path/filepath"
	"regexp"
	"slices"
	"sort"
	"strings"
	"time"
	"unicode"

	"golang.org/x/crypto/pbkdf2"

	"github.com/mdopp/gestaltung"
	"github.com/mdopp/laib/internal/state"
)

// Output maps a relative path to file content. Paths:
//
//	quadlet/<service>/<file>      → ~/.config/containers/systemd/<service>/<file>
//	caddy/Caddyfile               → /mnt/data/laib/render/caddy/Caddyfile
//	status/fallback.html          → /mnt/data/laib/render/status/… (Caddy's /srv/status, #1043)
//	authelia/laib-access.yml      → /mnt/data/laib/render/authelia/…
//	authelia/laib-clients.yml
//	adguard/rewrites.json
//	nftables/laib.nft
type Output map[string]string

// Placeholder is what a secret renders as when no secret values are given
// (lint, review) and what Redact turns a real value back into.
func Placeholder(name string) string { return "${secret:" + name + "}" }

// Render produces every file. secrets may be nil: then secret references
// render as placeholders, which is what `laib template lint` and a review
// see. Plan and apply pass the real values; an unset one renders empty.
func Render(st *state.State, secrets map[string]string) (Output, error) {
	out := Output{}
	for _, name := range st.ServiceNames() {
		svc := st.Services[name]
		if unmet := svc.Unmet(secrets); secrets != nil && len(unmet) > 0 {
			return nil, fmt.Errorf("services/%s: %s", name, strings.Join(unmet, "; ")) // before anything is written (#184)
		}
		vars := variables(st, svc, secrets)
		for file, content := range svc.Units {
			if err := secretOffEnvironment(svc, file, content); err != nil {
				return nil, err
			}
			switch strings.TrimPrefix(filepath.Ext(file), ".") {
			case "service", "timer":
				out["systemd/"+file] = substitute(content, vars) // a plain host unit next to laib's own
			default:
				unit, _, err := secretEnv(svc, file, content, vars)
				if err != nil {
					return nil, err
				}
				// laib-lease runs from the image this laib was released with (ADR 0027)
				out["quadlet/"+name+"/"+file] = strings.ReplaceAll(unit, "\nImage="+LeaseLatest+"\n", "\nImage="+LeaseImage+"\n")
			}
		}
		for file, content := range svc.Assets {
			out["quadlet/"+name+"/"+file] = content
		}
		maps.Copy(out, own(name, svc)) // its values hash, or a site's files (#1333)
		if len(svc.Hooks) > 0 {
			out["quadlet/"+name+"/"+HooksFile] = hooks(name, svc)
		}
	}
	if uses(st, "PEOPLE_REV") {
		// box.yml people for bote-notify (ADR 0022 §3), mounted as a folder so a rewrite is seen
		out["people/people.json"] = st.PeopleJSON()
	}
	if st.Box.Roles.Proxy != "" {
		out["caddy/Caddyfile"] = caddyfile(st, secrets)
	}
	maps.Copy(out, lanFallback(st))
	maps.Copy(out, appsIndex(st))
	if st.Box.Roles.SSO != "" {
		out["authelia/laib-access.yml"] = autheliaAccess(st)
		out["authelia/laib-clients.yml"] = autheliaClients(st, secrets)
	}
	if st.Box.Roles.Identity != "" {
		// the service accounts the identity service seeds (laib#1009): names, never a password;
		// its hook removes an account it seeded that is gone from here
		b, _ := json.MarshalIndent(append([]state.Account{}, st.Accounts()...), "", "  ") // [] when none
		out["identity/accounts.json"] = string(b) + "\n"
	}
	if st.Box.Roles.DNS != "" && st.Box.LanIP != "" {
		out["adguard/rewrites.json"] = adguardRewrites(st)
	}
	if nft := nftables(st, gate(st, out)); nft != "" {
		out["nftables/laib.nft"] = nft
	}
	if st.Box.Backup.Repo != "" {
		out["systemd/laib-backup.service"] = backupService()
		out["systemd/laib-backup.timer"] = backupTimer(st.Box.Backup.Schedule)
		// the monthly restore test (#40): restic check on a sample plus one path restored and compared
		out["systemd/laib-backup-check.service"] = "# Rendered by laib: the monthly restore test (laib backup check).\n[Unit]\nDescription=Laib backup check\n\n[Service]\nType=oneshot\nExecStart=/var/opt/laib/laib backup check\nEnvironment=LAIB_HOME=/mnt/data/laib\nEnvironment=LAIB_ACTOR=laib\n"
		out["systemd/laib-backup-check.timer"] = "# Rendered by laib: once a month, a restore test.\n[Unit]\nDescription=Laib backup check timer\n\n[Timer]\nOnCalendar=monthly\nPersistent=true\nRandomizedDelaySec=1h\n\n[Install]\nWantedBy=timers.target\n"
	}
	// Laib's own programs in their containers (ADR 0027)
	if st.Box.Operator.Enabled {
		out["quadlet/laib-operator/laib-operator.container"], _ = operatorUnit(st, secrets)
	}
	out["quadlet/laib-haushalt/laib-haushalt.container"], _ = haushaltUnit(st, secrets)
	out["quadlet/laib-updater/laib-updater.container"], _ = updaterUnit(st, secrets)
	if notifier(st) {
		out["quadlet/laib-notify/laib-notify.container"], _ = notifyUnit(st, secrets)
		out["systemd/laib-notify.timer"] = "# Rendered by laib: the watchdog ping and the owner's mail every five minutes (#443).\n[Unit]\nDescription=Laib notify timer\n\n[Timer]\nOnBootSec=2m\nOnUnitActiveSec=5m\n\n[Install]\nWantedBy=timers.target\n"
	}
	if st.Policy.Autonomy["converge"] == "on" {
		out["systemd/laib-converge.service"] = "# Rendered by laib: the converge loop (docs/DESIGN.md Repair).\n[Unit]\nDescription=Laib converge\n\n[Service]\nType=oneshot\nExecStart=/var/opt/laib/laib converge\nEnvironment=LAIB_HOME=/mnt/data/laib\nEnvironment=LAIB_ACTOR=laib\n"
		out["systemd/laib-converge.timer"] = "# Rendered by laib: every ten minutes, and after boot.\n[Unit]\nDescription=Laib converge timer\n\n[Timer]\nOnBootSec=2m\nOnUnitActiveSec=10m\n\n[Install]\nWantedBy=timers.target\n"
	}
	if v := st.Policy.Autonomy["template-update"]; v != "" && len(st.Box.Registries) > 0 {
		out["systemd/laib-template-sync.service"] = "# Rendered by laib: pull registries and propose template updates.\n[Unit]\nDescription=Laib template sync\n\n[Service]\nType=oneshot\nExecStart=/var/opt/laib/laib template sync --propose\nEnvironment=LAIB_HOME=/mnt/data/laib\nEnvironment=LAIB_ACTOR=laib\n"
		out["systemd/laib-template-sync.timer"] = "# Rendered by laib: weekly, inside the update window's day when one is set.\n[Unit]\nDescription=Laib template sync timer\n\n[Timer]\nOnCalendar=Sat *-*-* 04:00:00\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n"
	}
	// #528: the images of the services without data, nightly after the
	// backup (box.yml updates: days and time; default every night, 90 minutes
	// after backup.schedule). It replaces podman auto-update, whose timer
	// stays masked (ADR 0002 amendment).
	bt, _ := time.Parse("15:04", cmp.Or(st.Box.Backup.Schedule, "03:00"))
	at := strings.TrimSpace(strings.Join(st.Box.Updates.Days, ",") + " *-*-* " + cmp.Or(st.Box.Updates.Time, bt.Add(90*time.Minute).Format("15:04")) + ":00")
	// #547: Laib itself first (box.yml updates.laib); a failed self-update never stops the image run
	out["systemd/laib-images.service"] = "# Rendered by laib (#528, #547): Laib's own update, then the images laib keeps current, verify, the previous one back on red.\n[Unit]\nDescription=Laib images\n\n[Service]\nType=oneshot\nExecStartPre=-/bin/bash /var/opt/laib/self-update.sh\nExecStart=/var/opt/laib/laib updates --run\nExecStartPost=-/var/opt/laib/laib template sync --propose\nEnvironment=LAIB_HOME=/mnt/data/laib\nEnvironment=LAIB_ACTOR=laib\nEnvironment=LAIB_UPDATE=" + cmp.Or(st.Box.Updates.Laib, "auto") + "\n"
	out["systemd/laib-images.timer"] = "# Rendered by laib from box.yml updates and backup.schedule (#528).\n[Unit]\nDescription=Laib images timer\n\n[Timer]\nOnCalendar=" + at + "\nRandomizedDelaySec=15m\n\n[Install]\nWantedBy=timers.target\n"
	return out, nil
}

// BackupPaths lists what `laib backup` snapshots: the state repo, the
// journal and every declared data path not marked backup: false, with
// ${DATA_DIR} expanded. Sorted and deduplicated.
func BackupPaths(st *state.State, stateDir, journalDir string) []string {
	seen := map[string]bool{stateDir: true, journalDir: true}
	out := []string{stateDir, journalDir}
	add := func(path string) {
		if p := strings.ReplaceAll(path, "${DATA_DIR}", st.Box.DataDir); !seen[p] {
			seen[p] = true
			out = append(out, p)
		}
	}
	for _, name := range st.ServiceNames() {
		for _, d := range st.Services[name].Contract.Data {
			if d.Backup == nil || *d.Backup {
				add(d.Path)
			}
		}
	}
	for _, k := range st.Box.Backup.Keep { // a removed service's data: backed up until a human deletes them
		add(k)
	}
	sort.Strings(out[2:])
	return out
}

// ValuesFile holds a service's values (#364): a value only a hook reads
// changes no unit, and through this file it is still a change of the
// service, so apply re-runs its hooks and restarts it. Quadlet ignores it.
const ValuesFile = "values.laib"

// HooksFile holds a hash of each hook (#496): a template update that only
// changes pre-start or post-deploy changes no unit, and through this file
// it is still a change of the service, so apply runs the new hook.
const HooksFile = "hooks.laib"

func hooks(name string, svc *state.Service) string {
	b := "# Rendered by laib: the hooks of " + name + " (#496), by their hash.\n"
	for _, h := range slices.Sorted(maps.Keys(svc.Hooks)) {
		b += fmt.Sprintf("%s=sha256:%x\n", h, sha256.Sum256([]byte(svc.Hooks[h])))
	}
	return b
}

func values(name string, svc *state.Service) string {
	var b strings.Builder
	b.WriteString("# Rendered by laib: the values of " + name + " (#364); a secret by its name only.\n")
	for _, k := range slices.Sorted(maps.Keys(svc.Values)) {
		v := svc.Values[k].Literal
		if s := svc.Values[k].Secret; s != "" {
			v = "!secret " + s
		}
		b.WriteString(k + "=" + v + "\n")
	}
	return b.String()
}

func backupService() string {
	return "# Rendered by laib: the nightly backup run (docs/BACKUP.md).\n[Unit]\nDescription=Laib backup\n\n[Service]\nType=oneshot\nExecStart=/var/opt/laib/laib backup\nEnvironment=LAIB_HOME=/mnt/data/laib\nEnvironment=LAIB_ACTOR=laib\n"
}

func backupTimer(schedule string) string {
	schedule = cmp.Or(schedule, "03:00")
	return "# Rendered by laib from box.yml backup.schedule.\n[Unit]\nDescription=Laib backup timer\n\n[Timer]\nOnCalendar=*-*-* " + schedule + ":00\nPersistent=true\nRandomizedDelaySec=10m\n\n[Install]\nWantedBy=timers.target\n"
}

// Redact replaces every secret value in the output with its placeholder, so
// a diff or a repo copy never carries a secret.
func Redact(out Output, secrets map[string]string) Output {
	if len(secrets) == 0 {
		return out
	}
	red := Output{}
	for p, c := range out {
		for name, val := range secrets {
			if val != "" {
				c = strings.ReplaceAll(c, val, Placeholder(name))
			}
		}
		red[p] = c
	}
	return red
}

// ProxySecret is the header value Caddy adds so the pages know a request
// came through Authelia and not from a process on the box (ADR 0012).
const ProxySecret = "LAIB_PROXY_SECRET"

// SecretNames lists every secret a state declares, sorted. Laib's own proxy
// secret is always declared when a proxy role exists.
// ModelKeySecret is the model key's name in secrets.age: declared by the
// model role's template on the GPU box, set by hand on a box that uses a
// remote proxy (box.yml model.keySecret).
const ModelKeySecret = "MODEL_API_KEY"

func SecretNames(st *state.State) []state.Secret {
	var out []state.Secret
	if st.Box.Roles.Proxy != "" {
		out = append(out, state.Secret{Name: ProxySecret})
	}
	if st.Box.Model.KeySecret != "" {
		out = append(out, state.Secret{Name: st.Box.Model.KeySecret, External: true})
	}
	if st.Box.Operator.Enabled {
		out = append(out, state.Secret{Name: OperatorToken, External: true}) // minted by laib operator enable
	}
	if notifier(st) {
		out = append(out, state.Secret{Name: NotifyToken, External: true, Mint: "notify"}) // minted on apply
	}
	out = append(out, state.Secret{Name: HaushaltToken, External: true, Mint: "haushalt"}, state.Secret{Name: HaushaltKey}) // laib-haushalt's call back (minted on apply), the door's key (generated), ADR 0027
	out = append(out, state.Secret{Name: UpdaterKey})                                                                       // laib-updater's one credential, the door's key (generated), ADR 0035
	for _, name := range st.ServiceNames() {
		svc := st.Services[name]
		out = append(out, svc.Contract.Secrets...) // a name seeded here and read elsewhere as external sorts first (#1168)
		if svc.Contract.OIDC != nil {
			out = append(out, state.Secret{Name: state.OIDCSecretName(svc.Contract.OIDC.ClientID)})
		}
	}
	sort.SliceStable(out, func(i, j int) bool { return !out[i].External && out[j].External }) // a name seeded by one template and read as external by another: the seeding first (#1168)
	sort.SliceStable(out, func(i, j int) bool { return out[i].Name < out[j].Name })
	return out
}

// OwnerSecret is a key the owner brings from outside (#696) and the
// service whose template asks for it.
type OwnerSecret struct {
	Service string
	state.Secret
}

// OwnerSecrets: the secrets a template marks owner:, by service, once
// each; never one another declaration has the box make or mint. A peer
// box's model key (box.yml model.keySecret, no template) is the owner's too.
func OwnerSecrets(st *state.State) []OwnerSecret {
	made := map[string]bool{}
	for _, d := range SecretNames(st) {
		made[d.Name] = made[d.Name] || !d.External || d.Mint != ""
	}
	var out []OwnerSecret
	if k := st.Box.Model.KeySecret; k != "" && !made[k] {
		out = append(out, OwnerSecret{"", state.Secret{Name: k, External: true, Owner: &state.OwnerKey{Label: "Sprachmodell: Schlüssel",
			Warum: "Damit spricht die Box mit dem Sprachmodell einer anderen Box oder eines Anbieters.", Hilfe: "Derselbe Wert wie MODEL_API_KEY auf der Box mit dem Sprachmodell, oder der API-Schlüssel des Anbieters."}}})
	}
	if len(st.Box.Registries) > 0 && !made[GHCRKey] { // the household's own images, private on ghcr.io (#1331)
		out = append(out, OwnerSecret{"", state.Secret{Name: GHCRKey, External: true, Owner: &state.OwnerKey{Label: "GitHub: Programme der Werkstatt laden",
			Warum: "Damit die Box die Programme aus deinem GitHub laden kann, ohne dass du jedes Paket öffentlich machst. Er darf nur lesen.",
			Hilfe: "Auf GitHub: Settings → Developer settings → Personal access tokens → Tokens (classic) → Generate new token (classic), nur das Häkchen „read:packages“, Ablauf nach Wahl. Den Token hier einfügen.",
			Link:  "https://github.com/settings/tokens/new?scopes=read:packages&description=laib-box-ghcr-read"}}})
	}
	if len(st.Box.Registries) > 0 && !made[PRKey] { // the owner's approve merges a new page's pull request (#1332)
		out = append(out, OwnerSecret{"", state.Secret{Name: PRKey, External: true, Owner: &state.OwnerKey{Label: "GitHub: neue Seiten zusammenführen",
			Warum: "Damit dein Freigeben einer neuen Seite ihren Pull Request auf GitHub zusammenführt. Ohne ihn wartet die Karte.",
			Hilfe: "Auf GitHub: Settings → Developer settings → Fine-grained tokens → Generate new token; Repository access: Only select repositories, nur das Repo der Seiten (mdopp/laib-apps); Permissions: Contents „Read and write“ und Pull requests „Read and write“, sonst nichts. Den Token hier einfügen.",
			Link:  "https://github.com/settings/personal-access-tokens/new"}}})
	}
	for _, name := range st.ServiceNames() {
		for _, d := range st.Services[name].Contract.Secrets {
			if d.Owner != nil && !made[d.Name] && !slices.ContainsFunc(out, func(o OwnerSecret) bool { return o.Name == d.Name }) {
				out = append(out, OwnerSecret{name, d})
			}
		}
	}
	return out
}

// GHCRKey is the owner's read-only token for the household's images on
// ghcr.io (#1331, apply.RegistryLogin).
const GHCRKey = "GHCR_READ_TOKEN"

// PRKey is the owner's bot key that merges a new page's pull request on
// the approve and closes it on a no (#1332, inbox.mergePR).
const PRKey = "PR_BOT_TOKEN"

// KeyLink is the box page's form for exactly one key (#696): what a
// finding, or another app's settings, points the owner to.
func KeyLink(st *state.State, name string) string {
	return PageLink(st, "/schluessel?name="+url.QueryEscape(name))
}

// PageLink is a path on the box page, e.g. /inbox#12.
func PageLink(st *state.State, path string) string {
	return "https://" + fqdn(st, st.Box.Laib.Host) + path
}

// SecretUsers are the services that reference a secret in a value or
// declare it, OIDC secrets for their client (#17): what applies again
// when its value changes.
func SecretUsers(st *state.State, name string) []string {
	var out []string
	for _, svcName := range st.ServiceNames() {
		svc := st.Services[svcName]
		uses := slices.ContainsFunc(svc.Contract.Secrets, func(d state.Secret) bool { return d.Name == name }) ||
			svc.Contract.OIDC != nil && strings.HasPrefix(name, "OIDC_")
		for _, v := range svc.Values {
			uses = uses || v.Secret == name
		}
		if uses {
			out = append(out, svcName)
		}
	}
	return st.Order(out)
}

func variables(st *state.State, svc *state.Service, secrets map[string]string) map[string]string {
	vars := map[string]string{
		"DOMAIN":   st.Box.Domain,
		"DATA_DIR": st.Box.DataDir,
		"TZ":       st.Box.Timezone,
		"SERVICE":  svc.Name,
		"PERSON":   svc.Contract.Person, // a person's instance (#986)
		"LAN_IP":   st.Box.LanIP,
		// an app on a path of box.yml sites.host builds its links from it (#1330)
		"BASE_PATH": svc.BasePath(),
		// the box page, never a hard-coded laib.<domain> (#381)
		"LAIB_PAGE_URL": "https://" + fqdn(st, st.Box.Laib.Host) + "/",
		"APPS_URL":      appsURL(st),
	}
	maps.Copy(vars, ModelVars(st, secrets))
	vars["ASSISTANT"] = st.Box.Assistant // the name the family talks to (ADR 0030)
	vars["WAKEWORD"], vars["WAKEWORD_PHRASE"] = st.Box.Wakeword, state.Wakewords[st.Box.Wakeword]
	vars["PEOPLE_REV"], vars["NOTIFY_PERSON"], vars["BOTE_SIGNAL"] = st.PeopleRev(), st.Box.Notify.Person, st.BoteSignal()
	maps.Copy(vars, st.ZuhauseVars())
	maps.Copy(vars, resolveValues(svc, secrets, vars))
	return vars
}

// Values are a service's values.yml as a unit and a hook get them: a secret
// resolved, and a builtin inside a literal rendered (#647: the homes
// template's RADICALE_PUBLIC_URL: https://caldav.${DOMAIN} reached Homes as
// https://caldav.). Only builtins: one value naming another stays as written.
func Values(st *state.State, svc *state.Service, secrets map[string]string) map[string]string {
	return resolveValues(svc, secrets, variables(st, svc, secrets))
}

func resolveValues(svc *state.Service, secrets, vars map[string]string) map[string]string {
	builtins := map[string]string{}
	for _, k := range state.Builtins {
		builtins[k] = vars[k]
	}
	out := map[string]string{}
	for k, v := range svc.Values {
		if v.Secret != "" {
			out[k] = secretValue(secrets, v.Secret)
			continue
		}
		out[k] = substitute(v.Literal, builtins)
	}
	return out
}

// ModelVars are the builtins MODEL_URL, MODEL_LEASE and MODEL_KEY as units
// and hooks get them. Both read them in a container, whose 127.0.0.1 is its
// own: the model role's proxy and lease are host.containers.internal there
// (ADR 0007, #198, #200); no template's host .service reads them. The key
// is box.yml's, or the local proxy's own (the llama template declares it):
// the Bote, the Werkstatt and the Operator take the lease with it (#42).
func ModelVars(st *state.State, secrets map[string]string) map[string]string {
	inContainer := func(url string) string {
		return strings.Replace(url, "://127.0.0.1:", "://host.containers.internal:", 1)
	}
	key := ""
	if st.Box.Model.KeySecret != "" {
		key = secretValue(secrets, st.Box.Model.KeySecret)
	} else if st.Box.Roles.Model != "" {
		key = secretValue(secrets, ModelKeySecret)
	}
	return map[string]string{"MODEL_URL": inContainer(st.ModelURL()), "MODEL_LEASE": inContainer(st.ModelLease()), "MODEL_KEY": key}
}

// uses: some service's unit names a value starting with prefix (PEOPLE_REV).
func uses(st *state.State, prefix string) bool {
	return slices.ContainsFunc(slices.Collect(maps.Values(st.Services)), func(svc *state.Service) bool { return svc.Uses(prefix) })
}

// secretValue: the placeholder only while no secrets are given (plan,
// lint); with them an unset secret is an empty value, never the
// placeholder text (#185), as in a hook's LAIB_SECRET_<NAME>.
func secretValue(secrets map[string]string, name string) string {
	if secrets == nil {
		return Placeholder(name)
	}
	return secrets[name]
}

// PodmanSecrets: every podman secret the rendered units name (#224), name →
// value. Apply hands each to podman on stdin before a unit starts.
func PodmanSecrets(st *state.State, secrets map[string]string) map[string]string {
	all := map[string]string{}
	for _, name := range st.ServiceNames() {
		svc := st.Services[name]
		vars := variables(st, svc, secrets)
		for file, content := range svc.Units {
			_, sec, _ := secretEnv(svc, file, content, vars) // Render reported an error first
			maps.Copy(all, sec)
		}
	}
	if st.Box.Operator.Enabled {
		_, sec := operatorUnit(st, secrets)
		maps.Copy(all, sec)
	}
	if notifier(st) {
		_, sec := notifyUnit(st, secrets)
		maps.Copy(all, sec)
	}
	_, sec := haushaltUnit(st, secrets)
	maps.Copy(all, sec)
	_, sec = updaterUnit(st, secrets)
	maps.Copy(all, sec)
	return all
}

// secretEnv substitutes a unit; in a .container each Environment= line that
// names a secret-backed value becomes Secret=<name>,type=env,target=<KEY>
// (#224), and Secret=${VALUE},type=mount,target=<file> names the podman
// secret mounted as /run/secrets/<file> (laib#1009): Quadlet puts every
// Environment= value on podman run's argv, where ps shows it to every user on the box. The values come back under the
// names. An empty value stays an empty Environment= line: nothing to hide,
// and podman refuses an empty secret. What podman cannot take as one secret
// (two assignments, a key with a comma, quote or blank) is an error, never
// an Environment= line.
func secretEnv(svc *state.Service, file, content string, vars map[string]string) (string, map[string]string, error) {
	if !strings.HasSuffix(file, ".container") {
		return substitute(content, vars), nil, nil
	}
	sec := map[string]string{}
	lines := strings.Split(content, "\n")
	for i, line := range lines {
		k, rest, _ := strings.Cut(line, "=") // systemd takes blanks around the =
		if k = strings.TrimSpace(k); k != "Environment" && k != "Secret" || !slices.ContainsFunc(state.Placeholders(rest), isSecret(svc)) {
			lines[i] = substitute(line, vars)
			continue
		}
		if k == "Secret" {
			// a secret as a file (laib#1009): Secret=${VALUE},type=mount,target=<file>
			// becomes the podman secret mounted at /run/secrets/<file>
			ref, opts, _ := strings.Cut(strings.TrimSpace(rest), ",")
			target := mountTarget(opts)
			if names := state.Placeholders(ref); len(names) != 1 || ref != "${"+names[0]+"}" || target == "" {
				return "", nil, fmt.Errorf("services/%s/%s: %s: a secret as a file is Secret=${VALUE},type=mount,target=<file> (laib#1009)", svc.Name, file, line)
			}
			val := substitute(ref, vars)
			if val == "" {
				lines[i] = "# " + strings.TrimSpace(line) + ": not set, no file" // podman refuses an empty secret
				continue
			}
			name := podmanSecretName(svc.Name, strings.TrimSuffix(file, ".container"), target)
			sec[name] = val
			lines[i] = "Secret=" + name + "," + opts
			continue
		}
		words := envWords(rest)
		if len(words) != 1 {
			return "", nil, fmt.Errorf("services/%s/%s: %s: a line that names a secret holds one assignment (#224)", svc.Name, file, line)
		}
		key, val, _ := strings.Cut(substitute(words[0], vars), "=")
		if key == "" || strings.ContainsAny(key, ",\"'") || strings.ContainsFunc(key, unicode.IsSpace) {
			return "", nil, fmt.Errorf("services/%s/%s: %s: its key is no podman secret target (a comma, quote or blank)", svc.Name, file, line)
		}
		if val == "" {
			lines[i] = "Environment=" + key + "="
			continue
		}
		name := podmanSecretName(svc.Name, strings.TrimSuffix(file, ".container"), key)
		sec[name] = val
		lines[i] = "Secret=" + name + ",type=env,target=" + key
	}
	return strings.Join(lines, "\n"), sec, nil
}

// mountTarget: the file a Secret= line's options mount the secret as
// (type=mount,target=<file>), "" for any other shape
func mountTarget(opts string) string {
	o := map[string]string{}
	for _, kv := range strings.Split(opts, ",") {
		k, v, _ := strings.Cut(kv, "=")
		if !secretOpt.MatchString(kv) || o[k] != "" {
			return ""
		}
		o[k] = v
	}
	return map[bool]string{true: o["target"]}[o["type"] == "mount"]
}

var secretOpt = regexp.MustCompile(`^[a-z]+=[A-Za-z0-9._-]+$`)

// isSecret: the value is secret-backed, a !secret or the builtin MODEL_KEY.
func isSecret(svc *state.Service) func(string) bool {
	return func(v string) bool { return v == "MODEL_KEY" || svc.Values[v].Secret != "" }
}

// secretOffEnvironment refuses a secret-backed value anywhere in a unit but
// an Environment= line (#233): substituted into Exec=, PodmanArgs=, Label=
// or a host unit's ExecStart= it lands in the unit file and on argv, where
// ps shows it to every user on the box. The error names the template line,
// which holds the placeholder, never the value.
func secretOffEnvironment(svc *state.Service, file, content string) error {
	for i, line := range strings.Split(content, "\n") {
		k, _, _ := strings.Cut(line, "=")
		if k = strings.TrimSpace(k); k == "Environment" || k == "Secret" && strings.HasSuffix(file, ".container") {
			continue // a container's Secret= mounts it as a file (laib#1009)
		}
		names := state.Placeholders(line)
		if v := slices.IndexFunc(names, isSecret(svc)); v >= 0 {
			return fmt.Errorf("services/%s/%s:%d: %s: ${%s} is a secret; only an Environment= or a container's Secret= line may carry one (#224, #233)", svc.Name, file, i+1, line, names[v])
		}
	}
	return nil
}

// envWords splits an Environment= value into its assignments as systemd
// does: at blanks outside quotes, the quotes dropped.
func envWords(s string) (words []string) {
	var w strings.Builder
	quote, in := rune(0), false
	for _, r := range s {
		switch {
		case quote != 0 && r == quote:
			quote = 0
		case quote == 0 && (r == '"' || r == '\''):
			quote, in = r, true
		case quote == 0 && unicode.IsSpace(r):
			if in {
				words, in = append(words, w.String()), false
				w.Reset()
			}
		default:
			w.WriteRune(r)
			in = true
		}
	}
	if in {
		words = append(words, w.String())
	}
	return words
}

var plainSecretName = regexp.MustCompile(`^laib\.[a-z0-9-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_]*[A-Za-z0-9]$`)

// podmanSecretName is laib.<service>.<container>.<KEY> when podman takes it
// (253 of [a-zA-Z0-9_.-], alphanumeric at both ends) and its three dots are
// the only ones. A key built from a value (ACCOUNT_${SHARE_USER}) can break
// either; that line gets a hash of container and key instead, a name with
// two dots, so it never meets a readable one.
func podmanSecretName(svc, stem, key string) string {
	name := "laib." + svc + "." + stem + "." + key
	if len(name) <= 253 && plainSecretName.MatchString(name) {
		return name
	}
	sum := sha256.Sum256([]byte(stem + "\x00" + key))
	return "laib." + svc + "." + hex.EncodeToString(sum[:12])
}

func substitute(content string, vars map[string]string) string {
	for _, name := range state.Placeholders(content) {
		if v, ok := vars[name]; ok {
			content = strings.ReplaceAll(content, "${"+name+"}", v)
		}
	}
	return content
}

// fqdn is a route's name: host.<domain>; "@" is the domain itself (a route
// on the apex, homes' teaser, or a redirectFrom name).
func fqdn(st *state.State, host string) string {
	if host == "@" {
		return st.Box.Domain
	}
	return host + "." + st.Box.Domain
}

// ssoPort is the Authelia listener Caddy forwards auth to: the sso service's
// first route port.
func ssoPort(st *state.State) int {
	if svc, ok := st.Services[st.Box.Roles.SSO]; ok && len(svc.Contract.Routes) > 0 {
		return svc.Contract.Routes[0].Port
	}
	return 9091
}

// HomesURL is the family's entry, Homes's first route, or "" without a
// service that provides homes.
func HomesURL(st *state.State) string {
	for _, name := range st.ServiceNames() {
		if c := st.Services[name].Contract; slices.Contains(c.Provides, "homes") && len(c.Routes) > 0 {
			return "https://" + fqdn(st, c.Routes[0].Host) + "/"
		}
	}
	return ""
}

// StartURL is where a login without a target lands (#381): Homes once it is
// installed, else the box page (box.yml laib.host). Both appear in
// laib-access.yml, so a change to either reruns the sso hook that reads it.
func StartURL(st *state.State) string {
	return cmp.Or(HomesURL(st), "https://"+fqdn(st, st.Box.Laib.Host)+"/")
}

// LogoutURL is Authelia's logout (#480); its rd, escaped, is where the
// login afterwards returns to.
func LogoutURL(st *state.State) string {
	return "https://" + fqdn(st, portalHost(st)) + "/logout"
}

// portalHost is Authelia's portal: the sso service's first route, as
// ssoPort is its port.
func portalHost(st *state.State) string {
	if svc, ok := st.Services[st.Box.Roles.SSO]; ok && len(svc.Contract.Routes) > 0 {
		return svc.Contract.Routes[0].Host
	}
	return "auth"
}

// denyPage is a denial a person can read (#480): German, the household look
// (#382), the reason and the way out, with its status. Caddy fills
// {http.request.host}.
func denyPage(indent, title, body, status string) string {
	return indent + "header Content-Type \"text/html; charset=utf-8\"\n" + indent + "respond <<HTML\n" + indent + "\t" + page(title, "", body) + "\n" + indent + "\tHTML " + status + "\n"
}

// look is the shared look's tokens (mdopp/gestaltung, #1261) on one line, for
// a page inside the Caddyfile's heredoc and the status page.
var look = regexp.MustCompile(`(?s)/\*.*?\*/|\s*\n\s*`).ReplaceAllString(gestaltung.Tokens, "")

// page is a page of the household's look (#382): a denial, the apps' list.
func page(title, css, body string) string {
	css = look +
		`body{margin:0 auto;max-width:34rem;padding:1.5rem 1rem;background:var(--bg);color:var(--ink);font:var(--text-m)/var(--leading) var(--font)}main{background:var(--card);border-radius:var(--radius-m);padding:.25rem 1.25rem}h1{font-size:var(--text-section);line-height:1.2}a{color:var(--accent)}.muted{color:var(--muted)}` + css
	return `<!doctype html><html lang=de><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><meta name=color-scheme content="dark light"><title>` +
		title + "</title><style>" + css + "</style></head><body><main>" + body + "</main></body></html>"
}

// denySnippets are the denials as snippets: lanonly for a LAN-only name
// reached from outside (after the unchanged LAN check, before Authelia),
// denied for a login whose account may not open the name, down for a
// service (or Authelia) that does not answer, unknown for a name without a
// route under the wildcard certificate.
func denySnippets(st *state.State) string {
	home := ""
	if u := HomesURL(st); u != "" {
		home = `<p><a href="` + u + `">Zur Startseite</a> <span class=muted>– die geht auch unterwegs</span></p>`
	}
	lan := "<h1>Diese Seite ist nur zu Hause im WLAN erreichbar</h1><p>{http.request.host} ist mit Absicht nicht aus dem Internet zu öffnen. Dein Gerät ist gerade nicht im WLAN zu Hause, zum Beispiel über mobile Daten.</p><p><b>So geht es:</b> mit dem WLAN zu Hause verbinden und die Seite neu laden.</p><p class=muted>Du bist doch im WLAN zu Hause? Dann fragt dein Gerät einen fremden Namensdienst (am Handy „Privates DNS“, im Browser „Sicheres DNS“, am iPhone „Privat-Relay“) und kommt über das Internet: die Box sieht die Adresse {http.request.remote.host}. Das abschalten, dann geht es.</p>" + home
	deny := "<h1>Kein Zugang mit diesem Konto</h1><p>Du bist angemeldet, aber dein Konto darf {http.request.host} nicht öffnen. Manche Seiten sind nur für die Admins der Box.</p><p><a href=\"" + LogoutURL(st) + "?rd=https://{http.request.host}/\">Abmelden und mit einem anderen Konto anmelden</a></p>" + home
	down := "<h1>{http.request.host} antwortet gerade nicht</h1><p>Der Dienst dahinter startet vermutlich gerade neu, nach einem Update oder einer Reparatur. Das dauert meist nur eine Minute.</p><p><b>So geht es:</b> kurz warten und die Seite neu laden. Bleibt es länger so, sag den Admins der Box Bescheid.</p>" + home
	unknown := "<h1>Diese Adresse gibt es auf dieser Box nicht</h1><p>Unter {http.request.host} läuft kein Dienst, vielleicht ein Tippfehler oder ein altes Lesezeichen.</p><p><a href=\"" + StartURL(st) + "\">Zur Startseite</a></p>"
	return "(lanonly) {\n\thandle {\n" + denyPage("\t\t", "Nur zu Hause", lan, "403") + "\t}\n}\n\n(denied) {\n" + denyPage("\t", "Kein Zugang", deny, "403") +
		"}\n\n(down) {\n\thandle_errors 502 503 504 {\n" + denyPage("\t\t", "Gerade nicht erreichbar", down, "{err.status_code}") +
		"\t}\n}\n\n(unknown) {\n" + denyPage("\t", "Unbekannte Adresse", unknown, "404") + "}\n\n"
}

// PublicResolvers answer what Let's Encrypt sees, not the LAN's rewrites:
// Caddy's DNS-01 checks and diag's challenge probe ask them (#378).
var PublicResolvers = []string{"9.9.9.9", "1.1.1.1"}

// site opens an HTTPS name's block: the client's own Remote-* go, and for 30 days its browser asks for
// https alone; not with Caddy's own CA, whose warning a phone could then not pass.
func site(st *state.State, name string) string {
	hsts := map[bool]string{false: "\theader ?Strict-Transport-Security \"max-age=2592000\"\n"}[st.Box.TLS == "internal"]
	return name + " {\n\trequest_header -Remote-*\n" + hsts
}

func caddyfile(st *state.State, secrets map[string]string) string {
	var b strings.Builder
	b.WriteString("# Rendered by laib. Do not edit; change services/*/laib.yml and run laib apply.\n")
	b.WriteString("{\n\temail admin@" + st.Box.Domain + "\n")
	// before forward_auth, which runs first by default: every site strips the
	// client's Remote-* and only Authelia's copy reaches an app (#231)
	b.WriteString("\torder request_header first\n")
	// DNS-01 (#378): one issuer for every name, the challenge at the alias if
	// there is one. Not acme_dns: it replaces the issuer's challenge config.
	// local_certs and cert_issuer exclude each other, so internal wins.
	dns01 := st.Box.DNS.Provider != "" && st.Box.TLS != "internal"
	if dns01 {
		token := "{env.LAIB_DNS_TOKEN}"
		if st.Box.DNS.Provider == "desec" { // its module takes no positional token
			token = "{\n\t\t\ttoken {env.LAIB_DNS_TOKEN}\n\t\t}"
		}
		fmt.Fprintf(&b, "\tcert_issuer acme {\n\t\tdns %s %s\n", st.Box.DNS.Provider, token)
		if a := st.Box.DNS.ChallengeAlias; a != "" {
			fmt.Fprintf(&b, "\t\tdns_challenge_override_domain %s\n", a)
		}
		// public resolvers: the box's AdGuard rewrites *.<domain>, _acme-challenge too
		fmt.Fprintf(&b, "\t\tresolvers %s\n\t}\n", strings.Join(PublicResolvers, " "))
	}
	if st.Box.TLS == "internal" {
		b.WriteString("\tlocal_certs\n") // every host from Caddy's internal CA; trust data/caddy/pki/authorities/local/root.crt on the devices
	}
	b.WriteString("}\n\n")
	b.WriteString(denySnippets(st))
	if st.Box.Roles.SSO != "" {
		// Authelia's 403 (signed in, but not this account's name) becomes the denied page
		fmt.Fprintf(&b, "(authelia) {\n\tforward_auth 127.0.0.1:%d {\n\t\turi /api/authz/forward-auth\n\t\tcopy_headers Remote-User Remote-Groups Remote-Email Remote-Name\n\t\t@denied status 403\n\t\thandle_response @denied {\n\t\t\timport denied\n\t\t}\n\t}\n}\n\n", ssoPort(st))
	}
	if st.Box.Roles.Proxy != "" {
		// Laib's own page: LAN only, Authelia, and a proxy secret so the pages
		// trust Remote-User only when it arrived through Caddy (ADR 0012).
		b.WriteString(site(st, fqdn(st, st.Box.Laib.Host)) + "\timport down\n\t@lan remote_ip private_ranges\n\thandle @lan {\n")
		if st.Box.Roles.SSO != "" {
			b.WriteString("\t\timport authelia\n")
		}
		b.WriteString(upstream("\t\t", st.Box.Laib.Port, "X-Laib-Proxy", secretValue(secrets, ProxySecret)) + "\t}\n\timport lanonly\n}\n\n")
	}
	b.WriteString(lanSite(st)) // the status page at the bare LAN address (#1043)
	if dns01 {
		// one wildcard certificate: Caddy (2.10+) then gets none per name, a
		// new route has a certificate at once and no name reaches the CT logs;
		// a name without a route proxies nowhere and says so (#480)
		b.WriteString(site(st, "*."+st.Box.Domain) + "\timport unknown\n}\n\n")
	}
	done := map[string]bool{st.Box.SitesHost(): true} // the paths' name is one site of its own (#1330)
	for _, name := range st.ServiceNames() {
		svc := st.Services[name]
		for _, r := range svc.Contract.Routes {
			if done[r.Host] {
				continue // the persons' instances share one site (#986)
			}
			done[r.Host] = true
			b.WriteString(site(st, fqdn(st, r.Host)) + "\timport down\n" + publicPaths(r))
			indent := "\t"
			if r.Exposure == "internal" {
				b.WriteString("\t@lan remote_ip private_ranges\n\thandle @lan {\n")
				indent = "\t\t"
			}
			b.WriteString(lanBypassPaths(r, indent))
			b.WriteString(bypassPaths(r, indent))
			// an agent reaches a person's instance at /p/<person>/, past
			// Authelia (its bypass rule) and without the instance's key: the
			// instance checks the key it is sent (#986); only where its
			// person switched it on (AGENT_PATH, plan 12)
			instances := st.Instances(r.Host)
			for _, i := range state.AgentPaths(instances) {
				p := i.Service.Contract.Person
				fmt.Fprintf(&b, "%shandle /p/%s/* {\n%s\turi strip_prefix /p/%s\n%s%s}\n", indent, p, indent, p, upstream(indent+"\t", i.Route.Port), indent)
			}
			if forwardAuth(st, name, r) {
				b.WriteString(indent + "import authelia\n")
			}
			if r.Caddy != "" {
				for _, line := range strings.Split(strings.TrimRight(r.Caddy, "\n"), "\n") {
					b.WriteString(indent + line + "\n")
				}
			}
			// a signed-in person to their own instance: Remote-User is
			// Authelia's, the site stripped the client's first; anyone else
			// signed in is denied
			for _, i := range instances {
				p := i.Service.Contract.Person
				fmt.Fprintf(&b, "%s@person_%s header Remote-User %s\n%shandle @person_%s {\n", indent, p, p, indent, p)
				b.WriteString(proxyTo(st, indent+"\t", i.Service, i.Route, secrets))
				b.WriteString(indent + "}\n")
			}
			if instances != nil {
				fmt.Fprintf(&b, "%shandle {\n%s\timport denied\n%s}\n", indent, indent, indent)
			} else {
				b.WriteString(proxyTo(st, indent, svc, r, secrets))
			}
			if r.Exposure == "internal" {
				b.WriteString("\t}\n" + away(r))
			}
			b.WriteString("}\n\n")
			if len(r.RedirectFrom) > 0 {
				var from []string
				for _, h := range r.RedirectFrom {
					from = append(from, fqdn(st, h))
				}
				b.WriteString(site(st, strings.Join(from, ", ")) + "\tredir https://" + fqdn(st, r.Host) + "{uri}\n}\n\n")
			}
		}
	}
	b.WriteString(sitesSite(st, secrets))
	return b.String()
}

// accessRule is one of Authelia's rules: autheliaAccess writes them, Net
// reads them, so the map shows the factor Authelia asks for (#487).
type accessRule struct {
	Domain, Policy string
	Subjects       []string // groups
	Resource       string   // a bypass's path, as Authelia's regular expression
	Networks       []string // the rule holds only for these client networks (laib#1131)
}

func accessRules(st *state.State) []accessRule {
	// the Inbox decides what the chat may not (#441): behind the second factor
	rules := []accessRule{{Domain: fqdn(st, st.Box.Laib.Host), Policy: "two_factor", Subjects: []string{st.Box.Laib.Group}}}
	rules = append(rules, pathRules(st)...) // sites.host: a rule per path, nothing else (#1330)
	done := map[string]bool{st.Box.SitesHost(): true}
	for _, name := range st.ServiceNames() {
		for _, r := range st.Services[name].Contract.Routes {
			if done[r.Host] {
				continue
			}
			done[r.Host] = true
			for _, p := range agentBypass(st, r) {
				res := "^" + p + ".*$" // a prefix; one file is that path alone, with or without a query
				if !strings.HasSuffix(p, "/") {
					res = "^" + regexp.QuoteMeta(p) + `(\?.*)?$`
				}
				rules = append(rules, accessRule{Domain: fqdn(st, r.Host), Policy: "bypass", Resource: res})
			}
			for _, p := range r.LanBypass { // Caddy never asks Authelia for them; the rule says the same for laib net and a check
				rules = append(rules, accessRule{Domain: fqdn(st, r.Host), Policy: "bypass", Resource: "^" + p + ".*$", Networks: lanNetworks})
			}
			rule := accessRule{Domain: fqdn(st, r.Host), Policy: policyOf(r)}
			if rule.Policy != "bypass" {
				rule.Subjects = subjects(r)
			}
			rules = append(rules, outside(rule, r)...)
		}
	}
	return rules
}

// lanNetworks are Caddy's private_ranges, the LAN its @lan matcher means;
// Authelia sees the client's address in X-Forwarded-For, which Caddy sets
// and never takes from a client (no trusted_proxies).
var lanNetworks = []string{"192.168.0.0/16", "172.16.0.0/12", "10.0.0.0/8", "127.0.0.0/8", "fd00::/8", "::1/128"}

// outside: a route asking more beyond the LAN (laib#1131, decision I) is two
// rules, the first match wins: the LAN its own factor, everyone else Outside.
func outside(rule accessRule, r state.Route) []accessRule {
	if r.Outside == "" {
		return []accessRule{rule}
	}
	home := rule
	home.Networks, rule.Policy = lanNetworks, r.Outside
	return []accessRule{home, rule}
}

// publicPaths: an internal route's paths for everyone, before the LAN's
// handle and without Authelia (laib#1133); the rest stays at home.
func publicPaths(r state.Route) string {
	if len(r.PublicPaths) == 0 {
		return ""
	}
	var ms []string
	for _, p := range r.PublicPaths {
		ms = append(ms, strings.TrimSuffix(p, "/")+"/*")
	}
	return fmt.Sprintf("\t@public path %s\n\thandle @public {\n%s\t}\n", strings.Join(ms, " "), upstream("\t\t", r.Port))
}

// away is what an internal route answers outside the home: nobody, or a device whose certificate `ask` knows; asked before each request, a header of the client's own is replaced.
func away(r state.Route) string {
	addr, uri, on := strings.Cut(r.Certified.Ask, "/")
	if !on {
		return "\timport lanonly\n"
	}
	return fmt.Sprintf("\ttls {\n\t\tclient_auth {\n\t\t\tmode request\n\t\t}\n\t}\n\thandle {\n\t\tforward_auth %s {\n\t\t\turi /%s\n\t\t\theader_up X-Homes-Zertifikat {http.request.tls.client.fingerprint}\n\t\t}\n\t\t%s\n%s\t}\n", addr, uri, strings.ReplaceAll(strings.TrimRight(r.Caddy, "\n"), "\n", "\n\t\t"), upstream("\t\t", r.Port))
}

// bypassPaths: the bypass prefixes straight to the service; one file (no trailing /, homes ADR
// 0004 §5) is Authelia's bypass alone, served below with the proxy header and no Remote-User.
func bypassPaths(r state.Route, indent string) string {
	var ms []string
	for _, p := range r.Bypass {
		if strings.HasSuffix(p, "/") {
			ms = append(ms, "path "+p+"*")
		}
	}
	if len(ms) == 0 {
		return ""
	}
	return fmt.Sprintf("%s@bypass %s\n%shandle @bypass {\n%s%s}\n", indent, strings.Join(ms, " "), indent, upstream(indent+"\t", r.Port), indent)
}

// lanBypassPaths: a public route's paths without a login from the LAN only
// (homes ADR 0007): straight to the service from Caddy's private_ranges,
// with no proxy header and no Remote-User; from anywhere else the same
// paths get the lanonly page and never reach it, Authelia not asked.
func lanBypassPaths(r state.Route, indent string) string {
	if len(r.LanBypass) == 0 {
		return ""
	}
	var ms []string
	for _, p := range r.LanBypass {
		ms = append(ms, p+"*")
	}
	paths := strings.Join(ms, " ")
	return fmt.Sprintf("%[1]s@lanbypass {\n%[1]s\tpath %[2]s\n%[1]s\tremote_ip private_ranges\n%[1]s}\n%[1]shandle @lanbypass {\n%[3]s%[1]s}\n"+
		"%[1]s@lanbypass_aussen path %[2]s\n%[1]shandle @lanbypass_aussen {\n%[1]s\timport lanonly\n%[1]s}\n", indent, paths, upstream(indent+"\t", r.Port))
}

// agentBypass is the route's bypass and, for a host the persons' instances
// share, the path of each one whose person switched it on (#986, plan 12).
func agentBypass(st *state.State, r state.Route) []string {
	out := slices.Clone(r.Bypass)
	for _, i := range state.AgentPaths(st.Instances(r.Host)) {
		out = append(out, "/p/"+i.Service.Contract.Person+"/")
	}
	return out
}

func autheliaAccess(st *state.State) string {
	var b strings.Builder
	// Every rule Authelia has (#249): a list from a later config file replaces
	// an earlier one instead of joining it, so the auth hook's config has none.
	b.WriteString("# Rendered by laib: every access rule. Anything unlisted, the bare apex\n# included, is denied.\naccess_control:\n  default_policy: deny\n  rules:\n")
	for _, r := range accessRules(st) {
		fmt.Fprintf(&b, "    - domain: %s\n      policy: %s\n", r.Domain, r.Policy)
		if r.Resource != "" {
			fmt.Fprintf(&b, "      resources: [%q]\n", r.Resource)
		}
		if len(r.Networks) > 0 {
			fmt.Fprintf(&b, "      networks: [\"%s\"]\n", strings.Join(r.Networks, `", "`))
		}
		// family and admins, never just any LLDAP account (radicale's bind
		// account is one); admins reach what the family reaches
		var groups []string
		for _, g := range r.Subjects {
			groups = append(groups, `"group:`+g+`"`)
		}
		switch len(groups) {
		case 0:
		case 1:
			b.WriteString("      subject: " + groups[0] + "\n")
		default:
			b.WriteString("      subject: [" + strings.Join(groups, ", ") + "]\n")
		}
	}
	return b.String()
}

func autheliaClients(st *state.State, secrets map[string]string) string {
	var b strings.Builder
	b.WriteString("# Rendered by laib: one OIDC client per service that declares oidc.\n")
	if !slices.ContainsFunc(st.ServiceNames(), func(name string) bool { return st.Services[name].Contract.OIDC != nil }) {
		// Authelia refuses an oidc block without jwks and clients (#36): no
		// block at all until the first service declares oidc
		b.WriteString("# no service declares oidc yet: Authelia gets no OIDC block (it refuses an empty one)\n")
		return b.String()
	}
	b.WriteString("identity_providers:\n  oidc:\n    clients:\n")
	for _, name := range st.ServiceNames() {
		o := st.Services[name].Contract.OIDC
		if o == nil {
			continue
		}
		// one factor, as ServiceBay registered the family's clients (Authelia's default is two, #251)
		fmt.Fprintf(&b, "      - client_id: %s\n        client_name: %s\n        client_secret: %q\n        authorization_policy: one_factor\n        token_endpoint_auth_method: %s\n        redirect_uris:\n",
			o.ClientID, name, clientSecretHash(secrets, o.ClientID), cmp.Or(o.TokenEndpointAuthMethod, "client_secret_basic"))
		for _, u := range o.RedirectURIs {
			fmt.Fprintf(&b, "          - %s\n", strings.ReplaceAll(u, "${DOMAIN}", st.Box.Domain))
		}
		b.WriteString("        scopes: [" + cmp.Or(strings.Join(o.Scopes, ", "), "openid, profile, email, groups") + "]\n")
	}
	return b.String()
}

// GuestNames are the names meant for guests on their own phones (field
// failure 2026-11-28): a public route without a login (auth: none), the SSO's
// portal aside, which the family's logins need at home. Inside the house they
// resolve as outside: a link from a public page to the LAN address is what
// Chrome's Local Network Access refuses. A box on tls: internal has no public
// answer, so none.
func GuestNames(st *state.State) []string {
	var out []string
	if st.Box.TLS == "internal" {
		return nil
	}
	for _, name := range st.ServiceNames() {
		for _, r := range st.Services[name].Contract.Routes {
			// a path shares its name with the family's paths: at home that name stays the box's (#1330)
			if n := fqdn(st, r.Host); r.Path == "" && r.Exposure == "public" && r.Auth == "none" && !(name == st.Box.Roles.SSO && r.Host == portalHost(st)) && !slices.Contains(out, n) {
				out = append(out, n)
			}
		}
	}
	return out
}

// adguardRewrites: *.<domain> and the apex to the box's LAN address, a guest
// name excepted: AdGuard's answer "A" or "AAAA" on an exact name keeps the
// upstream answer for it, over the wildcard.
func adguardRewrites(st *state.State) string {
	type rw struct {
		Domain string `json:"domain"`
		Answer string `json:"answer"`
	}
	guests := GuestNames(st)
	rws := []rw{{Domain: "*." + st.Box.Domain, Answer: st.Box.LanIP}}
	if !slices.Contains(guests, st.Box.Domain) {
		rws = append(rws, rw{Domain: st.Box.Domain, Answer: st.Box.LanIP})
	}
	for _, g := range guests {
		rws = append(rws, rw{Domain: g, Answer: "A"}, rw{Domain: g, Answer: "AAAA"})
	}
	b, _ := json.MarshalIndent(rws, "", "  ")
	return string(b) + "\n"
}

// droppedPorts: what the nftables drop keeps off the LAN; Net reads it too (#487).
func droppedPorts(st *state.State) []int {
	var ports []int
	if st.Box.Laib.Listen != "127.0.0.1" {
		ports = append(ports, st.Box.Laib.Port)
	}
	for _, name := range st.ServiceNames() {
		for _, p := range st.Services[name].Contract.Ports {
			if !p.LAN {
				ports = append(ports, p.Port)
			}
		}
	}
	return ports
}

func nftables(st *state.State, gate string) string {
	var ports []string
	for _, p := range droppedPorts(st) {
		ports = append(ports, fmt.Sprint(p))
	}
	if len(ports) == 0 && gate == "" {
		return ""
	}
	// a port's devices pass the drop; their connections to its from port are
	// redirected to it before the drop sees them (laib#1593)
	const phys = `iifname { "en*", "eth*", "wl*" } `
	var accept, redirect, toBox string
	if st.Box.LanIP != "" { // only what the devices send to the box itself (#1605)
		toBox = "ip daddr " + st.Box.LanIP + " "
	}
	for _, name := range st.ServiceNames() {
		svc := st.Services[name]
		for _, p := range svc.Contract.Ports {
			if addrs := svc.DeviceAddrs(p); len(addrs) > 0 {
				from := phys + "ip saddr { " + strings.Join(addrs, ", ") + " } "
				accept += fmt.Sprintf("\t\t%stcp dport %d accept\n", from, p.Port)
				if p.From != 0 {
					redirect += fmt.Sprintf("\t\t%s%stcp dport %d redirect to :%d\n", from, toBox, p.From, p.Port)
				}
			}
		}
	}
	if len(ports) > 0 {
		accept += "\t\t" + phys + "tcp dport { " + strings.Join(ports, ", ") + " } drop\n"
	}
	if redirect != "" {
		redirect = "\tchain prerouting {\n\t\ttype nat hook prerouting priority dstnat; policy accept;\n" + redirect + "\t}\n"
	}
	// Physical interfaces only: loopback, the pasta/bridge interfaces of
	// pods (host.containers.internal) and VPN tunnels keep reaching these
	// ports; the WLAN and the wired LAN do not.
	// One nft transaction that replaces the table (#102): a table block on an
	// existing table only adds to it, so a port leaving this list stayed
	// dropped until a reboot. The bare declaration keeps the delete from
	// failing on a boot where the table does not exist yet.
	return "# Rendered by laib: ports declared lan: false are dropped on physical interfaces (en*, eth*, wl*).\n" +
		"table inet laib\ndelete table inet laib\n" +
		"table inet laib {\n\tchain input {\n\t\ttype filter hook input priority -10; policy accept;\n" + accept + "\t}\n" + redirect + gate + "}\n"
}

// clientSecretHash renders Authelia's expected PBKDF2-SHA512 digest of the
// client secret: `$pbkdf2-sha512$<iter>$<salt>$<key>` with the salt and key
// in passlib's adapted base64 ('.' for '+', no padding). The salt is derived
// from the secret and client id so a re-render is byte-identical and `laib
// plan` stays quiet (ADR 0001). The plain value stays with the service.
func clientSecretHash(secrets map[string]string, clientID string) string {
	name := state.OIDCSecretName(clientID)
	plain := secrets[name]
	if plain == "" {
		return secretValue(secrets, name)
	}
	return PBKDF2SHA512(plain, clientID)
}

const pbkdf2Iterations = 310000

// PBKDF2SHA512 is exported for the test that re-derives it.
func PBKDF2SHA512(plain, saltSeed string) string {
	sum := sha256.Sum256([]byte("laib-oidc-salt:" + saltSeed + ":" + plain))
	salt := sum[:16]
	key := pbkdf2.Key([]byte(plain), salt, pbkdf2Iterations, 64, sha512.New)
	return fmt.Sprintf("$pbkdf2-sha512$%d$%s$%s", pbkdf2Iterations, ab64(salt), ab64(key))
}

func ab64(b []byte) string {
	return strings.ReplaceAll(base64.RawStdEncoding.EncodeToString(b), "+", ".")
}

// NotifyToken is laib-notify's bearer (#443), as the notify hand.
const NotifyToken = "NOTIFY_TOKEN"

// mailTo is the owner's address when Authelia has mail settings (#393): one
// mail config on the box. Empty: no mail.
func mailTo(st *state.State) string {
	sso := st.Services[st.Box.Roles.SSO]
	if sso == nil || !sso.Set("SMTP_HOST") {
		return ""
	}
	return cmp.Or(st.Box.Notify.Mail, sso.Values["OPERATOR_EMAIL"].Literal)
}

// notifier: laib-notify runs when it has something to do (#443).
func notifier(st *state.State) bool {
	return st.Box.Watchdog.URL != "" || mailTo(st) != "" || st.Box.Notify.Person != ""
}

// OperatorImage, NotifyImage, HaushaltImage, UpdaterImage and LeaseImage are the images
// of Laib's own programs that run in containers (ADR 0027). The release
// pins them by digest (ldflags -X, .github/workflows/release.yml), so they
// move with the binary that renders their units: self-update and
// self-rollback carry them along. A build from source renders the floating
// tag CI publishes on main. The lease's unit is the llama template's: it
// names LeaseLatest, and laib puts LeaseImage in.
var (
	OperatorImage = "ghcr.io/mdopp/laib-operator:latest"
	NotifyImage   = "ghcr.io/mdopp/laib-notify:latest"
	HaushaltImage = "ghcr.io/mdopp/laib-haushalt:latest"
	UpdaterImage  = "ghcr.io/mdopp/laib-updater:latest"
	LeaseImage    = LeaseLatest
	HooksImage    = "ghcr.io/mdopp/laib-hooks:latest" // where a template's hooks run, unless box.yml names another
)

const LeaseLatest = "ghcr.io/mdopp/laib-lease:latest"

// Own are those programs by unit name (ADR 0027): their output is
// quadlet/<name>/<name>.container, apply starts the long-running ones.
var Own = []string{"laib-operator", "laib-notify", "laib-haushalt", "laib-updater"}

// LaibHome is where they keep their folders; units carry no LAIB_HOME of
// a test, as every unit laib renders.
const LaibHome = "/mnt/data/laib"

// ownUnit renders one of them as a Quadlet container: the host's network
// (laib, the model, Frage and bote-notify stay on 127.0.0.1 as before), its
// own folders as the only mounts (host path, then where and how inside),
// made on the host before it starts, a read-only root without
// capabilities, and its secrets as podman secrets (#224): no secret on
// argv, in the unit or in a file. An empty secret is left out, podman
// refuses one. The zone is box.yml's by name, never Timezone=local: podman
// resolves that through /etc/localtime, which Fedora CoreOS does not ship,
// and refuses the start (#673). It returns the unit and the secrets.
func ownUnit(st *state.State, name, head string, mounts []string, env, sec []string, service string) (string, map[string]string) {
	image := map[string]string{"laib-operator": OperatorImage, "laib-notify": NotifyImage, "laib-haushalt": HaushaltImage, "laib-updater": UpdaterImage}[name]
	var b, mkdir strings.Builder
	fmt.Fprintf(&b, "%s\n[Container]\nImage=%s\nNetwork=host\n", head, image)
	if tz := st.Box.Timezone; tz != "" {
		fmt.Fprintf(&b, "Timezone=%s\n", tz)
	}
	b.WriteString("ReadOnly=true\nNoNewPrivileges=true\nDropCapability=all\n")
	for i := 0; i+1 < len(mounts); i += 2 {
		fmt.Fprintf(&b, "Volume=%s:%s\n", mounts[i], mounts[i+1])
		fmt.Fprintf(&mkdir, "ExecStartPre=/usr/bin/mkdir -p %s\n", mounts[i])
	}
	for i := 0; i+1 < len(env); i += 2 {
		fmt.Fprintf(&b, "Environment=\"%s=%s\"\n", env[i], strings.NewReplacer(`\`, `\\`, `"`, `\"`, "%", "%%").Replace(env[i+1]))
	}
	secrets := map[string]string{}
	for i := 0; i+1 < len(sec); i += 2 {
		if sec[i+1] == "" {
			continue
		}
		n := podmanSecretName(name, name, sec[i])
		secrets[n] = sec[i+1]
		fmt.Fprintf(&b, "Secret=%s,type=env,target=%s\n", n, sec[i])
	}
	fmt.Fprintf(&b, "\n[Service]\n%s%s", mkdir.String(), service)
	return b.String(), secrets
}

// HaushaltToken is laib-haushalt's bearer for its call back, as the
// haushalt hand; HaushaltKey is how it knows a call came through laib's
// verb door (ADR 0026, 0027). HaushaltListen is where the door finds it.
const (
	HaushaltToken  = "LAIB_HAUSHALT_TOKEN"
	HaushaltKey    = "LAIB_HAUSHALT_KEY"
	HaushaltListen = "127.0.0.1:5902"
)

// UpdaterKey is how laib-updater knows a call came from laib, its only
// credential (ADR 0035); UpdaterListen is where the kernel asks it.
const (
	UpdaterKey    = "LAIB_UPDATER_KEY"
	UpdaterListen = "127.0.0.1:5903"
)

// updaterUnit is laib-updater's container, on every box: the registries,
// GitHub's changelogs and cosign for laib updates (ADR 0035), on 127.0.0.1
// in the host's network. No mount, no token of laib's: the door's key as a
// podman secret is all it holds of the box.
func updaterUnit(st *state.State, secrets map[string]string) (string, map[string]string) {
	return ownUnit(st, "laib-updater", "# Rendered by laib: the registries, changelogs and signatures for laib updates, in its container (ADR 0035).\n[Unit]\nDescription=Laib updater\nAfter=laib.service\n",
		nil, []string{"UPDATER_LISTEN", UpdaterListen}, []string{"UPDATER_KEY", secretValue(secrets, UpdaterKey)}, "Restart=always\nRestartSec=5\n\n[Install]\nWantedBy=default.target\n")
}

// ScanFolder is the service that provides scan, its status file and its
// orders folder beside it (#568), as host paths; "" without the service,
// status and orders "" without a status file. laib-haushalt writes the
// orders, the door reads the status.
func ScanFolder(st *state.State) (svc, status, orders string) {
	for _, name := range st.ServiceNames() {
		c := st.Services[name].Contract
		if !slices.Contains(c.Provides, "scan") {
			continue
		}
		svc, status, orders = name, "", ""
		if c.Status != nil && c.Status.File != "" {
			status = strings.ReplaceAll(c.Status.File, "${DATA_DIR}", st.Box.DataDir)
			orders = filepath.Join(filepath.Dir(status), "auftrag")
		}
	}
	return svc, status, orders
}

// haushaltUnit is laib-haushalt's container, on every box: the household
// verbs behind the verb door (ADR 0026), on 127.0.0.1 in the host's network
// (net geraete reads its neighbour table), its token and the door's key as
// podman secrets. Its one mount is the scan service's orders folder, at the
// same path (the door names it), shared with the scan container. No Bote's or
// Homes' key:
// messages, HA's automations and a phone's measurement are reached by
// Homes and the Werkstatt themselves (laib#1360, #1358, #1359).
func haushaltUnit(st *state.State, secrets map[string]string) (string, map[string]string) {
	var mounts []string
	if _, _, orders := ScanFolder(st); orders != "" {
		mounts = []string{orders, orders + ":z"}
	}
	env := []string{"HAUSHALT_LISTEN", HaushaltListen, "LAIB_MCP_URL", fmt.Sprintf("http://127.0.0.1:%d/mcp", st.Box.Laib.Port)}
	sec := []string{"LAIB_TOKEN", secretValue(secrets, HaushaltToken), "HAUSHALT_KEY", secretValue(secrets, HaushaltKey)}
	if len(st.Box.Registries) > 0 && secrets[PRKey] != "" { // a new page's pull request, merged on the owner's approve (#1332)
		sec = append(sec, PRKey, secretValue(secrets, PRKey))
	}
	return ownUnit(st, "laib-haushalt", "# Rendered by laib: the household verbs behind the verb door (ADR 0026), in its container (ADR 0027).\n[Unit]\nDescription=Laib haushalt\nAfter=laib.service\n",
		mounts, env, sec, "Restart=always\nRestartSec=5\n\n[Install]\nWantedBy=default.target\n")
}

// notifyUnit is laib-notify's container, a oneshot its timer starts: laib's
// MCP and /ready, the watchdog URL and Authelia's mail settings; the token
// and the SMTP password as podman secrets. Its folder holds mail.json and
// watchdog.last, which /ready reads.
func notifyUnit(st *state.State, secrets map[string]string) (string, map[string]string) {
	base := fmt.Sprintf("http://127.0.0.1:%d", st.Box.Laib.Port)
	env := []string{"LAIB_MCP_URL", base + "/mcp", "LAIB_READY_URL", base + "/ready", "NOTIFY_HOME", "/notify", "LAIB_DOMAIN", st.Box.Domain, "LAIB_ASSISTANT", st.Box.Assistant,
		"WATCHDOG_URL", st.Box.Watchdog.URL, "LAIB_INBOX_URL", "https://" + fqdn(st, st.Box.Laib.Host) + "/inbox"}
	sec := []string{"LAIB_TOKEN", secretValue(secrets, NotifyToken)}
	if p := st.Box.Notify.Person; p != "" {
		// the Bote's channels first (#441): bote-notify on the host port templates/bote declares
		env = append(env, "NOTIFY_PERSON", p, "BOTE_NOTIFY_URL", "http://127.0.0.1:8645")
		sec = append(sec, "BOTE_NOTIFY_TOKEN", secretValue(secrets, "BOTE_NOTIFY_TOKEN"))
	}
	if to := mailTo(st); to != "" {
		v := st.Services[st.Box.Roles.SSO].Values
		env = append(env, "MAIL_TO", to)
		for _, k := range []string{"SMTP_HOST", "SMTP_PORT", "SMTP_SECURITY", "SMTP_USER", "SMTP_FROM"} {
			env = append(env, k, v[k].Literal)
		}
		sec = append(sec, "SMTP_PASSWORD", secretValue(secrets, "AUTHELIA_SMTP_PASSWORD"))
	}
	// #624: what the host unit kept in LAIB_HOME moves into the folder once
	move := fmt.Sprintf("ExecStartPre=-/usr/bin/mv -n %[1]s/mail.json %[1]s/watchdog.last %[1]s/notify/\nType=oneshot\n", LaibHome)
	return ownUnit(st, "laib-notify", "# Rendered by laib: the watchdog ping and the owner's mail (#443), in its container (ADR 0027).\n[Unit]\nDescription=Laib notify\nAfter=laib.service\n",
		[]string{LaibHome + "/notify", "/notify:Z"}, env, sec, move)
}

// OperatorToken is the secret holding the operator's ops bearer.
const OperatorToken = "OPERATOR_TOKEN"

func operatorUnit(st *state.State, secrets map[string]string) (string, map[string]string) {
	env := []string{"LAIB_MCP_URL", fmt.Sprintf("http://127.0.0.1:%d/mcp", st.Box.Laib.Port), "MODEL_URL", st.ModelURL(),
		"MODEL_NAME", cmp.Or(st.Box.Operator.Model, "qwen3.6-35b-a3b"), "OPERATOR_HOME", "/operator", "OPERATOR_LISTEN", "127.0.0.1:5901",
		"OPERATOR_TICK", cmp.Or(st.Box.Operator.Tick, "10m"), "OPERATOR_REPORT_AT", cmp.Or(st.Box.Operator.ReportAt, "07:00")}
	key := ""
	if st.Box.Model.KeySecret != "" {
		key = secretValue(secrets, st.Box.Model.KeySecret)
	}
	if n := st.Box.Operator.ContextWindow; n > 0 {
		env = append(env, "OPERATOR_CONTEXT_WINDOW", fmt.Sprint(n))
	}
	sec := []string{"LAIB_TOKEN", secretValue(secrets, OperatorToken), "MODEL_KEY", key}
	for _, name := range st.ServiceNames() {
		c := st.Services[name].Contract
		if len(c.Ports) == 0 {
			continue
		}
		if slices.Contains(c.Provides, "usage-metrics") {
			// the nutzung skill reads usage-metrics with its token (#270), on the host port
			env = append(env, "USAGE_METRICS_URL", "http://127.0.0.1:"+fmt.Sprint(c.Ports[0].Port))
			sec = append(sec, "USAGE_METRICS_TOKEN", secretValue(secrets, "USAGE_METRICS_TOKEN"))
		}
		if slices.Contains(c.Provides, "frage") {
			// the web search reads through Frage's SearXNG (#544), on the host port
			env = append(env, "FRAGE_URL", "http://127.0.0.1:"+fmt.Sprint(c.Ports[0].Port))
		}
	}
	return ownUnit(st, "laib-operator", "# Rendered by laib: the box's admin agent (ADR 0013), in its container (ADR 0027).\n[Unit]\nDescription=Laib operator\nAfter=laib.service\nWants=laib.service\n",
		[]string{LaibHome + "/operator", "/operator:Z"}, env, sec, "Restart=always\nRestartSec=5\n\n[Install]\nWantedBy=default.target\n")
}
