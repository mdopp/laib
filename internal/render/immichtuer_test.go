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
)

func immichTuer(t *testing.T) string {
	t.Helper()
	out, err := Render(shippedBox(t), map[string]string{})
	if err != nil {
		t.Fatal(err)
	}
	caddy := out["caddy/Caddyfile"]
	i := strings.Index(caddy, "\nimmich.x.home {\n")
	if i < 0 {
		t.Fatalf("no site immich.x.home:\n%s", caddy)
	}
	return withoutCookie(caddy[i+1 : i+strings.Index(caddy[i:], "\n}\n")+3])
}

// The door to the photos (homes ADR 0013) asks Homes with the certificate's
// own fingerprint before anything reaches Immich; photos.<domain> stays home.
func TestImmichTuerAsksHomesFirst(t *testing.T) {
	s := immichTuer(t)
	at := -1
	for _, want := range []string{"mode request", "request_header -X-Homes-Zertifikat", "forward_auth 127.0.0.1:8650", "uri /napi/zertifikat", "header_up X-Homes-Zertifikat {http.request.tls.client.fingerprint}", "reverse_proxy 127.0.0.1:2283"} {
		i := strings.Index(s, want)
		if i <= at {
			t.Fatalf("%q is missing or out of order:\n%s", want, s)
		}
		at = i
	}
}

// Ablauf L-225, in Caddy itself (LAIB_CADDY names a caddy binary).
func TestCaddyImmichTuerOnTheRealBinary(t *testing.T) {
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
	site := strings.NewReplacer("127.0.0.1:8650", strings.TrimPrefix(homes.URL, "http://"), "127.0.0.1:2283", strings.TrimPrefix(immich.URL, "http://")).Replace(immichTuer(t))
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
	const tuer = "immich.x.home"
	for range 100 {
		if strings.HasPrefix(ask(tuer, tuer, 0), "403") {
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
