package main

import (
	"context"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/inbox"
	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/secrets"
)

// Owner 2026-12-18 („die kann ganz weg“): the service abstimmung went
// (Inbox #940), its secret ABSTIMMUNG_EINLADUNG stayed in secrets.age, and
// its value, a word, masked that word in every log and every laib read.
// A removal takes the secrets only it declared; `laib secret weg` (or a
// card, laib propose --weg) drops one nothing reads any more.

const einladung = "Keller"

// wegBox is testBox with a second service, abstimmung, that declares its
// own secret and reads whoami's as external; both values set.
func wegBox(t *testing.T) *cliEnv {
	t.Helper()
	env, _ := testBox(t)
	dir := filepath.Join(env.Paths.State, "services", "abstimmung")
	os.MkdirAll(dir, 0o755)
	for name, content := range map[string]string{
		"laib.yml":             "name: abstimmung\nsecrets:\n  - name: ABSTIMMUNG_EINLADUNG\n  - name: WHOAMI_TOKEN\n    external: true\n",
		"values.yml":           "IMAGE: docker.io/traefik/whoami:v1.10\nEINLADUNG: !secret ABSTIMMUNG_EINLADUNG\n",
		"abstimmung.container": "[Container]\nImage=${IMAGE}\nEnvironment=EINLADUNG=${EINLADUNG}\n\n[Install]\nWantedBy=default.target\n",
	} {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(content), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	secrets.EnsureKey(env.Paths.Key)
	sec, _ := secrets.Load(env.Paths.Secrets, env.Paths.Key)
	sec["WHOAMI_TOKEN"], sec["ABSTIMMUNG_EINLADUNG"] = "whoami-token-weg", einladung
	if err := secrets.Save(env.Paths.Secrets, env.Paths.Key, sec); err != nil {
		t.Fatal(err)
	}
	if err := proposal.CommitDirty(context.Background(), env.Paths.State, "human:test"); err != nil {
		t.Fatal(err)
	}
	return env
}

func secretsOf(t *testing.T, env *cliEnv) map[string]string {
	t.Helper()
	sec, err := secrets.Load(env.Paths.Secrets, env.Paths.Key)
	if err != nil {
		t.Fatal(err)
	}
	return sec
}

// removalPatch is the patch that takes services/abstimmung out, as #940's.
func removalPatch(t *testing.T, env *cliEnv) string {
	t.Helper()
	os.RemoveAll(filepath.Join(env.Paths.State, "services", "abstimmung"))
	out, err := runGitCmd(t, "-C", env.Paths.State, "diff", "--", "services/abstimmung")
	if err != nil {
		t.Fatal(err)
	}
	runGitCmd(t, "-C", env.Paths.State, "checkout", "--", "services/abstimmung")
	return out
}

// Ablauf L-199
func TestARemovedServiceTakesItsOwnSecretsAndARevertBringsThemBack(t *testing.T) {
	ctx := context.Background()
	env := wegBox(t)
	out, code := mcp.Call(ctx, env, mustState(t, env), "claude", "laib_propose", map[string]any{"reason": "Die Abstimmung kommt ganz weg", "patch": removalPatch(t, env)})
	if code != cli.ExitOK {
		t.Fatalf("the removal's card: exit %d: %s", code, out)
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	if len(open) != 1 || len(open[0].Removes) != 1 {
		t.Fatalf("want one card that removes abstimmung: %+v", open)
	}
	if _, ok := secretsOf(t, env)["ABSTIMMUNG_EINLADUNG"]; !ok {
		t.Fatal("the secret went on the proposal alone")
	}
	if code := inbox.Approve(ctx, env, []string{strconv.Itoa(open[0].ID)}); code != cli.ExitOK {
		t.Fatalf("the owner's approval: exit %d", code)
	}
	sec := secretsOf(t, env)
	if _, ok := sec["ABSTIMMUNG_EINLADUNG"]; ok {
		t.Fatal("the removed service's own secret stayed in secrets.age")
	}
	if sec["WHOAMI_TOKEN"] != "whoami-token-weg" {
		t.Fatal("a secret whoami still declares went with abstimmung")
	}
	if out, _ := runGitCmd(t, "-C", env.Paths.State, "status", "--porcelain"); strings.TrimSpace(out) != "" {
		t.Fatalf("state repo not clean:\n%s", out)
	}
	if code := inbox.Rollback(ctx, env, []string{"#" + strconv.Itoa(open[0].ID)}); code != cli.ExitOK {
		t.Fatalf("Zurücknehmen: exit %d", code)
	}
	if got := secretsOf(t, env)["ABSTIMMUNG_EINLADUNG"]; got != einladung {
		t.Fatalf("the service came back without the value its data were made with: %q", got)
	}
}

func TestLaibRemoveTakesTheSecretsOnlyItDeclared(t *testing.T) {
	env := wegBox(t)
	if code := cmdRemove(context.Background(), env, []string{"abstimmung"}); code != cli.ExitOK {
		t.Fatalf("remove: exit %d", code)
	}
	if sec := secretsOf(t, env); sec["ABSTIMMUNG_EINLADUNG"] != "" || sec["WHOAMI_TOKEN"] != "whoami-token-weg" {
		t.Fatalf("want abstimmung's own secret gone and whoami's kept: %v", sec)
	}
}

// leftBehind is the box after #940: abstimmung gone, its secret still set,
// as a removal left it before this change; and a key the owner set that no
// service ever declared.
func leftBehind(t *testing.T) *cliEnv {
	t.Helper()
	env := wegBox(t)
	os.RemoveAll(filepath.Join(env.Paths.State, "services", "abstimmung"))
	sec := secretsOf(t, env)
	sec["OWNER_OWN_KEY"], sec["GHCR_READ_TOKEN"] = "owner-key-weg", "ghcr-token-weg"
	secrets.Save(env.Paths.Secrets, env.Paths.Key, sec)
	if err := proposal.CommitDirty(context.Background(), env.Paths.State, "human:test"); err != nil {
		t.Fatal(err)
	}
	return env
}

// Ablauf L-200
func TestSecretWegDropsOnlyASecretNothingReads(t *testing.T) {
	ctx := context.Background()
	env := leftBehind(t)
	claude := &cliEnv{Paths: env.Paths, Actor: "claude"}
	if code := cmdSecret(ctx, claude, []string{"weg", "ABSTIMMUNG_EINLADUNG"}); code == cli.ExitOK {
		t.Fatal("a hand dropped a secret without a card")
	}
	for _, name := range []string{"WHOAMI_TOKEN", "GHCR_READ_TOKEN", "OWNER_OWN_KEY", "NOPE"} {
		if code := cmdSecret(ctx, env, []string{"weg", name}); code == cli.ExitOK {
			t.Errorf("laib secret weg %s went through", name)
		}
	}
	if sec := secretsOf(t, env); sec["WHOAMI_TOKEN"] == "" || sec["GHCR_READ_TOKEN"] == "" || sec["OWNER_OWN_KEY"] == "" || sec["ABSTIMMUNG_EINLADUNG"] != einladung {
		t.Fatalf("a refusal changed secrets.age: %v", sec)
	}
	if code := cmdSecret(ctx, env, []string{"weg", "ABSTIMMUNG_EINLADUNG"}); code != cli.ExitOK {
		t.Fatalf("laib secret weg: exit %d", code)
	}
	if _, ok := secretsOf(t, env)["ABSTIMMUNG_EINLADUNG"]; ok {
		t.Fatal("still in secrets.age")
	}
	if log, _ := runGitCmd(t, "-C", env.Paths.State, "log", "-1", "--format=%s", "--", "secrets.age"); strings.TrimSpace(log) != "secret weg ABSTIMMUNG_EINLADUNG" {
		t.Fatalf("not committed on main: %q", log)
	}
}

func TestSecretWegAsACardRunsOnlyAfterAHumanApproves(t *testing.T) {
	ctx := context.Background()
	env := leftBehind(t)
	if out, code := mcp.Call(ctx, env, mustState(t, env), "claude", "laib_propose", map[string]any{"reason": "x", "weg": "WHOAMI_TOKEN"}); code == cli.ExitOK {
		t.Fatalf("a card for a secret whoami reads: %s", out)
	}
	if st := mustState(t, env); inbox.Repairable(st, []string{"secret", "weg", "WHOAMI_TOKEN"}) || !inbox.Repairable(st, []string{"secret", "weg", "ABSTIMMUNG_EINLADUNG"}) {
		t.Fatal("a hand-made repair file drops a secret whoami reads, or not the one nothing reads")
	}
	out, code := mcp.Call(ctx, env, mustState(t, env), "claude", "laib_propose", map[string]any{"reason": "Der Schlüssel der Abstimmung verdeckt das Wort Keller", "weg": "ABSTIMMUNG_EINLADUNG"})
	if code != cli.ExitOK {
		t.Fatalf("the card: exit %d: %s", code, out)
	}
	open, _ := proposal.List(cli.InboxDir(env), true)
	if len(open) != 1 || open[0].Class != "human" || !strings.Contains(open[0].Does, "ABSTIMMUNG_EINLADUNG") || open[0].Undo == "" {
		t.Fatalf("want one card a human decides, saying what goes: %+v", open)
	}
	id := strconv.Itoa(open[0].ID)
	if out, code := mcp.Call(ctx, env, mustState(t, env), "ops", "laib_approve", map[string]any{"args": id}); code == cli.ExitOK {
		t.Fatalf("ops approved it: %s", out)
	}
	if secretsOf(t, env)["ABSTIMMUNG_EINLADUNG"] != einladung {
		t.Fatal("gone without a human")
	}
	if code := inbox.Decide(ctx, env, []string{id}, true); code != cli.ExitOK {
		t.Fatalf("the human's approval: exit %d", code)
	}
	if _, ok := secretsOf(t, env)["ABSTIMMUNG_EINLADUNG"]; ok {
		t.Fatal("approved, but still in secrets.age")
	}
}
