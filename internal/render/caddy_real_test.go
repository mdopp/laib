package render

import (
	"crypto/tls"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// Caddy itself, as the box runs it: Authelia is asked with the session, the
// service behind it gets every other cookie and who is signed in, by the
// login and by a path past it. LAIB_CADDY names the binary (CI: the one in
// the caddy template's image).
func TestCaddyHandsNoLoginOnOnTheRealBinary(t *testing.T) {
	bin := os.Getenv("LAIB_CADDY")
	if bin == "" {
		t.Skip("LAIB_CADDY names no caddy")
	}
	golden, err := os.ReadFile("../../testdata/golden/nuc/expected/caddy/Caddyfile")
	if err != nil {
		t.Fatal(err)
	}
	asked := make(chan string, 100)
	authelia := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		asked <- r.Header.Get("Cookie")
		w.Header().Set("Remote-User", "anna")
	}))
	defer authelia.Close()
	service := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintf(w, "%s|%s", r.Header.Get("Cookie"), r.Header.Get("Remote-User"))
	}))
	defer service.Close()
	free := func() string {
		l, err := net.Listen("tcp", "127.0.0.1:0")
		if err != nil {
			t.Fatal(err)
		}
		defer l.Close()
		return strings.TrimPrefix(l.Addr().String(), "127.0.0.1:")
	}
	port := free()
	cf := strings.NewReplacer("127.0.0.1:9091", strings.TrimPrefix(authelia.URL, "http://"), "127.0.0.1:8080", strings.TrimPrefix(service.URL, "http://")).Replace(string(golden))
	cf = strings.Replace(cf, "\n{\n", "\n{\n\tadmin off\n\tskip_install_trust\n\thttp_port "+free()+"\n\thttps_port "+port+"\n", 1)
	dir := t.TempDir()
	os.WriteFile(filepath.Join(dir, "Caddyfile"), []byte(cf), 0o644)
	cmd := exec.Command(bin, "run", "--config", filepath.Join(dir, "Caddyfile"), "--adapter", "caddyfile")
	cmd.Env = append(os.Environ(), "HOME="+dir, "XDG_DATA_HOME="+dir, "XDG_CONFIG_HOME="+dir)
	var log strings.Builder
	cmd.Stdout, cmd.Stderr = &log, &log
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	defer func() { cmd.Process.Kill(); cmd.Wait() }()
	client := &http.Client{Transport: &http.Transport{TLSClientConfig: &tls.Config{InsecureSkipVerify: true, ServerName: "whoami.nuc.home"}}}
	get := func(path, cookie string) (string, error) {
		r, _ := http.NewRequest("GET", "https://127.0.0.1:"+port+path, nil)
		r.Host = "whoami.nuc.home"
		r.Header.Set("Cookie", cookie)
		r.Header.Set("Remote-User", "admin") // the client's own: never believed
		resp, err := client.Do(r)
		if err != nil {
			return "", err
		}
		defer resp.Body.Close()
		b, err := io.ReadAll(resp.Body)
		return string(b), err
	}
	for i := 0; ; i++ {
		if _, err := get("/", ""); err == nil {
			break
		} else if i > 100 {
			cmd.Process.Kill()
			cmd.Wait()
			t.Fatalf("caddy does not answer: %v\n%s", err, log.String())
		}
		time.Sleep(100 * time.Millisecond)
	}
	for len(asked) > 0 {
		<-asked
	}
	for _, path := range []string{"/", "/napi/x"} {
		got, err := get(path, "a=1; authelia_session=geheim; b=2")
		if err != nil || got != "a=1; b=2|anna" {
			t.Errorf("%s: the service gets %q (%v), want its cookies and anna", path, got, err)
		}
		if saw := <-asked; saw != "a=1; authelia_session=geheim; b=2" {
			t.Errorf("%s: Authelia is asked with %q", path, saw)
		}
	}
}
