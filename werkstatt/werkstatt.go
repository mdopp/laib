// Package werkstatt ships the Werkstatt's own routines inside the laib
// binary too (ADR 0039 §5, §6), as package guide ships its guide skills, so
// laib skill list can show them in Homes' Skills area: files of this repo,
// read, never a call to the Werkstatt. werkstatt-routinen in the
// Werkstatt's image runs them; Laib runs none.
package werkstatt

import "embed"

// Routinen holds every image routine's SKILL.md under routinen/eingebaut.
//
//go:embed routinen/eingebaut/*/SKILL.md
var Routinen embed.FS
