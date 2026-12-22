package apply

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

// The firewall is the one piece of state that is not a file on disk: nft
// loads the rendered ruleset into the kernel, and a reboot empties the
// kernel while the file stays the same, so plan and converge saw no drift
// and every lan: false port was open after the first reboot (#37).
// Readiness asks the kernel; serve and converge load what is missing.

func FirewallFile(paths boxfs.Paths) string {
	return filepath.Join(paths.Render, "nftables", "laib.nft")
}

// FirewallState: "" (nothing rendered), "geladen", "fehlt".
func FirewallState(ctx context.Context, paths boxfs.Paths) string {
	rules, _ := os.ReadFile(FirewallFile(paths))
	if len(rules) == 0 {
		return ""
	}
	_, err := sysd.Run(ctx, "sudo", "nft", "list", "table", "inet", "laib")
	route, _ := sysd.Run(ctx, "ip", "-4", "route", "show", "table", "local", render.ReachNet)
	if err != nil || strings.Contains(string(rules), render.ReachNet) && strings.TrimSpace(route) == "" { // without the route a program goes past the gate under the box's address (ADR 0042)
		return "fehlt"
	}
	return "geladen"
}

// EnsureFirewall loads the rendered ruleset when the kernel has no table.
// Returns whether it loaded something.
func EnsureFirewall(ctx context.Context, paths boxfs.Paths) (bool, error) {
	if FirewallState(ctx, paths) != "fehlt" {
		return false, nil
	}
	if out, err := sysd.Run(ctx, "sudo", "nft", "-f", FirewallFile(paths)); err != nil {
		return false, fmt.Errorf("nft -f: %s", strings.TrimSpace(out))
	}
	if out, err := sysd.Run(ctx, "sudo", "ip", "route", "replace", "local", render.ReachNet, "dev", "lo"); err != nil {
		return false, fmt.Errorf("ip route: %s", strings.TrimSpace(out))
	}
	return true, nil
}

var askedElem = regexp.MustCompile(`"concat":\s*\[\s*"([\d.]+)",\s*(\d+)`)

// Asked is what the services behind the gate asked the box for and do not
// name, since the ruleset was loaded: ports by service (ADR 0042).
func Asked(ctx context.Context, st *state.State) map[string][]string {
	out, _ := sysd.Run(ctx, "sudo", "nft", "-j", "list", "set", "inet", "laib", "asked") // no set: nothing is held
	asked := map[string][]string{}
	for name, addr := range render.ReachAddrs(st) {
		for _, m := range askedElem.FindAllStringSubmatch(out, -1) {
			if m[1] == addr {
				asked[name] = append(asked[name], m[2])
			}
		}
	}
	return asked
}
