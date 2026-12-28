// Package templates ships the built-in templates inside the binary, so a
// fresh box can add caddy, authelia, whoami or werkstatt offline.
package templates

import "embed"

// FS holds every built-in template folder (ADR 0004).
//
//go:embed adguard auth caddy whoami werkstatt bote frage media audiobookshelf music-assistant radicale vaultwarden mosquitto esphome beets home-assistant immich immich-public-proxy immich-tuer file-share stimme paperless homes llama usage-metrics kalender scan archiv reitti druck
var FS embed.FS
