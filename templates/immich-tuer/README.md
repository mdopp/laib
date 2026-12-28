# immich-tuer

Immich from anywhere, only for devices the household let in (owner
2026-12-28, homes ADR 0013). An option: without this service nothing of it
exists. `photos.<domain>` stays as it is, at home.

- **How it works.** `immich.<domain>` is public. In the TLS handshake Caddy
  asks the device for a client certificate, which proves that the device holds
  its private key, and gives the certificate's SHA-256 to Homes
  (`/napi/zertifikat`, `forward_auth`) before every request. Homes knows the
  devices it made certificates for; anything else gets a 403 and never reaches
  Immich. Immich then asks for its own login.
- **No file, no authority.** Caddy needs nothing at start that could be
  missing, and there is no key that could sign another device. A device locked
  out in the app is out at its next request.
- **Homes' side:** its value `FOTOS_TUER: https://immich.<domain>` switches the
  list of devices on. With this service and without that value the door is
  there and opens for nobody.
- **The check** knocks every 15 minutes without a certificate; an answer from
  Immich turns the box red.
- **DNS:** the name needs its own record, as every name here.
- **Removing it** closes the door; the devices' list stays with Homes.
