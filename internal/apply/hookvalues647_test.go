package apply

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/state"
)

// #647: a hook gets a value as a unit does, its builtins rendered; a secret
// stays the secret's value.
func TestHookGetsAValueWithItsBuiltinsRendered(t *testing.T) {
	home := t.TempDir()
	dir := filepath.Join(home, "services", "homes")
	os.MkdirAll(dir, 0o755)
	os.WriteFile(filepath.Join(dir, "post-deploy"), []byte("#!/bin/sh\n"), 0o755)
	paths := boxfs.Paths{Home: home, Render: filepath.Join(home, "r")}
	st := &state.State{Box: state.Box{Domain: "x.home", DataDir: filepath.Join(home, "d")}, Services: map[string]*state.Service{
		"homes": {Name: "homes", Dir: dir, Values: map[string]state.Value{
			"RADICALE_PUBLIC_URL": {Literal: "https://caldav.${DOMAIN}"}, "KEY": {Secret: "HOMES_KEY"}}},
	}}
	realHook := RunHook
	defer func() { RunHook = realHook }()
	var env string
	RunHook = func(_ context.Context, h HookSpec) (string, error) {
		b, _ := os.ReadFile(h.EnvFile)
		env = string(b)
		return "", nil
	}
	if c, ran := runHook(context.Background(), st, st.Services["homes"], paths, "post-deploy", map[string]string{"HOMES_KEY": "k-1"}, map[string]string{}); !ran || !c.OK {
		t.Fatalf("the hook did not run green: %+v", c)
	}
	for _, want := range []string{"\nRADICALE_PUBLIC_URL=https://caldav.x.home\n", "\nKEY=k-1\n"} {
		if !strings.Contains(env, want) {
			t.Errorf("the hook's environment lacks %q:\n%s", strings.TrimSpace(want), env)
		}
	}
}

// ADR 0030, amended 2026-12-04: a hook (home-assistant's post-deploy) gets
// box.yml wakeword as LAIB_WAKEWORD and its spoken form, as LAIB_ASSISTANT.
func TestHookGetsTheBoxsWakeWord(t *testing.T) {
	home := t.TempDir()
	dir := filepath.Join(home, "services", "home-assistant")
	os.MkdirAll(dir, 0o755)
	os.WriteFile(filepath.Join(dir, "post-deploy"), []byte("#!/bin/sh\n"), 0o755)
	paths := boxfs.Paths{Home: home, Render: filepath.Join(home, "r")}
	st := &state.State{Box: state.Box{Domain: "x.home", DataDir: filepath.Join(home, "d"), Assistant: "Homes", Wakeword: "hey_jarvis"},
		Services: map[string]*state.Service{"home-assistant": {Name: "home-assistant", Dir: dir}}}
	realHook := RunHook
	defer func() { RunHook = realHook }()
	var env string
	RunHook = func(_ context.Context, h HookSpec) (string, error) {
		b, _ := os.ReadFile(h.EnvFile)
		env = string(b)
		return "", nil
	}
	if c, ran := runHook(context.Background(), st, st.Services["home-assistant"], paths, "post-deploy", nil, map[string]string{}); !ran || !c.OK {
		t.Fatalf("the hook did not run green: %+v", c)
	}
	for _, want := range []string{"\nLAIB_WAKEWORD=hey_jarvis\n", "\nLAIB_WAKEWORD_PHRASE=Hey Jarvis\n", "\nLAIB_ASSISTANT=Homes\n"} {
		if !strings.Contains(env, want) {
			t.Errorf("the hook's environment lacks %q:\n%s", strings.TrimSpace(want), env)
		}
	}
}
