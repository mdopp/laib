package skill

import (
	"bytes"
	"errors"
	"fmt"
	"regexp"
	"strings"

	"github.com/mdopp/laib/trigger"
	"gopkg.in/yaml.v3"
)

// A Pflicht (ADR 0039) is a skill in the Agent Skills form: a folder with a
// SKILL.md — frontmatter (name, description, license, compatibility,
// metadata, allowed-tools) and the instructions — and, built in, its
// run.py. The kernel reads two fields: name, which is the folder's, and
// metadata.trigger, when it runs. The description is shown, the body is the
// model's text; allowed-tools is description, never a grant: a Pflicht may
// call the hand's verbs in policy.yml, within the Vocabulary. Its fixed
// rules (a cap per tool, where the model decides) are its script's.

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

// TriggerOf is a SKILL.md's metadata.trigger as written, "" when it has
// none or does not parse: what the content review names on a card.
func TriggerOf(b []byte) string {
	fm, _, err := split(b)
	if err != nil {
		return ""
	}
	return fm.Metadata["trigger"]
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
	case tr.Ereignis != "":
		s.Trigger.Event = "red" // today's one event, rot, as the old way names it
	}
	return s
}
