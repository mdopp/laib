package render

import (
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/state"
	"gopkg.in/yaml.v3"
)

func reachBox(t *testing.T, enforce string) *state.State {
	t.Helper()
	repo := t.TempDir()
	write := func(path, text string) {
		os.MkdirAll(filepath.Dir(filepath.Join(repo, path)), 0o755)
		if err := os.WriteFile(filepath.Join(repo, path), []byte(text), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	write("box.yml", "domain: x.home\ndataDir: /d\nlanIp: 192.168.1.10\nroles: {}\nhostNetwork: [haus]\nlaib: {listen: 0.0.0.0, enforce: ["+enforce+"]}\n")
	write("policy.yml", "tiers: [read, propose, apply, destroy]\nhands: {human: {ceiling: destroy}}\n")
	write("services/web/laib.yml", "name: web\nreaches: [3890]\nports:\n  - {port: 7001, lan: false}\n")
	write("services/web/values.yml", "HOOK_URL: http://host.containers.internal:8720/hook\nTWO: a=http://host.containers.internal:5001 b=http://host.containers.internal:5002\n")
	write("services/web/web.pod", "[Pod]\nPublishPort=7001:80\nAddHost=auth.${DOMAIN}:host-gateway\n")
	write("services/web/web.container", "# not http://host.containers.internal:9999\n[Container]\nImage=docker.io/library/busybox:1\nPod=web.pod\nEnvironment=URL=http://host.containers.internal:7002\n")
	write("services/open/laib.yml", "name: open\nports:\n  - {port: 7002, lan: false}\n")
	write("services/open/open.container", "[Container]\nImage=docker.io/library/busybox:1\nPublishPort=7002:80\nEnvironment=URL=http://host.containers.internal:7001\n")
	write("services/haus/laib.yml", "name: haus\nhostNetwork: true\nreaches: []\n")
	write("services/haus/haus.container", "[Container]\nImage=docker.io/library/busybox:1\nNetwork=host\n")
	st, err := state.Load(repo)
	if err != nil {
		t.Fatal(err)
	}
	return st
}

// ADR 0042: a service with reaches: goes out under its own address and
// reaches the ports it names; another port is kept in the set asked, and
// refused once box.yml says so. A service without the key is left alone.
// Ablauf L-202
func TestAServiceReachesTheBoxsPortsItNamesAndNoOther(t *testing.T) {
	st := reachBox(t, "")
	out, err := Render(st, nil)
	if err != nil {
		t.Fatal(err)
	}
	addr, nft := ReachAddrs(st)["web"], out["nftables/laib.nft"]
	if want := "[Pod]\nNetwork=pasta:--ipv4-only,--outbound," + addr + "\nPublishPort="; !strings.HasPrefix(out["quadlet/web/web.pod"], want) {
		t.Errorf("the pod has no address of its own:\n%s", out["quadlet/web/web.pod"])
	}
	for _, unit := range []string{"web/web.container", "open/open.container", "haus/haus.container"} { // in the pod; not held; on the box's network
		if strings.Contains(out["quadlet/"+unit], "pasta") {
			t.Errorf("%s got an address", unit)
		}
	}
	var got []string
	for _, m := range regexp.MustCompile(`ip saddr (\S+) ip daddr != 127.0.0.0/8 tcp dport (\d+) accept`).FindAllStringSubmatch(nft, -1) {
		if m[1] != addr {
			t.Errorf("an allowed port for another address: %s", m[0])
		}
		got = append(got, m[2])
	}
	if want := []string{"443", "3890", "5001", "5002", "7002", "8720"}; !slices.Equal(got, want) {
		t.Errorf("allowed %v, want %v", got, want)
	}
	if strings.Contains(nft, "reject") || !strings.Contains(nft, "update @asked { ip saddr . th dport }") {
		t.Errorf("not enforced: it reports and refuses nothing:\n%s", nft)
	}
	if !strings.Contains(nft, `oifname "lo" snat ip to 192.168.1.10`) {
		t.Errorf("the box's programs must see its address, never loopback:\n%s", nft)
	}

	shut, _ := Render(reachBox(t, "web"), nil)
	nft = shut["nftables/laib.nft"]
	asked, refused := strings.Index(nft, "update @asked"), strings.Index(nft, "ip saddr "+addr+" reject")
	if refused < asked || asked < strings.LastIndex(nft, " accept #") {
		t.Errorf("first the named ports, then the set, then the refusal:\n%s", nft)
	}
	if shut["quadlet/web/web.pod"] != out["quadlet/web/web.pod"] {
		t.Error("enforcing restarts the service: its unit changed")
	}
}

// laib net shows the whole list, held or not, so it can be compared before
// anything is refused.
func TestNetShowsWhatEachServiceNames(t *testing.T) {
	var got []string
	for _, l := range Net(reachBox(t, "web")).Links {
		got = append(got, l.From+" "+l.To+" "+strconv.Itoa(l.Port)+" "+l.Gate)
	}
	want := []string{"open web 7001 offen", "web ? 443 zu", "web ? 3890 zu", "web ? 5001 zu", "web ? 5002 zu", "web open 7002 zu", "web ? 8720 zu"}
	if !slices.Equal(got, want) {
		t.Errorf("links\n%q\nwant\n%q", got, want)
	}
}

// Two names on one address would share their ports; the address stays when
// another service comes.
func TestEveryServiceHasAnAddressOfItsOwnThatStays(t *testing.T) {
	st := reachBox(t, "")
	before, seen := ReachAddrs(st)["web"], map[string]string{}
	for i := range 800 {
		n := "s" + strconv.Itoa(i)
		st.Services[n] = &state.Service{Name: n}
	}
	for name, addr := range ReachAddrs(st) {
		if seen[addr] != "" || addr == "198.18.0.0" {
			t.Fatalf("%s and %s: %s", name, seen[addr], addr)
		}
		seen[addr] = name
	}
	if after := ReachAddrs(st)["web"]; after != before {
		t.Errorf("web moved from %s to %s", before, after)
	}
}

// What a template's scripts and settings files name on the box and no unit
// or value of it shows stands in reaches:, or here with its reason.
var askedFromTheHost = map[string]string{
	"audiobookshelf 13378": "abs-pflege runs beside the service, in a container of its own that is not held",
	"usage-metrics 8094":   "usage-metrics-check runs beside the service, in a container of its own that is not held",
	"scan ":                "on the box's own network, no gate holds it (templates/hostnet.yml)",
}

func TestEveryPortATemplateNamesIsOnItsList(t *testing.T) {
	port := regexp.MustCompile(`host\.containers\.internal(?::(\d+))?`) // no port: written elsewhere, in a field of its own
	dirs, _ := filepath.Glob("../../templates/*/laib.yml")
	if len(dirs) < 25 {
		t.Fatalf("only %d templates", len(dirs))
	}
	used := map[string]bool{}
	for _, laib := range dirs {
		dir, name := filepath.Dir(laib), filepath.Base(filepath.Dir(laib))
		var c state.Contract
		b, _ := os.ReadFile(laib)
		if err := yaml.Unmarshal(b, &c); err != nil {
			t.Fatal(err)
		}
		if units, _ := filepath.Glob(filepath.Join(dir, "*.container")); len(units) > 0 && !c.HostNetwork && c.Reaches == nil {
			t.Errorf("%s: laib.yml has no reaches:, so it asks any port of the box unseen (ADR 0042); reaches: [] when its units and values name them all", name)
		}
		named, scripts := map[string]bool{}, map[string]string{}
		for _, p := range c.Reaches {
			named[strconv.Itoa(p)] = true
		}
		files, _ := os.ReadDir(dir)
		for _, f := range files {
			if f.IsDir() || strings.HasSuffix(f.Name(), ".md") || f.Name() == "news" || f.Name() == "laib.yml" {
				continue
			}
			b, _ := os.ReadFile(filepath.Join(dir, f.Name()))
			text := regexp.MustCompile(`(?m)^\s*(#|//).*`).ReplaceAllString(string(b), "")
			for _, m := range port.FindAllStringSubmatch(text, -1) {
				if ext := filepath.Ext(f.Name()); m[1] != "" && (ext == ".container" || ext == ".pod" || f.Name() == "values.example.yml") {
					named[m[1]] = true
				} else {
					scripts[m[1]] = f.Name()
				}
			}
		}
		for p, file := range scripts {
			key := name + " " + p
			switch {
			case askedFromTheHost[key] != "":
				used[key] = true
			case p == "" && len(c.Reaches) == 0:
				t.Errorf("%s: %s names the box without a port: put the port in reaches: of its laib.yml", name, file)
			case p != "" && !named[p]:
				t.Errorf("%s: %s asks the box for %s, and neither a unit, a value nor reaches: says so", name, file, p)
			}
		}
	}
	for key := range askedFromTheHost {
		if !used[key] {
			t.Errorf("%s: no longer needed, take it off the list", key)
		}
	}
}
