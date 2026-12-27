package render

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/state"
)

// devicesState: the nuc golden case, whose whoami takes 443 of two devices
// on its lan: false 8080; values names the addresses (empty: none).
func devicesState(t *testing.T, devices string) *state.State {
	t.Helper()
	src := filepath.Join("..", "..", "testdata", "golden", "nuc", "state")
	dst := t.TempDir()
	if err := os.CopyFS(dst, os.DirFS(src)); err != nil {
		t.Fatal(err)
	}
	v := filepath.Join(dst, "services", "whoami", "values.yml")
	b, _ := os.ReadFile(v)
	os.WriteFile(v, []byte(strings.Replace(string(b), `DEVICES: "192.168.178.201 192.168.178.202"`, `DEVICES: "`+devices+`"`, 1)), 0o644)
	st, err := state.Load(dst)
	if err != nil {
		t.Fatal(err)
	}
	return st
}

// laib#1593: the devices of a lan: false port pass the drop on the
// physical interfaces, and their connections to its from port of the box
// are redirected to it; everyone else keeps the drop and the box's 443.
// Ablauf L-196
func TestDevicesPassTheDropAndTheirPortIsRedirected(t *testing.T) {
	nft := nftables(devicesState(t, "192.168.178.201 192.168.178.202"), "")
	accept := "\t\tiifname { \"en*\", \"eth*\", \"wl*\" } ip saddr { 192.168.178.201, 192.168.178.202 } tcp dport 8080 accept\n"
	drop := "\t\tiifname { \"en*\", \"eth*\", \"wl*\" } tcp dport { 8083, 9091, 17170, 3890, 8710, 8094, 8080 } drop\n"
	redirect := "\tchain prerouting {\n\t\ttype nat hook prerouting priority dstnat; policy accept;\n" +
		"\t\tiifname { \"en*\", \"eth*\", \"wl*\" } ip saddr { 192.168.178.201, 192.168.178.202 } ip daddr 192.168.1.10 tcp dport 443 redirect to :8080\n\t}\n"
	if !strings.Contains(nft, accept+drop+"\t}\n"+redirect+"}\n") {
		t.Fatalf("the devices' accept goes before the drop, the redirect into its own nat chain:\n%s", nft)
	}
	// not set yet: the port is a plain lan: false port, no rule names a device
	nft = nftables(devicesState(t, ""), "")
	if strings.Contains(nft, "saddr") || strings.Contains(nft, "prerouting") || !strings.Contains(nft, drop) {
		t.Fatalf("without addresses only the drop stays:\n%s", nft)
	}
}

// laib#1593: laib net says which devices reach the port and which of their
// ports lands there; the flowchart draws it from the LAN.
func TestNetSaysWhichDevicesReachAPortAndWhatIsRedirected(t *testing.T) {
	st := devicesState(t, "192.168.178.201")
	n := Net(st)
	var got *NetPort
	for i, p := range n.Ports {
		if p.Service == "whoami" && p.Port == 8080 {
			got = &n.Ports[i]
		}
	}
	if got == nil || got.Reach != "nur Box und Pods" || got.Devices != "192.168.178.201" || got.From != 443 {
		t.Fatalf("whoami's 8080 on the map: %+v", got)
	}
	if m := n.Mermaid(st); !strings.Contains(m, "  lan -->|443 → 8080, nur 192.168.178.201| whoami\n") {
		t.Fatalf("the flowchart does not draw the device's way:\n%s", m)
	}
	for _, p := range Net(devicesState(t, "")).Ports {
		if p.Service == "whoami" && (p.Devices != "" || p.From != 443) {
			t.Fatalf("without addresses no device is on the map: %+v", p)
		}
	}
}
