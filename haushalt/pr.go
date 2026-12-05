package haushalt

import (
	"bytes"
	"cmp"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"strings"
	"time"
)

// PR is the kernel's own call after the owner decided a new page's card
// (#1332): merge the pull request at the head the card showed, or close it
// with the owner's reason. No caller reaches it: "pr" is no verb of the
// table, only the kernel's approve and reject send it.
type PR struct {
	Repo  string `json:"repo"` // owner/name on GitHub, a registry of box.yml
	Num   string `json:"num"`
	Head  string `json:"head"`
	Title string `json:"title,omitempty"`
	Close bool   `json:"close,omitempty"`
	Why   string `json:"why,omitempty"`
}

// PullRequest merges or closes env.PR with the bot's key (PR_BOT_TOKEN, a
// fine-grained PAT on the pages' repo: contents and pull requests write).
// A head other than the card's is never merged; GitHub's no is a German sentence.
func PullRequest(ctx context.Context, env *Env) int {
	pr := env.PR
	if pr == nil || pr.Repo == "" || pr.Num == "" {
		return env.fail(errors.New("pr: only the kernel's approve or reject sends it"))
	}
	if env.GitHub.Bot == "" {
		return env.fail(errors.New("der Box fehlt der Schlüssel PR_BOT_TOKEN (GitHub: neue Seiten zusammenführen)"))
	}
	gh, path := env.GitHub, "/repos/"+pr.Repo
	if pr.Close {
		c, _, err := gh.call(ctx, "POST", path+"/issues/"+pr.Num+"/comments", map[string]string{"body": "In der Inbox abgelehnt: " + cmp.Or(pr.Why, "ohne Grund")})
		if err == nil && c == 201 {
			c, _, err = gh.call(ctx, "PATCH", path+"/pulls/"+pr.Num, map[string]string{"state": "closed"})
		}
		if err != nil || c != 200 {
			return env.fail(fmt.Errorf("GitHub schließt den Pull Request %s#%s nicht (%d)", pr.Repo, pr.Num, c))
		}
		return env.emit(map[string]bool{"closed": true})
	}
	c, got, err := gh.call(ctx, "GET", path+"/pulls/"+pr.Num, nil)
	head, _ := got["head"].(map[string]any)
	changed := fmt.Errorf("der Pull Request %s#%s hat sich seit dieser Karte geändert: diese Karte ablehnen, die Werkstatt legt eine neue an", pr.Repo, pr.Num)
	switch {
	case err != nil:
		return env.fail(err)
	case c == 401:
		return env.fail(errors.New("GitHub lehnt den Schlüssel PR_BOT_TOKEN ab: abgelaufen? Einen neuen hinterlegen"))
	case c != 200:
		return env.fail(fmt.Errorf("GitHub zeigt den Pull Request %s#%s nicht (%d): darf PR_BOT_TOKEN dieses Repo lesen?", pr.Repo, pr.Num, c))
	case head["sha"] != pr.Head:
		return env.fail(changed)
	case got["merged"] == true:
		return env.emit(map[string]bool{"merged": true})
	case got["state"] != "open":
		return env.fail(fmt.Errorf("der Pull Request %s#%s ist auf GitHub geschlossen: diese Karte ablehnen", pr.Repo, pr.Num))
	}
	c, got, err = gh.call(ctx, "PUT", path+"/pulls/"+pr.Num+"/merge", map[string]string{"sha": pr.Head, "merge_method": "squash", "commit_title": pr.Title})
	switch {
	case err != nil:
		return env.fail(err)
	case c == 409:
		return env.fail(changed)
	case c == 405:
		return env.fail(fmt.Errorf("GitHub führt den Pull Request %s#%s nicht zusammen: eine Prüfung ist rot oder eine Schutzregel fehlt noch (%v)", pr.Repo, pr.Num, got["message"]))
	case c != 200:
		return env.fail(fmt.Errorf("GitHub führt den Pull Request %s#%s nicht zusammen (%d): darf PR_BOT_TOKEN dort schreiben?", pr.Repo, pr.Num, c))
	}
	return env.emit(map[string]bool{"merged": true})
}

// call is one request with the bot's key: the status and the JSON answer.
func (g GitHub) call(ctx context.Context, method, path string, body any) (int, map[string]any, error) {
	var in bytes.Buffer
	if body != nil {
		json.NewEncoder(&in).Encode(body)
	}
	ctx, cancel := context.WithTimeout(ctx, 30*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, method, strings.TrimRight(cmp.Or(g.API, "https://api.github.com"), "/")+path, &in)
	if err != nil {
		return 0, nil, err
	}
	req.Header.Set("Authorization", "Bearer "+g.Bot)
	req.Header.Set("Accept", "application/vnd.github+json")
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return 0, nil, errors.New("GitHub antwortet nicht")
	}
	defer resp.Body.Close()
	out := map[string]any{}
	json.NewDecoder(resp.Body).Decode(&out)
	return resp.StatusCode, out, nil
}
