package inbox

import (
	"io/fs"
	"os"
	"path/filepath"
	"testing"

	"github.com/mdopp/laib/internal/boxfs"
	"github.com/mdopp/laib/internal/cli"
)

// A template comes from its registry's checkout alone: a name is no path,
// and a link in the checkout does not lead out of it.
func TestATemplateIsReadOnlyInsideItsRegistry(t *testing.T) {
	home := t.TempDir()
	env := &cli.Env{Paths: boxfs.Paths{Home: home}}
	reg, outside := filepath.Join(home, "registries", "r"), filepath.Join(home, "fremd")
	for _, d := range []string{filepath.Join(reg, "apps", "gut"), outside} {
		os.MkdirAll(d, 0o755)
		os.WriteFile(filepath.Join(d, "laib.yml"), []byte("name: x\n"), 0o644)
	}
	os.Symlink("apps", filepath.Join(reg, "templates")) // a registry's path (#906)
	os.Symlink(outside, filepath.Join(reg, "apps", "ganz"))
	os.Symlink(filepath.Join(outside, "laib.yml"), filepath.Join(reg, "apps", "gut", "x.json"))

	tpl, err := addTemplate(env, "gut", "")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := fs.ReadFile(tpl, "laib.yml"); err != nil {
		t.Errorf("the template's own file: %v", err)
	}
	if b, err := fs.ReadFile(tpl, "x.json"); err == nil {
		t.Errorf("read through a link out of the checkout: %q", b)
	}
	for _, name := range []string{"ganz", "../../../fremd", "../apps/gut"} {
		if _, err := addTemplate(env, name, ""); err == nil {
			t.Errorf("%s is taken for a template", name)
		}
	}
	if _, err := addTemplate(env, "../x", "r#1"); err == nil {
		t.Error("a pull request's template name may be a path")
	}
}
