#!/usr/bin/env python3
"""immich-tuer's detail line for the Box page: is the door to the photos shut
for a device without a certificate?

One request to Caddy with the door's name, as a stranger's browser sends it:
Immich's /api/server/ping, which Immich itself answers to anybody. 403 is
right; an answer from Immich is a red finding, everything else a yellow one
(Homes does not answer, no certificate for the name yet). The server's
certificate is read unverified, as caddy-check does: it is this box's own.

Environment: NAME, TLS_HOST, TLS_PORT, STATUS_DIR.
"""
import datetime, http.client, json, os, socket, ssl

NAME = os.environ["NAME"]
TLS_HOST, TLS_PORT = os.environ.get("TLS_HOST", "host.containers.internal"), int(os.environ.get("TLS_PORT", "443"))
STATUS = os.path.join(os.environ.get("STATUS_DIR", "/data"), "laib-status.json")


def status(detail, *findings):
    s = {"at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "detail": detail, "findings": list(findings)}
    os.makedirs(os.path.dirname(STATUS), exist_ok=True)
    with open(STATUS + ".tmp", "w") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    os.replace(STATUS + ".tmp", STATUS)


def knock():
    """the HTTP status a device without a certificate gets"""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    with socket.create_connection((TLS_HOST, TLS_PORT), timeout=15) as raw, ctx.wrap_socket(raw, server_hostname=NAME) as s:
        s.sendall(f"GET /api/server/ping HTTP/1.1\r\nHost: {NAME}\r\nConnection: close\r\n\r\n".encode())
        r = http.client.HTTPResponse(s)
        r.begin()
        return r.status


def main():
    try:
        code = knock()
    except (OSError, http.client.HTTPException) as e:
        return status("nicht erreichbar", {"severity": "gelb", "detail": f"Die Fotos sind unter {NAME} nicht erreichbar ({type(e).__name__}); zu Hause geht alles wie immer",
                                           "fix": f"Gibt es bei Strato den Eintrag für {NAME}? Sonst: laib logs caddy"})
    if code == 403:
        return status("zu für Geräte ohne Zertifikat")
    if code < 400:
        return status("steht offen", {"severity": "rot", "detail": f"Immich antwortet unter {NAME} auch Geräten ohne Zertifikat; davor steht nur noch Immichs eigene Anmeldung",
                                      "fix": "Den Dienst immich-tuer entfernen, bis die Ursache klar ist; laib logs caddy"})
    status("zu, auch für eure Geräte", {"severity": "gelb", "detail": f"Unter {NAME} kommt gerade niemand herein (Antwort {code}); zu Hause geht alles wie immer",
                                        "fix": "Läuft Homes, und steht dort FOTOS_TUER? laib logs homes"})


if __name__ == "__main__":
    main()
