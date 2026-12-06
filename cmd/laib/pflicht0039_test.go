package main

import (
	"slices"
	"testing"

	"github.com/mdopp/laib/internal/mcp"
	"github.com/mdopp/laib/internal/skill"
)

// ADR 0039 §7: no skill ever gets destroy. Whatever hand a skill is bound
// to, the skill vocabulary holds no verb of tier destroy, nor approve,
// rollback or restore.
func TestNoSkillEverGetsDestroy(t *testing.T) {
	for _, v := range mcp.Verbs {
		if slices.Contains(skill.Vocabulary, v.Name) && v.Tier == "destroy" {
			t.Errorf("%s is of tier destroy and in the skill vocabulary", v.Name)
		}
	}
	for _, v := range []string{"approve", "rollback", "restore", "remove", "recovery-sheet"} {
		if slices.Contains(skill.Vocabulary, v) {
			t.Errorf("%s is in the skill vocabulary", v)
		}
	}
	if len(mcp.Verbs) == 0 {
		t.Fatal("no verbs to check")
	}
}
