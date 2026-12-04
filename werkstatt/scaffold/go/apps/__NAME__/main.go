// __NAME__: a small Laib app. One page, a health check, and the user
// Caddy forwarded: Remote-User counts only when the request carries the
// proxy secret, which Caddy adds after Authelia's check (ADR 0012 §3), so a
// process on the box cannot forge a login by setting the header itself.
//
// On a path of the box's sites host (apps.<domain>/__NAME__/, laib#1330)
// Caddy strips the path before the request arrives, and BASE_PATH says
// what it was: every link the app writes starts with it (link), so the
// browser asks for /__NAME__/… and never leaves the app's path.
package main

import (
	"crypto/subtle"
	"fmt"
	"html"
	"log"
	"net/http"
	"os"
	"strings"
)

const proxyHeader = "X-__Name__-Proxy" // the header laib renders for the route's proxySecret

// link is a path of the app as the browser must ask for it: below
// BASE_PATH (/__NAME__ on the sites host, "" on a name of its own).
func link(base, p string) string {
	return strings.TrimSuffix(base, "/") + "/" + strings.TrimPrefix(p, "/")
}

func handler(secret, base string) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintln(w, "ok")
	})
	mux.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		greeting := "Hallo!"
		if user := forwardedUser(r, secret); user != "" {
			greeting = "Hallo, " + user + "!"
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		fmt.Fprintf(w, "<!doctype html><html lang=de><meta charset=utf-8><meta name=viewport content=\"width=device-width,initial-scale=1\"><title>__NAME__</title>"+
			"<h1>%s</h1><p><a href=\"%s\">Neu laden</a></p></html>\n", html.EscapeString(greeting), html.EscapeString(link(base, "/")))
	})
	return mux
}

// forwardedUser is the logged-in user, or "" when the request did not come
// through Caddy with the secret.
func forwardedUser(r *http.Request, secret string) string {
	got := r.Header.Get(proxyHeader)
	if secret == "" || subtle.ConstantTimeCompare([]byte(got), []byte(secret)) != 1 {
		return ""
	}
	return r.Header.Get("Remote-User")
}

func main() {
	addr := os.Getenv("LISTEN")
	if addr == "" {
		addr = ":8080"
	}
	log.Printf("__NAME__ listens on %s", addr)
	log.Fatal(http.ListenAndServe(addr, handler(os.Getenv("PROXY_SECRET"), os.Getenv("BASE_PATH"))))
}
