// Rotations as proposals (owner 2026-12-11, Laib tasks #33, #34): `laib
// propose --rotate [<service>/]<NAME>` files `laib secret rotate <NAME>` as
// a repair a human approves; laib makes the new value then, as the approver,
// and nobody sees it. The card says what restarts and what a person must
// carry to devices by hand.

package inbox

import (
	"errors"
	"fmt"
	"slices"
	"strings"
	"time"

	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/state"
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

// rotating fills edit and anchor for --rotate (none: as they are), its own
// words the reason when the proposer gave none, and returns the card's facts.
func rotating(st *state.State, arg string, usePatch bool, edit *proposal.Edit, anchor *proposal.Anchor, words []string) ([]string, []string, error) {
	if arg == "" {
		return words, nil, nil
	}
	if usePatch || edit.Set != nil || edit.Add != nil || edit.Grant != nil || edit.At != nil {
		return nil, nil, errors.New("--rotate ist ein Vorschlag für sich, ohne andere Änderung")
	}
	var facts []string
	var err error
	if edit.Patch, anchor.Does, anchor.Undo, facts, err = rotation(st, arg); err == nil && len(words) == 0 {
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
	file := "repairs/" + time.Now().UTC().Format("2006-01-02T15-04-05.000000") + ".md"
	patch = fmt.Sprintf("--- /dev/null\n+++ b/%s\n@@ -0,0 +1,3 @@\n+# %s\n+\n+laib secret rotate %s\n", file, does, name)
	return patch, does, undo, facts, nil
}
