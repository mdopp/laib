package templates

import (
	"io/fs"
	"path"
	"regexp"
	"strings"
	"testing"

	"gopkg.in/yaml.v3"
)

type credContract struct {
	Private     string
	Credentials []string
	Data        []struct{ Path string }
}

func credContracts(t *testing.T) map[string]credContract {
	t.Helper()
	out := map[string]credContract{}
	dirs, _ := fs.ReadDir(FS, ".")
	for _, d := range dirs {
		b, err := fs.ReadFile(FS, d.Name()+"/laib.yml")
		if err != nil {
			continue
		}
		var c credContract
		if err := yaml.Unmarshal(b, &c); err != nil {
			t.Fatalf("%s: %v", d.Name(), err)
		}
		out[d.Name()] = c
	}
	return out
}

// 2026-11-30 (#1313): laib read of Authelia's db.sqlite3, LLDAP's users.db
// and Homes' devices.json went through without an Einblick while Immich's
// photos needed one. Each class of store that holds logins, keys, sessions
// or tokens is declared under credentials: in its template.
func TestCredentialStoresAreDeclared(t *testing.T) {
	cs := credContracts(t)
	for tpl, names := range map[string][]string{
		"auth":            {"users.db*", "server_key*", "db.sqlite3*", "notification.txt", "oidc.pem", "dump.rdb", "appendonly*"}, // the auth stack: directory, 2FA, sessions, signing key
		"homes":           {"devices.json*", "discogs-konten.json*", "reitti-konten.json*"},                                       // device and OAuth token lists
		"home-assistant":  {"auth", "auth_provider.*", "application_credentials", "secrets.yaml", "settings.json*", "chip.json*"}, // HA's .storage auth, Z-Wave and Matter keys
		"bote":            {".env", "auth.json*", "state.db*", "sessions", "memories", "accounts.json*", "*.d"},                   // platform credentials, conversations, Signal identity
		"caddy":           {"*.key"},                                                                                              // TLS and ACME private keys
		"werkstatt":       {".credentials.json", "hosts.yml", ".git-credentials", ".ssh", "ssh_host_*_key"},                       // agent logins, ssh keys
		"mosquitto":       {"passwd"},
		"media":           {"jellyfin.db*"},
		"esphome":         {"secrets.yaml"},
		"music-assistant": {"settings.json*"},
	} {
		var have []string
		for _, c := range cs[tpl].Credentials {
			have = append(have, path.Base(c))
		}
		for _, n := range names {
			if !strings.Contains(" "+strings.Join(have, " ")+" ", " "+n+" ") {
				t.Errorf("templates/%s declares no credential %q (has %v)", tpl, n, have)
			}
		}
	}
}

// sensitiveData names a data path that, by its name, holds an auth stack's
// stores, sessions, keys or tokens.
var sensitiveData = regexp.MustCompile(`(?i)auth|lldap|login|session|token|secret|credential|passw|ssh|key|vault|signal|hermes|homeassistant|zwave|matter|/homes$`)

// notCredentials are such paths that hold none, with the reason.
var notCredentials = map[string]string{
	"${DATA_DIR}/auth/anmeldungen": "the failed-login counter's cursor and incidents: names and times, no credential",
	"${DATA_DIR}/auth/kennungen":   "Authelia's number of a person and the login it stands for; neither signs anybody in",
}

// The guard (#1313): a template that is not private and declares a data
// path named like a credential store declares a credential under it; every
// credential lies under one of its data paths and names a file or folder,
// not everything.
func TestNoCredentialStoreWithoutClassification(t *testing.T) {
	for tpl, c := range credContracts(t) {
		if c.Private != "" {
			continue
		}
		for _, cred := range c.Credentials {
			under := false
			for _, d := range c.Data {
				under = under || strings.HasPrefix(cred, d.Path+"/")
			}
			if b := path.Base(cred); !under || strings.Trim(b, "*?") == "" {
				t.Errorf("templates/%s: credential %q lies under none of its data paths or names everything", tpl, cred)
			}
		}
		for _, d := range c.Data {
			if !sensitiveData.MatchString(d.Path) || notCredentials[d.Path] != "" || !strings.HasPrefix(d.Path, "${DATA_DIR}/"+tpl) {
				continue
			}
			found := false
			for _, cred := range c.Credentials {
				found = found || strings.HasPrefix(cred, d.Path+"/")
			}
			if !found {
				t.Errorf("templates/%s: %s looks like it holds logins, keys, sessions or tokens: name them under credentials: (laib#1313), make the template private:, or say why not in notCredentials", tpl, d.Path)
			}
		}
	}
}
