package apply

import (
	"encoding/base64"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/mdopp/laib/atomicfile"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/state"
)

// AuthFile is podman's credentials file for the user that pulls (core):
// the one podman reads after a reboot too, for apply, Quadlet's pulls and
// auto-update alike (#37; ${XDG_RUNTIME_DIR}'s is a tmpfs).
var AuthFile = func() string {
	dir, err := os.UserConfigDir()
	if err != nil {
		dir = filepath.Join(os.Getenv("HOME"), ".config")
	}
	return filepath.Join(dir, "containers", "auth.json")
}

var githubOwner = regexp.MustCompile(`github\.com[:/]([A-Za-z0-9-]+)/`)

// RegistryLogin keeps ghcr.io's entry in AuthFile as GHCR_READ_TOKEN says
// (#1331): written with it (0600, never printed), and without it Laib's
// own entry taken out; an entry Laib did not write (install-box.sh
// --token, #37) is left alone. Nothing to do writes nothing.
func RegistryLogin(st *state.State, sec map[string]string) error {
	path := AuthFile()
	auths := map[string]json.RawMessage{}
	file := map[string]json.RawMessage{}
	if b, err := os.ReadFile(path); err == nil {
		if err := json.Unmarshal(b, &file); err != nil {
			return errors.New(path + ": kein gültiges JSON, ghcr.io nicht eingetragen")
		}
		json.Unmarshal(file["auths"], &auths)
	} else if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	var have struct {
		Auth string `json:"auth"`
		Laib string `json:"laib"`
	}
	json.Unmarshal(auths["ghcr.io"], &have)
	token := strings.TrimSpace(sec[render.GHCRKey])
	switch {
	case token == "" && have.Laib == "":
		return nil // none of Laib's: nothing to take out
	case token == "":
		delete(auths, "ghcr.io")
	default:
		user := "laib"
		for _, r := range st.Box.Registries { // ghcr takes the token; the name is the packages' owner
			if m := githubOwner.FindStringSubmatch(r.URL); m != nil {
				user = m[1]
				break
			}
		}
		auth := base64.StdEncoding.EncodeToString([]byte(user + ":" + token))
		if have.Auth == auth && have.Laib == render.GHCRKey {
			return nil
		}
		auths["ghcr.io"], _ = json.Marshal(map[string]string{"auth": auth, "laib": render.GHCRKey})
	}
	file["auths"], _ = json.Marshal(auths)
	b, err := json.MarshalIndent(file, "", "  ")
	if err == nil {
		err = os.MkdirAll(filepath.Dir(path), 0o700)
	}
	if err == nil {
		err = atomicfile.Write(path+".laib-tmp", path, append(b, '\n'), 0o600)
	}
	return err
}

// pullRefused: a pull of ghcr.io that GitHub refused, in the owner's words
// with the key's form (#1331), or that a registry's limit is reached; "" for any other failure.
func pullRefused(st *state.State, sec map[string]string, image, out string) string {
	if strings.Contains(out, "toomanyrequests") { // #1144
		return image + ": Der Anbieter lässt die Box gerade nichts mehr herunterladen (zu viele Downloads). Meist geht es nach etwa sechs Stunden wieder, dann noch einmal freigeben"
	}
	if low := strings.ToLower(out); !strings.HasPrefix(image, "ghcr.io/") || !strings.Contains(low, "unauthorized") && !strings.Contains(low, "denied") && !strings.Contains(low, "403") {
		return ""
	}
	if sec[render.GHCRKey] == "" {
		return image + " ist privat, und der Box fehlt der Lesezugang für GitHub (Schlüssel " + render.GHCRKey + "). Schlüssel hinterlegen: " + render.KeyLink(st, render.GHCRKey)
	}
	return "GitHub lehnt den Lesezugang für " + image + " ab: der Schlüssel " + render.GHCRKey + " ist abgelaufen oder darf dieses Paket nicht lesen. Einen neuen anlegen und ersetzen: " + render.KeyLink(st, render.GHCRKey)
}
