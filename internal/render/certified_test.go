package render

import (
	"bytes"
	"crypto/rand"
	"crypto/rsa"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/hex"
	"fmt"
	"io"
	"math/big"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/mdopp/laib/internal/state"
)

// photosSite is Immich's name as rendered, with its option on or off.
func photosSite(t *testing.T, on string) (site, reach string) {
	t.Helper()
	st := shippedBox(t)
	dir := st.Services["immich"].Dir
	f := filepath.Join(dir, "values.yml")
	b, _ := os.ReadFile(f)
	os.WriteFile(f, []byte(strings.Replace(string(b), `VON_UEBERALL: ""`, `VON_UEBERALL: "`+on+`"`, 1)), 0o644)
	st, err := state.Load(filepath.Dir(filepath.Dir(dir)))
	if err != nil {
		t.Fatal(err)
	}
	out, err := Render(st, map[string]string{})
	if err != nil {
		t.Fatal(err)
	}
	for _, n := range Net(st).Names {
		if n.Name == "photos.x.home" {
			reach = n.Reach
		}
	}
	caddy := out["caddy/Caddyfile"]
	i := strings.Index(caddy, "\nphotos.x.home {\n")
	return withoutCookie(caddy[i+1 : i+strings.Index(caddy[i:], "\n}\n")+3]), reach
}

// Off, the photos are at home alone, as ever; on, home stays as it was and
// from outside Homes is asked before anything reaches Immich (homes ADR 0013).
func TestCertifiedOnlyOnceSwitchedOn(t *testing.T) {
	off, reach := photosSite(t, "")
	if !strings.HasSuffix(off, "\t}\n\timport lanonly\n}\n") || strings.Contains(off, "client_auth") || reach != "nur LAN" {
		t.Fatalf("off, %s:\n%s", reach, off)
	}
	on, reach := photosSite(t, "on")
	if strings.Contains(on, "lanonly") || reach != "nur LAN; aus dem Internet: nur mit Zertifikat" {
		t.Fatalf("on, %s:\n%s", reach, on)
	}
	if home := strings.TrimSuffix(off, "\timport lanonly\n}\n"); !strings.HasPrefix(on, home) {
		t.Fatalf("home changed:\n%s", on)
	}
	away := on[strings.Index(on, "\ttls {"):]
	if a, p := strings.Index(away, "forward_auth 127.0.0.1:8650 {\n\t\t\turi /napi/zertifikat\n"), strings.Index(away, "reverse_proxy"); a < 0 || p < a || !strings.Contains(away, "max_size 50GB") {
		t.Fatalf("Homes is not asked first:\n%s", away)
	}
}

func TestCertifiedOnlyWhereItMeansSomething(t *testing.T) {
	const good = "exposure: internal\n    auth: none\n    certified: {when: AN, ask: 127.0.0.1:8650/x}"
	for route, ok := range map[string]bool{
		good: true,
		strings.Replace(good, "internal", "public", 1):              false,
		strings.Replace(good, "none", "one_factor", 1):              false,
		strings.Replace(good, "when: AN", "when: FEHLT", 1):         false,
		strings.Replace(good, "127.0.0.1:8650/x", "10.0.0.9/x", 1):  false,
		strings.Replace(good, "127.0.0.1:8650/x", "127.0.0.1:1", 1): false,
	} {
		dir := t.TempDir()
		copyTree(t, "../../testdata/golden/perperson/state", dir)
		f := filepath.Join(dir, "services", "leser", "laib.yml")
		b, _ := os.ReadFile(f)
		s := strings.Replace(string(b), "exposure: internal\n    auth: one_factor\n    publicPaths: [/share/, /api/public/]", route, 1)
		if s == string(b) {
			t.Fatal("the golden leser route changed: adapt the test")
		}
		os.WriteFile(f, []byte(s), 0o644)
		v := filepath.Join(dir, "services", "leser", "values.yml")
		b, _ = os.ReadFile(v)
		os.WriteFile(v, append(b, "\nAN: \"\"\n"...), 0o644)
		if _, err := state.Load(dir); (err == nil) != ok || (!ok && !strings.Contains(err.Error(), "certified")) {
			t.Errorf("%s: %v", route, err)
		}
	}
}

// Ablauf L-225, in Caddy itself (LAIB_CADDY names a caddy binary).
func TestCaddyCertifiedOnTheRealBinary(t *testing.T) {
	bin := os.Getenv("LAIB_CADDY")
	if bin == "" {
		t.Skip("LAIB_CADDY names no caddy binary")
	}
	cert := func() tls.Certificate {
		k, err := rsa.GenerateKey(rand.Reader, 2048)
		if err != nil {
			t.Fatal(err)
		}
		v := &x509.Certificate{SerialNumber: big.NewInt(1), Subject: pkix.Name{CommonName: "Gerät"}, NotAfter: time.Now().Add(time.Hour)}
		der, err := x509.CreateCertificate(rand.Reader, v, v, &k.PublicKey, k)
		if err != nil {
			t.Fatal(err)
		}
		return tls.Certificate{Certificate: [][]byte{der}, PrivateKey: k}
	}
	known, foreign := cert(), cert()
	sum := sha256.Sum256(known.Certificate[0])
	finger := hex.EncodeToString(sum[:])
	homes := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/napi/zertifikat" || r.Header.Get("X-Homes-Zertifikat") != finger {
			w.WriteHeader(http.StatusForbidden)
			io.WriteString(w, "nicht freigeschaltet")
			return
		}
		w.WriteHeader(http.StatusNoContent)
	}))
	defer homes.Close()
	immich := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		n, _ := io.Copy(io.Discard, r.Body)
		fmt.Fprintf(w, "immich %s %d", r.URL.Path, n)
	}))
	defer immich.Close()
	frei := func() string {
		l, err := net.Listen("tcp", "127.0.0.1:0")
		if err != nil {
			t.Fatal(err)
		}
		defer l.Close()
		return strings.Split(l.Addr().String(), ":")[1]
	}
	port := frei()
	site0, _ := photosSite(t, "on")
	site := strings.NewReplacer("127.0.0.1:8650", strings.TrimPrefix(homes.URL, "http://"), "127.0.0.1:2283", strings.TrimPrefix(immich.URL, "http://")).Replace(strings.Replace(site0, "@lan remote_ip private_ranges", "@lan header X-Zuhause ja", 1))
	dir := t.TempDir()
	file := filepath.Join(dir, "Caddyfile")
	os.WriteFile(file, []byte("{\n\tadmin off\n\thttps_port "+port+"\n\thttp_port "+frei()+"\n\tlocal_certs\n\tskip_install_trust\n\torder request_header first\n}\n\n(down) {\n}\n\n"+site+"\nwww.x.home {\n\trespond \"www\"\n}\n"), 0o644)
	cmd := exec.Command(bin, "run", "--config", file, "--adapter", "caddyfile")
	cmd.Env = append(os.Environ(), "XDG_DATA_HOME="+dir, "XDG_CONFIG_HOME="+dir)
	var log bytes.Buffer
	cmd.Stderr = &log
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { cmd.Process.Kill(); cmd.Wait() })
	ask := func(sni, host string, body int, certs ...tls.Certificate) string {
		c := &http.Client{Timeout: 10 * time.Second, Transport: &http.Transport{TLSClientConfig: &tls.Config{InsecureSkipVerify: true, ServerName: sni, Certificates: certs}}}
		req, _ := http.NewRequest("POST", "https://127.0.0.1:"+port+"/api/x", bytes.NewReader(make([]byte, body)))
		req.Host = host
		req.Header.Set("X-Homes-Zertifikat", finger) // a client's own is dropped
		resp, err := c.Do(req)
		if err != nil {
			return err.Error()
		}
		defer resp.Body.Close()
		b, _ := io.ReadAll(resp.Body)
		return fmt.Sprintf("%d %s", resp.StatusCode, b)
	}
	const tuer = "photos.x.home"
	for range 100 {
		// each name has a certificate of its own, made one after the other
		if strings.HasPrefix(ask(tuer, tuer, 0), "403") && strings.HasPrefix(ask("www.x.home", "www.x.home", 0), "200") {
			break
		}
		time.Sleep(100 * time.Millisecond)
	}
	for _, c := range []struct {
		wer, sni, host string
		certs          []tls.Certificate
		body           int
		want           string
	}{
		{"no certificate", tuer, tuer, nil, 0, "403 nicht freigeschaltet"},
		{"a foreign one", tuer, tuer, []tls.Certificate{foreign}, 0, "403 nicht freigeschaltet"},
		{"the known device", tuer, tuer, []tls.Certificate{known}, 3 << 20, "200 immich /api/x 3145728"},
		{"a known one again", tuer, tuer, []tls.Certificate{known}, 0, "200 immich /api/x 0"},
		{"round by another name", "www.x.home", tuer, nil, 0, "421 "},
		{"the other names ask for none", "www.x.home", "www.x.home", nil, 0, "200 www"},
	} {
		if got := ask(c.sni, c.host, c.body, c.certs...); got != c.want {
			t.Errorf("%s: %q, want %q", c.wer, got, c.want)
		}
	}
	if t.Failed() {
		t.Log(log.String())
	}
}
