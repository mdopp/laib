package inbox

import (
	"cmp"
	"context"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"

	"github.com/mdopp/laib/internal/cli"
	"github.com/mdopp/laib/internal/proposal"
	"github.com/mdopp/laib/internal/render"
	"github.com/mdopp/laib/internal/state"
	"github.com/mdopp/laib/internal/sysd"
)

// One wish, one card (#1332): `laib propose --add <name> --pr <registry>#<n>`
// takes the template from the pull request's head in the registry's clone,
// and the owner's approve merges exactly that head on GitHub (the bot's
// key, PR_BOT_TOKEN) before the state takes the service; a no closes the
// pull request. Only a human approves such a card: nothing merges without it.

var (
	prArg  = regexp.MustCompile(`^([a-z0-9][a-z0-9-]*)#([1-9][0-9]{0,6})$`)
	ghRepo = regexp.MustCompile(`^https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$`)
)

// prRepo: the registry's clone, its GitHub owner/repo and ref, and the number.
func prRepo(env *cli.Env, st *state.State, pr string) (dir, repo, ref, num string, err error) {
	m := prArg.FindStringSubmatch(pr)
	if m == nil {
		return "", "", "", "", fmt.Errorf("--pr %q: <registry>#<nummer>, z. B. laib-apps#12", pr)
	}
	for _, r := range st.Box.Registries {
		if r.Name != m[1] {
			continue
		}
		g := ghRepo.FindStringSubmatch(r.URL)
		if g == nil {
			return "", "", "", "", fmt.Errorf("--pr: die Registry %s liegt nicht auf github.com", r.Name)
		}
		dir = filepath.Join(env.Paths.Home, "registries", r.Name)
		if _, err := os.Stat(filepath.Join(dir, ".git")); err != nil {
			return "", "", "", "", fmt.Errorf("--pr: die Registry %s ist noch nicht geholt: laib template sync", r.Name)
		}
		return dir, g[1] + "/" + g[2], cmp.Or(r.Ref, "main"), m[2], nil
	}
	return "", "", "", "", fmt.Errorf("--pr: keine Registry %q in box.yml", m[1])
}

// prTemplate is the template <name> at the pull request's head, its sha
// and the pull request's page; cleanup removes the checkout.
func prTemplate(ctx context.Context, env *cli.Env, st *state.State, pr, name string) (fs.FS, string, string, func(), error) {
	dir, repo, _, num, err := prRepo(env, st, pr)
	if err != nil {
		return nil, "", "", nil, err
	}
	if out, err := sysd.Run(ctx, "git", "-C", dir, "fetch", "-q", "--depth", "1", "origin", "pull/"+num+"/head"); err != nil {
		return nil, "", "", nil, fmt.Errorf("Pull Request %s nicht geholt: %s", pr, out)
	}
	head, err := sysd.Run(ctx, "git", "-C", dir, "rev-parse", "FETCH_HEAD")
	head = strings.TrimSpace(head)
	wt, err2 := os.MkdirTemp("", "laib-pr")
	if err = errors.Join(err, err2); err == nil {
		os.Remove(wt)
		_, err = sysd.Run(ctx, "git", "-C", dir, "worktree", "add", "-q", "--detach", wt, head)
	}
	if err != nil {
		return nil, "", "", nil, fmt.Errorf("Pull Request %s nicht ausgecheckt: %w", pr, err)
	}
	cleanup := func() { sysd.Run(context.WithoutCancel(ctx), "git", "-C", dir, "worktree", "remove", "--force", wt) }
	for _, sub := range []string{"templates", "sites"} { // a registry's path (#906) is the clone's templates link
		if p, err := os.Readlink(filepath.Join(dir, sub)); err == nil && filepath.IsLocal(p) { // that link only: the box's home is behind one too (#1600)
			sub = p
		}
		if tpl, err := folder(wt, sub+"/"+name); err == nil {
			return tpl, head, "https://github.com/" + repo + "/pull/" + num, cleanup, nil
		}
	}
	cleanup()
	return nil, "", "", nil, fmt.Errorf("Pull Request %s bringt keine Vorlage %s (templates/%s/ oder sites/%s/)", pr, name, name, name)
}

// folder is the template dir of a registry's checkout, read so that no link leads out of the checkout.
func folder(checkout, dir string) (fs.FS, error) {
	root, err := os.OpenRoot(checkout)
	if err != nil {
		return nil, err
	}
	if _, err := root.Stat(dir + "/laib.yml"); err != nil {
		return nil, err
	}
	return fs.Sub(root.FS(), dir)
}

// cutFlag takes a flag and its value out of propose's arguments: --pr
// <registry>#<n>, --rotate [<service>/]<NAME>.
func cutFlag(args []string, flag string) ([]string, string) {
	i := slices.Index(args, flag)
	if i < 0 || i+1 >= len(args) {
		return args, ""
	}
	return slices.Concat(args[:i], args[i+2:]), args[i+1]
}

// addTemplate: --add's template from the registries, or later from the
// pull request's head (fromPR).
func addTemplate(env *cli.Env, name, pr string) (fs.FS, error) {
	if !state.NameRe.MatchString(name) {
		return nil, fmt.Errorf("%q is no template name (%s)", name, state.NameRe)
	}
	if pr != "" {
		return nil, nil
	}
	return TemplateFS(env, name)
}

// fromPR: with --pr the add's template is the pull request's head, and
// the card waits for the bot's key; cleanup always runs.
func fromPR(ctx context.Context, env *cli.Env, st *state.State, pr, name string, e *proposal.Edit, waits *[]string) (head, link string, cleanup func(), err error) {
	if pr == "" {
		return "", "", func() {}, nil
	}
	if e.Add == nil {
		return "", "", func() {}, errors.New("--pr <registry>#<n> goes with --add")
	}
	if e.Add.Template, head, link, cleanup, err = prTemplate(ctx, env, st, pr, name); err != nil {
		return "", "", func() {}, err
	}
	*waits = append(*waits, "schluessel:"+render.PRKey)
	return head, link, cleanup, nil
}

// markPR: only a human merges code into the household's repo (#1332).
func markPR(p *proposal.Proposal, pr, head, link string) {
	if pr != "" {
		p.PR, p.PRHead, p.Class = pr, head, "human"
		p.Facts = append(p.Facts, "Freigeben führt den Pull Request "+link+" auf GitHub zusammen; Ablehnen schließt ihn.")
		p.Reasons = append(p.Reasons, "führt Code aus "+link+" ins Repo des Haushalts")
	}
}

// PullRequest merges (close false) or closes a pull request on GitHub at
// head: laib-haushalt does it behind the door with the bot's key (#797:
// the kernel holds no GitHub client); main sets it.
var PullRequest func(ctx context.Context, env *cli.Env, repo, num, head, title string, close bool, why string) error

// decidePR carries the owner's decision to p's pull request: an approve
// merges the head the card shows and brings the registry's clone to the
// merged ref, a no closes it with the reason.
func decidePR(ctx context.Context, env *cli.Env, st *state.State, p *proposal.Proposal, approve bool, why string) error {
	dir, repo, ref, num, err := prRepo(env, st, p.PR)
	if err == nil {
		err = PullRequest(ctx, env, repo, num, p.PRHead, p.Reason+" (#"+num+")", !approve, fmt.Sprintf("%s (Karte #%d)", cmp.Or(why, "ohne Grund"), p.ID))
	}
	if err == nil && approve {
		if _, err := sysd.Run(ctx, "git", "-C", dir, "fetch", "-q", "--depth", "1", "origin", ref); err == nil {
			sysd.Run(ctx, "git", "-C", dir, "reset", "-q", "--hard", "FETCH_HEAD")
		}
	}
	return err
}
