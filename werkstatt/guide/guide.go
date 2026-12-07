// Package guide ships the Werkstatt's guide skills inside the laib binary
// too (ADR 0039 §6), so laib skill list can show them in Homes' Skills area
// as Laib shipped them: files of this repo, read, never a call to the
// Werkstatt. The Werkstatt's image carries the same folder for its agents.
package guide

import "embed"

// Skills holds every guide skill's SKILL.md.
//
//go:embed skills/*/SKILL.md
var Skills embed.FS
