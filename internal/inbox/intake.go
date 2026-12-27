// The Operator's wish as a proposal (#56, ADR 0023 §6); every other hand's
// laib-haushalt serves behind the verb door (#797).

package inbox

import (
	"context"
	"fmt"
	"strings"
	"time"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/journal"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/state"
)

// WishProposal: the Operator's wish waits for the admin (ADR 0023 §6). It
// is a proposal that adds wishes/<time>.md — class human in the review —
// and approved it stays in the state repo with its status (`laib wish list`).
func WishProposal(ctx context.Context, env *cli.Env, st *state.State, title, body string) int {
	name := "wishes/" + time.Now().UTC().Format("2006-01-02T15-04-05.000000") + ".md"
	lines := strings.Split("# "+title+"\n\n"+body, "\n")
	patch := fmt.Sprintf("--- /dev/null\n+++ b/%s\n@@ -0,0 +1,%d @@\n+%s\n", name, len(lines), strings.Join(lines, "\n+"))
	p, err := proposal.CreateFromEdit(ctx, env.Paths.State, cli.InboxDir(env), env.Actor, title, proposal.Edit{Patch: patch}, JudgeFor(st, env.Actor))
	if err == nil {
		err = Anchor(cli.InboxDir(env), p, proposal.Anchor{Wish: body}) // the card shows what the admin approves (#896)
	}
	if err != nil {
		return env.Fail(err)
	}
	cli.Record(env, st, journal.Entry{Actor: env.Actor, Verb: "wish", Result: "info", Reason: title, Detail: fmt.Sprintf("#%d wartet auf Freigabe", p.ID)})
	if env.JSON {
		return cli.Emit(env, p)
	}
	fmt.Fprintf(env.W(), "Vorschlag #%d angelegt: nach der Freigabe steht er in der Liste der Wünsche (laib wish list).\n", p.ID)
	return cli.ExitOK
}
