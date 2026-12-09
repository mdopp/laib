package skill

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/mdopp/laib/atomicfile"
)

// Umzug rewrites the state repo's skills once into the one place (ADR 0039,
// Addendum 3; no path reads the old, owner 2026-11-28): each
// routinen/<name>/ moves to skills/<name>/ with metadata.wer werkstatt, and
// each skills/<name>/SKILL.md that names no wer gets wer laib, the
// Operator's, as it was. It says what it rewrote; a second call finds
// nothing. laib serve calls it at start and commits and journals it.
func Umzug(stateDir string) ([]string, error) {
	var done []string
	olds, _ := filepath.Glob(filepath.Join(stateDir, "routinen", "*", PflichtFile))
	for _, f := range olds {
		name := filepath.Base(filepath.Dir(f))
		dst := filepath.Join(stateDir, "skills", name)
		if _, err := os.Stat(dst); err == nil {
			return done, fmt.Errorf("routinen/%s bleibt: skills/%s gibt es schon", name, name)
		}
		b, err := os.ReadFile(f) // a box routine is its SKILL.md alone (no script, ADR 0039 §4)
		if err == nil {
			err = os.MkdirAll(dst, 0o755)
		}
		if err == nil {
			err = atomicfile.Write(filepath.Join(dst, ".umzug"), filepath.Join(dst, PflichtFile), b, 0o644)
		}
		if err == nil {
			err = setWer(filepath.Join(dst, PflichtFile), "werkstatt")
		}
		if err == nil {
			err = os.RemoveAll(filepath.Dir(f))
		}
		if err != nil {
			return done, err
		}
		done = append(done, "routinen/"+name+" → skills/"+name+" (wer: werkstatt)")
	}
	os.Remove(filepath.Join(stateDir, "routinen")) // only when empty
	mds, _ := filepath.Glob(filepath.Join(stateDir, "skills", "*", PflichtFile))
	for _, f := range mds {
		if b, err := os.ReadFile(f); err != nil || WerOf(b) != "" {
			continue
		}
		if err := setWer(f, "laib"); err != nil {
			return done, err
		}
		done = append(done, "skills/"+filepath.Base(filepath.Dir(f))+" (wer: laib)")
	}
	return done, nil
}

var (
	metaBlock  = regexp.MustCompile(`(?m)^metadata:[ \t]*$`)
	metaInline = regexp.MustCompile(`(?m)^metadata:[ \t]*\{`)
)

// setWer writes metadata.wer into a SKILL.md's head, unless it names one.
func setWer(f, wer string) error {
	b, err := os.ReadFile(f)
	if err != nil || WerOf(b) != "" {
		return err
	}
	s := strings.ReplaceAll(string(b), "\r\n", "\n")
	head, body, ok := strings.Cut(strings.TrimPrefix(s, "---\n"), "\n---\n")
	if !strings.HasPrefix(s, "---\n") || !ok {
		return fmt.Errorf("%s: kein Kopf zwischen zwei Zeilen ---", f)
	}
	switch loc := metaBlock.FindStringIndex(head); {
	case loc != nil:
		head = head[:loc[1]] + "\n  wer: " + wer + head[loc[1]:]
	case metaInline.MatchString(head):
		head = metaInline.ReplaceAllString(head, "metadata: {wer: "+wer+", ")
	default:
		head += "\nmetadata:\n  wer: " + wer
	}
	return atomicfile.Write(f+".umzug", f, []byte("---\n"+head+"\n---\n"+body), 0o644)
}
