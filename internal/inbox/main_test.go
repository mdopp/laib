package inbox

import (
	"fmt"
	"os"
	"runtime/metrics"
	"testing"
	"time"
)

// TestMain ends a test run whose heap passes 1 GiB; no test here needs a
// fraction of that. scripts/ratchet.py mutation turns Propose's argument
// loop into an endless one (i++ → i--: every pass appends to waits), and
// such a test then grew to 8 GiB before gremlins' timeout: two at once shut
// GitHub's runner down (exit 143 on #1382) instead of failing like any
// other killed mutant.
func TestMain(m *testing.M) {
	go func() {
		s := []metrics.Sample{{Name: "/memory/classes/heap/objects:bytes"}}
		for range time.Tick(50 * time.Millisecond) {
			if metrics.Read(s); s[0].Value.Uint64() > 1<<30 {
				fmt.Fprintln(os.Stderr, "inbox tests: the heap passed 1 GiB, an endless loop")
				os.Exit(3)
			}
		}
	}()
	os.Exit(m.Run())
}
