package main

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// wish runs laib wish as the verb table has it.
func (c *cbox) wish(t *testing.T, args ...string) int {
	t.Helper()
	return verb(t, "wish").Run(context.Background(), c.env, args)
}

// #797 (ADR 0026 §4): the kernel holds no GitHub client and reads no
// GitHub token; a wish is a Box-Aufgabe (#1361).
func TestTheKernelHoldsNoGitHubClient(t *testing.T) {
	for _, dir := range []string{"../../cmd", "../../internal"} {
		filepath.WalkDir(dir, func(p string, d os.DirEntry, err error) error {
			if err != nil || d.IsDir() || !strings.HasSuffix(p, ".go") || strings.HasSuffix(p, "_test.go") {
				return err
			}
			b, _ := os.ReadFile(p)
			for _, s := range []string{"api.github.com", "GITHUB_INTAKE_TOKEN", "TokenSecret"} {
				if strings.Contains(string(b), s) {
					t.Errorf("%s: %s — the kernel files no GitHub issue itself (#797)", p, s)
				}
			}
			return nil
		})
	}
}
