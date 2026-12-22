package render

import (
	"cmp"
	"fmt"
	"hash/crc32"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"

	"github.com/mdopp/laib/internal/state"
)

// The gate between the box's programs (ADR 0042). A service that declares
// reaches: goes out under an address of its own, which pasta sets on the
// host, outside the container; nftables lets that address to the ports of
// the box the service names and keeps what else it asked for in the set
// asked. Only box.yml laib.enforce refuses it, service by service.

// ReachNet are those addresses, for benchmarks (RFC 2544): no home network
// has them. Without its route pasta takes the box's own address, past the
// gate, so the route is part of the firewall (apply.FirewallState).
const ReachNet = "198.18.0.0/16"

// ReachAddrs is each service's address, by its name's hash: it stays when
// other services come and go.
func ReachAddrs(st *state.State) map[string]string {
	out, taken := map[string]string{}, map[uint32]bool{0: true}
	for _, name := range st.ServiceNames() {
		h := crc32.ChecksumIEEE([]byte(name)) % 65000
		for taken[h] {
			h++
		}
		taken[h] = true
		out[name] = fmt.Sprintf("198.18.%d.%d", h>>8, h&255)
	}
	return out
}

var (
	boxPort  = regexp.MustCompile(`host\.containers\.internal:(\d+)|:host-gateway`)
	unitNote = regexp.MustCompile(`(?m)^#.*`)
)

// Asks are the box's ports a service names: in its units and values as
// host.containers.internal:<port>, Caddy's by an AddHost to host-gateway,
// and in reaches: what neither shows.
func Asks(st *state.State, svc *state.Service) []int {
	ports, vars := slices.Clone(svc.Contract.Reaches), variables(st, svc, nil)
	var text strings.Builder
	for file, unit := range svc.Units {
		if ext := filepath.Ext(file); ext == ".container" || ext == ".pod" {
			text.WriteString(substitute(unitNote.ReplaceAllString(unit, ""), vars) + "\n")
		}
	}
	for _, v := range Values(st, svc, nil) {
		text.WriteString(v + "\n")
	}
	for _, m := range boxPort.FindAllStringSubmatch(text.String(), -1) {
		p, _ := strconv.Atoi(cmp.Or(m[1], "443"))
		ports = append(ports, p)
	}
	slices.Sort(ports)
	return slices.Compact(ports)
}

// Gate is how a service is held: "offen", "meldet" or "zu".
func Gate(st *state.State, svc *state.Service) string {
	switch {
	case svc.Contract.Reaches == nil || st.Box.LanIP == "":
		return "offen"
	case slices.Contains(st.Box.Laib.Enforce, svc.Name):
		return "zu"
	}
	return "meldet"
}

// gate gives the held services' units their address and returns the chains.
// The box's programs see its LAN address, as without the gate, and never
// loopback, which some of them trust.
func gate(st *state.State, out Output) string {
	var allow, refuse string
	addrs, held := ReachAddrs(st), false
	for _, name := range st.ServiceNames() {
		svc, addr := st.Services[name], addrs[name]
		how := Gate(st, svc)
		if how == "offen" {
			continue
		}
		held = true
		for file := range svc.Units {
			path, head := "quadlet/"+name+"/"+file, map[string]string{".container": "\n[Container]\n", ".pod": "\n[Pod]\n"}[filepath.Ext(file)]
			if unit := "\n" + out[path]; head != "" && !strings.Contains(unit, "\nNetwork=") && !strings.Contains(unit, "\nPod=") {
				out[path] = strings.Replace(unit, head, head+"Network=pasta:--ipv4-only,--outbound,"+addr+"\n", 1)[1:]
			}
		}
		for _, p := range Asks(st, svc) {
			allow += fmt.Sprintf("\t\tip saddr %s ip daddr != 127.0.0.0/8 tcp dport %d accept # %s\n", addr, p, name)
		}
		if how == "zu" {
			refuse += fmt.Sprintf("\t\tip saddr %s meta l4proto tcp reject with tcp reset\n\t\tip saddr %s reject\n", addr, addr)
		}
	}
	if !held {
		return ""
	}
	from := "\t\tip saddr " + ReachNet
	return "\tset asked {\n\t\ttype ipv4_addr . inet_service; flags dynamic; size 4096;\n\t}\n" +
		"\tchain reach {\n\t\ttype filter hook output priority -10; policy accept;\n" +
		"\t\tip saddr != " + ReachNet + " accept\n\t\tmeta nfproto ipv6 accept\n\t\tfib daddr type != local accept\n\t\tmeta l4proto { tcp, udp } th dport 53 accept\n" + allow +
		"\t\tmeta l4proto { tcp, udp } update @asked { ip saddr . th dport }\n" + refuse + "\t}\n" +
		"\tchain reachout {\n\t\ttype nat hook postrouting priority srcnat; policy accept;\n" +
		from + " ip daddr 127.0.0.0/8 snat ip to 127.0.0.1\n" + from + " oifname \"lo\" snat ip to " + st.Box.LanIP + "\n" + from + " masquerade\n\t}\n"
}
