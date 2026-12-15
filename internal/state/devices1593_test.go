package state

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// laib#1593: a lan: false port names a value of LAN addresses (devices)
// that pass the drop, and from, their port of the box redirected to it.
// Load takes IPv4 addresses and an empty value, and refuses the rest in
// plain words, naming the port.
func TestDevicesNameAValueOfIPv4AddressesOnALANFalsePort(t *testing.T) {
	c := "name: robot\ntemplate: {registry: laib-apps, name: robot, version: 1}\nroutes: []\nsecrets: []\ndata: []\nhealth: {http: http://127.0.0.1:1/}\nports:\n  - %s\n"
	unit := map[string]string{"robot.container": "[Container]\nImage=${IMAGE}\nPublishPort=0.0.0.0:8443:8443\n"}
	for _, tc := range []struct{ port, devices, want string }{
		{"{port: 8443, lan: false, from: 443, devices: ROBOT_IP}", "192.168.178.201", ""},
		{"{port: 8443, lan: false, from: 443, devices: ROBOT_IP}", "192.168.178.201 192.168.178.202", ""},
		{"{port: 8443, lan: false, from: 443, devices: ROBOT_IP}", "", ""}, // not set yet: a plain lan: false port
		{"{port: 8443, lan: false, devices: ROBOT_IP}", "192.168.178.201", ""},
		{"{port: 8443, lan: false, devices: ROBOT_IP}", "robot.fritz.box", "is no IPv4 address"},
		{"{port: 8443, lan: false, devices: ROBOT_IP}", "fd00::43", "is no IPv4 address"},
		{"{port: 8443, lan: false, devices: KEIN_WERT}", "192.168.178.201", "devices names KEIN_WERT, which values.yml does not have"},
		{"{port: 8443, lan: true, devices: ROBOT_IP}", "192.168.178.201", "devices is for a lan: false port"},
		{"{port: 8443, lan: false, from: 443}", "192.168.178.201", "from (1-65535) needs devices"},
		{"{port: 8443, lan: false, from: 70000, devices: ROBOT_IP}", "192.168.178.201", "from (1-65535) needs devices"},
	} {
		repo := box46(t, "")
		writeSvc(t, repo, "robot", strings.Replace(c, "%s", tc.port, 1), unit)
		os.WriteFile(filepath.Join(repo, "services", "robot", "values.yml"), []byte("IMAGE: img\nROBOT_IP: \""+tc.devices+"\"\n"), 0o644)
		st, err := Load(repo)
		if tc.want == "" {
			if err != nil {
				t.Errorf("%s with %q: refused: %v", tc.port, tc.devices, err)
				continue
			}
			svc := st.Services["robot"]
			if got := strings.Join(svc.DeviceAddrs(svc.Contract.Ports[0]), " "); got != tc.devices {
				t.Errorf("%s with %q: the addresses are %q", tc.port, tc.devices, got)
			}
			continue
		}
		if err == nil || !strings.Contains(err.Error(), tc.want) || !strings.Contains(err.Error(), "port 8443") {
			t.Errorf("%s with %q: want an error with %q naming the port, got %v", tc.port, tc.devices, tc.want, err)
		}
	}
}
