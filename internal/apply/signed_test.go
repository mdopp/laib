package apply

import (
	"context"
	"errors"
	"slices"
	"strings"
	"testing"

	"github.com/mdopp/laib/internal/sysd"
)

// An image the check refuses is never pulled: where the box has a copy that
// one runs on, and the run says so; where it has none, the run ends.
func TestAnImageWithoutItsSignatureStaysAway(t *testing.T) {
	realRun, realCheck := sysd.Run, Unsigned
	t.Cleanup(func() { sysd.Run, Unsigned = realRun, realCheck })
	sysd.Run = func(_ context.Context, name string, args ...string) (string, error) {
		if strings.Join(args, " ") == "image exists ghcr.io/mdopp/alt:latest" {
			return "", nil
		}
		return "", errors.New("exit status 1")
	}
	Unsigned = func(image string) string {
		return map[bool]string{true: image + " ist nicht signiert"}[strings.HasPrefix(image, "ghcr.io/mdopp/")]
	}
	ok, kept, err := signed(context.Background(), []string{"docker.io/redis:7", "ghcr.io/mdopp/alt:latest"})
	if err != nil || !slices.Equal(ok, []string{"docker.io/redis:7"}) || len(kept) != 1 || !kept[0].OK || !strings.Contains(kept[0].Detail, "nicht signiert") {
		t.Errorf("pull %v, kept %+v, %v", ok, kept, err)
	}
	if ok, _, err := signed(context.Background(), []string{"docker.io/redis:7", "ghcr.io/mdopp/neu:latest"}); err == nil || ok != nil {
		t.Errorf("a new image without a signature: pull %v, %v", ok, err)
	}
}
