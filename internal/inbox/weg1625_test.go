package inbox

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/secrets"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

// #1625 (owner 2026-12-18, „die kann ganz weg“): abstimmung went, its
// secret stayed and its value, a word, masked that word in every log.

func TestNeededIsWhatSomethingStillReads(t *testing.T) {
	st := rotateState1548()
	st.Box.DNS.SecretRef = "DNS_KEY"
	st.Box.Backup.Offsite = &state.Backup{Secrets: []string{"B2_KEY"}}
	st.Services["reader"] = &state.Service{Name: "reader", Values: map[string]state.Value{"K": {Secret: "VALUE_ONLY"}}}
	for _, name := range []string{"MQTT_PASSWORD", "MQTT_PASSWORD.next", "SCAN_MQTT_PASSWORD", "HOMES_TOKEN", "GHCR_READ_TOKEN", "PR_BOT_TOKEN",
		"RESTIC_PASSWORD", "KALENDER_ABOS", "DNS_KEY", "B2_KEY", "VALUE_ONLY", "LAIB_UPDATER_KEY"} {
		if !Needed(st, name) {
			t.Errorf("%s is read, yet not Needed", name)
		}
	}
	for _, name := range []string{"ABSTIMMUNG_EINLADUNG", "ABSTIMMUNG_EINLADUNG.next"} {
		if Needed(st, name) {
			t.Errorf("%s: nothing reads it, yet Needed", name)
		}
	}
	st.Box.Backup.Offsite = nil // no offsite repo: none of its names
	if Needed(st, "B2_KEY") {
		t.Error("B2_KEY Needed without an offsite repo")
	}
	if !Repairable(st, []string{"secret", "weg", "ABSTIMMUNG_EINLADUNG"}) || Repairable(st, []string{"secret", "weg", "MQTT_PASSWORD"}) {
		t.Error("a repair file drops what is read, or not what nothing reads")
	}
}

func TestDroppingIsACardForWhatNothingReads(t *testing.T) {
	st := rotateState1548()
	if _, _, _, _, err := dropping(st, "MQTT_PASSWORD"); err == nil || !strings.Contains(err.Error(), "MQTT_PASSWORD") {
		t.Errorf("a card for a secret ha reads: %v", err)
	}
	patch, does, undo, facts, err := dropping(st, "ABSTIMMUNG_EINLADUNG")
	if err != nil || !strings.Contains(patch, "+laib secret weg ABSTIMMUNG_EINLADUNG\n") || !strings.Contains(patch, "+++ b/repairs/") ||
		!strings.Contains(does, "ABSTIMMUNG_EINLADUNG") || undo == "" || len(facts) != 1 {
		t.Errorf("the card: %q %q %q %v %v", patch, does, undo, facts, err)
	}
	var edit proposal.Edit
	var anchor proposal.Anchor
	words, _, err := rotating(st, "", "ABSTIMMUNG_EINLADUNG", false, &edit, &anchor, nil)
	if err != nil || len(words) != 1 || words[0] != does || !strings.Contains(edit.Patch, "laib secret weg ABSTIMMUNG_EINLADUNG") {
		t.Errorf("--weg without words: %v %q %v", words, edit.Patch, err)
	}
}

// wegRepo is chainBox's state as a git repo with a second service,
// abstimmung, that declares its own secret and reads whoami's as external;
// secrets.age in the repo, as on the box.
func wegRepo(t *testing.T) (*cli.Env, *state.State, func(args ...string) string) {
	t.Helper()
	real := sysd.Run
	env, _, _ := chainBox(t)
	sysd.Run = func(ctx context.Context, name string, args ...string) (string, error) {
		if name == "git" {
			return real(ctx, name, args...)
		}
		return "", os.ErrNotExist
	}
	git := func(args ...string) string {
		t.Helper()
		out, err := exec.Command("git", append([]string{"-C", env.Paths.State, "-c", "user.name=t", "-c", "user.email=t@t"}, args...)...).CombinedOutput()
		if err != nil {
			t.Fatalf("git %v: %v %s", args, err, out)
		}
		return strings.TrimSpace(string(out))
	}
	dir := filepath.Join(env.Paths.State, "services", "abstimmung")
	os.MkdirAll(dir, 0o755)
	os.WriteFile(filepath.Join(dir, "laib.yml"), []byte("name: abstimmung\nsecrets:\n  - name: ABSTIMMUNG_EINLADUNG\n  - name: WHOAMI_TOKEN\n    external: true\n"), 0o644)
	os.WriteFile(filepath.Join(dir, "abstimmung.container"), []byte("[Container]\nImage=docker.io/traefik/whoami:v1.10\n"), 0o644)
	env.Paths.Secrets = filepath.Join(env.Paths.State, "secrets.age")
	if err := secrets.Save(env.Paths.Secrets, env.Paths.Key, map[string]string{"WHOAMI_TOKEN": "t", "ABSTIMMUNG_EINLADUNG": "Keller", "ABSTIMMUNG_EINLADUNG.next": "Dach"}); err != nil {
		t.Fatal(err)
	}
	git("init", "-q", "-b", "main")
	git("add", "-A")
	git("commit", "-q", "-m", "init")
	st, err := cli.LoadState(env)
	if err != nil {
		t.Fatal(err)
	}
	return env, st, git
}

func secretsIn(t *testing.T, env *cli.Env) map[string]string {
	t.Helper()
	sec, err := secrets.Load(env.Paths.Secrets, env.Paths.Key)
	if err != nil {
		t.Fatal(err)
	}
	return sec
}

func TestARemovalTakesOnlyItsOwnSecretsAndTheyComeBack(t *testing.T) {
	ctx := context.Background()
	env, was, git := wegRepo(t)
	git("rm", "-rq", "services/abstimmung")
	git("commit", "-q", "-m", "remove abstimmung")
	if err := DropGone(ctx, env, was, "remove abstimmung"); err != nil {
		t.Fatal(err)
	}
	sec := secretsIn(t, env)
	if _, ok := sec["ABSTIMMUNG_EINLADUNG"]; ok || sec["ABSTIMMUNG_EINLADUNG.next"] != "" || sec["WHOAMI_TOKEN"] != "t" {
		t.Fatalf("want abstimmung's own (and its .next) gone, whoami's kept: %v", sec)
	}
	if s := git("log", "-1", "--format=%s"); s != "remove abstimmung: secrets of removed services dropped" || git("status", "--porcelain") != "" {
		t.Fatalf("not committed: %q", s)
	}
	gone, err := cli.LoadState(env)
	if err != nil {
		t.Fatal(err)
	}
	if err := bringBack(ctx, env, gone, "nichts"); err != nil || git("log", "-1", "--format=%s") != "remove abstimmung: secrets of removed services dropped" {
		t.Fatalf("nothing came back, yet a commit: %v", err)
	}
	git("revert", "--no-edit", "HEAD~1")
	if err := bringBack(ctx, env, gone, "rollback x"); err != nil {
		t.Fatal(err)
	}
	if got := secretsIn(t, env); got["ABSTIMMUNG_EINLADUNG"] != "Keller" || got["WHOAMI_TOKEN"] != "t" {
		t.Fatalf("the returning service's value: %v", got)
	}
	if s := git("log", "-1", "--format=%s"); s != "rollback x: secrets of returning services back" || git("status", "--porcelain") != "" {
		t.Fatalf("not committed: %q", s)
	}
}

func TestDroppableOnlyWhatAServiceOnceDeclaredAndNothingReads(t *testing.T) {
	ctx := context.Background()
	env, _, git := wegRepo(t)
	git("rm", "-rq", "services/abstimmung")
	git("commit", "-q", "-m", "remove abstimmung")
	st, err := cli.LoadState(env)
	if err != nil {
		t.Fatal(err)
	}
	sec := map[string]string{"ABSTIMMUNG_EINLADUNG": "Keller", "WHOAMI_TOKEN": "t", "OWNER_KEY": "o"}
	for name, want := range map[string]string{"WHOAMI_TOKEN": "braucht die Box noch", "OWNER_KEY": "nie ein Dienst", "NOPE": "steht nicht"} {
		if err := Droppable(ctx, env.Paths.State, st, sec, name); err == nil || !strings.Contains(err.Error(), want) {
			t.Errorf("%s: %v, want %q", name, err, want)
		}
	}
	if err := Droppable(ctx, env.Paths.State, st, sec, "ABSTIMMUNG_EINLADUNG"); err != nil {
		t.Errorf("abstimmung's, gone with it: %v", err)
	}
}

// An approved removal takes the secrets at once; one that removes nothing
// leaves them.
func TestApprovingARemovalDropsItsSecrets(t *testing.T) {
	ctx := context.Background()
	for _, c := range []struct {
		removes []string
		gone    bool
	}{{nil, false}, {[]string{"abstimmung"}, true}} {
		env, st, git := wegRepo(t)
		git("checkout", "-q", "-b", "proposal/1")
		git("rm", "-rq", "services/abstimmung")
		git("commit", "-q", "-m", "card")
		git("checkout", "-q", "main")
		p := save(t, env, &proposal.Proposal{ID: 1, Status: "open", Tier: "apply", Class: "human", Actor: "claude", Branch: "proposal/1", Removes: c.removes})
		if code := decide(ctx, env, st, p, []string{"1"}, true); code != cli.ExitOK {
			t.Fatalf("approve: exit %d", code)
		}
		if _, ok := secretsIn(t, env)["ABSTIMMUNG_EINLADUNG"]; ok == c.gone {
			t.Errorf("removes %v: the secret still there: %v", c.removes, ok)
		}
	}
}
