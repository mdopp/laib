package diag

import (
	"slices"

	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/state"
)

// keyFindings: an owner's key that is missing while what it serves is in
// use (#696) — a set value requires it, or it is the DNS-01 token — names
// it with the link to its own form. Whether a family uses a feature that
// only the app knows (Homes' Discogs) Laib cannot tell: no finding, no nag.
func keyFindings(st *state.State, sec map[string]string) []Finding {
	var out []Finding
	for _, k := range MissingKeys(st, sec) {
		out = append(out, Finding{Severity: "gelb", Probe: "schluessel", Service: k.Service, Topic: k.Name,
			Detail: k.Owner.Label + " fehlt: " + k.Owner.Warum, Fix: "Schlüssel hinterlegen: " + render.KeyLink(st, k.Name)})
	}
	return out
}

// MissingKeys: the owner's keys that are not set while something on the
// box waits for them; an optional one nobody waits for is not among them
// (homes#362, owner 2026-11-12). Names and labels, never a value.
func MissingKeys(st *state.State, sec map[string]string) []render.OwnerSecret {
	var out []render.OwnerSecret
	for _, k := range render.OwnerSecrets(st) {
		inUse := k.Name == st.Box.DNS.SecretRef && st.Box.DNS.Provider != "" && st.Box.TLS != "internal"
		for _, svc := range st.Services {
			// an image of the household's own repo: private on ghcr.io unless made public (#1331)
			inUse = inUse || k.Name == render.GHCRKey && svc.Contract.Kind != "site" && slices.ContainsFunc(st.Box.Registries, func(r state.Registry) bool { return r.Name == svc.Contract.Template.Registry })
			for v, needs := range svc.Contract.Requires {
				inUse = inUse || svc.Set(v) && slices.ContainsFunc(needs, func(w string) bool { return svc.Values[w].Secret == k.Name })
			}
		}
		if inUse && sec[k.Name] == "" {
			out = append(out, k)
		}
	}
	return out
}
