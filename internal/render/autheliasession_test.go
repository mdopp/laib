package render

import (
	"bytes"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// A session begun at home with the password alone opens Homes there and is
// asked for the second factor from outside: Homes lets a signed-in person
// switch the house from anywhere (homes ADR 0009) because of this. Authelia
// itself runs (LAIB_AUTHELIA) with the rendered access rules of Homes' route;
// only its accounts and its session store are the test's.
func TestAutheliaSessionFromHomeOutsideOnTheRealBinary(t *testing.T) {
	bin := os.Getenv("LAIB_AUTHELIA")
	if bin == "" {
		t.Skip("LAIB_AUTHELIA (the authelia binary) not set")
	}
	const pw = "ein-langes-passwort"
	out, err := exec.Command(bin, "crypto", "hash", "generate", "argon2", "--password", pw).Output()
	if err != nil {
		t.Fatal(err)
	}
	hash := strings.TrimSpace(strings.TrimPrefix(string(out), "Digest: "))
	dir, host := t.TempDir(), "www.x.home"
	_, access := homesWWW(t)
	if !strings.Contains(access, host) {
		t.Fatalf("no rule for %s:\n%s", host, access)
	}
	l, _ := net.Listen("tcp", "127.0.0.1:0")
	addr := l.Addr().String()
	l.Close()
	file := func(name, text string) string {
		p := filepath.Join(dir, name)
		if err := os.WriteFile(p, []byte(text), 0o600); err != nil {
			t.Fatal(err)
		}
		return p
	}
	users := file("users.yml", fmt.Sprintf("users:\n  anna:\n    displayname: Anna\n    password: %q\n    email: anna@x.home\n    groups: [family]\n", hash))
	conf := file("configuration.yml", fmt.Sprintf(`server: {address: 'tcp://%s'}
identity_validation: {reset_password: {jwt_secret: 'a-test-value-that-is-long-enough-0123456789'}}
authentication_backend: {file: {path: %q}}
session:
  secret: 'a-test-value-that-is-long-enough-0123456789'
  cookies: [{domain: 'x.home', authelia_url: 'https://auth.x.home', default_redirection_url: 'https://www.x.home'}]
storage: {encryption_key: 'a-test-value-that-is-long-enough-0123456789', local: {path: %q}}
notifier: {filesystem: {filename: %q}}
`, addr, users, filepath.Join(dir, "db.sqlite3"), filepath.Join(dir, "mail.txt")))
	rules := file("laib-access.yml", access)
	cmd := exec.Command(bin, "--config", conf, "--config", rules)
	var logs bytes.Buffer
	cmd.Stdout, cmd.Stderr = &logs, &logs
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { cmd.Process.Kill(); cmd.Wait() })
	var cookie []*http.Cookie
	ask := func(method, path, ip, body string) (int, http.Header, string) {
		req, _ := http.NewRequest(method, "http://"+addr+path, strings.NewReader(body))
		h, uri := "auth.x.home", path
		if strings.HasPrefix(path, "/api/authz/") {
			h, uri = host, "/schalten"
		}
		req.Host = h
		for k, v := range map[string]string{"X-Forwarded-For": ip, "X-Forwarded-Proto": "https", "X-Forwarded-Host": h, "X-Forwarded-Uri": uri, "X-Forwarded-Method": "POST",
			"Content-Type": "application/json", "Accept": "application/json"} {
			req.Header.Set(k, v)
		}
		for _, c := range cookie {
			req.AddCookie(c)
		}
		resp, err := (&http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}).Do(req)
		if err != nil {
			return 0, nil, err.Error()
		}
		defer resp.Body.Close()
		if c := resp.Cookies(); len(c) > 0 {
			cookie = c
		}
		b, _ := io.ReadAll(resp.Body)
		return resp.StatusCode, resp.Header, string(b)
	}
	const daheim, draussen = "192.168.178.20", "203.0.113.7"
	for range 100 {
		if c, _, _ := ask("GET", "/api/health", daheim, ""); c == 200 {
			break
		}
		time.Sleep(100 * time.Millisecond)
	}
	const tor = "/api/authz/forward-auth"
	if c, _, _ := ask("GET", tor, daheim, ""); c == 200 {
		t.Fatalf("nobody signed in, and Homes opens")
	}
	if c, _, b := ask("POST", "/api/firstfactor", daheim, `{"username":"anna","password":"`+pw+`","keepMeLoggedIn":true}`); c != 200 {
		t.Fatalf("the password at home: %d %s\n%s", c, b, logs.String())
	}
	if c, h, _ := ask("GET", tor, daheim, ""); c != 200 || h.Get("Remote-User") != "anna" {
		t.Fatalf("at home with the password: %d %q", c, h.Get("Remote-User"))
	}
	for _, ip := range []string{draussen, "2001:db8::7", "100.64.1.2"} {
		if c, h, _ := ask("GET", tor, ip, ""); c == 200 || h.Get("Remote-User") != "" {
			t.Errorf("the same session from %s opens Homes without the second factor: %d %q", ip, c, h.Get("Remote-User"))
		}
	}
	if c, _, _ := ask("GET", tor, daheim, ""); c != 200 {
		t.Errorf("back home the session is gone: %d", c)
	}
}
