package render

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/state"
)

// #1549 (owner, 2026-12-11): the shipped archive reads the household's
// document mailbox with Paperless' own PAPERLESS_MAIL_PASSWORD, by
// reference: the instance's mount secret carries that value, and a new
// one at Paperless applies the archive too. The person's own login
// (DOKUMENTE_MAIL_PASSWORD_<PERSON>) stays possible and unused.
// Ablauf L-168
func TestTheArchiveReadsTheDocumentMailboxWithPaperlessPassword(t *testing.T) {
	st := archivBox(t, false)
	anna := st.Services["archiv-anna"]
	if got := anna.Values["DOKUMENTE_MAIL_PASSWORD"].Secret; got != "PAPERLESS_MAIL_PASSWORD" {
		t.Fatalf("the archive's mailbox password is %s, want Paperless' own", got)
	}
	users := SecretUsers(st, "PAPERLESS_MAIL_PASSWORD")
	if !strings.Contains(" "+strings.Join(users, " ")+" ", " archiv-anna ") || !strings.Contains(" "+strings.Join(users, " ")+" ", " paperless ") {
		t.Errorf("a new value at Paperless applies the archive too: %v", users)
	}
	sec := PodmanSecrets(st, map[string]string{"PAPERLESS_MAIL_PASSWORD": "mailbox-pw-1549", "DOKUMENTE_MAIL_PASSWORD_ANNA": "own-pw-1549"})
	found := 0
	for name, v := range sec {
		if strings.HasPrefix(name, "laib.archiv-anna.") && v == "mailbox-pw-1549" {
			found++
		}
		if v == "own-pw-1549" {
			t.Errorf("the person's own login is not named, yet %s carries it", name)
		}
	}
	if found != 1 {
		t.Errorf("want the archive's one mount secret with Paperless' value, got %d", found)
	}
	out, err := Render(st, nil)
	if err != nil {
		t.Fatal(err)
	}
	if unit := out["quadlet/archiv-anna/archiv-anna.container"]; !strings.Contains(unit, ",type=mount,target=dokumente-mail-password") || strings.Contains(unit, "Environment=DOKUMENTE_MAIL_PASSWORD") {
		t.Errorf("the password reaches the container as a file only:\n%s", unit)
	}
	// the owner's choice of a login of the person's own still loads, and is the person's
	repo := st.Dir
	f := filepath.Join(repo, "services", "archiv-anna", "values.yml")
	b, _ := os.ReadFile(f)
	os.WriteFile(f, []byte(strings.Replace(string(b), "!secret PAPERLESS_MAIL_PASSWORD", "!secret DOKUMENTE_MAIL_PASSWORD", 1)), 0o644)
	own, err := state.Load(repo)
	if err != nil {
		t.Fatal(err)
	}
	if got := own.Services["archiv-anna"].Values["DOKUMENTE_MAIL_PASSWORD"].Secret; got != "DOKUMENTE_MAIL_PASSWORD_ANNA" {
		t.Errorf("a login of her own is anna's: %s", got)
	}
}
