package skill

import (
	"bytes"
	"errors"
	"fmt"
	"regexp"
	"slices"
	"strings"

	"github.com/mdopp/laib/trigger"
	"gopkg.in/yaml.v3"
)

// A Pflicht (ADR 0039) is a skill in the Agent Skills form: a folder with a
// SKILL.md — frontmatter (name, description, license, compatibility,
// metadata, allowed-tools) and the instructions — and, built in, its
// run.py. The kernel reads name (the folder's), metadata.trigger (when it
// runs) and allowed-tools, which narrows and never grants: a Pflicht is
// granted allowed-tools ∩ the hand's verbs in policy.yml, as a skill.yml's
// tools were (ADR 0023). The description is shown, the body is the model's
// text; the session's other rules are its script's RULES.

// PflichtFile is the file that makes a folder a Pflicht.
const PflichtFile = "SKILL.md"

// the standard's name: lowercase, digits, single hyphens, at most 64
var specName = regexp.MustCompile(`^[a-z0-9]+(-[a-z0-9]+)*$`)

// frontmatter is the standard's fields; any other is refused.
type frontmatter struct {
	Name          string            `yaml:"name"`
	Description   string            `yaml:"description"`
	License       string            `yaml:"license"`
	Compatibility string            `yaml:"compatibility"`
	Metadata      map[string]string `yaml:"metadata"`
	AllowedTools  string            `yaml:"allowed-tools"`
}

// split cuts a SKILL.md into its frontmatter and its body.
func split(b []byte) (frontmatter, string, error) {
	var fm frontmatter
	rest, ok := bytes.CutPrefix(bytes.ReplaceAll(b, []byte("\r\n"), []byte("\n")), []byte("---\n"))
	head, body, ok2 := bytes.Cut(rest, []byte("\n---\n"))
	if !ok || !ok2 {
		return fm, "", errors.New("SKILL.md beginnt mit einem Kopf zwischen zwei Zeilen ---")
	}
	dec := yaml.NewDecoder(bytes.NewReader(head))
	dec.KnownFields(true)
	if err := dec.Decode(&fm); err != nil {
		return fm, "", err
	}
	return fm, strings.TrimSpace(string(body)), nil
}

// HeadOf is a SKILL.md's metadata.trigger and allowed-tools as written, ok false when its head does not parse: what the content review names on a card (#1442).
func HeadOf(b []byte) (trigger, tools string, ok bool) {
	fm, _, err := split(b)
	return fm.Metadata["trigger"], fm.AllowedTools, err == nil
}

// pflicht reads one SKILL.md; script says the folder brings a run.py, both
// that it has a skill.yml too.
func pflicht(name, source string, b []byte, err error, script, both bool) Skill {
	s := Skill{Name: name, Source: source, Format: "pflicht"}
	var fm frontmatter
	if err == nil {
		fm, s.Prompt, err = split(b)
	}
	tr, terr := trigger.Parse(fm.Metadata["trigger"])
	s.Description, s.Trigger.Pflicht = strings.TrimSpace(fm.Description), strings.TrimSpace(fm.Metadata["trigger"])
	tools, bad := allowed(fm.AllowedTools)
	s.Tools = tools
	if script {
		s.Run = "run.py"
	}
	switch {
	case err != nil:
		s.Refused = "die Datei ist nicht lesbar: " + err.Error()
	case both:
		s.Refused = "ein Ordner ist eine Pflicht (SKILL.md) oder eine Fähigkeit alter Art (skill.yml), nicht beides (ADR 0039)"
	case fm.Name != name || len(name) > 64 || !specName.MatchString(name):
		s.Refused = fmt.Sprintf("name %q muss der Name des Ordners sein (%s: Kleinbuchstaben, Ziffern, einzelne Bindestriche)", fm.Name, name)
	case s.Description == "" || len(s.Description) > 1024 || s.Prompt == "":
		s.Refused = "description (höchstens 1024 Zeichen) und eine Anleitung unter dem Kopf sind Pflicht"
	case terr != nil:
		s.Refused = terr.Error()
	case bad != "":
		s.Refused = "allowed-tools: " + bad
	case !slices.Contains(tools, "note"):
		s.Refused = "allowed-tools braucht laib_note: es begrenzt, was die Pflicht darf, und jede Sitzung endet mit einer Notiz"
	case tr.Ereignis == "rot":
		s.Trigger.Event = "red" // rot, as the old way names it
	case tr.Ereignis != "":
		s.Trigger.Event = tr.Ereignis // durchgang-rot
	}
	return s
}

// allowed reads allowed-tools (laib_<verb>, space-separated) into verbs of
// the Vocabulary; bad says why one is none.
func allowed(field string) ([]string, string) {
	var out []string
	for _, f := range strings.Fields(field) {
		v, ok := strings.CutPrefix(f, "laib_")
		if !ok || !slices.Contains(Vocabulary, v) {
			return nil, fmt.Sprintf("%s gehört nicht zu den Werkzeugen einer Pflicht (laib_ und eines von %s)", f, strings.Join(Vocabulary, ", "))
		}
		out = append(out, v)
	}
	return out, ""
}

// Check says why a SKILL.md may not be the box's Pflicht name (ADR 0039
// §7), as the registry would refuse it, or "".
func Check(name string, b []byte) string {
	return pflicht(name, "box", b, nil, false, false).Refused
}
