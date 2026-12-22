// Package apply makes the box match the state: snapshot, write, reload,
// restart, verify. A red verify is a red result, never a retry. It also
// holds what every mutating verb runs around that (run.go: the one lock
// with an owner, the secrets a plan needs, the journal line), converge
// (converge.go: the box back to the state within a budget) and the
// firewall's kernel state (firewall.go). Trust kernel (#309).
package apply

import (
	"cmp"
	"context"
	"errors"
	"fmt"
	"maps"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"

	"github.com/mdopp/laib/atomicfile"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/plan"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

// Check is one verification step.
type Check struct {
	Service string `json:"service"`
	What    string `json:"what"`
	OK      bool   `json:"ok"`
	Detail  string `json:"detail,omitempty"`
}

// Result is what apply reports.
type Result struct {
	Commit     string            `json:"commit"`
	Written    []string          `json:"written"`
	Restarted  []string          `json:"restarted"`
	Checks     []Check           `json:"checks"`
	Green      bool              `json:"green"`
	Gemessen   []Gemessen        `json:"gemessen,omitempty"` // ADR 0037 §9: before and after, per measured service
	NewSecrets map[string]string `json:"-"`                  // emitted by post-deploy hooks; the caller stores them
}

// Run applies a computed plan. The snapshot is a Git commit of the state repo
// (the data-volume snapshot comes with backup, later); every written file is
// written atomically.
func Run(ctx context.Context, st *state.State, p *plan.Plan, paths boxfs.Paths, secrets map[string]string, reason string) (Result, error) {
	res := Result{NewSecrets: map[string]string{}}
	if len(p.Conflicts) > 0 {
		return res, fmt.Errorf("another unit runs these services; stop it and move its file out of the Quadlet root first: %s", strings.Join(p.Conflicts, "; "))
	}
	commit, err := snapshot(ctx, paths.State, reason)
	if err != nil {
		return res, fmt.Errorf("snapshot: %w", err)
	}
	res.Commit = commit
	say(ctx, false, "richtet die Änderung ein")
	// activation owed from here until verify ran (#39): an apply killed in between is finished by the next apply or converge
	if err := WritePending(paths, p.Services, reason); err != nil {
		return res, fmt.Errorf("pending marker: %w", err)
	}

	// role outputs are validated before anything is written (#50): a Caddyfile a snippet broke never reaches the box
	for _, c := range p.Changes {
		if c.Kind == "delete" {
			continue
		}
		if err := ValidateOutput(ctx, st, c.Path, p.Output[c.Path]); err != nil {
			return res, err
		}
	}
	previousImages := imagesNow(p)
	images, kept, err := signed(ctx, imagesToPull(p, previousImages))
	if err != nil {
		return res, err
	}
	res.Checks = append(res.Checks, kept...)
	var drop []plan.Change // a removed podman secret goes after the restarts, below
	for _, c := range p.Changes {
		if name, ok := strings.CutPrefix(c.Path, "secret/"); ok {
			// a podman secret (#224), the value on stdin (argv shows in ps), before any unit starts
			if c.Kind == "delete" {
				drop = append(drop, c)
				continue
			}
			args := map[bool][]string{false: {"secret", "create", name, "-"}, true: {"secret", "create", "--replace", name, "-"}}[c.Kind == "change"] // podman 4.9's --replace fails on a new name
			if out, err := sysd.Run(sysd.WithStdin(ctx, p.Secrets[name]), "podman", args...); err != nil {
				return res, fmt.Errorf("%s: %s", c.Target, out)
			}
			res.Written = append(res.Written, c.Target)
			continue
		}
		if c.Kind == "delete" {
			// a unit whose file goes must stop first: after daemon-reload systemd forgets it, and a running
			// container would keep running unmanaged; a host unit is disabled too, or it is back on the
			// next boot (#41); a failed one is reset, or it stays listed as failed (#551)
			if unit := state.UnitName(filepath.Base(c.Path)); unit != "" {
				sysd.Stop(ctx, unit)
				sysd.ResetFailed(ctx, unit)
				if strings.HasPrefix(c.Path, "systemd/") {
					sysd.Run(ctx, "systemctl", "--user", "disable", unit)
				}
			}
			if err := os.Remove(c.Target); err != nil && !errors.Is(err, os.ErrNotExist) {
				return res, err
			}
			if strings.HasPrefix(c.Path, "quadlet/") {
				os.Remove(filepath.Dir(c.Target)) // the folder, once empty
			}
			res.Written = append(res.Written, c.Target+" (removed)")
			continue
		}
		if err := writeAtomic(c.Target, p.Output[c.Path]); err != nil {
			return res, err
		}
		res.Written = append(res.Written, c.Target)
	}

	// the manifest: what laib put on the box this time (#41)
	var managed []string
	for k := range p.Output {
		managed = append(managed, plan.Target(paths, k))
	}
	if err := plan.WriteManifest(paths, managed); err != nil {
		return res, fmt.Errorf("manifest: %w", err)
	}

	// The declared data paths exist before any unit starts: podman refuses a bind mount of a missing
	// directory (statfs: no such file), and a directory podman created would belong to the wrong user.
	for _, name := range st.ServiceNames() {
		for _, d := range st.Services[name].Contract.Data {
			dir := strings.ReplaceAll(d.Path, "${DATA_DIR}", st.Box.DataDir)
			if was := strings.ReplaceAll(d.Was, "${DATA_DIR}", st.Box.DataDir); d.Was != "" {
				if moved, err := carry(dir, was); err != nil {
					return res, err
				} else if moved {
					res.Written = append(res.Written, dir+" (aus "+was+")")
				}
			}
			if err := os.MkdirAll(dir, 0o755); err != nil {
				return res, fmt.Errorf("data path %s: %w", dir, err)
			}
		}
	}

	// pre-start hooks: config files and folders the units need, before anything starts
	for _, name := range hookTargets(st, p) {
		if svc, ok := st.Services[name]; ok {
			if c, ok := runHook(ctx, st, svc, paths, "pre-start", secrets, res.NewSecrets); ok {
				res.Checks = append(res.Checks, c)
			}
		}
	}
	// a unit's first start has 90 s and must not include the image pull (#46): new images are pulled now
	res.Checks = append(res.Checks, pull(ctx, st, secrets, images)...)
	if err := sysd.DaemonReload(ctx); err != nil {
		return res, fmt.Errorf("daemon-reload: %w", err)
	}
	for _, c := range p.Changes {
		if strings.HasPrefix(c.Path, "systemd/") && (strings.HasSuffix(c.Path, ".timer") || strings.HasSuffix(c.Path, ".service")) && !strings.Contains(c.Path, ".d/") && c.Kind != "delete" {
			unit := strings.TrimPrefix(c.Path, "systemd/")
			if !strings.Contains(p.Output[c.Path], "[Install]") {
				continue // a timer's oneshot service: the timer is enabled, the service only runs when it fires (VM run 23)
			}
			if _, err := sysd.Run(ctx, "systemctl", "--user", "enable", "--now", unit); err != nil {
				res.Checks = append(res.Checks, Check{Service: "laib", What: "enable " + unit, OK: false, Detail: err.Error()})
			} else {
				if strings.HasSuffix(unit, ".service") {
					sysd.Restart(ctx, unit) // a changed service unit must pick up its new environment
				}
				res.Restarted = append(res.Restarted, unit)
			}
		}
	}
	// Laib's own programs in containers (ADR 0027): a changed unit or secret restarts the long-running one, verified like a service's
	for _, name := range render.Own {
		if !slices.Contains(p.Services, name) || !strings.Contains(p.Output["quadlet/"+name+"/"+name+".container"], "[Install]") {
			continue
		}
		unit := name + ".service"
		if err := sysd.Restart(ctx, unit); err != nil {
			res.Checks = append(res.Checks, Check{Service: "laib", What: "restart " + unit, OK: false, Detail: err.Error()})
			continue
		}
		res.Restarted = append(res.Restarted, unit)
		res.Checks = append(res.Checks, waitActive(ctx, "laib", unit))
	}
	for _, c := range p.Changes {
		if c.Path == "nftables/laib.nft" && c.Kind == "delete" {
			// no port is dropped any more: the table goes too, or it keeps dropping until the next reboot (#102). Already gone is fine.
			if out, err := sysd.Run(ctx, "sudo", "nft", "delete", "table", "inet", "laib"); err != nil && !strings.Contains(out, "No such file or directory") {
				res.Checks = append(res.Checks, Check{Service: "laib", What: "nft delete table", OK: false, Detail: out})
			} else {
				res.Restarted = append(res.Restarted, "nftables")
			}
		}
		if c.Path == "nftables/laib.nft" && c.Kind != "delete" {
			// core has passwordless sudo on CoreOS; the ruleset is idempotent (its own table), so loading it twice is harmless.
			if out, err := sysd.Run(ctx, "sudo", "nft", "-f", c.Target); err != nil {
				res.Checks = append(res.Checks, Check{Service: "laib", What: "nft -f", OK: false, Detail: out})
			} else {
				res.Restarted = append(res.Restarted, "nftables")
			}
		}
	}
	restart := map[string]bool{}
	for _, name := range p.Services {
		restart[name] = true
	}
	// A changed role output restarts the role's service.
	for _, c := range p.Changes {
		if c.Service == "" {
			switch strings.SplitN(c.Path, "/", 2)[0] {
			case "caddy":
				restart[st.Box.Roles.Proxy] = true
			case "authelia":
				restart[st.Box.Roles.SSO] = true
			case "identity": // its post-deploy seeds the service accounts (laib#1009)
				restart[st.Box.Roles.Identity] = true
			case "adguard":
				restart[st.Box.Roles.DNS] = true
			}
		}
	}
	var restartOrder []string
	for name := range restart {
		if _, ok := st.Services[name]; ok {
			restartOrder = append(restartOrder, name)
		}
	}
	restartOrder = st.Order(restartOrder)
	vorher := measureBefore(ctx, st, restartOrder) // ADR 0037 §9: what worked before the restart
	for _, name := range restartOrder {
		say(ctx, false, "startet %s", name)
		for _, unit := range PodRestartSet(st.Services[name].UnitNames()) {
			if err := sysd.Restart(ctx, unit); err != nil {
				res.Checks = append(res.Checks, Check{Service: name, What: "restart " + unit, OK: false, Detail: err.Error()})
				continue
			}
			res.Restarted = append(res.Restarted, unit)
		}
	}
	dropSecrets(ctx, drop, &res)
	// Verify what changed — and every role restarted for a changed output (#50: a Caddy restarted
	// into a bad config was never looked at); with no change, the scoped service or everything. A
	// service the plan only deleted (a rollback, a remove) is gone from the state: nothing to verify,
	// no hook to run (#41).
	var targets []string
	seenTarget := map[string]bool{}
	for _, name := range slices.Concat(p.Services, restartOrder) {
		if _, ok := st.Services[name]; ok && !seenTarget[name] {
			seenTarget[name] = true
			targets = append(targets, name)
		}
	}
	if len(targets) == 0 {
		if p.Only != "" {
			targets = []string{p.Only}
		} else {
			targets = st.ServiceNames()
		}
	}
	switch targets = st.Order(targets); {
	case len(targets) > 3:
		say(ctx, false, "prüft, ob alles läuft")
	case len(targets) > 1:
		say(ctx, false, "prüft, ob %s laufen", strings.Join(targets, ", "))
	default:
		say(ctx, false, "prüft, ob %s läuft", strings.Join(targets, ", "))
	}
	res.Checks = append(res.Checks, Verify(ctx, st, targets)...)
	// Post-deploy hooks run only for services whose verify is green.
	redByService := map[string]bool{}
	for _, c := range res.Checks {
		if !c.OK {
			redByService[c.Service] = true
		}
	}
	for _, name := range targets {
		if redByService[name] {
			continue
		}
		if c, ok := runHook(ctx, st, st.Services[name], paths, "post-deploy", secrets, res.NewSecrets); ok {
			res.Checks = append(res.Checks, c)
		}
	}
	broke := measureAll(ctx, st, paths, targets, vorher, redByService, changedImages(p, previousImages), &res)
	var red []string
	for _, c := range res.Checks {
		if !c.OK && !slices.Contains(red, c.Service) {
			red = append(red, c.Service)
		}
	}
	if res.Green = len(red) == 0; !res.Green {
		say(ctx, true, "%s", cmp.Or(broke, strings.Join(red, ", ")+" danach nicht richtig lief"))
	}
	ClearPending(paths) // activated and verified
	return res, nil
}

// dropSecrets removes the podman secrets no unit names, after the restarts: a container keeps the names of
// its secrets, and podman exec into it (the measurement before) fails once one is gone (laib#1620).
func dropSecrets(ctx context.Context, drop []plan.Change, res *Result) {
	for _, c := range drop { // one podman still holds on to is red, gone on the next run
		if out, err := sysd.Run(ctx, "podman", "secret", "rm", strings.TrimPrefix(c.Path, "secret/")); err != nil {
			res.Checks = append(res.Checks, Check{Service: "laib", What: c.Target + " (removed)", Detail: out})
			continue
		}
		res.Written = append(res.Written, c.Target)
	}
}

// Verify checks the named services (all when nil): unit active, health answers.
func Verify(ctx context.Context, st *state.State, services []string) []Check {
	if services == nil {
		services = st.ServiceNames()
	}
	var checks []Check
	for _, name := range services {
		svc, ok := st.Services[name]
		if !ok {
			continue
		}
		for _, unit := range svc.UnitNames() {
			checks = append(checks, waitActive(ctx, name, unit))
		}
		if svc.Contract.Health.HTTP != "" {
			checks = append(checks, waitHTTP(ctx, name, svc.Contract.Health))
		}
	}
	return checks
}

func waitActive(ctx context.Context, service, unit string) Check {
	deadline := time.Now().Add(60 * time.Second)
	last := ""
	for time.Now().Before(deadline) {
		if ctx.Err() != nil { // a cancelled apply (#608): no unit is "unknown", the wait is over
			return Check{Service: service, What: "unit " + unit, OK: false, Detail: ctx.Err().Error()}
		}
		last = sysd.Active(ctx, unit)
		if last == "active" {
			return Check{Service: service, What: "unit " + unit, OK: true}
		}
		if last == "failed" {
			break
		}
		time.Sleep(2 * time.Second)
	}
	return Check{Service: service, What: "unit " + unit, OK: false, Detail: last}
}

// httpDeadline and httpRetry pace the health probe (a test shortens them).
var httpDeadline, httpRetry = 90 * time.Second, 3 * time.Second

func waitHTTP(ctx context.Context, service string, h state.Health) Check {
	url := h.HTTP
	client := &http.Client{Timeout: 5 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	deadline := time.Now().Add(httpDeadline)
	last := ""
	for time.Now().Before(deadline) && (ctx.Err() == nil || last == "") {
		req, _ := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
		resp, err := client.Do(req)
		if err == nil {
			resp.Body.Close()
			if h.Answers(resp.StatusCode) {
				return Check{Service: service, What: "health " + url, OK: true, Detail: resp.Status}
			}
			last = resp.Status
		} else {
			last = err.Error()
		}
		time.Sleep(httpRetry)
	}
	return Check{Service: service, What: "health " + url, OK: false, Detail: last}
}

func writeAtomic(target, content string) error {
	if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
		return err
	}
	// Unit files carry rendered secrets (Environment=…), people.json the
	// household's numbers (#177); keep them private.
	mode := os.FileMode(0o644)
	if strings.Contains(content, "Environment=") || strings.Contains(content, "header_up X-Laib-Proxy") || strings.HasSuffix(target, "/people/people.json") {
		mode = 0o600
	}
	return atomicfile.Write(target+".laib-tmp", target, []byte(content), mode)
}

// snapshot commits the state repo so the applied state has a hash. A clean
// tree returns HEAD.
func snapshot(ctx context.Context, repo, reason string) (string, error) {
	defer proposal.LockRepo(repo)() // beside an approve's merge (#609)
	git := func(args ...string) (string, error) {
		return sysd.Run(ctx, "git", append([]string{"-C", repo}, args...)...)
	}
	if _, err := os.Stat(filepath.Join(repo, ".git")); err != nil {
		if _, err := git("init", "-q"); err != nil {
			return "", err
		}
	}
	if _, err := git("add", "-A"); err != nil {
		return "", err
	}
	status, _ := git("status", "--porcelain")
	if status != "" {
		msg := "apply: " + reason
		if reason == "" {
			msg = "apply"
		}
		if out, err := git("-c", "user.name=laib", "-c", "user.email=laib@localhost", "commit", "-q", "-m", msg); err != nil {
			return "", fmt.Errorf("%s: %w", out, err)
		}
	}
	return git("rev-parse", "--short", "HEAD")
}

// ValidateOutput checks a rendered role output before it is written (#50).
// The Caddyfile runs through `caddy validate` in the proxy's own image —
// the config it will be fed, with the adapter it will use. Tests swap it.
var ValidateOutput = func(ctx context.Context, st *state.State, key, content string) error {
	if key != "caddy/Caddyfile" {
		return nil
	}
	image := "ghcr.io/mdopp/laib-caddy:2"
	if svc, ok := st.Services[st.Box.Roles.Proxy]; ok {
		if v, ok := svc.Values["IMAGE"]; ok && v.Literal != "" {
			image = v.Literal
		}
	}
	tmp, err := os.CreateTemp("", "laib-caddyfile-*")
	if err != nil {
		return err
	}
	defer os.Remove(tmp.Name())
	tmp.WriteString(content)
	tmp.Close()
	out, err := sysd.Run(ctx, "podman", "run", "--rm", "-v", tmp.Name()+":/tmp/Caddyfile:ro,z", image, "caddy", "validate", "--config", "/tmp/Caddyfile", "--adapter", "caddyfile")
	if err != nil {
		return fmt.Errorf("the rendered Caddyfile does not validate (nothing written): %s", strings.TrimSpace(out))
	}
	return nil
}

// imageOf returns the Image= of a container unit.
func imageOf(unit string) string {
	for _, line := range strings.Split(unit, "\n") {
		if strings.HasPrefix(strings.TrimSpace(line), "Image=") {
			return strings.TrimSpace(strings.TrimPrefix(strings.TrimSpace(line), "Image="))
		}
	}
	return ""
}

// Unsigned is why an image may not run, "" when it may; main sets it (registry.Unsigned).
var Unsigned = func(image string) string { return "" }

// signed are the images to pull: a moved tag without our signature stays
// away and the local copy runs on; without a copy the run ends before
// anything is written.
func signed(ctx context.Context, images []string) (ok []string, kept []Check, err error) {
	for _, image := range images {
		why := Unsigned(image)
		if why == "" {
			ok = append(ok, image)
		} else if _, missing := sysd.Run(ctx, "podman", "image", "exists", image); missing == nil {
			kept = append(kept, Check{Service: "laib", What: "pull " + image, OK: true, Detail: "die lokale Kopie läuft weiter: " + why})
		} else {
			return nil, nil, errors.New(why)
		}
	}
	return ok, kept, nil
}

// imagesNow is Image= on the box, before this apply, by its change's path.
func imagesNow(p *plan.Plan) map[string]string {
	now := map[string]string{}
	for _, c := range p.Changes {
		if b, err := os.ReadFile(c.Target); err == nil && strings.HasSuffix(c.Path, ".container") {
			now[c.Path] = imageOf(string(b))
		}
	}
	return now
}

// imagesToPull: the images of added containers and of containers whose
// Image= changed, and the floating images (AutoUpdate=registry, :latest or
// no tag, no digest) of every service the plan restarts: a template update
// keeps the tag, and the restart would start the old local copy (#523).
// Each once.
// pull fetches the images before any unit starts; a household image comes
// with podman's login for ghcr.io (#1331).
func pull(ctx context.Context, st *state.State, secrets map[string]string, images []string) []Check {
	var out []Check
	if err := RegistryLogin(st, secrets); err != nil && len(images) > 0 {
		out = append(out, Check{Service: "laib", What: "ghcr.io", OK: false, Detail: err.Error()})
	}
	for _, image := range images {
		say(ctx, false, "lädt eine neue Version herunter")
		if msg, err := sysd.Run(ctx, "podman", "pull", "-q", image); err != nil {
			// an image present locally starts the unit, and verify judges it: no DNS while
			// the dns role's own AdGuard is replaced is no red (#370)
			_, missing := sysd.Run(ctx, "podman", "image", "exists", image)
			if missing == nil {
				msg = "Image nicht aktualisiert, die lokale Kopie startet: " + msg
			} else if why := pullRefused(st, secrets, image, msg); why != "" {
				msg = why
			}
			out = append(out, Check{Service: "laib", What: "pull " + image, OK: missing == nil, Detail: strings.TrimSpace(msg)})
		}
	}
	return out
}

func imagesToPull(p *plan.Plan, previous map[string]string) []string {
	var out []string
	seen := map[string]bool{}
	add := func(img string) {
		if img != "" && !strings.Contains(img, "${") && !seen[img] {
			seen[img] = true
			out = append(out, img)
		}
	}
	for _, c := range p.Changes {
		if c.Kind == "delete" || !strings.HasSuffix(c.Path, ".container") {
			continue
		}
		if img := imageOf(p.Output[c.Path]); c.Kind != "change" || previous[c.Path] != img {
			add(img)
		}
	}
	for _, path := range slices.Sorted(maps.Keys(p.Output)) {
		if !strings.HasSuffix(path, ".container") || !slices.Contains(p.Services, plan.ServiceOf(path)) {
			continue
		}
		if img := imageOf(p.Output[path]); floats(p.Output[path], img) {
			add(img)
		}
	}
	return out
}

// floats: the image's tag moves under it (AutoUpdate=registry, :latest or no
// tag); a digest never does.
func floats(unit, img string) bool {
	if strings.Contains(img, "@") {
		return false
	}
	if strings.Contains(unit, "\nAutoUpdate=registry") {
		return true
	}
	_, tag, ok := strings.Cut(img[strings.LastIndex(img, "/")+1:], ":")
	return !ok || tag == "latest"
}

// HookSpec is one hook run: what to mount, the environment file, the command.
type HookSpec struct {
	Image   string
	Mounts  []string // host paths mounted at the same path inside; suffix ":ro" for read-only
	EnvFile string   // KEY=value lines, mode 0600, removed after the run
	Dir     string   // working directory (the service folder)
	Command []string // the hook, by its path inside the container (same as on the host)
}

// RunHook executes a hook spec and returns its combined output. The default
// runs it in the hooks image with podman (host network, so the hook reaches
// the service on 127.0.0.1 and the service's data paths at their host
// paths). Swapped in tests.
var RunHook = func(ctx context.Context, h HookSpec) (string, error) {
	args := []string{"run", "--rm", "--network", "host", "--env-file", h.EnvFile, "-w", h.Dir}
	for _, m := range h.Mounts {
		src, opt := m, "z"
		if strings.HasSuffix(m, ":ro") {
			src, opt = strings.TrimSuffix(m, ":ro"), "ro,z"
		}
		args = append(args, "-v", src+":"+src+":"+opt)
	}
	args = append(args, h.Image)
	args = append(args, h.Command...)
	return sysd.Run(ctx, "podman", args...)
}

// runHook runs services/<name>/<phase> if it exists and is executable, in
// the hooks image, never on the host. The phase is one of the two moments a
// template may act (ADR 0004 amended, #36): pre-start renders config and
// folders before the units start and may not assume the service is up;
// post-deploy talks to the running service. The hook gets the builtins, every
// value and LAIB_SECRET_<NAME> for the service's declared secrets in its
// environment, the service folder read-only, the render folder read-only
// and the service's data paths read-write at their host paths. It may
// print `laib-secret: NAME=value` to hand a credential back into
// secrets.age, and `laib-exec: <container> <cmd…>` to have Laib run a
// command in one of the service's own containers (the one thing a hook
// cannot do from inside its image), and `laib-wartet: <Titel> | <warum>`
// for a precondition only the owner meets (#1209): the run that carries a
// proposal then holds it for that task instead of calling it red. Non-zero
// exit is red.
func runHook(ctx context.Context, st *state.State, svc *state.Service, paths boxfs.Paths, phase string, secrets map[string]string, newSecrets map[string]string) (Check, bool) {
	hook := filepath.Join(svc.Dir, phase)
	info, err := os.Stat(hook)
	if err != nil || info.IsDir() {
		return Check{}, false
	}
	if info.Mode()&0o111 == 0 {
		// present but not executable: a red check, never a silent skip (PR #70's first VM run)
		return Check{Service: svc.Name, What: phase, OK: false, Detail: "hook is not executable (chmod +x services/" + svc.Name + "/" + phase + ")"}, true
	}
	spec, cleanup, err := hookSpec(st, svc, paths, phase, secrets)
	if err != nil {
		return Check{Service: svc.Name, What: phase, OK: false, Detail: err.Error()}, true
	}
	defer cleanup()
	spec.Command = []string{hook}
	hctx, cancel := context.WithTimeout(ctx, 10*time.Minute)
	defer cancel()
	out, err := RunHook(hctx, spec)
	var kept []string
	execFailed := false
	for _, line := range strings.Split(out, "\n") {
		switch {
		case strings.HasPrefix(line, "laib-secret: "):
			if k, v, ok := strings.Cut(strings.TrimPrefix(line, "laib-secret: "), "="); ok && k != "" {
				if _, rotating := secrets[k+".next"]; rotating && execFailed { // #665: the app may not have taken it
					kept = append(kept, "laib-secret "+k+" nicht übernommen: ein laib-exec davor ist gescheitert")
					continue
				}
				newSecrets[k] = v
			}
		case strings.HasPrefix(line, "laib-wartet: "):
			heard(ctx, strings.TrimPrefix(line, "laib-wartet: "))
			kept = append(kept, line)
		case strings.HasPrefix(line, "laib-exec: "):
			f := strings.Fields(strings.TrimPrefix(line, "laib-exec: "))
			red := render.Redact(render.Redact(render.Output{"l": line}, secrets), newSecrets)["l"]
			if red != line { // podman's argv shows in ps to every user on the box (#214)
				kept = append(kept, "laib-exec refused (a secret on argv: hand it over on stdin or in a file): "+red)
				execFailed = true
				err = errors.Join(err, fmt.Errorf("laib-exec refused: a secret on argv: %s", red))
				continue
			}
			if len(f) < 2 || !slices.Contains(svc.Containers(), f[0]) {
				kept = append(kept, "laib-exec refused (not one of "+svc.Name+"'s containers): "+line)
				execFailed = true
				err = errors.Join(err, fmt.Errorf("laib-exec refused: %s", line))
				continue
			}
			o, e := sysd.Run(hctx, "podman", append([]string{"exec", f[0]}, f[1:]...)...)
			kept = append(kept, "laib-exec "+f[0]+" "+f[1]+": "+cli.Tail(strings.TrimSpace(o), 200))
			if e != nil {
				execFailed = true
				err = errors.Join(err, fmt.Errorf("laib-exec %s: %w", f[1], e))
			}
		default:
			kept = append(kept, line)
		}
	}
	tail := cli.Tail(strings.TrimSpace(render.Redact(render.Redact(render.Output{"t": strings.Join(kept, "\n")}, secrets), newSecrets)["t"]), 2000) // what an app echoes (#665)
	if err != nil {
		return Check{Service: svc.Name, What: phase, OK: false, Detail: err.Error() + "\n" + tail}, true
	}
	return Check{Service: svc.Name, What: phase, OK: true, Detail: tail}, true
}

// hookSpec is a hook's run in the hooks image, without its command: the
// builtins, every value and LAIB_SECRET_<NAME> for the service's declared
// secrets in a 0600 env file (cleanup removes it), the service folder and
// the render folder read-only, the data paths read-write.
func hookSpec(st *state.State, svc *state.Service, paths boxfs.Paths, phase string, secrets map[string]string) (HookSpec, func(), error) {
	model := render.ModelVars(st, secrets) // as a unit gets them (#200)
	var env []string
	env = append(env,
		"LAIB_SERVICE="+svc.Name, "LAIB_PERSON="+svc.Contract.Person, "LAIB_DOMAIN="+st.Box.Domain, "LAIB_DATA_DIR="+st.Box.DataDir,
		"LAIB_TZ="+st.Box.Timezone, "LAIB_LAN_IP="+st.Box.LanIP, "LAIB_PHASE="+phase, "LAIB_RENDER_DIR="+paths.Render, "LAIB_ASSISTANT="+st.Box.Assistant,
		"LAIB_WAKEWORD="+st.Box.Wakeword, "LAIB_WAKEWORD_PHRASE="+state.Wakewords[st.Box.Wakeword],
		"MODEL_URL="+model["MODEL_URL"], "MODEL_LEASE="+model["MODEL_LEASE"], "MODEL_KEY="+model["MODEL_KEY"],
		"LAIB_MCP_URL=http://host.containers.internal:"+fmt.Sprint(st.Box.Laib.Port)+"/mcp", "LAIB_START_URL="+render.StartURL(st), "LAIB_HOMES_URL="+render.HomesURL(st))
	if svc.Uses("ZUHAUSE_") { // the address only where a unit reads it (#561)
		for k, v := range st.ZuhauseVars() {
			env = append(env, k+"="+v)
		}
	}
	vals := render.Values(st, svc, secrets) // a builtin inside a value rendered, as in a unit (#647)
	for k, v := range svc.Values {
		val := vals[k]
		if v.Secret != "" {
			val = secrets[v.Secret]
		}
		env = append(env, k+"="+val)
	}
	if svc.Name == st.Box.Roles.Identity { // the passwords of the service accounts it seeds (laib#1009)
		for _, a := range st.Accounts() {
			env = append(env, "LAIB_SECRET_"+a.Secret+"="+secrets[a.Secret])
		}
	}
	for _, sec := range svc.Contract.Secrets {
		env = append(env, "LAIB_SECRET_"+sec.Name+"="+secrets[sec.Name])
		if v, ok := secrets[sec.Name+".next"]; ok && sec.Rotate { // #665: the value to set inside the app
			env = append(env, "LAIB_ROTATE_"+sec.Name+"="+v)
		}
	}
	envFile, err := os.CreateTemp(paths.Home, ".hook-env-*")
	if err != nil {
		return HookSpec{}, func() {}, err
	}
	os.Chmod(envFile.Name(), 0o600)
	envFile.WriteString(strings.Join(env, "\n") + "\n")
	envFile.Close()
	mounts := []string{svc.Dir + ":ro", paths.Render + ":ro"}
	for _, d := range svc.Contract.Data {
		p := strings.ReplaceAll(d.Path, "${DATA_DIR}", st.Box.DataDir)
		os.MkdirAll(p, 0o755)
		mounts = append(mounts, p)
	}
	return HookSpec{Image: cmp.Or(st.Box.Laib.HooksImage, render.HooksImage), Mounts: mounts, EnvFile: envFile.Name(), Dir: svc.Dir},
		func() { os.Remove(envFile.Name()) }, nil
}

// RunTool runs one of a template's own tools (a Python file in its folder,
// e.g. auth's person.py, #360) the way a hook runs: in the hooks image, with
// the hook's environment and mounts, never on the host. The argv must hold
// no secret (ps shows it); the output is the tool's.
func RunTool(ctx context.Context, st *state.State, svc *state.Service, paths boxfs.Paths, secrets map[string]string, tool string, args ...string) (string, error) {
	spec, cleanup, err := hookSpec(st, svc, paths, "tool", secrets)
	if err != nil {
		return "", err
	}
	defer cleanup()
	spec.Command = append([]string{"python3", filepath.Join(svc.Dir, tool)}, args...)
	tctx, cancel := context.WithTimeout(ctx, 2*time.Minute)
	defer cancel()
	return RunHook(tctx, spec)
}

// PodRestartSet: a service with a Quadlet pod restarts the pod unit only.
// Its containers are BindsTo= the pod and Wants= by it, so they stop and
// start with it; restarting them one by one on top is not harmless — the
// pod runs with --exit-policy stop, and a container restart that is the
// last one running stops the pod under the others (#70's VM runs: lldap's
// restart stopped the auth pod, Authelia then failed its start limit).
func PodRestartSet(units []string) []string {
	pods := slices.DeleteFunc(slices.Clone(units), func(u string) bool { return !strings.HasSuffix(u, "-pod.service") })
	if len(pods) > 0 {
		return pods
	}
	return units
}

// hookTargets: the services whose hooks run for this plan — those with a
// change of their own, plus the role holders whose rendered files changed
// (authelia/*.yml → sso, identity/accounts.json → identity, caddy/Caddyfile
// → proxy, adguard/rewrites.json → dns): their config is written by their
// hook from those files.
func hookTargets(st *state.State, p *plan.Plan) []string {
	out := append([]string{}, p.Services...)
	seen := map[string]bool{}
	for _, n := range out {
		seen[n] = true
	}
	add := func(name string) {
		if name != "" && !seen[name] {
			seen[name] = true
			out = append(out, name)
		}
	}
	for _, c := range p.Changes {
		switch strings.SplitN(c.Path, "/", 2)[0] {
		case "authelia":
			add(st.Box.Roles.SSO)
		case "identity":
			add(st.Box.Roles.Identity)
		case "caddy":
			add(st.Box.Roles.Proxy)
		case "adguard":
			add(st.Box.Roles.DNS)
		}
	}
	return out
}

// carry moves a renamed service's data to its new place (laib#1021): the
// former place is renamed when the new one is missing or empty. The units
// that kept it stopped above, its file being deleted; nothing has mounted
// the new one yet. Both holding files is the owner's to sort out, never a merge.
func carry(dir, was string) (bool, error) {
	if _, err := os.Stat(was); err != nil {
		return false, nil
	}
	if entries, err := os.ReadDir(dir); err == nil {
		if len(entries) > 0 {
			return false, fmt.Errorf("data path %s and its former place %s both hold files: move one by hand", dir, was)
		}
		if err := os.Remove(dir); err != nil {
			return false, err
		}
	}
	if err := os.MkdirAll(filepath.Dir(dir), 0o755); err != nil {
		return false, err
	}
	return true, atomicfile.MoveDir(was, dir)
}
