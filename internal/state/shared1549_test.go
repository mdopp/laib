package state

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// #1549 (owner, 2026-12-11): a person's archive reads the household's
// document mailbox with the password Paperless already holds, by
// reference, instead of a copy the owner types per person. A declaration
// `shared: true` keeps its name in a person's instance; its own secrets
// still end in _<PERSON>.
func sharedMail1549(t *testing.T, decl string) string {
	t.Helper()
	repo := perPerson986(t)
	dir := filepath.Join(repo, "services", "notizbuch-anna")
	b, _ := os.ReadFile(filepath.Join(dir, "laib.yml"))
	os.WriteFile(filepath.Join(dir, "laib.yml"), []byte(strings.Replace(string(b), "secrets:\n", "secrets:\n  - name: HAUS_MAIL_PASSWORD\n"+decl, 1)), 0o644)
	v, _ := os.ReadFile(filepath.Join(dir, "values.yml"))
	os.WriteFile(filepath.Join(dir, "values.yml"), append(v, "MAIL: !secret HAUS_MAIL_PASSWORD\n"...), 0o644)
	return repo
}

func TestASharedSecretKeepsItsNameInAPersonsInstance(t *testing.T) {
	st, err := Load(sharedMail1549(t, "    external: true\n    optional: true\n    shared: true\n"))
	if err != nil {
		t.Fatal(err)
	}
	anna := st.Services["notizbuch-anna"]
	if anna.Values["MAIL"].Secret != "HAUS_MAIL_PASSWORD" || anna.Contract.Secrets[0].Name != "HAUS_MAIL_PASSWORD" {
		t.Errorf("the household's value is named as it is: %v %v", anna.Values["MAIL"], anna.Contract.Secrets[0])
	}
	if anna.Values["KEY"].Secret != "NOTIZBUCH_KEY_ANNA" || anna.Contract.Secrets[1].Name != "NOTIZBUCH_KEY_ANNA" {
		t.Errorf("the instance's own secret is still its own: %v %v", anna.Values["KEY"], anna.Contract.Secrets[1])
	}
}

func TestAnUnsharedSecretOfAnInstanceIsThePersons(t *testing.T) {
	st, err := Load(sharedMail1549(t, "    external: true\n    optional: true\n"))
	if err != nil {
		t.Fatal(err)
	}
	if got := st.Services["notizbuch-anna"].Values["MAIL"].Secret; got != "HAUS_MAIL_PASSWORD_ANNA" {
		t.Errorf("without shared: the person's own: %s", got)
	}
}

func TestSharedIsAnothersValueOnly(t *testing.T) {
	for _, decl := range []string{
		"    shared: true\n", // generated here: the box would make a second value under the household's name
		"    external: true\n    shared: true\n    owner: {label: x, warum: y, hilfe: z}\n", // the owner's key is set where it belongs, once
	} {
		if _, err := Load(sharedMail1549(t, decl)); err == nil || !strings.Contains(err.Error(), "shared:") {
			t.Errorf("%q: want refused, got %v", decl, err)
		}
	}
}
