# scan — Dokumente: paper stacks into Paperless, contracts and invoices read (#568, ADR 0028)

The program is **Dokumente** (`mdopp/dokumente`, image
`ghcr.io/mdopp/dokumente`), its own repo with its own CI and tests; its
README's section „The contract with laib's template“ is what this template
fulfils. This template is the box's part: the scanner, the folders, the
model through the lease, the secrets, laib-notify's eingang. The service
keeps the name `scan`, so its state, values and history carry over; what
follows describes what the program does, its source is in that repo.

A stack of paper goes in; the documents in it come out in Paperless, each
on its own, blank pages gone, titled `JJJJ-MM-TT Absender - Titel`. One
stack at a time, and exactly one closing message per stack.

## Two ways in

**A — the inbox folder (default, no device control).** A scanner that scans
to a network folder writes to `\\<box>\data\scan-eingang` (Samba, the
file-share; it must speak SMB3 with encryption). One file is one stack: PDF, a multi-page TIFF, JPG or PNG. It
is taken once its size held still for 15 s and it carries no temporary
ending (`.part`, `.tmp`, `~`, a leading dot). A subfolder names the person
the message goes to: `scan-eingang/mama/…` (not a login: such a folder is
hidden in the common share). The file moves into the
stack's archive at once; nothing stays in the inbox. A PDF's own text layer
is used as it is, and its documents are cut from the original's pages.

**B — a SANE scanner on the network or the box's USB (optional, `SCANNER` set).** `laib scan start`
(Homes's „Stapel scannen“, the Bote, the CLI) scans the feeder, duplex as
`SCAN_DUPLEX` says, over the fixed `SCAN_AREA`. The WF-3540 needs
`210x297`; SANE's default 215.9×297.18 jams it. Only "out of documents" in
scanimage's whole output is a clean end. Any other stop is a pause: the
pages scanned stay, the state is `wartet-auf-rest`, and the person hears
which sheet to start the rest from. `weiter` scans on from that sheet (a
half-scanned sheet is dropped and scanned again), `abschliessen` files what
is there, `verwerfen` drops it. A reminder after 30 minutes; dropped after
a day, with a message. The device's own scan button is not used: the
WF-3540's never reaches SANE.

The feeder's options follow the device's backend (#801): epson2 and the
rest take `--source "Automatic Document Feeder" --adf-mode Duplex|Simplex
--auto-eject=yes`; fujitsu takes `--source "ADF Duplex"|"ADF Front"` and
fails on the other two. A fujitsu page defaults to Letter, so
`--page-width`/`--page-height` carry `SCAN_AREA` before `-x`/`-y`, or the
area is cut to 279 mm.

**A scanner on the box's USB (#801).** `scan.container` passes
`/dev/bus/usb` whole: libusb opens `/dev/bus/usb/<bus>/<device>` as sysfs
names it, and both numbers change when the scanner is switched on again,
so neither one node nor a symlink to it would do. A USB node is root's
0664; the box's udev rule (`99-laib-scanner.rules`, written by
`install-box.sh` on every install, vendor and product matched) makes the
scanner's node core's, which the rootless container opens; every other
node stays root's. podman passes the nodes there are when the container
starts: when sysfs shows a USB device whose node the container lacks
(the scanner switched on later), the idle service writes „neu
eingeschaltet …“ and exits, `Restart=` brings it back with the node, and
an order that came in meanwhile waits in `auftrag/`. Once per set of
missing nodes, so a node podman cannot pass is no restart loop.
`SCANNER` is the backend alone (`fujitsu`), which opens its first device;
`fujitsu:libusb:001:005` would be wrong after the next power cycle. A new
model of scanner needs its vendor and product in the rule.

## One way through

1. Each page: Tesseract's orientation (turned at confidence ≥ 2), OCR `deu`,
   brightness. Blank is bright with fewer than 4 words, or a back page whose
   front shows through: mirrored, the OCR reads clearly more. A page whose
   Code 128 or QR code reads exactly `PATCH T` (Paperless-ngx' default
   `CONSUMER_BARCODE_STRING`; Homes prints these sheets) is a separator, never
   blank (libzbar, after the turn, before the blank check, #814).
2. A stack with a separator: the documents are the runs between separators,
   the separators and blank pages dropped, after a face-up stack was turned
   round (#808). The model only names each run (kind, sender, date, title);
   one it cannot name is filed as „Dokument“, still split. `plan.json` lists
   the separators' pages under `trennblaetter`; the closing message adds
   „3 Trennblätter erkannt.“ A stack without one goes on to step 3.
3. The household model (`MODEL_NAME`, through the lease's proxy, JSON,
   temperature 0.1) marks for each page whether a new document starts, and
   names each document's kind, sender, date and title. Documents are the runs
   from one start to the next, never page groups the model makes up. A page
   the model calls blank goes only when it is bright. While the card is lent
   to another mode the service waits up to 30 minutes. A model that fails or
   answers nonsense gives one document "Stapel unsortiert": nothing is lost.
   Above 40 pages the stack goes in overlapping windows of 30.
4. One PDF per document into Paperless' consume folder,
   `<consume>/<SCAN_TAG>/` (the folder is the tag), staged as `._scan-*.part`
   and renamed whole. A name taken gets ` (2)`.
4. The closing message through bote-notify, to the order's person, else the
   inbox subfolder's, else `SCAN_NOTIFY`, else box.yml `notify.person`:
   **FERTIG** („Scan fertig: 20 Blatt, 38 Seiten, 9 leer entfernt, 7 Dokumente
   in Paperless (Tag Stapel): …“), **WARTET**, **ABGEBROCHEN** („nichts
   abgelegt“) or **FEHLER**, also after a restart mid-stack, saying what is in
   Paperless already.

## The interface

**Orders** — `laib scan <action>` (MCP `laib_scan`, tier propose: the homes
hand by its verbs, the Bote by its ceiling) writes one JSON file into
`${DATA_DIR}/scan/auftrag/`: `{"aktion", "stapel", "person", "von", "at"}`.
Actions: `start`, `weiter`, `abschliessen`, `verwerfen`, `redo` (with
`stapel`), and for the setup `suchen`, `pruefen`, `probe` (#571). The
service takes them within seconds; one that does not fit the state (weiter
with nothing waiting) is logged and dropped.

`laib scan einrichten [--geraet <sane-gerät>]` writes no order: it is a
proposal. Without the scan service it adds the template with that scanner
(class human: the owner approves); with it, it sets `SCANNER` in its
values, a value change the box's dial decides like any other (`values:
auto` applies it and rolls back on red). A device name with a quote, a
newline, `%` or `$` is refused.

**Status** — `${DATA_DIR}/scan/laib-status.json`, written on every change,
read by `laib status`, `laib diag`, `laib scan status` and Homes:

```json
{
  "at": "2026-10-22T10:15:00Z",
  "detail": "Der Scanner hat bei Blatt 6 abgebrochen (…)",
  "zustand": "bereit | scannt | wartet-auf-rest | trennt | legt-ab | fertig | fehler",
  "seite": 12,
  "blatt": 6,
  "grund": "sane_start: Error during device I/O",
  "scanner": true,
  "eingang": "scan-eingang",
  "stapel": "2026-10-22T10-12-40",
  "person": "mama",
  "findings": [{"severity": "gelb", "detail": "…", "fix": "laib scan redo --stapel …"}],
  "letzte": [{"stapel": "…", "ende": "fertig | abgebrochen | fehler", "quelle": "scanner | ordner",
              "datei": "Scan_0001.pdf", "at": "…", "seiten": 38, "leer": 9, "meldung": "…",
              "dokumente": [{"titel": "2023-05-01 Mosel - Rechnung", "datei": "2023-05-01 Mosel - Rechnung.pdf"}]}]
}
```

`suche` is the last search, `{"zustand": "läuft | fertig | fehler", "at",
"detail", "gefragt", "einzelheiten"?, "funde": [{"geraet":
"epson2:net:192.168.178.87", "name": "Epson PID 0899 flatbed scanner"}]}`;
a `geraet` goes into `einrichten --geraet` as it is. A USB find is its
backend alone (`fujitsu`) while it is the only device of that backend, else
SANE's numbered name. `gefragt` is how many
LAN neighbours the search asked directly (#589). `pruefung` is the last
check, `{"geraet", "ok", "at", "detail", "einzelheiten"?, "probe"?}`: on
the first start with a new `SCANNER`, on `pruefen` (the device opened,
nothing scanned) and on `probe` (one sheet from the feeder, read, never
filed). Both stay in every status until the next search or check.

`detail` is always a German sentence for the family („Der Scanner unter
192.168.178.87 antwortet nicht – ist er an?“); the raw words of SANE, of a
socket or of a tool go only into `einzelheiten` (#589, #588), also on a
stack in `letzte` that failed before its first sheet.

`seite` is set while `scannt` (the page being scanned), `blatt` and `grund`
while `wartet-auf-rest` (the sheet to put the rest in from, the scanner's
reason). `fertig` and `fehler` are the last stack's end; a new stack may
start from them as from `bereit`. `scanner: false` means no way B: Homes
shows no „Stapel scannen“. `letzte` holds the last ten stacks, newest first;
a document's `datei` is its original file name in Paperless.

**Archive** — `${DATA_DIR}/scan/<stapel>/`: `original.<ext>` or `roh/`
(the scanner's pages in scan order), `seiten/` (turned), `plan.json` (each
page's verdict, the documents), `log.txt`, `stapel.json`. Not backed up;
gone after `SCAN_KEEP_DAYS`. `laib scan redo --stapel <stapel>` splits and
files it again (Paperless refuses a document it holds already).

## The scanner in Home Assistant (homes ADR 0004 §6)

The scanner is an ordinary device in Home Assistant, for automations,
voice and dashboards: `scan-mqtt.container` runs `scan-mqtt.py` (the
standard library in a stock Python image) beside Dokumente and announces
it by **MQTT discovery** on the box's Mosquitto. Home Assistant's MQTT
integration (set up by hand once, discovery on, prefix `homeassistant`)
picks it up by itself.

| Entity | `unique_id` | What |
|---|---|---|
| button „Scannen – Haushalt“ | `laib-scan-haushalt` | `laib scan start`: the stack is the household's |
| sensor „Zustand“ (`enum`) | `laib-scan-zustand` | `bereit`, `scannt`, `wartet`, `fertig`, `fehler` |

Both on one device „Scanner“ (`identifiers: [laib-scan]`). Home Assistant
names the entities after the device and the entity, so they come up as
`button.scanner_scannen_haushalt` and `sensor.scanner_zustand` unless
someone renames them; Homes finds them by `unique_id`.

**No button per person** (the owner on laib#1287, 2026-11-27). HA has no
permission per entity and an MQTT press carries no user, so every HA user
could press another person's button and file their papers into that
person's Paperless. „Für mich“ stays where the person is known: Homes'
Scannen („Für mich“, `laib scan start --person … --fuer person`) and a tag
at the scanner, which acts for the person who touched it (homes ADR 0004
§4, §8). A box that ran the first build loses its person buttons on the
bridge's next connect (below).

- **A press** (`laib/scan/befehl`, payload `haushalt`) writes the order
  `laib scan start` writes for the household (haushalt/scan.go): one JSON
  file in `auftrag/`, written whole and renamed, no `fuer`, no person,
  `"von": "home-assistant"`. The scan service decides as for every order (a
  stack still waiting for its rest, no scanner: refused), and its messages
  go to `SCAN_NOTIFY`, else `notify.person`. Any other payload (a person's
  `person:<login>` from the first build included), a retained one (it would
  start a stack on every reconnect) and a second press within 3 s start
  nothing. Laib's journal does not see a press (it is no `laib` call); the
  scan service's log and HA's logbook do.
- **The state** (`laib/scan/zustand`, retained, JSON): the status file's
  `zustand` mapped — `scannt`, `trennt` and `legt-ab` are `scannt`,
  `wartet-auf-rest` is `wartet` — the raw one as `roh`, and `seite` /
  `blatt`. Never `detail` (a finished stack's sentence names documents) nor
  who started the stack: every HA user sees an entity's attributes. A state
  the bridge does not know is HA's „unbekannt“.
- **Availability** (`laib/scan/verfuegbar`): `online` while the bridge is
  connected and a scanner is set up; the connection's will and a stop
  publish `offline`, retained, so HA shows „nicht verfügbar“ and keeps
  the device. A restart never removes it (its device id, which an
  automation may name, would change).
- **Removed cleanly.** Every config is retained, and cleared (an empty
  retained message, which makes HA remove the entity, and the device with
  its last one) when it is no longer wanted: both when the status says
  `scanner: false` (`SCANNER` emptied). On every connect the bridge also
  clears whatever an earlier run left under its node (the first build's
  person buttons). A status file that cannot be read changes nothing.
  **Not covered: removing the scan service itself.** Laib runs no hook on
  a removal, so the device stays in HA as „nicht verfügbar“ until someone
  presses „Löschen“ on its device page in HA (which clears the retained
  configs) — or `SCANNER` is emptied before the service goes.
- **The login.** Mosquitto's post-deploy keeps a second broker user,
  `scan`, and mints its password into `SCAN_MQTT_PASSWORD` (handed back,
  so scan applies again with it), as Home Assistant mints Homes's token.
  Without Mosquitto it is empty and the bridge says so in its log and
  idles. The broker has no ACL: like every MQTT login on the box, `scan`
  could publish to any topic (docs/DATA.md, #1286).
- **Who may press:** every Home Assistant user; the stack is the
  household's, as from Homes' „Für den Haushalt“.
- Not on the host network: Mosquitto's 1883 is published beyond loopback,
  so the unit reaches it at `host.containers.internal` (`MQTT_HOST`). It
  mounts only the scan service's folder (the status file, `auftrag/`).

## Values

| Value | Default | |
|---|---|---|
| `SCANNER` | empty | a SANE device, `epson2:net:192.168.178.87`, or a USB scanner's backend, `fujitsu`; `<backend>:net:<host>` is added to the backend's config at start. Empty: only the inbox |
| `SCAN_DPI` | 300 | |
| `SCAN_MODE` | Gray | or Color |
| `SCAN_AREA` | 210x297 | mm |
| `SCAN_DUPLEX` | true | |
| `SCAN_BACK_FIRST` | true | duplex: the WF-3540 delivers each sheet's back first; a Fujitsu fi its front first, `false` |
| `SCAN_TAG` | Stapel | the Paperless tag |
| `SCAN_NOTIFY` | empty | a person from box.yml `people`; empty: `notify.person` |
| `SCAN_KEEP_DAYS` | 14 | |
| `MODEL_NAME` | qwen3.6-35b-a3b | the household model |
| `MQTT_IMAGE` | python:3.13-alpine | scan-mqtt's image (the standard library only) |
| `MQTT_HOST` | host.containers.internal | Mosquitto, from scan-mqtt's container |

No secret of its own: bote-notify's bearer (`BOTE_NOTIFY_TOKEN`, generated by
`laib add bote`), the model key (`MODEL_KEY`), Paperless' token
(`PAPERLESS_TOKEN`, minted by paperless' post-deploy), the hook's token
(`DOKUMENTE_WEBHOOK_TOKEN`, generated by paperless), Homes's Haushalt
bearer (`HOMES_HAUSHALT_TOKEN`) and scan-mqtt's broker login
(`SCAN_MQTT_PASSWORD`, minted by mosquitto's post-deploy) arrive in the environment as podman secrets,
never on argv.

## Setting it up

From Homes (haus#77): „Scannen einrichten“ proposes the service; „Scanner
suchen“ lists what the network and the box's USB answer, „Diesen einrichten“ (or a device
typed by hand, `epson2:net:<ip>`) sets it, the check follows by itself,
„Probeseite“ scans one sheet. The search finds epson2 devices (with `net
autodiscovery`, which the service adds) and eSCL/AirScan devices
(sane-airscan), and then asks the LAN's neighbours directly (#589): the
host's neighbour table (`/proc/net/arp`, the host's own, as `laib net
geraete` reads it; complete IPv4 entries on the default route's
interface), after one UDP knock on the discard port of each address of
their /24, as `laib net geraete --wecken` does. Each neighbour is asked on
two ports only, TCP 1865 (epson2: a find `epson2:net:<ip>`) and eSCL
(`/eSCL/ScannerCapabilities` on 80, then 443: `escl:http://<ip>:80`, the
SANE escl backend's name, or sane-airscan's device when it lists that
address), in parallel, 1.5 s per knock and 3 s all told after a 1.5 s
wake. A device asleep through the knock, or outside that /24, is not found:
type it by hand.

The check knocks on the device's port first (1865 for `epson2:net:`, the
URL's for `escl:`; an `airscan:` name carries no address and goes straight
to SANE): no answer is „antwortet nicht – ist er an?“, and SANE is not
asked.
A scanner that scans to a folder is set up in its own web menu: the share
`\\<box>\data`, the folder `scan-eingang`, a family member's Samba account.

By hand: `laib add scan SCANNER=<gerät>`.
The service runs on the host network (the scanner on the LAN, the lease's
proxy and bote-notify on loopback), so box.yml `hostNetwork` must list
`scan`; `laib add scan` proposes it, and the owner approves. The SANE
scanner needs a fixed address on the LAN. The image is
`ghcr.io/mdopp/dokumente` (`DOKUMENTE_IMAGE`), built by that repo on every
push to main; laib-images pulls it nightly. Until ADR 0028 it was
`ghcr.io/mdopp/laib-scan` from `scan/` in this repo, which is gone: a box
keeps its `SCAN_IMAGE` value, unused, and gets `DOKUMENTE_IMAGE` with the
template update (a value a box has is never changed, #215).

## Contracts and invoices (ADR 0028)

The same container reads contracts and invoices, which until ADR 0028 was
`paperless-vertraege.timer` inside Paperless' container: their fields from
the text (only the empty ones), the notice reminders in Homes's Haushalt and,
on the day, a message for the owner, the household's people kept off the
documents as senders, the senders into the family address book. What it
does in detail is Dokumente's README (`vertraege/`).

- **Paperless' API** at `PAPERLESS_URL` (`127.0.0.1:8000`, the host
  network) with `PAPERLESS_TOKEN`, the token of Paperless' user
  `dokumente`: paperless' post-deploy makes that user, with the rights to
  see and change documents (tags, notes, custom field values,
  correspondent), make tags and read the names it needs, never an
  administrator, and mints its token into this secret. Without it the
  status says „Dokumente hat keinen Zugang zu Paperless“ and nothing is
  read.
- **When.** Paperless' workflow „Dokument hinzugefügt“ (made by paperless'
  post-deploy) posts to `http://host.containers.internal:8720/hook` with
  `X-Dokumente-Token: DOKUMENTE_WEBHOOK_TOKEN`; a run starts once the hooks
  of a stack are quiet, and hourly anyway. Port 8720 has Homes's 8650's
  shape: reachable from the pods through `host.containers.internal`,
  dropped on the LAN (`ports: lan: false`), no route through Caddy.
- **Messages** go into laib-notify's eingang
  (`/mnt/data/laib/notify/eingang`, mounted at `/meldungen`), one
  `dokumente-*.json` per reminder, which laib-notify tells the owner.
- **The record** `laib-vertraege.json` lies in `${DATA_DIR}/dokumente`
  (backed up, mounted at `/dokumente`, `VERTRAEGE_FILE`), not in the scan's
  transient `/data`; paperless' post-deploy copied it once from Paperless'
  data folder when the helper moved.
- **Values** `VERTRAG_ARTEN`, `VERTRAG_VORLAUF_TAGE`, `RECHNUNG_ARTEN`,
  `HAUSHALT_NAMEN` moved from paperless' values to these; one the owner
  changed there is set here again by hand.

## Accepted when

1. A multi-page PDF in `\\<box>\data\scan-eingang` → its documents in
   Paperless and the FERTIG message.
2. A stack of ~20 sheets on the WF-3540, one stop rescued with `weiter` →
   FERTIG. At least 90 % of the documents split right, no blank page in
   Paperless.
3. „Scannen – Haushalt“ pressed in Home Assistant → a stack scanned and
   the FERTIG message; the sensor „Zustand“ goes bereit → scannt → fertig.
