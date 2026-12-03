package updater

import (
	"context"
	"fmt"
	"net/url"
	"regexp"
	"strings"
	"time"
)

// Extension (ADR 0037 §9, field bug 2026-12-03): what an extension's own
// repository says of its service's new version — Home Assistant 2026.12.0
// removed what meross_lan 6.0.2 used, its repository had the issue a week
// before (on the beta) and the fixing release the night before. So: the
// issues of the last 90 days that name the version's first two numbers
// ("2026.12", the betas included), up to three links; and when one of the
// releases after the installed one names that version or one of those
// issues, the newest release as the fix, the address of the one that names
// it and its line. Untrusted text, as every changelog: the fix is a
// proposal a person approves, never applied on its word.
func (g GitHub) Extension(ctx context.Context, repo, installed, version string, now time.Time) (n int, links []string, fix, fixURL, note string) {
	parts := strings.Split(strings.TrimPrefix(version, "v"), ".")
	if !ghRepo.MatchString(repo) || len(parts) < 2 {
		return 0, nil, "", "", ""
	}
	minor := parts[0] + "." + parts[1]
	var found struct {
		Total int `json:"total_count"`
		Items []struct {
			Number int    `json:"number"`
			URL    string `json:"html_url"`
		} `json:"items"`
	}
	q := url.QueryEscape(fmt.Sprintf(`repo:%s is:issue "%s" created:>=%s`, repo, minor, now.AddDate(0, 0, -90).Format("2006-01-02")))
	g.get(ctx, "/search/issues?per_page=10&q="+q, &found)
	names := []string{regexp.QuoteMeta(minor)}
	for i, it := range found.Items {
		if i < 3 {
			links = append(links, it.URL)
		}
		names = append(names, fmt.Sprintf(`#%d\b`, it.Number))
	}
	mentions := regexp.MustCompile(strings.Join(names, "|"))
	var rs []struct {
		Tag        string `json:"tag_name"`
		Body       string `json:"body"`
		URL        string `json:"html_url"`
		Draft      bool   `json:"draft"`
		Prerelease bool   `json:"prerelease"`
	}
	if installed != "" {
		g.get(ctx, "/repos/"+repo+"/releases?per_page=15", &rs)
	}
	for _, r := range rs { // newest first, down to the installed one
		if strings.TrimPrefix(r.Tag, "v") == strings.TrimPrefix(installed, "v") {
			break
		}
		if r.Draft || r.Prerelease {
			continue
		}
		if fix == "" {
			fix = r.Tag
		}
		for _, line := range strings.Split(r.Body, "\n") {
			if fixURL == "" && mentions.MatchString(line) {
				fixURL, note = r.URL, clip(strings.TrimSpace(line), 200)
			}
		}
	}
	if fixURL == "" {
		fix = "" // a newer release that says nothing of this version is no known fix
	}
	return found.Total, links, fix, fixURL, note
}
