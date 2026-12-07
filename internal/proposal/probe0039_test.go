package proposal

import (
	"context"
	"os"
	"path/filepath"
	"testing"
)

// ADR 0039 §6: a proposal made under WithProbe is a Probe, from either way of
// filing one; ApproveChecked refuses it for every caller; and a real
// proposal is never folded into an open Probe of the same change (nor a
// Probe into a real one), so neither steals the other's card.
func TestAProbeIsMarkedAndNeverMerged(t *testing.T) {
	ctx := context.Background()
	if IsProbe(ctx) || !IsProbe(WithProbe(ctx)) {
		t.Fatal("WithProbe/IsProbe")
	}

	repo, inbox := goldenRepo(t)
	p, err := CreateFromEdit(WithProbe(ctx), repo, inbox, "arbeiter", "probiert", Edit{Set: map[string]string{"services/whoami/values.yml:IMAGE": "docker.io/traefik/whoami:v1.11"}}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if !p.Probe {
		t.Fatal("CreateFromEdit under WithProbe: no Probe")
	}
	if q, _ := Get(inbox, p.ID); !q.Probe {
		t.Fatal("the stored entry lost the mark")
	}
	if err := Approve(ctx, repo, inbox, p, "human:mdopp"); err != ErrProbe {
		t.Fatalf("approving a probe: %v, want ErrProbe", err)
	}
	real, err := CreateFromEdit(ctx, repo, inbox, "ops", "echt", Edit{Set: map[string]string{"services/whoami/values.yml:IMAGE": "docker.io/traefik/whoami:v1.12"}}, nil)
	if err != nil || real.Probe {
		t.Fatalf("a proposal outside a probe: %v, probe %v", err, real.Probe)
	}

	repo, inbox = setup(t)
	os.WriteFile(filepath.Join(repo, "box.yml"), []byte("domain: y\n"), 0o644)
	probe, err := Create(WithProbe(ctx), repo, inbox, "arbeiter", "probiert", nil)
	if err != nil || !probe.Probe {
		t.Fatalf("Create under WithProbe: %v, probe %v", err, probe != nil && probe.Probe)
	}
	os.WriteFile(filepath.Join(repo, "box.yml"), []byte("domain: y\n"), 0o644)
	same, err := Create(ctx, repo, inbox, "ops", "dieselbe Änderung, echt", nil)
	if err != nil || same.ID == probe.ID || same.Probe {
		t.Fatalf("the same change for real: %v, got #%d (probe #%d), probe %v", err, same.ID, probe.ID, same.Probe)
	}
	if err := Approve(ctx, repo, inbox, same, "human:mdopp"); err != nil {
		t.Fatalf("the real one is approvable: %v", err)
	}
}
