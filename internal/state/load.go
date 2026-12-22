package state

import (
	"cmp"
	"errors"
	"fmt"
	"maps"
	"net"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"sort"
	"strings"
	"time"
	"unicode"

	"gopkg.in/yaml.v3"
)

// NameRe is a service's or a person's name: one word, never a path.
var NameRe = regexp.MustCompile(`^[a-z][a-z0-9-]{0,62}$`)

// unitExts are the Quadlet file kinds Laib copies verbatim after substitution.
var unitExts = map[string]bool{".container": true, ".pod": true, ".volume": true, ".network": true, ".kube": true, ".service": true, ".timer": true}

// assetExts are files copied next to the units without substitution
// (a presets.json the sidecar reads, a config a hook renders from).
var assetExts = map[string]bool{".json": true, ".ini": true, ".toml": true, ".conf": true, ".py": true, ".sh": true, ".sql": true} // .py, .sh: a small program a stock image runs (bote-notify, samba-accounts); .sql: what a hook has psql run (reitti)

// Load reads and validates a state repo. All validation errors are joined so
// an agent sees every problem at once.
// releaseTag is a Laib release, the only thing box.yml updates.laib may hold
// besides auto and off (#547): it lands in a unit and a download URL.
var releaseTag = regexp.MustCompile(`^v\d+\.\d+\.\d+(-[0-9A-Za-z.]+)?$`)

func Load(dir string) (*State, error) {
	st := &State{Dir: dir, Services: map[string]*Service{}}
	var errs []error

	if err := ReadYAML(filepath.Join(dir, "box.yml"), &st.Box); err != nil {
		errs = append(errs, err)
	}
	if err := ReadYAML(filepath.Join(dir, "policy.yml"), &st.Policy); err != nil {
		errs = append(errs, err)
	}
	if b, err := os.ReadFile(filepath.Join(dir, "ignore.yml")); err == nil {
		var ig struct {
			Units []string `yaml:"units"`
		}
		if err := yaml.Unmarshal(b, &ig); err != nil {
			errs = append(errs, fmt.Errorf("ignore.yml: %w", err))
		}
		st.Ignore = ig.Units
	}

	entries, _ := os.ReadDir(filepath.Join(dir, "services"))
	for _, e := range entries {
		if !e.IsDir() {
			continue
		}
		svc, err := loadService(filepath.Join(dir, "services", e.Name()))
		if err != nil {
			errs = append(errs, err)
			continue
		}
		st.Services[svc.Name] = svc
	}
	for _, name := range st.ServiceNames() {
		st.Off = append(st.Off, st.Services[name].off...)
	}

	errs = append(errs, st.Box.defaultAssistant()...)
	errs = append(errs, st.validatePeople()...)
	errs = append(errs, st.Box.Zuhause.validate()...)
	errs = append(errs, st.validate()...)
	errs = append(errs, st.sites()...) // after validate: it sets the path routes' host (#1330)
	errs = append(errs, st.reach()...)
	st.Warnings = slices.Concat(st.purposeWarnings(), st.zuhauseWarnings())
	if len(errs) > 0 {
		return st, errors.Join(errs...)
	}
	return st, nil
}

// ReadYAML reads one YAML file into a value.
func ReadYAML(path string, into any) error {
	b, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	if err := yaml.Unmarshal(b, into); err != nil {
		return fmt.Errorf("%s: %w", filepath.Base(path), err)
	}
	return nil
}

func loadService(dir string) (*Service, error) {
	svc := &Service{Name: filepath.Base(dir), Dir: dir, Values: map[string]Value{}, Units: map[string]string{}, Assets: map[string]string{}, Hooks: map[string]string{}}
	if err := ReadYAML(filepath.Join(dir, "laib.yml"), &svc.Contract); err != nil {
		return nil, fmt.Errorf("services/%s: %w", svc.Name, err)
	}
	if b, err := os.ReadFile(filepath.Join(dir, "values.yml")); err == nil {
		var doc yaml.Node
		if err := yaml.Unmarshal(b, &doc); err != nil {
			return nil, fmt.Errorf("services/%s/values.yml: %w", svc.Name, err)
		}
		if len(doc.Content) == 1 && doc.Content[0].Kind == yaml.MappingNode {
			m := doc.Content[0]
			var bad []error
			for i := 0; i+1 < len(m.Content); i += 2 {
				k, v := m.Content[i], m.Content[i+1]
				// text or `!secret NAME`; anything else once loaded as a silent empty literal (#185)
				tagged := strings.HasPrefix(v.Tag, "!") && !strings.HasPrefix(v.Tag, "!!")
				switch {
				case v.Kind != yaml.ScalarNode || tagged && v.Tag != "!secret" || v.Tag == "!secret" && strings.TrimSpace(v.Value) == "":
					bad = append(bad, fmt.Errorf("services/%s/values.yml:%d: %s is neither text nor `!secret NAME`", svc.Name, v.Line, k.Value))
				case strings.ContainsFunc(k.Value+v.Value, unicode.IsControl): // it would end its line in a unit or a hook's env file
					bad = append(bad, fmt.Errorf("services/%s/values.yml:%d: %q is not one line of text", svc.Name, v.Line, k.Value))
				case v.Tag == "!secret":
					svc.Values[k.Value] = Value{Secret: v.Value}
				default:
					lit := v.Value
					if v.Tag == "!!null" || strings.TrimSpace(lit) == "" {
						lit = "" // ~, null and blanks are unset, and render empty (#184)
					}
					svc.Values[k.Value] = Value{Literal: lit}
				}
			}
			if len(bad) > 0 {
				return nil, errors.Join(bad...)
			}
		}
	}
	files, _ := os.ReadDir(dir)
	for _, f := range files {
		ext := filepath.Ext(f.Name())
		if f.IsDir() || !(unitExts[ext] || assetExts[ext]) {
			continue
		}
		b, err := os.ReadFile(filepath.Join(dir, f.Name()))
		if err != nil {
			return nil, err
		}
		if assetExts[ext] {
			svc.Assets[f.Name()] = string(b)
			continue
		}
		svc.Units[f.Name()] = string(b)
	}
	svc.Site, svc.Assets = siteFiles(dir, svc.Contract.Kind, svc.Assets)
	for _, h := range []string{"pre-start", "post-deploy"} {
		if b, err := os.ReadFile(filepath.Join(dir, h)); err == nil {
			svc.Hooks[h] = string(b)
		}
	}
	if err := errors.Join(svc.applyWhen(), devicesErr(svc)); err != nil {
		return nil, err
	}
	svc.instance()
	if s := svc.Contract.Status; s != nil {
		if !strings.HasPrefix(s.File, "${DATA_DIR}/") || strings.Contains(s.File, "..") {
			return nil, fmt.Errorf("services/%s/laib.yml: status.file %q must lie under ${DATA_DIR}/", svc.Name, s.File)
		}
		if s.Check != "" && !slices.Contains(svc.Oneshots(), s.Check) {
			return nil, fmt.Errorf("services/%s/laib.yml: status.check %s is no .service of the template without [Install]", svc.Name, s.Check)
		}
		if _, err := time.ParseDuration(cmp.Or(s.Stale, "5m")); err != nil {
			return nil, fmt.Errorf("services/%s/laib.yml: status.stale %q: %w", svc.Name, s.Stale, err)
		}
		if b := s.Busy; b != nil {
			if _, err := time.ParseDuration(cmp.Or(b.Grace, "30m")); err != nil || b.Field == "" || len(b.Values) == 0 {
				return nil, fmt.Errorf("services/%s/laib.yml: status.busy wants a field, its values and a grace duration (%q)", svc.Name, b.Grace)
			}
		}
	}
	return svc, errors.Join(svc.checkMeasure(), svc.checkEntries())
}

// checkMeasure: measure: and updates: as ADR 0037 §9 reads them.
func (svc *Service) checkMeasure() error {
	if m := svc.Contract.Measure; m != nil && (!strings.HasPrefix(m.File, "${DATA_DIR}/") || strings.Contains(m.File, "..") || !slices.Contains(svc.Oneshots(), m.Unit)) {
		return fmt.Errorf("services/%s/laib.yml: measure wants a .service of the template without [Install] and a file under ${DATA_DIR}/", svc.Name)
	}
	if u := svc.Contract.Updates; u.Auto != "" && u.Auto != "patch" || (u.Auto != "" || u.Extensions != "") && u.Image == "" {
		return fmt.Errorf("services/%s/laib.yml: updates.auto is patch or nothing, and names its value in updates.image", svc.Name)
	}
	return nil
}

var needsRe = regexp.MustCompile(`(?m)^\s*(Pod|Requires|BindsTo)\s*=(.*)$`)

// applyWhen drops the units `when` turns off (#184): no unit, and its
// placeholders need no value. A name that is no unit or no value is an
// error, and so is dropping a unit a remaining one joins or requires. A
// port's own `when` (#190) drops its declaration and its PublishPort lines.
func (svc *Service) applyWhen() error {
	var errs []error
	off := map[string]bool{}
	for _, file := range slices.Sorted(maps.Keys(svc.Contract.When)) {
		vals := svc.Contract.When[file]
		if _, ok := svc.Units[file]; !ok {
			errs = append(errs, fmt.Errorf("services/%s/laib.yml: when names %s, which is not a unit of the service", svc.Name, file))
			continue
		}
		for _, v := range vals {
			if _, ok := svc.Values[v]; !ok {
				errs = append(errs, fmt.Errorf("services/%s/laib.yml: when %s names %s, which values.yml does not have", svc.Name, file, v))
			}
		}
		if !slices.ContainsFunc(vals, svc.Set) {
			off[file] = true
			svc.off = append(svc.off, fmt.Sprintf("services/%s/%s: aus, solange %s nicht gesetzt ist", svc.Name, file, strings.Join(vals, " oder ")))
		}
	}
	for file := range off {
		delete(svc.Units, file)
	}
	// a port with `when` (#190): off, it is neither declared nor published
	ports := svc.Contract.Ports[:0]
	for _, p := range svc.Contract.Ports {
		for _, v := range p.When {
			if _, ok := svc.Values[v]; !ok {
				errs = append(errs, fmt.Errorf("services/%s/laib.yml: port %d when names %s, which values.yml does not have", svc.Name, p.Port, v))
			}
		}
		if len(p.When) == 0 || slices.ContainsFunc(p.When, svc.Set) {
			ports = append(ports, p)
			continue
		}
		svc.off = append(svc.off, fmt.Sprintf("services/%s/laib.yml: Port %d aus, solange %s nicht gesetzt ist", svc.Name, p.Port, strings.Join(p.When, " oder ")))
		for file, content := range svc.Units {
			lines := strings.SplitAfter(content, "\n")
			svc.Units[file] = strings.Join(slices.DeleteFunc(lines, func(l string) bool {
				return slices.Contains(PublishedHostPorts(l), fmt.Sprint(p.Port))
			}), "")
		}
	}
	svc.Contract.Ports = ports
	for _, file := range slices.Sorted(maps.Keys(svc.Units)) {
		for _, m := range needsRe.FindAllStringSubmatch(svc.Units[file], -1) {
			for _, need := range strings.Fields(m[2]) {
				for gone := range off {
					if need == gone || need == unitName(gone) {
						errs = append(errs, fmt.Errorf("services/%s/%s: %s=%s, which when turns off", svc.Name, file, m[1], need))
					}
				}
			}
		}
	}
	return errors.Join(errs...)
}

// outsideMakesSense: outside: two_factor on a public one_factor route
// (laib#1131), publicPaths on an internal one (laib#1133).
func outsideMakesSense(svc *Service) (errs []error) {
	for i, r := range svc.Contract.Routes {
		if r.Outside != "" && (r.Outside != "two_factor" || r.Auth != "one_factor" || r.Exposure != "public") {
			errs = append(errs, fmt.Errorf("services/%s/laib.yml: routes[%d].outside is two_factor, on a public route with auth one_factor", svc.Name, i))
		}
		if len(r.LanBypass) > 0 && (r.Exposure != "public" || r.Auth == "none" || slices.ContainsFunc(r.LanBypass, func(p string) bool { return !strings.HasPrefix(p, "/") || !strings.HasSuffix(p, "/") || p == "/" })) {
			errs = append(errs, fmt.Errorf("services/%s/laib.yml: routes[%d].lanBypass are path prefixes below / ending in /, on a public route with a login (an internal one uses bypass)", svc.Name, i))
		}
		if len(r.PublicPaths) > 0 && (r.Exposure != "internal" || slices.ContainsFunc(r.PublicPaths, func(p string) bool { return !strings.HasPrefix(p, "/") || p == "/" })) {
			errs = append(errs, fmt.Errorf("services/%s/laib.yml: routes[%d].publicPaths are path prefixes below / on an internal route (a public one uses bypass)", svc.Name, i))
		}
	}
	return errs
}

func (st *State) validate() []error {
	var errs []error
	fail := func(format string, a ...any) { errs = append(errs, fmt.Errorf(format, a...)) }
	for _, svc := range st.Services {
		if err := proxySecretsDeclared(svc); err != nil {
			errs = append(errs, err)
		}
		errs = append(errs, outsideMakesSense(svc)...)
	}

	if st.Box.Domain == "" {
		fail("box.yml: domain is required")
	}
	if st.Box.DataDir == "" {
		fail("box.yml: dataDir is required")
	}
	errs = append(errs, keepErrors(st.Box.Backup.Keep)...)
	tier := map[string]bool{}
	for _, t := range st.Policy.Tiers {
		tier[t] = true
	}
	for name, h := range st.Policy.Hands {
		if !tier[h.Ceiling] {
			fail("policy.yml: hand %q has unknown ceiling %q", name, h.Ceiling)
		}
	}
	if _, ok := st.Policy.Hands["laib"]; !ok && st.Policy.Hands != nil {
		// the box's own timers (backup, its check, the snapshot before an image
		// update) run as laib (#444): a policy.yml from before it lacks the hand
		st.Policy.Hands["laib"] = BoxHand
	}
	if _, ok := st.Policy.Hands["notify"]; !ok && st.Policy.Hands != nil {
		st.Policy.Hands["notify"] = NotifyHand // laib-notify (#443), the same way
	}
	for name, h := range map[string]Hand{"haushalt": HaushaltHand, "lease": LeaseHand, "arbeiter": ArbeiterHand} { // ADR 0027, #1402, the same way
		if _, ok := st.Policy.Hands[name]; !ok && st.Policy.Hands != nil {
			st.Policy.Hands[name] = h
		}
	}
	st.Box.Laib.Host = cmp.Or(st.Box.Laib.Host, "laib")
	st.Box.Laib.Port = cmp.Or(st.Box.Laib.Port, 5900)
	st.Box.Laib.Listen = cmp.Or(st.Box.Laib.Listen, "127.0.0.1")
	st.Box.Laib.Group = cmp.Or(st.Box.Laib.Group, "admins")
	if u := st.Box.Updates.Laib; u != "" && u != "auto" && u != "off" && !releaseTag.MatchString(u) {
		fail("box.yml: updates.laib must be auto, off or a version like v0.16.0, not %q", u)
	}
	if st.Box.DNS.ChallengeAlias != "" && st.Box.DNS.Provider == "" {
		fail("box.yml: dns.challengeAlias needs dns.provider (the API that writes the TXT there)")
	}
	if st.Box.Roles.Model != "" && !st.Box.GPU.Present {
		fail("box.yml: roles.model is set but gpu.present is false")
	}
	if st.Box.Roles.Model != "" && st.Box.Model.URL != "" {
		fail("box.yml: roles.model and model.url are both set; a box either serves the model or points at one")
	}
	for role, svc := range map[string]string{"proxy": st.Box.Roles.Proxy, "sso": st.Box.Roles.SSO, "dns": st.Box.Roles.DNS, "identity": st.Box.Roles.Identity, "model": st.Box.Roles.Model} {
		if svc != "" {
			if _, ok := st.Services[svc]; !ok {
				fail("box.yml: roles.%s names %q, which is not under services/", role, svc)
			}
		}
	}

	hosts := map[string]string{st.Box.Laib.Host: "laib (box.yml laib.host)"}
	accounts := map[string]string{} // a service account's name → its service (laib#1009)
	for _, name := range st.ServiceNames() {
		svc := st.Services[name]
		c := svc.Contract
		if !NameRe.MatchString(name) {
			fail("services/%s: name must match %s", name, NameRe)
		}
		if c.Name != name {
			fail("services/%s/laib.yml: name is %q, folder is %q", name, c.Name, name)
		}
		if svc.lacksUnits() {
			fail("services/%s: no .container/.pod/.kube/.service file (a site says kind: site)", name)
		}
		declared := map[string]bool{}
		for _, s := range c.Secrets {
			declared[s.Name] = true
			switch a := s.Account; {
			case a == "":
			case s.External || st.Box.Roles.Identity == "":
				fail("services/%s/laib.yml: %s: account: wants a generated secret and box.yml roles.identity", name, s.Name)
			case !NameRe.MatchString(a) || st.Box.People[a] != nil || accounts[a] != "":
				fail("services/%s/laib.yml: %s: account %q: not a name LDAP can address, or a person's or another service's (%s)", name, s.Name, a, accounts[a])
			default:
				accounts[a] = name
			}
			if why := declFault(s); why != "" {
				fail("services/%s/laib.yml: %s: %s", name, s.Name, why)
			}
		}
		if c.OIDC != nil && c.OIDC.ClientID != "" {
			declared[OIDCSecretName(c.OIDC.ClientID)] = true // generated with the client, referenced by values
		}
		switch person := c.Person; {
		case person != "" && !c.PerPerson:
			fail("services/%s/laib.yml: person: on a template that is not perPerson", name)
		case c.PerPerson && person == "":
			fail("services/%s: a per-person template is installed for one person: laib add %s --person <name> (#986)", name, c.Template.Name)
		case person != "" && st.Box.People[person] == nil:
			fail("services/%s/laib.yml: person %q is not in box.yml people", name, person)
		case person != "" && c.OIDC != nil:
			fail("services/%s/laib.yml: a person's instance has no OIDC client: Authelia's login picks the instance (#986)", name)
		}
		for _, k := range slices.Sorted(maps.Keys(svc.Values)) {
			if ref := svc.Values[k].Secret; ref != "" && !declared[ref] {
				fail("services/%s/values.yml: %s references undeclared secret %s", name, k, ref)
			}
		}
		for i, r := range c.HostRoutes() { // a path route: sites (#1330)
			switch r.Exposure {
			case "internal", "public":
			default:
				fail("services/%s/laib.yml: routes[%d].exposure must be internal or public", name, i)
			}
			switch r.Auth {
			case "none", "one_factor", "two_factor":
			default:
				fail("services/%s/laib.yml: routes[%d].auth must be none, one_factor or two_factor", name, i)
			}
			if r.Host == "" || r.Port == 0 {
				fail("services/%s/laib.yml: routes[%d] needs host and port", name, i)
			}
			// the persons' instances of one template share their host (#986)
			if prev, dup := hosts[r.Host]; dup && (c.Person == "" || st.Services[prev] == nil || st.Services[prev].Contract.Person == "" || st.Services[prev].Contract.Template.Name != c.Template.Name) {
				fail("services/%s/laib.yml: host %q already published by %s", name, r.Host, prev)
			}
			if c.Person != "" && (r.Auth == "none" || len(r.Bypass)+len(r.LanBypass) > 0) {
				fail("services/%s/laib.yml: routes[%d]: a person's route has a login and no bypass: Remote-User picks the instance, /p/%s/ past Authelia only with AGENT_PATH set (#986)", name, i, c.Person)
			}
			hosts[r.Host] = name
			if r.Auth != "none" && st.Box.Roles.SSO == "" {
				fail("services/%s/laib.yml: route %s wants auth but box.yml has no roles.sso", name, r.Host)
			}
		}
		for _, v := range slices.Sorted(maps.Keys(c.Requires)) {
			for _, w := range append([]string{v}, c.Requires[v]...) {
				if _, ok := svc.Values[w]; !ok {
					fail("services/%s/laib.yml: requires names %s, which values.yml does not have", name, w)
				}
			}
		}
		for _, u := range svc.Unmet(nil) {
			fail("services/%s: %s", name, u)
		}
		if c.OIDC != nil && c.OIDC.ClientID == "" {
			fail("services/%s/laib.yml: oidc.clientId is required", name)
		}
		if c.GPU && !st.Box.GPU.Present {
			fail("services/%s/laib.yml: gpu: true but box.yml gpu.present is false", name)
		}
		carveOut := slices.Contains(st.Box.HostNetwork, name)
		unitHost := false
		for _, content := range svc.Units {
			if unitUsesHostNetwork(content) {
				unitHost = true
			}
		}
		switch {
		case unitHost && !c.HostNetwork:
			fail("services/%s: a unit says Network=host but laib.yml does not declare hostNetwork: true", name)
		case !unitHost && c.HostNetwork:
			fail("services/%s: laib.yml declares hostNetwork: true but no unit says Network=host", name)
		case c.HostNetwork && !carveOut:
			fail("services/%s: hostNetwork needs the service in box.yml hostNetwork (the closed carve-out list)", name)
		}
		for _, need := range c.Needs {
			switch need {
			case "mcp":
				if st.Box.Laib.Listen == "127.0.0.1" {
					fail("services/%s needs laib's MCP from a container: set box.yml laib.listen: 0.0.0.0 (the nftables drop keeps the LAN out, ADR 0012 §4)", name)
				}
			default:
				fail("services/%s/laib.yml: needs %q is not a facility laib knows (mcp)", name, need)
			}
		}
		for _, dep := range c.After {
			if _, ok := st.Services[dep]; !ok {
				fail("services/%s/laib.yml: after names %q, which is not under services/", name, dep)
			}
			if dep == name {
				fail("services/%s/laib.yml: after names itself", name)
			}
		}
		for file, content := range svc.Units {
			for _, v := range Placeholders(content) {
				if _, ok := svc.Values[v]; ok || builtin(v) {
					continue
				}
				fail("services/%s/%s: ${%s} has no value", name, file, v)
			}
		}
	}
	// one unit, one service (#986): Quadlet names a unit by its file, so two
	// per-person instances of one template must not keep the template's names;
	// and an instance keeps no data path another instance keeps
	unit, kept := map[string]string{}, map[string]string{}
	for _, name := range st.ServiceNames() {
		for _, file := range slices.Sorted(maps.Keys(st.Services[name].Units)) {
			if prev, ok := unit[cmp.Or(unitName(file), file)]; ok {
				fail("services/%s and services/%s both make the unit %s: a per-person template's files start with its name (#986)", prev, name, file)
			}
			unit[cmp.Or(unitName(file), file)] = name
		}
		for _, d := range st.Services[name].Contract.Data {
			if prev, ok := kept[d.Path]; ok && st.Services[name].Contract.Person != "" {
				fail("services/%s and services/%s both keep %s: a person's instance names ${SERVICE} or ${PERSON} in its data paths (#986)", prev, name, d.Path)
			} else if st.Services[name].Contract.Person != "" {
				kept[d.Path] = name
			}
		}
	}
	// a former place (laib#1021) is under the data dir and no service's own:
	// apply moves it, so a service still in the state would lose its data
	keeps := map[string]string{}
	for _, name := range st.ServiceNames() {
		for _, d := range st.Services[name].Contract.Data {
			keeps[d.Path] = name
		}
	}
	for _, name := range st.ServiceNames() {
		for _, d := range st.Services[name].Contract.Data {
			if d.Was != "" && (!strings.HasPrefix(d.Was, "${DATA_DIR}/") || strings.Contains(d.Was, "..") || keeps[d.Was] != "") {
				fail("services/%s/laib.yml: %s was %s: a former place is under ${DATA_DIR}/ and kept by no service (%s) (laib#1021)", name, d.Path, d.Was, keeps[d.Was])
			}
		}
		for _, s := range st.Services[name].Contract.Secrets {
			if s.Was == s.Name && s.Was != "" {
				fail("services/%s/laib.yml: %s was itself (laib#1021)", name, s.Name)
			}
		}
	}
	// one host port, one service (#46): two units publishing the same port
	// never both start, and podman says so only at the second start
	owner := map[string]string{}
	for _, name := range st.ServiceNames() {
		for _, content := range st.Services[name].Units {
			for _, hp := range PublishedHostPorts(content) {
				if prev, ok := owner[hp]; ok && prev != name {
					fail("services/%s and services/%s both publish host port %s", prev, name, hp)
				}
				owner[hp] = name
			}
		}
	}
	return errs
}

var placeholderRe = regexp.MustCompile(`\$\{([A-Z][A-Z0-9_]*)\}`)

// Placeholders lists the distinct ${VAR} names in a unit file.
func Placeholders(content string) []string {
	seen := map[string]bool{}
	var out []string
	for _, m := range placeholderRe.FindAllStringSubmatch(content, -1) {
		if !seen[m[1]] {
			seen[m[1]] = true
			out = append(out, m[1])
		}
	}
	return out
}

// proxySecretsDeclared: a route's proxySecret must be one of the service's
// own declared secrets, so apply generates it and the renderer finds it.
func proxySecretsDeclared(svc *Service) error {
	for _, r := range svc.Contract.Routes {
		if r.ProxySecret == "" {
			continue
		}
		if !slices.ContainsFunc(svc.Contract.Secrets, func(s Secret) bool { return s.Name == r.ProxySecret }) {
			return fmt.Errorf("services/%s: route %s names proxySecret %s, which the service does not declare under secrets", svc.Name, r.Host, r.ProxySecret)
		}
	}
	return nil
}

// Builtins are the placeholders every unit may use without a values.yml entry.
var Builtins = []string{"DOMAIN", "DATA_DIR", "TZ", "SERVICE", "LAN_IP", "MODEL_URL", "MODEL_KEY", "MODEL_LEASE",
	"ZUHAUSE_STREET", "ZUHAUSE_POSTCODE", "ZUHAUSE_CITY", "ZUHAUSE_COUNTRY", "ZUHAUSE_LATITUDE", "ZUHAUSE_LONGITUDE", "ZUHAUSE_ELEVATION", "ZUHAUSE_REV", // box.yml zuhause (#561)
	"ASSISTANT",                   // box.yml assistant: the name the family talks to (ADR 0030)
	"WAKEWORD", "WAKEWORD_PHRASE", // box.yml wakeword: its model id and spoken form (ADR 0030, 2026-12-04)
	"NOTIFY_PERSON", // box.yml notify.person: whom a service tells by default (#568)
	"PERSON",        // a person's instance: its person, the Remote-User it serves (#986); empty elsewhere
	"PEOPLE_REV",    // box.yml people (ADR 0022 §3): a unit that carries it gets render/people/people.json
	"BASE_PATH",     // an app on a path of box.yml sites.host: /<path>, else empty (#1330)
	"BOTE_SIGNAL",   // the number the household writes to on Signal, a service's channels.signal value (haus#175)
	"APPS_URL",      // the apps' list, https://<box.yml sites.host>.<domain>/, empty while no route has a path
	"LAIB_PAGE_URL"} // the box page, https://<box.yml laib.host>.<domain>/ (#381, #480)

// ModelURL is where a service on this box finds the LLM: the local model
// role's proxy, or box.yml model.url. Empty when there is neither.
func (st *State) ModelURL() string {
	if st.Box.Roles.Model != "" {
		port := 11435
		if svc, ok := st.Services[st.Box.Roles.Model]; ok && len(svc.Contract.Routes) > 0 {
			port = svc.Contract.Routes[0].Port
		}
		return fmt.Sprintf("http://127.0.0.1:%d/v1", port)
	}
	return st.Box.Model.URL
}

// ModelLease is the lease endpoint, local or remote; empty when none.
func (st *State) ModelLease() string {
	if st.Box.Roles.Model != "" {
		// the lease is served by the proxy, on the proxy's port: one port everywhere (#42)
		return strings.TrimSuffix(st.ModelURL(), "/v1") + "/api/model-lease"
	}
	return st.Box.Model.Lease
}

func builtin(v string) bool {
	_, legacy := LegacyBuiltins[v]
	return legacy || slices.Contains(Builtins, v)
}

// LegacyBuiltins are the persona builtins ADR 0030 retired, with the values
// 0.x rendered for the builtin Joshua (box.yml persona unset, no
// chatPersonas): a box's services from before 1.0 still name them, and
// their template updates arrive only once 1.x runs (#1024). Rendered as
// before, they change nothing on the update; the owner's template update
// moves each service to ${ASSISTANT} and the wake word of ADR 0030. Legacy name (ADR
// 0021 §8), ends once no service on the box names one.
var LegacyBuiltins = map[string]string{"PERSONA": "joshua", "PERSONA_DISPLAY": "Joshua", "PERSONA_PHRASE": "Hey Joshua",
	"PERSONA_WAKEWORD": "hey_joshua", "PERSONA_VOICE": "de_DE-thorsten-high", "PERSONA_LANGUAGES": "de,en", "PERSONA_REV": "e3a0b0524430"}

// ServiceNames returns the service names sorted, so every output is stable.
func (st *State) ServiceNames() []string {
	names := make([]string, 0, len(st.Services))
	for n := range st.Services {
		names = append(names, n)
	}
	sort.Strings(names)
	return names
}

// UnitNames returns the systemd unit names a service's Quadlet files produce.
// Quadlet names a `.container` file `x.container` as `x.service` and a `.pod`
// file `x.pod` as `x-pod.service`. A timer is a unit; the oneshot it fires
// is not (Oneshots).
func (svc *Service) UnitNames() []string {
	var out []string
	for file, content := range svc.Units {
		if u := unitName(file); u != "" && !oneshot(file, content) {
			out = append(out, u)
		}
	}
	sort.Strings(out)
	return out
}

// Oneshots returns the services a template's timer fires (#195): a .service
// without [Install], as apply treats it. They are inactive between runs, so
// nothing starts or waits for them; only a failed run counts.
func (svc *Service) Oneshots() []string {
	var out []string
	for file, content := range svc.Units {
		if oneshot(file, content) {
			out = append(out, file)
		}
	}
	sort.Strings(out)
	return out
}

// Helper says whether unit u only helps svc (2026-11-14): a timer, or a
// oneshot other than the check its status names (its health, #417). A
// helper that fails leaves the service running.
func (svc *Service) Helper(u string) bool {
	check := ""
	if s := svc.Contract.Status; s != nil {
		check = s.Check
	}
	return strings.HasSuffix(u, ".timer") || u != check && slices.Contains(svc.Oneshots(), u)
}

func oneshot(file, content string) bool {
	return filepath.Ext(file) == ".service" && !strings.Contains(content, "[Install]")
}

func unitName(file string) string {
	base := strings.TrimSuffix(file, filepath.Ext(file))
	switch filepath.Ext(file) {
	case ".container", ".kube":
		return base + ".service"
	case ".pod":
		return base + "-pod.service"
	case ".service", ".timer":
		return file // a plain user unit, e.g. llama-lease.service, or a timer
	}
	return ""
}

var hostNetRe = regexp.MustCompile(`(?m)^\s*Network\s*=\s*host\s*$`)

// unitUsesHostNetwork reports whether a Quadlet unit asks for the host
// network namespace.
func unitUsesHostNetwork(content string) bool { return hostNetRe.MatchString(content) }

// Order returns the service names in apply order (#12): platform roles first
// (identity, sso, proxy, dns, model), then everything else alphabetically,
// with `after:` honoured by moving a service behind its dependencies.
func (st *State) Order(names []string) []string {
	rank := map[string]int{}
	for i, role := range []string{st.Box.Roles.Identity, st.Box.Roles.SSO, st.Box.Roles.Proxy, st.Box.Roles.DNS, st.Box.Roles.Model} {
		if role != "" {
			rank[role] = i + 1
		}
	}
	sorted := append([]string(nil), names...)
	sort.SliceStable(sorted, func(i, j int) bool {
		ri, rj := cmp.Or(rank[sorted[i]], 100), cmp.Or(rank[sorted[j]], 100)
		if ri != rj {
			return ri < rj
		}
		return sorted[i] < sorted[j]
	})
	// after: a few passes of "move behind the last dependency"; N is small.
	for pass := 0; pass < len(sorted); pass++ {
		moved := false
		for i, name := range sorted {
			svc, ok := st.Services[name]
			if !ok {
				continue
			}
			last := -1
			for _, dep := range svc.Contract.After {
				for j, other := range sorted {
					if other == dep && j > last {
						last = j
					}
				}
			}
			if last > i {
				sorted = append(sorted[:i], sorted[i+1:]...)
				sorted = append(sorted[:last], append([]string{name}, sorted[last:]...)...)
				moved = true
				break
			}
		}
		if !moved {
			break
		}
	}
	return sorted
}

// purposeWarnings: a purpose served by more than one service is the "100
// tools for one topic" smell. It is a warning, not an error: the human sees
// it in the plan and in the Inbox and decides. Strict mode could make it an
// error later; nothing in the tree asks for that yet.
func (st *State) purposeWarnings() []string {
	by := map[string][]string{}
	for _, name := range st.ServiceNames() {
		c := st.Services[name].Contract
		who := name // the persons' instances of one template are one service here (#986)
		if c.Person != "" {
			who = c.Template.Name
		}
		for _, p := range c.Provides {
			if !slices.Contains(by[p], who) {
				by[p] = append(by[p], who)
			}
		}
	}
	var out []string
	for _, k := range slices.Sorted(maps.Keys(by)) {
		if len(by[k]) > 1 {
			out = append(out, fmt.Sprintf("Zweck %q wird von %d Diensten erfüllt: %s", k, len(by[k]), strings.Join(by[k], ", ")))
		}
	}
	return out
}

// OIDCSecretName is the secret that holds a service's OIDC client secret;
// generated on first apply like any declared secret.
func OIDCSecretName(clientID string) string {
	return "OIDC_" + strings.ToUpper(strings.ReplaceAll(clientID, "-", "_")) + "_SECRET"
}

// PublishedHostPorts lists the host ports a unit publishes (PublishPort=
// [ip:]host:container[/proto]).
func PublishedHostPorts(unit string) []string {
	var out []string
	for _, line := range strings.Split(unit, "\n") {
		line = strings.TrimSpace(line)
		if !strings.HasPrefix(line, "PublishPort=") {
			continue
		}
		spec := strings.SplitN(strings.TrimPrefix(line, "PublishPort="), "/", 2)[0]
		parts := strings.Split(spec, ":")
		switch len(parts) {
		case 2:
			out = append(out, parts[0])
		case 3:
			out = append(out, parts[1])
		}
	}
	return out
}

// keepErrors: box.yml backup.keep's entries that are no folder under ${DATA_DIR}/.
func keepErrors(keep []string) []error {
	var errs []error
	for _, k := range slices.DeleteFunc(slices.Clone(keep), underDataDir) {
		errs = append(errs, fmt.Errorf("box.yml: backup.keep %q is no folder under ${DATA_DIR}/", k))
	}
	return errs
}

// underDataDir: a backup.keep entry is a folder under ${DATA_DIR}/, never
// above it or the data folder itself.
func underDataDir(k string) bool {
	rest, ok := strings.CutPrefix(k, "${DATA_DIR}/")
	parts := strings.Split(rest, "/")
	return ok && rest != "" && !slices.Contains(parts, "..") && !slices.Contains(parts, "")
}

// declFault: what a secret's owner: or shared: lacks, "" when nothing.
func declFault(s Secret) string {
	if s.Shared && (!s.External || s.Owner != nil) {
		return "shared: is another's value, read as it is: external, without owner (#1549)"
	}
	if o := s.Owner; o != nil && (!s.External || s.Mint != "" || o.Label == "" || o.Warum == "" || o.Hilfe == "" || o.Link != "" && !strings.HasPrefix(o.Link, "https://")) {
		return "owner: wants external, no mint, a label, warum and hilfe, and an https link"
	}
	return ""
}

// devicesErr: a port's devices name a value of IPv4 addresses, only on a
// lan: false port, and from needs them (laib#1593).
func devicesErr(svc *Service) error {
	for _, p := range svc.Contract.Ports {
		bad := func(format string, x ...any) error {
			return fmt.Errorf("services/%s/laib.yml: port %d: "+format, append([]any{svc.Name, p.Port}, x...)...)
		}
		if _, ok := svc.Values[p.Devices]; p.Devices != "" && !ok {
			return bad("devices names %s, which values.yml does not have", p.Devices)
		}
		if (p.Devices != "" && p.LAN) || (p.From != 0 && p.Devices == "") || p.From < 0 || p.From > 65535 {
			return bad("devices is for a lan: false port, from (1-65535) needs devices")
		}
		for _, a := range svc.DeviceAddrs(p) {
			if ip := net.ParseIP(a); ip == nil || ip.To4() == nil {
				return bad("%s=%q: %q is no IPv4 address", p.Devices, svc.Values[p.Devices].Literal, a)
			}
		}
	}
	return nil
}
