// Rotations as proposals (owner 2026-12-11, Laib tasks #33, #34): `laib
// propose --rotate [<service>/]<NAME>` files `laib secret rotate <NAME>` as
// a repair a human approves; laib makes the new value then, as the approver,
// and nobody sees it. The card says what restarts and what a person must
// carry to devices by hand.
//
// Secrets nobody reads (owner 2026-12-18, „die kann ganz weg“: a removed
// service's value masked a word in every log): a removal takes the secrets
// only it declared, a revert brings their values back from the history, and
// `laib secret weg <NAME>` (a hand: `laib propose --weg <NAME>`) drops one a
// service once declared and nothing reads now.

package inbox

import (
	"context"
	"errors"
	"fmt"
	"os/exec"
	"slices"
	"strings"
	"time"

	"github.com/mdopp/laib/internal/backup"
	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/secrets"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
	"gopkg.in/yaml.v3"
)

// Rotatable: the service that declares name as a secret laib makes, and
// that declaration, when laib can make a new one: no external or minted
// one (another's to change), no data-bound one without its hook (#353).
func Rotatable(st *state.State, name string) (string, state.Secret, bool) {
	for _, svc := range st.ServiceNames() {
		for _, d := range st.Services[svc].Contract.Secrets {
			if d.Name == name && !d.External && d.Mint == "" {
				return svc, d, !d.DataBound || d.Rotate
			}
		}
	}
	return "", state.Secret{}, false
}

// rotating fills edit and anchor for --rotate or --weg (none: as they are), its own
// words the reason when the proposer gave none, and returns the card's facts.
func rotating(st *state.State, rotate, weg string, usePatch bool, edit *proposal.Edit, anchor *proposal.Anchor, words []string) ([]string, []string, error) {
	card, arg := rotation, rotate
	if weg != "" { // --weg (owner 2026-12-18): a secret nothing reads leaves secrets.age
		card, arg, usePatch = dropping, weg, usePatch || rotate != ""
	}
	if arg == "" {
		return words, nil, nil
	}
	if usePatch || edit.Set != nil || edit.Add != nil || edit.Grant != nil || edit.At != nil {
		return nil, nil, errors.New("--rotate und --weg sind je ein Vorschlag für sich, ohne andere Änderung")
	}
	var facts []string
	var err error
	if u, ok := strings.CutPrefix(weg, "person:"); ok && st.Box.People[u] != nil { // the Bote no longer knows who left
		edit.At = map[string]*yaml.Node{"box.yml:people." + u: nil}
	}
	if edit.Patch, anchor.Does, anchor.Undo, facts, err = card(st, arg); err == nil && len(words) == 0 {
		words = []string{anchor.Does}
	}
	return words, facts, err
}

// rotation is --rotate's proposal: the repair file, the card's headline,
// its facts and its way back.
func rotation(st *state.State, arg string) (patch, does, undo string, facts []string, err error) {
	want, name, scoped := strings.Cut(arg, "/")
	if !scoped {
		name = want
	}
	svc, d, ok := Rotatable(st, name)
	users := render.SecretUsers(st, name)
	if svc == "" {
		return "", "", "", nil, fmt.Errorf("%s ist kein Geheimnis, das die Box selbst erzeugt: ein fremdes wird dort erneuert, wo es herkommt, und mit laib secret set eingetragen", name)
	}
	if scoped && !slices.Contains(users, want) {
		return "", "", "", nil, fmt.Errorf("%s nutzt %s nicht (es gehört %s)", want, name, svc)
	}
	if !ok {
		return "", "", "", nil, fmt.Errorf("%s steckt in den Daten von %s: ein neuer Wert sperrte die App aus, deshalb erneuert ihn die Box nicht (#353)", name, svc)
	}
	named := make([]string, len(users))
	for i, u := range users {
		named[i] = proposal.Named(u)
	}
	does = "Das Passwort " + name + " von " + proposal.Named(svc) + " wird erneuert; den neuen Wert erzeugt die Box, niemand bekommt ihn zu sehen"
	facts = append(facts, "Danach starten neu: "+strings.Join(named, ", ")+".")
	undo = "Läuft danach ein Dienst nicht, nimmt die Box von selbst den alten Wert zurück."
	if d.Rotate {
		facts = append(facts, proposal.Named(svc)+" übernimmt das neue Passwort selbst; klappt das nicht, bleibt das alte.")
	}
	if d.Devices {
		where := "Geräte im Heimnetz"
		if d.Login != nil && d.Login.Note != "" {
			where += " (" + d.Login.Note + ")"
		}
		facts = append(facts, where+" kennen dann nur das alte und kommen nicht mehr hinein, bis du dort das neue einträgst. Du liest es an der Box mit laib recovery-sheet ab. Dafür bleibt eine Box-Aufgabe offen, bis du sie abhakst.")
		undo = "Willst du doch das alte zurück: laib repair secret " + svc + " gibt ihm den Wert vor der Erneuerung zurück."
	}
	return repairPatch(does, "laib secret rotate "+name), does, undo, facts, nil
}

// repairPatch adds one repair file: its headline, then the line it runs.
func repairPatch(does, cmdline string) string {
	file := "repairs/" + time.Now().UTC().Format("2006-01-02T15-04-05.000000") + ".md"
	return fmt.Sprintf("--- /dev/null\n+++ b/%s\n@@ -0,0 +1,3 @@\n+# %s\n+\n+%s\n", file, does, cmdline)
}

// Needed: something still reads name (or the base of a pending .next) from
// secrets.age: a declaration of the state, a value's reference, or a key of
// the kernel's that no template declares.
func Needed(st *state.State, name string) bool {
	base := strings.TrimSuffix(name, ".next")
	kernel := []string{render.GHCRKey, render.PRKey, backup.ResticPassword, "KALENDER_ABOS", st.Box.DNS.SecretRef}
	if off := st.Box.Backup.Offsite; off != nil {
		kernel = append(kernel, off.Secrets...)
	}
	return slices.Contains(kernel, base) || len(render.SecretUsers(st, base)) > 0 ||
		slices.ContainsFunc(render.SecretNames(st), func(d state.Secret) bool { return d.Name == base })
}

// Droppable: why `laib secret weg` keeps name, or nil. Only one a service
// of the state's history declared goes: an owner's or the kernel's own key
// no template names stays, whatever Needed knows of it.
func Droppable(ctx context.Context, repo string, st *state.State, sec map[string]string, name string) error {
	once, _ := sysd.Run(ctx, "git", "-C", repo, "log", "-1", "--format=%h", "-S", name, "main", "--", "services")
	never := strings.TrimSpace(once) == ""
	switch _, ok := sec[name]; {
	case !ok:
		return fmt.Errorf("%s steht nicht in den Geheimnissen der Box", name)
	case Needed(st, name):
		return fmt.Errorf("%s braucht die Box noch: ein Dienst oder die Box selbst liest ihn, er bleibt", name)
	case never:
		return fmt.Errorf("%s hat nie ein Dienst der Box erklärt: ein Schlüssel der Box selbst oder deiner, er bleibt", name)
	}
	return nil
}

// dropping is --weg's proposal: the repair file, the card's headline, its
// facts and its way back.
func dropping(st *state.State, name string) (patch, does, undo string, facts []string, err error) {
	if u, ok := strings.CutPrefix(name, "person:"); ok { // owner 2026-12-29: a resident's access, asked for in Homes
		does = "Der Zugang von " + u + " wird beendet; Dateien, Fotos und Kalender bleiben auf der Box"
		return repairPatch(does, "laib person_remove_kern "+u), does, "Mit demselben Namen neu einladen: Dateien, Fotos und Kalender sind dann wieder da.", []string{"Handys und Browser werden abgemeldet, das Netzlaufwerk ist gesperrt, neu anmelden geht nicht mehr.", "Den Passwort-Tresor sperrt das nicht: er hat ein eigenes Passwort."}, nil
	}
	if Needed(st, name) {
		return "", "", "", nil, fmt.Errorf("%s braucht die Box noch: ein Dienst oder die Box selbst liest ihn, er bleibt", name)
	}
	does = "Der alte Schlüssel " + name + " wird gelöscht; kein Dienst der Box braucht ihn mehr"
	facts = []string{"Danach kennt die Box seinen Wert nicht mehr, und Protokolle zeigen Wörter wieder, die er bisher verdeckt hat."}
	undo = "Kommt der Dienst mit „Zurücknehmen“ zurück, bringt die Box den alten Wert wieder mit."
	return repairPatch(does, "laib secret weg "+name), does, undo, facts, nil
}

// bringBack gives each service a revert brought back (in the state now,
// not in was) the values its declarations lost when it went: from the
// newest secrets.age in the history that has each.
func bringBack(ctx context.Context, env *cli.Env, was *state.State, why string) error {
	defer proposal.LockRepo(env.Paths.State)()
	now, err := cli.LoadState(env)
	sec, err2 := secrets.Load(env.Paths.Secrets, env.Paths.Key)
	if err = errors.Join(err, err2); err != nil {
		return err
	}
	missing := map[string]bool{}
	for _, name := range now.ServiceNames() {
		for _, d := range now.Services[name].Contract.Secrets {
			if _, has := sec[d.Name]; !has && was.Services[name] == nil {
				missing[d.Name] = true
			}
		}
	}
	log, _ := gitAs(ctx, env, "log", "--format=%H", "main", "--", "secrets.age")
	n := len(sec)
	for _, h := range strings.Fields(log) {
		if len(missing) == 0 {
			break
		}
		b, _ := exec.CommandContext(ctx, "git", "-C", env.Paths.State, "show", h+":secrets.age").Output() // the raw bytes: Run trims them
		old, _ := secrets.Decrypt(b, env.Paths.Key)
		for name := range missing {
			if v, ok := old[name]; ok {
				sec[name] = v
				delete(missing, name)
			}
		}
	}
	if len(sec) == n {
		return nil
	}
	if err := secrets.Save(env.Paths.Secrets, env.Paths.Key, sec); err != nil {
		return err
	}
	gitAs(ctx, env, "add", "--", "secrets.age")
	gitAs(ctx, env, "commit", "-q", "-m", why+": secrets of returning services back", "--", "secrets.age")
	return nil
}
