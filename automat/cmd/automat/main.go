// Command automat is the Bote's MCP tool for Home Assistant automations
// (#26): list, read, write, delete, switch — over HA's REST API, served as
// MCP on loopback inside the bote pod; with AUTOMAT_WERKSTATT_LISTEN also
// for the Werkstatt (homes ADR 0004 §3, laib#1358), behind the bearer
// AUTOMAT_TOKEN, in Werkstatt mode (automat.Config.Werkstatt): a change's
// code goes to AUTOMAT_NOTIFY_PERSON through bote-notify at
// AUTOMAT_NOTIFY_URL with AUTOMAT_NOTIFY_TOKEN.
package main

import (
	"context"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/mdopp/laib/automat"
)

var Version = "dev"

func main() {
	cfg := automat.Config{HAURL: env("HA_URL", "http://host.containers.internal:8123"), Token: os.Getenv("HA_TOKEN"), Data: env("AUTOMAT_DATA", "/data")}
	if cfg.Token == "" {
		log.Fatal("automat: HA_TOKEN is required")
	}
	srv := automat.Server(cfg, Version)
	addr := env("AUTOMAT_LISTEN", "127.0.0.1:8643") // Hermes, on the pod's loopback: no bearer
	mux := http.NewServeMux()
	mux.HandleFunc("/mcp", srv.Handler())
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) { w.Write([]byte("ok")) })
	log.Printf("automat: listening on %s, home assistant %s", addr, cfg.HAURL)
	hs := &http.Server{Addr: addr, Handler: mux, ReadHeaderTimeout: 5 * time.Second}
	if ws := os.Getenv("AUTOMAT_WERKSTATT_LISTEN"); ws != "" {
		// the Werkstatt's (laib#1284, #1358): every change waits for a code the Automat sends the
		// person, never in the answer; published for the Werkstatt, only with the bearer; its codes are its own
		wcfg := cfg
		wcfg.Werkstatt = true
		wcfg.Notify = automat.Notify{URL: os.Getenv("AUTOMAT_NOTIFY_URL"), Token: os.Getenv("AUTOMAT_NOTIFY_TOKEN"), Person: os.Getenv("AUTOMAT_NOTIFY_PERSON")}
		bearer := automat.Server(wcfg, Version)
		if bearer.Token = os.Getenv("AUTOMAT_TOKEN"); bearer.Token == "" {
			log.Fatal("automat: AUTOMAT_WERKSTATT_LISTEN needs AUTOMAT_TOKEN")
		}
		wm := http.NewServeMux()
		wm.HandleFunc("/mcp", bearer.Handler())
		log.Printf("automat: for the Werkstatt on %s, with its bearer; codes to %q", ws, wcfg.Notify.Person)
		go func() {
			log.Fatal((&http.Server{Addr: ws, Handler: wm, ReadHeaderTimeout: 5 * time.Second}).ListenAndServe())
		}()
	}
	// a planned stop is no failure (#956): stop accepting, give what runs 5 s, exit 0
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	go func() {
		if err := hs.ListenAndServe(); err != http.ErrServerClosed {
			log.Fatal(err)
		}
	}()
	<-ctx.Done()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	hs.Shutdown(ctx)
}

// env is the variable, or def when it is unset or empty.
func env(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}
