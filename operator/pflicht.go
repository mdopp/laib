package operator

import (
	"cmp"
	"context"
	"encoding/json"
	"fmt"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"time"
)

// A Pflicht (ADR 0039) is a skill in the Agent Skills form: the kernel
// reads its name, its time and allowed-tools (its grant is allowed-tools ∩
// the hand's verbs), the body is the model's text, and the session's rules
// — the tools it is offered, a cap per tool, where the model decides, its
// output — are its script's RULES, code in its folder, never prose. rules
// reads them once per session, through the same door as the script
// (laibskill.py --rules: no token, no address, the guard on). Their tools
// are a second fence behind the kernel's: they narrow, never widen.
type pflichtRules struct {
	Tools   []string       `json:"tools"`
	More    []string       `json:"more"`
	Limits  map[string]int `json:"limits"`
	Updates string         `json:"updates"`
	Lessons string         `json:"lessons"`
	Modell  string         `json:"modell"`
	Output  string         `json:"output"`
	Context string         `json:"context"`
}

func (o *Operator) rules(ctx context.Context, sk Skill) (Skill, error) {
	if sk.Format != "pflicht" || sk.ruled {
		return sk, nil
	}
	sk.ruled = true
	var r pflichtRules
	if sk.Run != "" {
		if !sk.shipped() || sk.Run != "run.py" || o.Skills == "" {
			return sk, fmt.Errorf("die Regeln der Pflicht %s stehen in ihrem Skript, und ein Skript kommt nur aus dem Image", sk.Name)
		}
		ctx, cancel := context.WithTimeout(ctx, 30*time.Second)
		defer cancel()
		cmd := exec.CommandContext(ctx, "python3", "-I", "-S", "-B", "-X", "utf8", filepath.Join(o.Skills, "laibskill.py"), "--rules", filepath.Join(o.Skills, sk.Name, "run.py"))
		cmd.Env, cmd.Dir = []string{}, o.Skills
		var errOut strings.Builder
		cmd.Stderr = &capped{b: &errOut}
		out, err := cmd.Output()
		if err == nil {
			err = json.Unmarshal(out, &r)
		}
		if err != nil {
			return sk, fmt.Errorf("die Regeln der Pflicht %s sind nicht lesbar: %v %s", sk.Name, err, lastLine(errOut.String()))
		}
	}
	if r.Tools == nil { // no script (a box's Pflicht): the kernel's grant, allowed-tools ∩ the hand, three proposals of each kind a run (#1443)
		r.Tools, r.Limits = sk.Granted, map[string]int{"propose": 3, "repair": 3, "wish": 3}
	}
	sk.Tools, sk.More, sk.Limits, sk.Updates, sk.Lessons = r.Tools, r.More, r.Limits, r.Updates, r.Lessons
	sk.Modell, sk.Output, sk.Context = cmp.Or(r.Modell, "frei"), cmp.Or(r.Output, "note"), r.Context
	switch {
	case !slices.Contains([]string{"frei", "urteil", "kurz", "nein"}, sk.Modell):
		return sk, fmt.Errorf("die Pflicht %s: modell %q gibt es nicht", sk.Name, sk.Modell)
	case !slices.Contains(sk.Tools, "note"):
		return sk, fmt.Errorf("die Pflicht %s: ihre Werkzeuge brauchen note, jede Sitzung endet mit einer Notiz", sk.Name)
	}
	sk.Granted = slices.DeleteFunc(slices.Clone(sk.Granted), func(g string) bool {
		return !slices.Contains(sk.Tools, g) && !slices.Contains(sk.More, g)
	})
	return sk, nil
}
