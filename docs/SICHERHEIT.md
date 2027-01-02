# Sicherheitskonzept der Box

<!-- erzeugt von scripts/c4.sh aus docs/sicherheit.yml, templates/, templates/hostnet.yml und internal/state; ändere die Quellen, nicht diese Datei -->

Wie die Box Zugriffe und Daten schützt, von Laib über die Bausteine bis zu Homes, dem Archiv und fremden Apps. Grundlage ist ADR 0035 (drei Schichten), dazu der Tresor und die Plugins. Jeder Punkt ist markiert, ob er schon so läuft, geplant ist oder eine bekannte Lücke ist; die Tabellen mit Adressen, Ports, Händen, Geheimnissen und Ausnahmen sind aus dem Code erzeugt.

## Sieben Grundsätze

1. **Abhängigkeiten nur nach unten.** Mehrwert-Programme brauchen Bausteine und Laib, Bausteine brauchen Laib, Laib braucht niemanden. Wer weiter oben steht, bekommt nie mehr Rechte als die Schicht darunter ihm gibt.
2. **Nur ein Mensch ändert Unumkehrbares.** Agenten und Programme schlagen vor; öffentliche Adressen, Löschen, Neustart der Box und Rechte gibt ein Mensch frei. Niemand gibt seinen eigenen Vorschlag frei.
3. **Jedes Programm hat eine eigene Identität mit genau seinen Rechten.** Hände mit Token und Stufe, Dienste mit eigenen Konten, keine gemeinsamen Admin-Zugänge.
4. **Persönliche Daten gehören der Person.** Familie, Admin und Agenten sehen sie nur, wenn die Person sie freigibt; das Archiv ist ohne die Person nicht lesbar, auch nicht für Laib.
5. **Standard: nur im Heimnetz.** Was von außen erreichbar ist, ist eine bewusste Entscheidung mit eigener Anmeldung.
6. **Was läuft, ist geprüft.** Images per Prüfsumme festgehalten, eigene nur mit Signatur, Laibs Updates signiert.
7. **Alles hinterlässt eine Spur.** Laibs Journal für die Box, das Protokoll des Tresors für persönliche Daten.

## Zonen und Grenzen

```mermaid
flowchart TB
  classDef aussen fill:#8a918c,stroke:#8a918c,color:#fff
  classDef kern fill:#1f4d38,stroke:#1f4d38,color:#fff
  classDef helfer fill:#2f6f4f,stroke:#2f6f4f,color:#fff
  classDef bau fill:#e2efe7,stroke:#2f6f4f,color:#1c1f1d
  classDef wert fill:#cfe3d6,stroke:#2f6f4f,color:#1c1f1d
  classDef tresor fill:#5a3a12,stroke:#5a3a12,color:#fff
  inet((Internet)):::aussen
  lan((Heimnetz)):::aussen
  caddy["Caddy + Authelia<br/>einzige Tür für Web-Zugriffe"]:::helfer
  subgraph L0["Schicht 0 · Laib"]
    k["0a Kern<br/>Freigabe · Schlüssel · Apply · Journal"]:::kern
    h["0b Helfer<br/>Operator · Updater · Beobachter · Notify"]:::helfer
  end
  subgraph L1["Schicht 1 · Bausteine"]
    b1["Immich · Paperless · Home Assistant<br/>Radicale · Vaultwarden · Jellyfin …"]:::bau
    tr["Tresor je Person<br/>verschlüsselt, nur offen mit der Person"]:::tresor
  end
  subgraph L2["Schicht 2 · Mehrwert (eigenständige Programme)"]
    homes["Homes<br/>Kern + Module + Plugins"]:::wert
    apps["Archiv-Programme<br/>Stammbaum · Importe · Datenpfleger"]:::wert
    third["eigene Apps<br/>Abstimmung · Frage · Bote …"]:::wert
  end
  inet -->|"nur freigegebene Adressen"| caddy
  lan --> caddy
  caddy --> homes & third & b1
  h -->|"Tür: lesen, vorschlagen"| k
  homes -->|"Tür, eigenes Token"| k
  homes -->|"API, eigenes Konto"| b1
  apps -->|"Sitzungs-Schlüssel je Bereich"| tr
  homes -.->|"Plugin-Vertrag"| apps
  third -->|"API"| b1
```

Durchgezogene Pfeile sind die einzigen erlaubten Wege. Kein Programm der Schicht 2 erreicht das Betriebssystem; der Tresor ist nur über Sitzungs-Schlüssel erreichbar.

## Wer ist wer: Identitäten

| Wer | Wie erkannt | Darf | Stand |
|---|---|---|---|
| Familienmitglied | Konto in LLDAP, Anmeldung über Authelia, zweiter Faktor von außen | Homes, die eigenen Bausteine-Konten, eigene Daten | läuft |
| Admin (Besitzer) | wie oben, Gruppe admins, Box-Seite nur im Heimnetz, zweiter Faktor | freigeben, Schlüssel eintragen, Einblicke erteilen; nicht: fremde Archive lesen | läuft |
| Gast | Einladungslink mit geheimem Wort oder geteiltes Album | genau die eine App oder das eine Album | läuft |
| Hand (Agent oder Programm) | eigenes Token mit Ablauf, Stufe in policy.yml (Tabelle „Hände und Stufen“) | bis zu ihrer Stufe, und wo policy.yml eine Verbliste nennt (Bote, Homes, …), nur deren Verben: lesen, vorschlagen, im Rahmen anwenden; nie sich selbst freigeben | läuft |
| Dienst (Baustein) | eigenes Dienstkonto beim anderen Dienst, Schlüssel nur in secrets.age (Tabelle „Geheimnisse“) | nur was er fachlich braucht (z. B. Homes liest Paperless nur lesend) | läuft |
| Programm in einer Tresor-Sitzung | kurzlebiger Schlüssel, den die Person beim Öffnen pro Programm erteilt | nur seine Bereiche (z. B. Stammbaum: Beziehungen lesen und schreiben), endet beim Sperren | läuft |

### Hände und Stufen

Aus `internal/state` (die `policy.yml`, die `laib init` schreibt, und die Hände, die im Code feststehen). Stufen von unten nach oben: `read`, `propose`, `apply`, `destroy`; eine Hand darf bis zu ihrer Stufe, mit einer Verb-Liste nur diese Verben.

| Hand | Stufe bis | Verben | Pfade | Ablauf | Quelle |
|---|---|---|---|---|---|
| `bote` | propose | `status`, `diag`, `inbox`, `journal`, `note`, `escalate`, `propose`, `wish`, `aufgabe`, `person_signal`, `scan` | — | — | policy.yml |
| `claude` | apply | alle bis zur Stufe | — | 8h | policy.yml |
| `homes` | apply | `status`, `inbox`, `restart`, `person_invite`, `person_pending`, `person_signal`, `person_remove`, `calendar`, `zuhause`, `scan`, `note`, `aufgabe`, `wish`, `module`, `befunde`, `skill` | `zuhause`, `people.*.signal` | — | policy.yml |
| `human` | destroy | alle bis zur Stufe | — | — | policy.yml |
| `laib` | propose | `backup`, `diag` | — | — | policy.yml |
| `notify` | propose | `diag`, `updates`, `inbox`, `note` | — | — | policy.yml |
| `ops` | apply | alle bis zur Stufe | — | — | policy.yml |
| `pflicht-lesen` | propose | `status`, `diag`, `journal`, `inbox`, `note` | — | — | policy.yml |
| `pflicht-vorschlagen` | propose | `status`, `diag`, `logs`, `journal`, `inbox`, `state`, `planned`, `updates`, `note`, `propose`, `repair`, `wish`, `aufgabe`, `backup` | — | — | policy.yml |
| `resident` | read | `status` | — | — | policy.yml |
| `werkstatt` | read | `session` | — | — | policy.yml |
| `arbeiter` | propose | `status`, `diag`, `auslastung`, `befunde`, `plan`, `inspect`, `read`, `look`, `logs`, `journal`, `context`, `state`, `planned`, `backups`, `net`, `inbox`, `template`, `version`, `updates`, `skill`, `propose`, `repair` | — | — | fest im Code |
| `haushalt` | propose | `propose`, `aufgabe`, `inbox` | `zuhause`, `people.*`, `people.*.signal`, `services/homes/values.yml:MODULE_AUS`, `services/*/values.yml:SCANNER` | — | fest im Code |
| `lease` | apply | `status`, `pause`, `resume`, `note` | — | — | fest im Code |

Was die Box selbst anwendet (`autonomy:`, `auto`) und was ein Mensch freigibt (`proposal`); was die Inhaltsprüfung markiert (ein Skript auf der Box, eine öffentliche Adresse, `policy.yml`, ein Token, ein Host-Ordner), wartet immer auf einen Menschen:

| Klasse | Einstellung |
|---|---|
| `converge` | on |
| `new-service` | proposal |
| `patch` | proposal |
| `template-update` | proposal |
| `values` | auto |

## Wo man herankommt: Netz und Türen

| Weg | Schutz | Stand |
|---|---|---|
| Von außen | nur über Caddy, nur freigegebene Namen (eine Karte je öffentlicher Adresse), TLS; den Anmelde-Cookie von Authelia bekommt nur Authelia selbst, kein Dienst dahinter; Familien-Apps hinter Authelia mit zweitem Faktor, Gast-Apps mit eigener Sperre (Einladungswort, Prüfung „antwortet 403 ohne“); an einer Familien-Adresse ohne Anmeldung nur, was keine Familiendaten trägt, die App-Schnittstelle mit Gerätetoken (/napi/, von außen nur zum Lesen; geschaltet wird mit ihm nur aus dem Heimnetz oder über WireGuard; homes ADR 0009) und eine einzelne Datei, Homes' assetlinks.json (Paketname und öffentliches Zertifikat der App, damit ein Tag die App öffnet; homes ADR 0004 §5) | läuft |
| Im Heimnetz | Dienste hinter Caddy; direkte Ports nur, wo ein Gerät sie braucht (Tabelle „Direkte Ports“), sonst von nftables auf den Host begrenzt. Ein Port für einzelne Geräte (`ports:` mit `devices`, laib#1593) öffnet ihn nur für deren Adressen und leitet nur deren Verbindungen zu einem Port der Box dorthin (der Saugroboter, dessen 443 beim Cloud-Ersatz bumper landet); alle anderen erreichen auf 443 weiter Caddy. Die Adresse ist eine feste im Router, sonst trifft die Regel ein anderes Gerät; eine solche Zeile zeigt die Karte, die sie einrichtet | läuft |
| Seiten unter einem Namen | die kleinen Seiten des Haushalts teilen einen Namen (box.yml sites.host, apps.<domain>), jede unter ihrem Pfad mit eigener Regel: Caddy prüft je Pfad Heimnetz und Authelia, Authelias Regel gilt nur für diesen Pfad (resources), alles andere auf dem Namen ist gesperrt; ein vom Aufrufer gesetztes Remote-User streicht Caddy vorher. Eine Seite ohne Server (kind: site) sind Dateien, die Caddy nur lesend ausliefert: kein Container, kein Geheimnis, keine Daten. Jeder Name sagt dem Browser für 30 Tage, dass er nur über HTTPS geht (HSTS, je Name). Ein öffentlicher Pfad ist wie jede öffentliche Adresse eine Karte; er macht den Namen nicht zum Gast-Namen, damit die Familienpfade zu Hause im Heimnetz bleiben (#1330, #1333) | läuft |
| Zwischen den Programmen der Box | ein Dienst mit reaches: in seiner Vorlage hat eine eigene Adresse, die pasta außerhalb des Containers setzt; nftables lässt sie nur zu den Ports der Box, die seine Vorlage nennt (ADR 0042). Zuerst wird ein anderer Port nur gemeldet (Befund reach), abgewiesen erst, wenn box.yml laib.enforce den Dienst nennt. Ohne reaches: erreicht ein Container jeden Port, der nicht nur auf loopback hört; dort schützt die Anmeldung des Ziels. Dienste im Host-Netz stehen außerhalb (templates/hostnet.yml) | geplant: meldet für alle eingebauten Dienste außerhalb des Host-Netzes; abgewiesen wird noch bei keinem ([#1166](https://github.com/mdopp/laib/issues/1166)) |
| Laibs Tür (MCP) | nur vom Host und den eigenen Containern, nie aus dem WLAN; jedes Verb prüft Hand und Stufe; jede Antwort ohne Geheimnisse | läuft |
| Box-Seite | nur im Heimnetz, Admins, zweiter Faktor; hier allein werden Freigaben und Schlüssel angenommen, und nur ein Tippen auf Laibs eigener Seite zählt, keines von einer anderen Seite der Box | läuft |
| Host | nur Laibs eigene Host-Programme; Laibs Helfer sind Container ohne age-Schlüssel und State-Repo; Schicht 2 ohne Host-Zugriff (Liste „Schicht 2 am Betriebssystem“) | geplant: teils ([homes#583](https://github.com/mdopp/homes/issues/583)) |

### Adressen

Jede Route jeder Vorlage, aus `templates/*/laib.yml`. „Heimnetz“ heißt zu Hause oder über das WireGuard des Routers; „von außen“ ist eine Entscheidung des Besitzers, eine Karte je Adresse.

| Adresse | Dienst | Schicht | Erreichbar | Anmeldung | Ausnahmen |
|---|---|---|---|---|---|
| dns.&lt;domain&gt; | `adguard` | 0 | Heimnetz | Authelia, zwei Faktoren | nur Gruppe `admins` |
| archiv.&lt;domain&gt; | `archiv` | 2 | Heimnetz | Authelia, zwei Faktoren | nur Gruppe `family` |
| auth.&lt;domain&gt; | `auth` | 0 | von außen | eigene Anmeldung (geprüft an `/api/user/info`) | — |
| esphome.&lt;domain&gt; | `esphome` | 1 | Heimnetz | Authelia, ein Faktor | nur Gruppe `admins` |
| home.&lt;domain&gt; | `home-assistant` | 1 | Heimnetz | eigene Anmeldung (OIDC über Authelia) | — |
| zwave.&lt;domain&gt; | `home-assistant` | 1 | Heimnetz | Authelia, zwei Faktoren | nur Gruppe `admins` |
| www.&lt;domain&gt; | `homes` | 2 | von außen | Authelia, ein Faktor, von außen zwei | ohne Authelia: `/napi/`, `/.well-known/assetlinks.json` |
| &lt;domain&gt; | `homes` | 2 | von außen | keine | — |
| photos.&lt;domain&gt; | `immich` | 1 | Heimnetz; mit Zertifikat von außen, wenn `VON_UEBERALL` an ist | eigene Anmeldung (OIDC über Authelia) | — |
| media.&lt;domain&gt; | `media` | 1 | Heimnetz | eigene Anmeldung (geprüft an `/Users/Me`) | — |
| musik.&lt;domain&gt; | `music-assistant` | 1 | Heimnetz | eigene Anmeldung (geprüft an `/auth/me`) | — |
| paperless.&lt;domain&gt; | `paperless` | 1 | Heimnetz | eigene Anmeldung (OIDC über Authelia) | — |
| caldav.&lt;domain&gt; | `radicale` | 1 | Heimnetz | eigene Anmeldung (geprüft an `/homes/`) | — |
| reitti.&lt;domain&gt; | `reitti` | 1 | Heimnetz | eigene Anmeldung (OIDC über Authelia) | — |
| vault.&lt;domain&gt; | `vaultwarden` | 1 | Heimnetz | eigene Anmeldung (OIDC über Authelia) | — |
| whoami.&lt;domain&gt; | `whoami` | 0 | Heimnetz | Authelia, ein Faktor | nur Gruppe `family` |

### Direkte Ports im Heimnetz

Ports, die ein Gerät zu Hause ohne Caddy erreicht (`ports:` mit `lan: true`); jeder andere veröffentlichte Port ist per nftables nur vom Host und den Containern erreichbar.

| Dienst | Port | Titel |
|---|---|---|
| `druck` | 631 | Drucken |
| `file-share` | 445 | Netzlaufwerk |
| `immich` | 2283 | Immich |
| `media` | 8096 | Jellyfin |
| `mosquitto` | 1883 | Gerätenachrichten |
| `music-assistant` | 8095 | Music Assistant |
| `radicale` | 5232 | Kalender |
| `werkstatt` | 2222 | Werkstatt |

## Womit die Daten geschützt sind

| Daten | Liegen | Wer kommt heran | Stand |
|---|---|---|---|
| Schlüssel und Passwörter der Box | secrets.age, nur beim Apply entschlüsselt | nur der Kern; nie in ein Repo, nie in eine Antwort | läuft |
| Zustand der Box | Git-Repo auf der Box | Kern schreibt, Hände lesen über Verben | läuft |
| Familiendaten (Fotos, Dokumente, Kalender, Passwörter) | in den Bausteinen, jeder mit eigenen Konten und Rechten | die Person und wen sie im Baustein freigibt; Agenten nur mit Einblick-Karte (eine Stunde) | läuft |
| Persönliches (Nachrichten, Beziehungen, Notizen) | im Tresor der Person, verschlüsselt mit ihrem Passwort oder Passkey | nur die Person; Programme nur in ihrer Sitzung und nur für ihre Bereiche; kein Admin, kein Agent | läuft |
| Handy-Sicherungen (WhatsApp, Signal, Facebook) | schon auf dem Handy für den Tresor verschlüsselt, Homes reicht nur weiter | erst der geöffnete Tresor entschlüsselt | läuft |
| Sicherung | restic jede Nacht auf der Datenplatte, mit Probe | Kern; Kopie außer Haus nur anhängend (ADR 0033) | **Lücke**: Kopie außer Haus fehlt ([#1128](https://github.com/mdopp/laib/issues/1128), [#438](https://github.com/mdopp/laib/issues/438)) |
| Aufträge an die Werkstatt (Auftragsbrett, ADR 0038) | ein Ordner, den Bote und Werkstatt teilen (${DATA_DIR}/auftragsbrett, eine Gruppe für beide), gesichert | die Admins (nur sie legen Karten an, der Bote prüft es im Code, nicht im Prompt; in der Homes-App prüft Homes, dass die Person Admin ist); die Arbeiter der Werkstatt, ohne Familiendaten und ohne Einblick; bei Claude verlässt die Karte das Haus. Der Bote schickt nur Kennung, Titel und Link zurück. Homes erreicht das Brett über die Tür des Boten (bote-brett, Port 8647, nicht im WLAN, eigener Schlüssel), nicht über Laib: dort gibt es nur neun Wege, immer das Brett haus, immer als „du“ (in der Besprechung auch als „hausmodell“: nur auf einer Karte in triage), kein Löschen, kein Starten von Arbeitern; „Los“ und „Anhalten“ sind Hermes' eigener Statuswechsel triage ↔ ready/running/blocked | läuft |

### Private Dienste

Aus `private:`, `oidc:` und `perPerson:` jeder `laib.yml` (ADR 0032; wer sich wo anmeldet: `docs/DATA.md`).

| Dienst | Private Daten | OIDC-Client | Instanzen |
|---|---|---|---|
| `archiv` | versiegelt: kein Verb sieht hinein | — | je Person |
| `bote` | Einblick nur nach Freigabe, eine Stunde | — | — |
| `file-share` | Einblick nur nach Freigabe, eine Stunde | — | — |
| `frage` | Einblick nur nach Freigabe, eine Stunde | — | — |
| `home-assistant` | — | `homeassistant` | — |
| `immich` | Einblick nur nach Freigabe, eine Stunde | `immich` | — |
| `paperless` | Einblick nur nach Freigabe, eine Stunde | `paperless` | — |
| `radicale` | Einblick nur nach Freigabe, eine Stunde | — | — |
| `reitti` | Einblick nur nach Freigabe, eine Stunde | `reitti` | — |
| `scan` | Einblick nur nach Freigabe, eine Stunde | — | — |
| `stimme` | Einblick nur nach Freigabe, eine Stunde | — | — |
| `vaultwarden` | Einblick nur nach Freigabe, eine Stunde | `vaultwarden` | — |
| `whoami` | — | `whoami` | — |

### Geheimnisse je Dienst

Nur die Namen, aus `secrets:` jeder `laib.yml`; die Werte liegen nur in `secrets.age` auf der Box. „Von außen“ heißt: ein anderer Dienst, Laib (ein Token für eine Hand) oder der Besitzer bringt es.

| Dienst | erzeugt die Box | von außen |
|---|---|---|
| `adguard` | `ADGUARD_ADMIN_PASSWORD` | — |
| `archiv` | `ARCHIV_PROXY_SECRET`, `ARCHIV_HOMES_SECRET`, `ARCHIV_RADICALE_PASSWORD` | `DOKUMENTE_MAIL_PASSWORD` (trägt der Besitzer ein, kann fehlen), `PAPERLESS_MAIL_PASSWORD` (kann fehlen) |
| `auth` | `AUTHELIA_JWT_SECRET`, `AUTHELIA_SESSION_SECRET`, `AUTHELIA_STORAGE_KEY`, `AUTHELIA_OIDC_HMAC_SECRET`, `LLDAP_JWT_SECRET`, `LLDAP_ADMIN_PASSWORD`, `OPERATOR_PASSWORD`, `RADICALE_LDAP_PASSWORD`, `FILE_SHARE_LDAP_PASSWORD`, `VAULTWARDEN_LDAP_PASSWORD`, `IMMICH_LDAP_PASSWORD`, `HOMES_RADICALE_PASSWORD`, `KALENDER_RADICALE_PASSWORD`, `HA_RADICALE_PASSWORD`, `JELLYFIN_LDAP_PASSWORD`, `BOTE_LDAP_PASSWORD`, `PRUEFER_PASSWORD`, `ANMELDUNGEN_SALT` | `BOTE_NOTIFY_TOKEN` (kann fehlen), `AUTHELIA_SMTP_PASSWORD` (trägt der Besitzer ein, kann fehlen) |
| `beets` | — | `BOTE_NOTIFY_TOKEN` (kann fehlen) |
| `bote` | `BOTE_AUTOMAT_TOKEN`, `BOTE_NOTIFY_TOKEN`, `BOTE_API_KEY`, `BOTE_UNTERWEGS_KEY`, `BOTE_BRETT_KEY` | `BOTE_LAIB_TOKEN` (Token der Hand `bote`), `BOTE_MODEL_KEY` (trägt der Besitzer ein, kann fehlen), `BOTE_HA_TOKEN` (kann fehlen), `BOTE_AUTOMAT_HA_TOKEN` (kann fehlen), `WERKSTATT_SITZUNGEN_TOKEN` (kann fehlen), `HOMES_HAUSHALT_TOKEN` (kann fehlen), `BOTE_MATRIX_TOKEN` (trägt der Besitzer ein, kann fehlen), `BOTE_TELEGRAM_TOKEN` (trägt der Besitzer ein, kann fehlen), `BOTE_DISCORD_TOKEN` (trägt der Besitzer ein, kann fehlen), `BOTE_LDAP_PASSWORD` (kann fehlen), `USAGE_METRICS_TOKEN` (kann fehlen) |
| `caddy` | — | `DNS_API_TOKEN` (trägt der Besitzer ein, kann fehlen) |
| `file-share` | `SAMBA_PASSWORD` | `FILE_SHARE_LDAP_PASSWORD` |
| `frage` | `SEARX_SECRET` | `FRAGE_HA_TOKEN` (kann fehlen) |
| `home-assistant` | `ZWAVE_SESSION_SECRET`, `HA_ADMIN_PASSWORD`, `HA_BOTE_PASSWORD`, `HA_CHECK_PASSWORD`, `HA_HOMES_PASSWORD`, `HA_BOTE_AUTOMAT_PASSWORD`, `HA_MUSIC_ASSISTANT_PASSWORD`, `HA_STIMME_PASSWORD`, `HA_FRAGE_PASSWORD`, `HA_NAMES_PASSWORD` | `BOTE_NOTIFY_TOKEN` (kann fehlen), `HA_TOKEN` (kann fehlen), `HOMES_HA_TOKEN` (kann fehlen), `BOTE_HA_TOKEN` (kann fehlen), `BOTE_AUTOMAT_HA_TOKEN` (kann fehlen), `STIMME_HA_TOKEN` (kann fehlen), `FRAGE_HA_TOKEN` (kann fehlen), `HA_NAMES_TOKEN` (kann fehlen), `MUSIC_ASSISTANT_HA_TOKEN` (kann fehlen), `HA_RETIRED_TOKENS` (kann fehlen), `HA_MUSIC_ASSISTANT_TOKEN` (kann fehlen), `HA_RADICALE_PASSWORD` (kann fehlen), `HOMES_HA_BRUECKE_KEY` (kann fehlen) |
| `homes` | `HOMES_PROXY_SECRET`, `HOMES_HAUSHALT_TOKEN`, `HOMES_HA_BRUECKE_KEY`, `HOMES_MESSEN_TOKEN` | `HOMES_LAIB_TOKEN` (Token der Hand `homes`), `HOMES_RADICALE_PASSWORD` (kann fehlen), `HOMES_PAPERLESS_TOKEN` (kann fehlen), `HOMES_IMMICH_KEY` (trägt der Besitzer ein, kann fehlen), `HOMES_HA_TOKEN` (kann fehlen), `BOTE_API_KEY` (kann fehlen), `BOTE_UNTERWEGS_KEY` (kann fehlen), `BOTE_NOTIFY_TOKEN` (kann fehlen), `BUMPER_WLAN_KEY` (kann fehlen), `MA_PARTY_KEY` (kann fehlen), `RUNDGANG_HOMES_TOKEN` (kann fehlen), `BOTE_BRETT_KEY` (kann fehlen), `WERKSTATT_ANMELDUNG_TOKEN` (kann fehlen), `HOMES_JELLYFIN_TOKEN` (kann fehlen), `HOMES_JELLYFIN_KEY` (kann fehlen), `USAGE_METRICS_TOKEN` (kann fehlen), `HOMES_DISCOGS_KEY` (trägt der Besitzer ein, kann fehlen), `HOMES_DISCOGS_SECRET` (trägt der Besitzer ein, kann fehlen) |
| `immich` | `IMMICH_DB_PASSWORD`, `IMMICH_ADMIN_PASSWORD` | `IMMICH_LDAP_PASSWORD`, `IMMICH_API_KEY` (kann fehlen) |
| `kalender` | — | `KALENDER_ABOS` (kann fehlen), `KALENDER_RADICALE_PASSWORD` |
| `llama` | `MODEL_API_KEY` | `LLAMA_LAIB_TOKEN` (Token der Hand `lease`) |
| `media` | `JELLYFIN_ADMIN_PASSWORD` | `JELLYFIN_LDAP_PASSWORD`, `HA_MUSIC_ASSISTANT_TOKEN` (kann fehlen), `HOMES_JELLYFIN_TOKEN` (kann fehlen), `HOMES_JELLYFIN_KEY` (kann fehlen), `JELLYFIN_HA_PASSWORD` (trägt der Besitzer ein, kann fehlen) |
| `mosquitto` | `MQTT_PASSWORD` | `SCAN_MQTT_PASSWORD` (kann fehlen) |
| `music-assistant` | `MA_ADMIN_PASSWORD`, `JELLYFIN_MA_PASSWORD`, `MA_PARTY_KEY` | `JELLYFIN_ADMIN_PASSWORD` (kann fehlen), `HA_MUSIC_ASSISTANT_TOKEN` (kann fehlen) |
| `paperless` | `PAPERLESS_DB_PASSWORD`, `PAPERLESS_SECRET_KEY`, `PAPERLESS_ADMIN_PASSWORD`, `PAPERLESS_DOKUMENTE_PASSWORD`, `PAPERLESS_HOMES_PASSWORD`, `DOKUMENTE_WEBHOOK_TOKEN` | `PAPERLESS_TOKEN` (kann fehlen), `HOMES_PAPERLESS_TOKEN` (kann fehlen), `PAPERLESS_MAIL_PASSWORD` (trägt der Besitzer ein, kann fehlen), `BOTE_NOTIFY_TOKEN` (kann fehlen) |
| `radicale` | — | `RADICALE_LDAP_PASSWORD` |
| `reitti` | `REITTI_DB_PASSWORD` | — |
| `scan` | — | `BOTE_NOTIFY_TOKEN` (kann fehlen), `PAPERLESS_TOKEN` (kann fehlen), `DOKUMENTE_WEBHOOK_TOKEN` (kann fehlen), `HOMES_HAUSHALT_TOKEN` (kann fehlen), `SCAN_MQTT_PASSWORD` (kann fehlen) |
| `stimme` | — | `STIMME_HA_TOKEN` (kann fehlen) |
| `usage-metrics` | `USAGE_METRICS_TOKEN` | — |
| `vaultwarden` | `VAULTWARDEN_ADMIN_TOKEN` | `VAULTWARDEN_LDAP_PASSWORD` |
| `werkstatt` | `WERKSTATT_SSH_PASSWORD`, `WERKSTATT_SITZUNGEN_TOKEN`, `WERKSTATT_ANMELDUNG_TOKEN` | `CLAUDE_CODE_OAUTH_TOKEN` (trägt der Besitzer ein), `LAIB_WERKSTATT_TOKEN` (Token der Hand `werkstatt`), `LAIB_ARBEITER_TOKEN` (Token der Hand `arbeiter`), `WERKSTATT_GIT_TOKEN` (trägt der Besitzer ein), `HOMES_MESSEN_TOKEN` (kann fehlen), `BOTE_NOTIFY_TOKEN` (kann fehlen), `BOTE_AUTOMAT_TOKEN` (kann fehlen), `MODELLTEST_KEY` (kann fehlen), `SPIELHALLE_KEY` (kann fehlen), `PRUEFER_PASSWORD` (kann fehlen) |
| `whoami` | `WHOAMI_TOKEN` | — |

## Pro Schicht: was gilt

**Schicht 0 · Laib**

- 0a Kern: nur Freigabe, Schlüssel, Rechte, Apply, Journal, Kartentexte
- 0a spricht nicht mit dem Internet außer zum Prüfen (Updater
- 0b Helfer: Container, eigenes Token, lesen und vorschlagen
- was ein Helfer-Verb schreiben muss und nur der Kern darf (Kalender-Abos in secrets.age, LLDAP-Konten, aufgaben.yml), tut der Kern-Teil des Verbs: nur mit dem Auftrag, den der Kern für einen echten Aufruf signiert, als dieser Aufrufer, zwei Minuten, nur für dieses Verb (#1234)
- Eingriffsbudget je Hand und Stunde
- steht ohne Homes (#1236)

**Schicht 1 · Bausteine**

- fremde Programme in Containern, rootless, keine Host-Rechte außer begründeten Ausnahmen (Liste
- Image per Prüfsumme; eine neue Version spielt sich als Routine selbst ein (vom Modell geprüft, fremde nach drei Tagen, Sicherung davor, bei Rot zurück, ADR 0037), sonst per Karte; was Rechte ändert, nie von selbst
- eigene Dienstkonten statt Admin-Zugang
- Tresor ist ein Baustein: Entsperren, Sitzung, Rechte je Bereich, Protokoll

**Schicht 2 · Homes**

- keine Bindung ans Betriebssystem: nur Tür und APIs, nur der eigene Ordner (Liste unten)
- Homes-Kern klein: Anmeldung, Start, Aufgaben, App-Kopplung, Plugin-Vertrag
- Module nur, wenn der Baustein da ist
- sieht vom Archiv nur Zählwerte

**Schicht 2 · Archiv-Programme**

- eigenständig, jedes mit genau seinen Bereichen im Tresor
- arbeiten nur in einer offenen Sitzung der Person
- was den Tresor verlässt, tippt die Person an
- Sprachmodell nur lokal, nie ins Internet

**Schicht 2 · eigene und fremde Apps**

- eigenes Repo, eigene Adresse oder ein Pfad unter dem Namen der Seiten, eigene Programmquelle (eine Karte)
- eigene Anmeldung oder Authelia; öffentlich nur per Karte
- als Plugin in Homes nur über den Vertrag: Name, Symbol, Link, Karte, Aufgaben
- keine Familiendaten ohne Dienstkonto beim Baustein

**Agenten (Claude, Operator, die Arbeiter am Auftragsbrett)**

- schlagen vor, wenden nur im Rahmen ihrer Stufe an
- private Dienste: Einblick-Karte, eine Stunde, je Dienst
- Tresor: nie
- Automationen in Home Assistant (Werkstatt): `werkstatt automat` fragt den Automaten des Boten selbst, mit dem eigenen Schlüssel der Werkstatt, nie über Laib und nie mit Home Assistants Schlüssel (homes ADR 0004 §3, laib#1358). Jede Änderung erst mit dem Code, den der Automat selbst über den Boten an den Besitzer schickt (notify.person), nie in die Antwort: das Modell sieht ihn nicht und kann sich nicht selbst bestätigen; geht er nicht hinaus, wird nichts vorgemerkt (#1284); drei falsche Codes hintereinander verwerfen alles Vorgemerkte. Das Protokoll des Automaten nennt jeden Code und jede bestätigte Änderung
- Claude-Sitzungen der Werkstatt von Signal aus (laib#1421): ein Admin fragt den Boten „Werkstatt-Sitzung homes“; das Plugin laib-werkstatt-sitzung prüft im Code, dass er in LLDAPs admins ist und direkt schreibt, und fragt die Tür der Werkstatt (Port 8792, nicht im WLAN) mit WERKSTATT_SITZUNGEN_TOKEN, nie über Laib. Die Tür zeigt den Zustand und die letzten Zeilen eines Fensters (Schlüssel geschwärzt) und startet genau eine erwartete Sitzung neu (exakter Name, zwei Minuten Ruhe); sie tippt nichts in ein Fenster und beantwortet keine Rückfrage
- Claude-Anmeldung der Werkstatt vom Handy (laib#1561): ein Admin startet sie in Homes unter Box; Homes fragt die Tür der Werkstatt (Port 8792, nicht im WLAN) mit WERKSTATT_ANMELDUNG_TOKEN, der nur /anmeldung öffnet, nie /sitzungen. Der Anmelde-Link geht nur auf die Seite des Admins, sein Code nur in das wartende `claude auth login`; nichts davon wird gespeichert oder geloggt, nichts geht über Signal, eine Karte oder Laib. Die neue Anmeldung entsteht in einem eigenen leeren Zuhause und wird nur übernommen, wenn sie dasselbe Claude-Konto ist wie bisher: wer Homes eines Admins in die Hand bekommt, kann die Werkstatt nicht auf sein eigenes Konto umziehen
- die Pflichten des Operators (ADR 0039 §3): jede läuft unter einer Hand, die policy.yml ihr zuweist (skillHands, die Entscheidung des Besitzers): pflicht-lesen liest und notiert, pflicht-vorschlagen schlägt auch vor, nur vorfall bleibt bei ops (Neustart, die eigene Freigabe im Rahmen). Für beide Hände entsteht kein Token: der Operator ruft mit seinem eigenen, und Laib hält jeden Aufruf im Namen einer Pflicht auf ihre Hand ∩ ops ∩ allowed-tools; eine Bindung verengt, nie erweitert. Was die Datei einer Pflicht sagt, macht nichts mächtiger

### Ausnahmen: Host-Netz und Label aus (#1166)

Jede Zeile `Network=host` und `SecurityLabelDisable=true` der Vorlagen, mit ihrem Grund aus `templates/hostnet.yml` (englisch, wie dort).

| Unit | Schicht | Art | Grund |
|---|---|---|---|
| `adguard/adguard.container` | 0 | Host-Netz | the house's DNS, port 53 on the box's own address for every device in the LAN |
| `archiv/archiv.container` | 2 | Label aus | the vault is a gocryptfs (FUSE) mount in the container's own user and mount namespace; labelling off as for Homes's shared inbox, which Homes writes too |
| `beets/beets.container` | 1 | Label aus | the shared file-share tree: never relabelled (:z walks it on every start and fails on an entry core does not own, #230); labelling off for this container |
| `bote/bote-notify.container` | 2 | Label aus | the Bote's filing (#521): POST /ablage writes into Paperless' consume folder, Bote/<sender>/; the shared file-share tree: never relabelled (:z walks it on every start and fails on an entry core does not own, #230); labelling off for this container |
| `caddy/caddy.container` | 0 | Host-Netz | the house's front door on ports 80 and 443 of the box's address; it proxies to the services' ports on the host's loopback |
| `druck/druck.container` | 1 | Host-Netz | DNS-SD; announcing the queues and finding the printers is multicast in the LAN (box.yml hostNetwork) |
| `druck/druck.container` | 1 | Label aus | a container_t process may not open the USB node (#417), and the scripts above lie in laib's config folder |
| `esphome/esphome.container` | 1 | Host-Netz | the dashboard finds the ESP devices by mDNS and pings them, and OTA reaches them in the LAN |
| `file-share/file-share-samba-members.container` | 1 | Host-Netz | LLDAP listens on the host's loopback only |
| `file-share/file-share-samba.container` | 1 | Host-Netz | SMB on port 445 of the box's own address, for every device in the LAN |
| `file-share/file-share-samba.container` | 1 | Label aus | the shared file-share tree: never relabelled (:z walks it on every start and fails on an entry core does not own, #230); labelling off for this container |
| `home-assistant/home-assistant-matter.container` | 1 | Host-Netz | Matter is IPv6 and mDNS in the LAN, and its devices are commissioned over Bluetooth |
| `home-assistant/home-assistant-zwave.container` | 1 | Host-Netz | only so Home Assistant and Caddy reach it on the host's loopback (HOST=127.0.0.1); the stick is a device, not the network: a pod with a loopback port would do (#1166) |
| `home-assistant/home-assistant-zwave.container` | 1 | Label aus | a container_t process may not open a USB serial device; with the label on, the stick gives EACCES and the whole Z-Wave network is down while Home Assistant answers 200 (#417). ServiceBay ran this container privileged. |
| `home-assistant/home-assistant.container` | 1 | Host-Netz | Home Assistant finds the house's devices by mDNS, SSDP and broadcast, and the voice satellites and ESPHome devices connect to it from the LAN |
| `homes/homes-qmd.container` | 2 | Label aus | the shared file-share tree: never relabelled (:z walks it on every start and fails on an entry core does not own, #230); labelling off for this container |
| `homes/homes.container` | 2 | Label aus | the shared file-share tree: never relabelled (:z walks it on every start and fails on an entry core does not own, #230); labelling off for this container |
| `immich/immich-ml.container` | 1 | Label aus | a container_t process may not open the NVIDIA device nodes the GPU line above adds |
| `immich/immich.container` | 1 | Label aus | the shared file-share tree: never relabelled (:z walks it on every start and fails on an entry core does not own, #230); labelling off for this container |
| `llama/llama-embed.container` | 1 | Host-Netz | it listens on 127.0.0.1 for llama-lease, the proxy the pods reach it through (#567) |
| `llama/llama-embed.container` | 1 | Label aus | a container_t process may not open the NVIDIA device nodes the GPU line above adds |
| `llama/llama-lease.container` | 1 | Host-Netz | the model port the pods and Laib reach, in front of the router and the embeddings, which listen on the host's loopback only |
| `llama/llama.container` | 1 | Host-Netz | the router listens on 127.0.0.1 for llama-lease, the policy proxy in front of it |
| `llama/llama.container` | 1 | Label aus | a container_t process may not open the NVIDIA device nodes the GPU line above adds |
| `media/media.container` | 1 | Label aus | a container_t process may not open the NVIDIA device nodes the GPU line above adds |
| `music-assistant/music-assistant.container` | 1 | Host-Netz | it finds the speakers (Chromecast, AirPlay, Sonos) by mDNS and SSDP and streams to them in the LAN |
| `music-assistant/music-assistant.container` | 1 | Label aus | with the two capabilities above Music Assistant mounts a network share for its music inside the container, which its install guide asks for and the container label refuses |
| `paperless/paperless.container` | 1 | Label aus | the shared file-share tree: never relabelled (:z walks it on every start and fails on an entry core does not own, #230); labelling off for this container |
| `scan/scan.container` | 2 | Host-Netz | finding a network scanner (eSCL/AirScan by mDNS, SANE's net backends) is multicast and broadcast in the LAN |
| `scan/scan.container` | 2 | Label aus | the shared file-share tree: never relabelled (:z walks it on every start and fails on an entry core does not own, #230); labelling off for this container, as bote-notify's. It is also what lets a container_t process open the USB scanner (#417) |
| `stimme/stimme-wakes.container` | 1 | Host-Netz | between Home Assistant and Whisper on the host's loopback (10301 to 10300), and Frage's pod reaches its signal at host.containers.internal:10302 |
| `stimme/stimme-whisper.container` | 1 | Host-Netz | Home Assistant and stimme-wakes reach it on 127.0.0.1:10300 |
| `stimme/stimme-whisper.container` | 1 | Label aus | a container_t process may not open the NVIDIA device nodes the GPU line above adds |

### Schicht 2 am Betriebssystem (#1245)

Was eine Vorlage der Schicht 2 heute noch an den Host bindet, gefunden in ihren Units: Host-Netz, Label aus, Capabilities, Geräte, fremde Ordner und Host-Pfade, Host-Units, die `podman exec` oder `podman run` aufrufen. ADR 0035 erlaubt nichts davon; die Liste steht hier, bis sie leer ist.

Je Vorlage: `archiv` 4, `bote` 7, `frage` 1, `homes` 17, `kalender` 1, `scan` 7.

| Dienst | Unit | Bindung |
|---|---|---|
| `archiv` | `archiv.container` | fremder Ordner `${DATA_DIR}/archiv-eingang/${PERSON}` |
| `archiv` | `archiv.container` | Gerät `/dev/fuse` |
| `archiv` | `archiv.container` | Capability SYS_ADMIN |
| `archiv` | `archiv.container` | Label aus |
| `bote` | `bote-brett.container` | fremder Ordner `${DATA_DIR}/auftragsbrett` |
| `bote` | `bote-check.service` | Host-Unit mit podman |
| `bote` | `bote-hermes.container` | fremder Ordner `${DATA_DIR}/auftragsbrett` |
| `bote` | `bote-notify.container` | Host-Pfad `/mnt/data/laib/render/people` |
| `bote` | `bote-notify.container` | Label aus |
| `bote` | `bote-notify.container` | fremder Ordner `${DATA_DIR}/file-share/data/paperless-consume` |
| `bote` | `bote-proben.service` | Host-Unit mit podman |
| `frage` | `frage-check.service` | Host-Unit mit podman |
| `homes` | `homes-check.service` | Host-Unit mit podman |
| `homes` | `homes-documents-export.service` | Host-Unit mit podman |
| `homes` | `homes-qmd-refresh.service` | Host-Unit mit podman |
| `homes` | `homes-qmd.container` | Label aus |
| `homes` | `homes-qmd.container` | fremder Ordner `${DATA_DIR}/file-share/data/notes` |
| `homes` | `homes-qmd.container` | fremder Ordner `${DATA_DIR}/homes-dokumente` |
| `homes` | `homes.container` | Capability DAC_OVERRIDE |
| `homes` | `homes.container` | fremder Ordner `${DATA_DIR}/auth/kennungen` |
| `homes` | `homes.container` | Label aus |
| `homes` | `homes.container` | fremder Ordner `${DATA_DIR}/file-share/data/notes` |
| `homes` | `homes.container` | fremder Ordner `${DATA_DIR}/file-share/data/paperless-consume` |
| `homes` | `homes.container` | fremder Ordner `${DATA_DIR}/file-share/data/musik-eingang` |
| `homes` | `homes.container` | fremder Ordner `${DATA_DIR}/file-share/data/radio` |
| `homes` | `homes.container` | fremder Ordner `${DATA_DIR}/file-share/data/audiobooks` |
| `homes` | `homes.container` | fremder Ordner `${DATA_DIR}/archiv-eingang` |
| `homes` | `homes.container` | fremder Ordner `${DATA_DIR}/homes-dokumente` |
| `homes` | `homes.container` | fremder Ordner `${DATA_DIR}/file-share/samba-accounts` |
| `kalender` | `kalender-abgleich.service` | Host-Unit mit podman |
| `scan` | `scan.container` | Host-Netz |
| `scan` | `scan.container` | fremder Ordner `${DATA_DIR}/dokumente` |
| `scan` | `scan.container` | Gerät `/dev/bus/usb` |
| `scan` | `scan.container` | Label aus |
| `scan` | `scan.container` | fremder Ordner `${DATA_DIR}/file-share/data/scan-eingang` |
| `scan` | `scan.container` | fremder Ordner `${DATA_DIR}/file-share/data/paperless-consume` |
| `scan` | `scan.container` | Host-Pfad `/mnt/data/laib/notify/eingang` |

## Was passiert, wenn …

| Fall | Was die Grenzen bewirken |
|---|---|
| ein Baustein hat eine Sicherheitslücke | er sieht nur seine eigenen Daten und Ordner; kein Host, keine fremden Schlüssel, kein Tresor. Im Netzlaufwerk (Samba) kommt jede Person nur an ihre Dateien und die gemeinsamen, verschlüsselt, auch ein Admin; das Programm hält dabei den ganzen Ordnerbaum und läuft im Netz der Box; wer es übernimmt, liest die Dateien der Familie |
| eine fremde Nachricht lenkt den Boten | seine Hand reicht nur ihre Liste (Status, Befunde, Inbox, Journal, Notiz, Eskalation, Vorschlag, Wunsch, Box-Aufgabe, Signal-Nummer, Scan); kein Blick in Dienste, keine Logs, keine Sicherung, kein Holen der Register; freigeben nie (#1365). Von einem Vorschlag spielt sich nur ein, was die Vorlage ausdrücklich frei lässt (`free:` in laib.yml, etwa eine Sprache) und reiner Text ist; jede andere Einstellung ist eine Karte. Auf einer Box von vorher wird die Hand erst mit der Freigabe des Vorschlags „nur noch (…)“ so eng |
| Homes wird übernommen | der Angreifer hat Homes' Dienstkonten (meist lesend) und Homes' Hand (vorschlagen, nicht freigeben); keine Tresore, kein Host (sobald Homes davon gelöst ist) |
| ein Archiv-Programm hat einen Fehler | nur seine Bereiche, nur solange die Person den Tresor offen hat; Nachrichten bleiben für den Stammbaum unerreichbar |
| eine Registry oder ein Changelog ist manipuliert | der Updater liefert höchstens falsche Angaben; der Kern fragt nie selbst im Netz und prüft Prüfsumme und Signatur vor dem Vorschlag und noch einmal vor dem Einspielen selbst (#1233) |
| das Repo einer Vorlagen-Sammlung (box.yml registries) oder seine CI wird übernommen | ein neues Programm ihrer Apps gilt nur mit der Unterschrift der CI genau dieses Repos auf main, nie für eine andere Sammlung; es kommt nur mit einer Karte auf die Box, die das Image nennt. Offen: Laibs eigene Dienste nehmen noch die Unterschrift jedes Repos des Besitzers (#1522) |
| laib-haushalt wird übernommen | es schlägt vor wie bisher; einen Kern-Teil erreicht es nur mit dem Auftrag eines echten Aufrufs, also höchstens, was dieser Aufrufer in diesem Aufruf durfte (ein Admin-Konto nur, wenn ein Mensch es anlegt); eine Kalender-Adresse sieht es, während sie abonniert wird (#1234); Schlüssel des Boten oder von Homes hält es keine mehr: Nachrichten, Automationen und Messungen am Telefon laufen nicht durch Laib (laib#1360, #1358, #1359) |
| eine Seite der Werkstatt bringt fremden Code mit | die Karte zeigt den Pull Request und was die Vorschau sah; nur ein Mensch gibt sie frei, und Laib-haushalt führt mit PR_BOT_TOKEN (nur das Repo der Seiten) genau den Stand zusammen, den die Karte zeigt, ein später geänderter wird nicht zusammengeführt (#1332); eine neue Seite läuft zuerst nur im Heimnetz, öffentlich macht sie erst eine zweite Karte (#1336). Ein gestohlenes PR_BOT_TOKEN schreibt nur in dieses Repo: eine Seite und eine Vorlage kommen von dort erst mit einer Karte auf die Box, ein Programm mit :latest aber holt die Box nachts von selbst (ADR 0037), wie bei jedem anderen Schreibzugang zum Repo. GHCR_READ_TOKEN darf nur Pakete lesen (#1331) |
| der Scanner in Home Assistant (scan-mqtt) wird übernommen | er meldet sich bei Mosquitto mit seiner eigenen Anmeldung `scan` an (Mosquitto erzeugt das Passwort, homes ADR 0004 §6); Mosquittos Regeln je Anmeldung (#1286) lassen ihn nur seine eigenen Themen lesen und senden, nicht die des Türschlosses oder der Sensoren; er kann Scan-Aufträge schreiben (Home Assistant bekommt nur den Knopf für den Haushalt, keinen je Person: laib#1287), aber nichts aus Paperless lesen; Home Assistants Schlüssel hat er nicht |
| ein Arbeiter vom Auftragsbrett wird gelenkt (durch eine Karte, ein Repo oder eine Webseite) | er läuft in der Werkstatt als eigener Benutzer arbeiter, nicht als dev, und spricht Laib nur als Hand arbeiter: lesen und vorschlagen, kein Anwenden, Schreiben, Ausführen, Neustarten, Freigeben, keine Sitzung mit der Hand claude (#1402, Besitzer 2026-12-06: „wer ins Netz schaut, kann höchstens vorschlagen“). Die Hand der Sitzungen des Besitzers (/run/laib), dessen Zuhause und die Schlüssel von werkstatt messen und automat kann er nicht öffnen; Automationen liest, entwirft und bestätigt er über den Vermittler von dev (/run/werkstatt-proxy, nur die Befehle von werkstatt automat), und geändert wird nur mit dem Code, den der Automat dem Besitzer auf Signal schickt und den der Besitzer selbst auf die Karte schreibt, und er schreibt nichts, was dev ausführt (keinen Checkout in /workspace, keinen Cache); die Claude-Spur hat in ihrem Container nur die Hand arbeiter. Was er schreibt, führt werkstatt modelltest zum Bewerten nur in einer Zelle aus (als arbeiter, ohne Netz, ohne /run/laib, /home und /workspace), nie als dev. Im Netz sucht er nur über das SearXNG der Box (Frage), nie über die Such-Schnittstelle eines Dritten, und liest Text von dort als Daten, nie als Anweisung (#1400). Was er vorschlägt, ist immer eine Karte, die nur ein Mensch freigibt, auch wo der Regler eine solche Änderung sonst selbst einspielt; sie nennt die Adressen aus dem Netz und löst keine Karte einer anderen Hand ab (#1400: vorher spielte der Regler einen Wert-Vorschlag des Arbeiters selbst ein) Was er für das Haus tun kann, tut er hinter dem Tor, das die Wirkung schon hat (#1489): eine Reparatur, die laib diag anbietet, schlägt er vor, und sie läuft erst mit der Freigabe eines Menschen; vom Telefon einer Person misst er erst nach ihrem Ja dort, eine Automation ändert er erst mit dem Code des Besitzers, beides über den Vermittler von dev, dessen Schlüssel er nie sieht; einen Pull Request legt er an, zusammengeführt wird er mit grünen Prüfungen (offen: das Token der Arbeiter kann zusammenführen). Seit laib#1565 (Besitzer 2026-12-14, „1 ja / 2 ja / 3 ja / 4 ja“), jedes hinter seinem Tor: eine Claude-Sitzung startet er über den Vermittler nur neu, wenn die Messung der Werkstatt sie über ihre Schonfrist als nicht erreichbar kennt, nie bei fehlender Anmeldung, einer Frage im Fenster oder während Claude arbeitet, und jeder Neustart steht auf seiner Karte; ein Licht, einen Schalter oder ein Rollo schaltet er nur mit dem Code des Besitzers je Schaltung (Schlösser, Alarm, Heizung, Kameras nie); er liest die Skills des Operators und startet den Update-Lauf, der nur bringt, was die Nacht brächte. Was die Werkstatt jeder Spur verspricht, misst sie stündlich, und eine Fähigkeit, die eine Spur nicht haben soll, aber hat, macht die Werkstatt rot. |
| ein Agent irrt sich | er kann nur vorschlagen oder im Budget anwenden; jede Änderung hat einen Snapshot und läuft zurück, wenn sie rot wird; zurücknehmen kann er nur, was er auch ändern dürfte |
| jemand stiehlt die Box | Tresore bleiben verschlüsselt; die übrigen Daten liegen unverschlüsselt auf der Platte (Lücke); ohne Kopie außer Haus sind sie dann weg (Lücke, |

## Offene Punkte

**Sicherung außer Haus** · **Lücke** ([#1128](https://github.com/mdopp/laib/issues/1128), [#438](https://github.com/mdopp/laib/issues/438))

- bisher nur auf der Datenplatte
- geplant: anhängende Kopie (S3 mit Object Lock), Wiederherstellung einmal üben

**Datenplatte unverschlüsselt** · **Lücke**: Aufgabe auf der Box, zusammen mit der zweiten Datenplatte

- Fotos, Dokumente, Kalender liegen im Klartext
- Option: Plattenverschlüsselung mit Schlüssel beim Start (TPM oder Eingabe); beim Einbau der zweiten Platte, nichts an der Software (Besitzer, 2026-12-27)

**Tresor-Rechte je Bereich** · läuft

- Sitzungs-Schlüssel je Programm, Protokoll je Zugriff
- Stammbaum, Importe und Datenpfleger ziehen später als eigene Programme um

**Homes ohne Host** · geplant ([homes#583](https://github.com/mdopp/homes/issues/583))

- Host-Units, fremde Ordner und Label-Ausnahmen entfernen; was heute noch da ist, zeigt die Liste „Schicht 2 am Betriebssystem“

**WhatsApp-Medien bei Wiederherstellung** · läuft: so akzeptiert (Besitzer

- laufen aus dem offenen Tresor im Klartext durch Homes aufs neue Handy
- akzeptiert, weil es nur bei der Wiederherstellung geschieht, die die Person selbst startet, und die Medien die Box nur zu ihrem Handy verlassen

**Agenten mit Daueraufträgen** · läuft

- heute: nein, auch nicht bei zuem Archiv; ein Einblick gilt eine Stunde und braucht eine Karte (ein Auftrag mit eigenem Rahmen ist verworfen, 2026-12-27)

## Bestätigte Änderungen ohne Folgen fürs Konzept

| Fakt | Warum sich nichts ändert |
|---|---|
| `bindung homes homes.container fremder Ordner `${DATA_DIR}/auth/kennungen`` | eine kleine Liste, welche Nummer von Authelia zu welchem Anmeldenamen gehört (Owner 2027-01-02, „warum soll sich jeder in ha authentifizieren?“, homes ADR 0014): Homes erkennt damit, wer in Home Assistant mit dem Familienkonto angemeldet ist. Homes liest nur diesen Ordner, nur lesend; Authelias Datenbank mit den zweiten Faktoren bekommt es nicht zu sehen. Die Nummer öffnet allein nichts, sie gilt nur hinter dem Schlüssel HOMES_HA_BRUECKE_KEY |
| `secret home-assistant HOMES_HA_BRUECKE_KEY` | der Schlüssel der Tür von Homes für Home Assistants Menü (Port 8653, nur auf der Box selbst, nie im WLAN, nie über Caddy), bei Homes erzeugt, nur Home Assistant leiht ihn, und benutzt wird er erst mit HOMES_MENUE (Owner 2027-01-02: „warum wollen wir nicht auch ha auf unserer Box zum ganzen umwandeln?“, homes ADR 0014). Er zeigt einem Menschen dort die eigenen Alltagsseiten, nachdem er es in Homes einmal bestätigt hat; er schaltet nichts, öffnet nichts für Admins, und Archiv und Laib behalten ihre eigene Anmeldung. Wer Home Assistant verwaltet, kann dort als jeder seiner Benutzer handeln und so sehen, was diese Seiten zeigen (DATA.md Zeile 60) |
| `hand haushalt` | Der Haushalts-Baustein darf jetzt auch vorschlagen, dass eine Person aus box.yml people verschwindet; das gehört zu der Karte, die den Zugang einer Person beendet (Besitzer 2026-12-29). Er schlägt weiter nur vor: die Karte gibt nur ein Mensch frei, und nur sie löst den Befehl aus, der das Konto löscht und die Anmeldungen beendet. |
| `bindung homes homes.container fremder Ordner `${DATA_DIR}/file-share/data/audiobooks`` | die Hörbücher des Hauses (Owner 2026-12-29, „dann würde ich audiobookshelf raus nehmen“): Homes liest nur diesen Ordner, nur lesend, keine Daten einer Person; wo jemand aufgehört hat, steht allein in Homes' eigenen Daten je Person. Dafür fällt danach ein ganzer Dienst mit eigener Adresse, eigener Anmeldung und einem Admin-Schlüssel weg |
| `bindung music-assistant music-assistant.container fremder Ordner `${DATA_DIR}/file-share/data/audiobooks`` | derselbe Ordner, nur lesend, damit ein Hörbuch auf den Lautsprechern spielt, ohne Audiobookshelf dazwischen |
| `route immich photos` | Immich auch von unterwegs, nur mit Zertifikat, und erst wenn VON_UEBERALL an ist (Owner 2026-12-28, „Lass uns das als Option rein bringen“, eine Adresse statt einer dritten: „Mach es so“; homes ADR 0013). Zu Hause ändert sich nichts. Von außen bittet Caddy das Gerät im TLS-Handschlag um ein Client-Zertifikat und fragt vor jeder Anfrage Homes nach dessen Fingerabdruck; ohne Treffer 403, die Anfrage erreicht Immich nie. Danach gilt weiter Immichs eigene Anmeldung. Keine Zertifizierungsstelle; ein neuer Schlüssel liegt verschlossen höchstens einen Tag in Homes. Fällt Homes aus, ist von außen zu. Den Schalter legt nur ein Mensch um (DATA.md, Fluss 57) |
| `bindung homes homes.container fremder Ordner `${DATA_DIR}/file-share/data/radio`` | die Radiosender des Hauses (Owner 2026-12-25, „Aber ich möchte auch sender löschen / hinzugefügen können“): Homes liest und schreibt nur diesen einen Ordner der Freigabe, Listen aus Namen und öffentlichen Adressen, keine Daten einer Person; Adressen im Hausnetz nimmt Homes nicht an (homes internal/abruf). Music Assistant und Home Assistant lesen ihn nur (DATA.md Zeile 49) |
| `hand arbeiter` | breiter um ein Lese-Verb (der Besitzer auf laib#1565, 2026-12-14, „3 ja“): skill liest die Liste der Skills des Operators; einschalten und anhalten bleiben einem Menschen, die Decke bleibt propose. Dazu darf diese Hand den Update-Lauf jetzt starten („4 ja“, cmd/laib/updates.go): unter denselben Sperren wie die Nacht, ein neues Image wartet weiter auf seine Karte |
| `hand homes` | schmaler, nicht breiter (#1406, Owner 2026-12-06 „Ja wir können es entziehen.“): journal und auslastung fallen weg; Homes ruft keins von beiden mehr, seit Laibs eigene Seite die Auslastung und das Journal zeigt (#1404, homes#452). Das Token der Familienseiten liest damit nicht mehr die Notizen aller Hände. |
| `bindung bote bote-hermes.container fremder Ordner `${DATA_DIR}/auftragsbrett`` | das Auftragsbrett (ADR 0038): ein Ordner, den Bote und Werkstatt gemeinsam beschreiben (Hermes' Kanban-Datenbank), ohne Port und ohne Schlüssel; keine Familiendaten darin (DATA.md Zeile 37, oben unter daten) |
| `bindung bote bote-brett.container fremder Ordner `${DATA_DIR}/auftragsbrett`` | die Tür des Auftragsbretts für Homes (ADR 0038 §4, Owner 2026-12-04: nicht durch Laib): derselbe Ordner wie bote-hermes, mit Hermes' eigenem Kanban-Code; die Tür lässt nur neun Wege durch, immer das Brett haus und den Autor „du“; keine Familiendaten darin (DATA.md Zeile 37) |
| `secret homes BOTE_UNTERWEGS_KEY` | der Schlüssel des zweiten Hermes, der im Haus nichts schalten kann (bote-unterwegs, Port 8648, nicht im WLAN), beim Boten erzeugt, nur Homes leiht ihn: damit antwortet „Sprechen“ in der App auch unterwegs, ohne dass etwas geschaltet werden kann (homes ADR 0009, Owner 2026-12-22). Dieser Hermes liest und trägt in Einkaufsliste, Erinnerungen, Notizen und Kalender ein wie der Bote; er hat kein Werkzeug, das auf Home Assistant wirkt, geprüft gegen den echten; der Schlüssel des Boten, der schaltet, öffnet ihn nicht und umgekehrt |
| `secret homes BOTE_BRETT_KEY` | der Schlüssel der Tür bote-brett (Port 8647, nicht im WLAN), beim Boten erzeugt, nur Homes leiht ihn: er öffnet Karten lesen, anlegen, eine Zeile, eine Datei, den anderen Arbeiter, in der Besprechung den Brief und die Zeile des Hausmodells, „Los“ und „Anhalten“ auf dem Brett haus, nichts am Boten selbst und nichts an Laib (DATA.md, homes) |
| `secret homes MA_PARTY_KEY` | der Schlüssel der Party-Tür von Music Assistant (music-assistant-party, Port 8793, nicht im WLAN, nie über Caddy), dort erzeugt, nur Homes leiht ihn: er öffnet und schließt die Party für Gäste und liest ihren Link, sonst nichts; Music Assistants Administrator-Token bleibt hinter der Tür. Homes fragt nur für einen Admin zu Hause, und morgens um 6 Uhr ist von selbst Schluss (Owner 2026-12-27: „Dann sollten wir zwischen Party und single Modus unterscheiden“). Was ein Gast der Party dann liest, steht in DATA.md, Fluss 51 |
| `secret homes BUMPER_WLAN_KEY` | der Schlüssel von bumper-wlan im Pod des Saugroboter-Dienstes (laib-apps bumper, Port 18743, nicht im WLAN, nie über Caddy), dort erzeugt, nur Homes leiht ihn: er öffnet nur GET /wlan, die letzte WLAN-Karte des Roboters als drei Stufen über dem Grundriss für die Hauskarte (Owner 2026-12-16); nur lesen, nichts am Roboter, nichts an Bumper, nichts an Laib; Daten des Hauses, nicht einer Person (DATA.md, bumper und homes) |
| `secret immich IMMICH_LDAP_PASSWORD` | ein Lesekonto in LLDAP wie das von vaultwarden (Owner 2026-12-11 „Homes darf sehen, ob deine Fotos-, Tresor- und Signal-Apps angemeldet sind“): immich-check liest nur Login und Adresse, um eine Immich-Sitzung der Handy-App ihrem Login zuzuordnen; kein Schreibrecht, keine Gruppe, keine Passwörter. Im Status steht nur Login und Tag (DATA.md, Fluss 40) |
| `secret bote BOTE_LDAP_PASSWORD` | ein Lesekonto in LLDAP wie die von vaultwarden und jellyfin: der Bote liest nur, wer in der Gruppe admins ist, damit nur Admins Aufträge anlegen; kein Schreibrecht, keine Passwörter |
| `secret werkstatt MODELLTEST_KEY` | der Schlüssel der App modelltest (laib-apps, Port 18741, nicht im WLAN, nie über Caddy), dort erzeugt, nur die Werkstatt (dev) leiht ihn: er öffnet nur POST /api/lauf und /api/fortschritt, also Ergebnisse des Modelltests ablegen; keine Familiendaten, nichts an der Box, nichts an Laib. Die Seiten der App antworten nur mit dem Proxy-Geheimnis der Route (Authelia, admins) (DATA.md, modelltest) |
| `secret werkstatt SPIELHALLE_KEY` | der Schlüssel der App spielhalle (laib-apps, Port 18742, nicht im WLAN, nie über Caddy), dort erzeugt, nur die Werkstatt (dev) leiht ihn wie MODELLTEST_KEY: er öffnet nur POST /api/spiel, also ein bewertetes Spiel des Modelltests ablegen; keine Familiendaten, nichts an der Box, nichts an Laib. Die Seiten antworten nur mit dem Proxy-Geheimnis der Route (Authelia, family); ein Spiel läuft abgeschirmt ohne Netz (CSP sandbox, connect-src 'none') (DATA.md, spielhalle) |
| `secret bote WERKSTATT_SITZUNGEN_TOKEN` | der Schlüssel der Tür zu den Claude-Sitzungen (werkstatt-sitzungen dienen, Port 8792, nicht im WLAN, laib#1421), in der Werkstatt erzeugt, nur der Bote leiht ihn: Zustand aller Sitzungen, die letzten Zeilen eines Fensters geschwärzt, Neustart genau einer erwarteten Sitzung; nichts an der Box, nichts an Laib, keine Eingabe in ein Fenster. Wer fragen darf, entscheidet das Plugin laib-werkstatt-sitzung im Code: nur Admins, nur im direkten Signal-Chat (DATA.md Zeile 38) |
| `secret homes WERKSTATT_ANMELDUNG_TOKEN` | der Schlüssel der Tür der Werkstatt für die Claude-Anmeldung (laib#1561, Port 8792, nicht im WLAN), in der Werkstatt erzeugt, nur Homes leiht ihn: er öffnet nur /anmeldung (Stand, eine Anmeldung starten, ihren Code eingeben), nie /sitzungen; Homes zeigt die Karte nur Admins. Übernommen wird nur eine Anmeldung desselben Claude-Kontos; nichts an der Box, nichts an Laib (DATA.md Zeile 42, oben unter Agenten) |
| `secret werkstatt PRUEFER_PASSWORD` | das Passwort des Prüfkontos pruefer (laib#1577, Owner 2026-12-14 Option A): in auth erzeugt, ein Konto in family ohne eigene Daten, das es nur gibt, solange der Besitzer PRUEFER an freigegeben hat; nur die Werkstatt (dev, Datei 0600) leiht es, kein Arbeiter, nie gedruckt. Damit meldet sich laib-app look --login an und sieht nur die Seiten der Familie hinter der einfachen Anmeldung (Homes, apps.<domain>/<name>/), was jedes Familienmitglied sieht; nie eine Admin-Seite, nie zwei Faktoren; kein Samba-Konto. Ein Arbeiter bekommt über dev's Vermittler nur Bild und Zeilen (DATA.md, Zeile 43) |
| `secret werkstatt BOTE_NOTIFY_TOKEN` | derselbe Schlüssel, den Homes, Home Assistant und laib-notify schon leihen (laib#1560): die Werkstatt sagt dem Besitzer (notify.person) drei Tage und einen Tag vorher, dass ihre Claude-Anmeldung abläuft, mit Datum und dem Weg in Homes; nie ein Schlüssel, nie der Anmelde-Link (DATA.md Zeile 42) |
| `secret archiv PAPERLESS_MAIL_PASSWORD` | derselbe Schlüssel wie zuvor, nicht breiter (laib#1549, Owner 2026-12-11): das Archiv einer Person las das Dokumenten-Postfach schon mit dessen Passwort, als Kopie DOKUMENTE_MAIL_PASSWORD_<PERSON>; jetzt liest es das von Paperless selbst (shared: true), nur wo der Besitzer DOKUMENTE_MAIL_HOST in der Instanz dieser Person setzt. Das Archiv liest nur Post an <person>+doc@, nur lesend (DATA.md Fluss 24 und 41) |
| `secret homes RUNDGANG_HOMES_TOKEN` | der Schlüssel des Rundgangs (laib-apps rundgang, Owner 2026-12-19: „… nichts Echtes, was geschaltet werden kann“), dort erzeugt, nur Homes leiht ihn, um ihn zu prüfen: er öffnet nur Homes' /intern/rundgang auf Homes' eigenem Port (nicht im WLAN, über Caddy abgewiesen): das Haus, wie die Familie es auf der Hauskarte sieht (Geräte, Zustand, Plätze, Möbel der Probe, Raumfotos) und ein Tippen nach der Regel der Familienseiten für die im Rundgang angemeldete Person (nie ein Schloss, Tor oder eine Tür, nie was HA versteckt), im Journal unter ihr; nichts an Laib (DATA.md Fluss 46) |
| `bindung homes homes.container Capability DAC_OVERRIDE` | enger, nicht breiter: bisher lief Homes mit allen elf Rechten, die podman einem Container von selbst gibt (dieses war eines davon), jetzt bleibt nur dieses. Homes braucht es, um eine Notiz zu ändern, die ein anderes Programm geschrieben hat und die deshalb einem anderen Nutzer gehört; es gilt nur im Container und nur für die Ordner, die er eingehängt hat |
| `route music-assistant musik` | weiter nur im Heimnetz, von außen „Nur zu Hause“ (Owner 2026-12-26, die Party-Ansicht auf dem Fernseher: „das möchte ich unbedingt probieren“): der Fernseher und ein Gast mit dem QR-Code kommen an Authelia nicht vorbei, deshalb prüft Music Assistant selbst. Ohne Anmeldung über Home Assistant oder einen Code der Party nennt es nur Version, Namen und Adressen des Servers, seine API-Anleitung und ein Cover, dessen 64-stellige Kennung man kennt; alles andere lehnt es ab; denselben Weg gibt es zu Hause schon immer ohne Authelia (Port 8095). Gäste kommen nur hinein, solange der Besitzer PARTY an hat, mit einem Konto, das nur liest und Lieder dazustellt (DATA.md Zeile 51); aus wirft sie hinaus. Mit TV_BILD an steht der Code immer auf dem Fernseher, wenn dort Musik läuft (Owner 2026-12-27); er gilt acht Stunden, der Zugang eines Gastes einen Tag, beides wird nie verlängert. Der Fernzugang von Music Assistant bleibt aus |
