# ADR 0022 — The app is a widget client; messages go through the person's chat; nothing old is carried

Applies when you are about to add a feature to the Android app, a path to
Haus's `/napi`, a notification of any kind ("Waschmaschine fertig", an
approval, a reminder), or a compatibility shim for the Solaris app.

- **Status:** Accepted, 2026-10-14. Amended 2026-12-03: the phone measures
  for the Werkstatt, after its person's yes (below; homes ADR 0006).
- **Deciders:** the owner (mdopp):
  - "Muss die Solaris app das überhaupt noch machen? … Sondiere das Mal!"
  - "Alles neu! Keine rückwärts Kompatibilität!"
  - "Ich mag meine Widgets." (after the comparison with the Home Assistant app)
  - Option 1 for keeping widgets current: "Ich will das Telefon nicht zumüllen."

## Context

The Solaris app (`solaris-android`, about 14,000 lines of Kotlin) wraps
Solaris's PWA as a TWA. It carries native widgets, a foreground realtime
service with notices, catch-up, a 4-minute poll and approvals, plus
diagnostics. Most of its jobs now have a better home:

- **Conversation:** the Bote talks with people on Signal, Matrix, Telegram,
  Discord and more (Hermes' gateway, ADR 0016).
- **Approvals:** the chat tells the admin of a new proposal in one line
  with the Inbox link; the Inbox decides (ADR 0012, #778).
- **Pages:** Haus's pages run in any browser (haus#22, haus#24).

What only the app does well is the widgets. The Home Assistant app's
widgets are plainer:

- one entity, a button, a media player, or a picture refreshed hourly;
- a template as text;
- a to-do list;
- no graphs, no lists of entities;
- a 30-minute refresh unless given notification access.

Hermes delivers to any of its platforms with `send_message`. That is
deliberately not a model tool. It is reachable through `hermes send` and
its stdio MCP server, both of which use Hermes' own per-platform senders.

## Decision

1. **The app is a widget client, built new.** It is a new app (new
   package id, new scheme, new token prefix, no Solaris names). It holds
   the home-screen widgets (devices, energy, camera, active devices, the
   household's tools) and pairing. It has no TWA or PWA shell, no
   approvals, no notices and no diagnostics. The widget code comes over
   from the old app, and so does the live mechanism (§2, amended);
   everything else stays behind.

2. **Widgets stay current through one lean live stream, only while the
   screen is on.**
   - Haus sends state changes (`card_state`) for the entities the device
     watches.
   - There are no notices, no catch-up and no polling with the screen off.
     On screen-on the app reconnects and resyncs.
   - No other app is needed on the phone.
   - UnifiedPush/ntfy was weighed and set aside: it would need an extra
     app on every phone.

   *(Amended 2026-10-14, haus-android#176.)*
   - **Where the stream lives:** the stream runs in one foreground service,
     as the Solaris app's did. It is of type `specialUse` and has a silent,
     low-importance "Live-Widgets" notification.
   - **Why not without a service:** a widget-only app without a foreground
     component is cached on Android 14+ and never hears screen-on, so the
     plan above did not hold.
   - **What the service does:**
     - It holds the connection only while the screen is on.
     - With the screen off it drops the connection.
     - On screen-on it resyncs every widget.
   - **Still forbidden:** a poll with the screen off, `updatePeriodMillis`,
     notices, catch-up and `dataSync`. Android 15 caps `dataSync` at
     6 h a day.
   - **On and off:** it is on once paired, and the app has a switch to
     turn it off.
   - **The owner's words:** "Solaris Android war da schon besser. Die
     gleiche Qualität bitte!" The service keeps only the old app's live
     mechanism; nothing else of its realtime package comes over.

   *(Amended 2026-11-03, haus-android#206, haus#218: the Haus account.)*
   - **What:** the household's shared contacts, calendars and reminders
     live in a real Android account „Haus“ on each family member's phone
     (AccountManager, one sync adapter each for ContactsContract and
     CalendarContract), so the dialer, WhatsApp, mail and the calendar
     app use them. Reminders are entries with an alarm in the phone's
     calendar, not a widget.
   - **The owner's words:** „Was wir jetzt aufs Handy bringen wollen sind
     gemeinsame Daten des Hauses.“ „Ich möchte sie ja auch zum
     Telefonieren, für WhatsApp, für E-Mails usw. nutzen.“
   - **Source:** Haus's `/napi/gemeinsam/kontakte` (vCard) and
     `/napi/gemeinsam/kalender` (iCalendar), with the device token. Shared
     is what lives in Haus's own Radicale home; a person's own calendars
     and contacts are not sent.
   - **When:** Android's SyncManager runs the adapters — when a switch is
     turned on, on „Jetzt abgleichen“, and hourly. That hourly sync is
     the one exception to "no poll with the screen off": a reminder must
     reach the phone before it is due. It is Android's own, batched with
     the other accounts' syncs; Haus's ETag makes an unchanged state a
     304. The app adds no job, alarm or worker of its own.
   - **Direction:** read only on the phone; edits happen in Haus. A
     person's own contacts and calendars keep going the other way, phone
     → archive (ADR 0029), and the Haus account's entries never join them.

3. **Messages to people go through the person's chat channel, not the
   app.**
   - A message is addressed to a **person**. It goes out on that person's
     channel (Signal, Matrix, Telegram, …), from the Bote, so the person
     can answer it.
   - A small service in the Bote's pod, built on the Hermes image,
     accepts a message for a person over HTTP with a token. It resolves
     the person's target from the state and delivers it with Hermes' own
     sender (`hermes send`).
   - Home Assistant automations call it.
   - People create those automations by voice or chat with the Bote's
     `automat` tool (draft, plain-words summary, a confirmation code, then
     Home Assistant).
   - People and their channels are declared once, in `box.yml`. A Matrix
     target is a room, the person's direct chat with the Bote (`!…:server`):
     Hermes' sender posts into a room and opens no direct chat for a user
     id (#189).

4. **Nothing old is carried (ADR 0010, sharpened).** These go, with no
   end condition and no compatibility period:
   - Haus's Solaris bridge;
   - the old app's names (`cloud.dopp.solaris`, `sol_device_`,
     `/napi/servicebay`);
   - the old app itself.

   Phones pair again with the new app. ADR 0021's legacy rows for Solaris
   and the app end here.

## Consequences

- Haus loses `internal/legacy`, the bridge and `SOLARIS_URL`. Its `/napi`
  becomes the new app's API: the Box keys, the house paths, the tool rows,
  camera, upload, the events stream and persona.
- The Solaris notification slice of haus#10 is not built. Neither is the
  name switch of haus#17.
- `solaris-android` is superseded; the new app is its successor. Whether
  it lives in a renamed repo or a new one is the owner's call (#30).
- `box.yml` gets the household's people and their channels. The Bote's
  `chatPersonas` keep mapping a number to a persona.
- The first real proof is Phase 2 on the NUC:
  - a sentence to the Bote becomes an automation;
  - the automation fires;
  - the message arrives on the person's channel.

  Until then the delivery path is proven in tests only.

## Amendment 2026-12-03 — the phone measures for the Werkstatt

The owner, 2026-12-03: „Baue es, aber nicht nur auf die Box, sondern auch
das Internet.“ A printer hunt failed for hours that day because the
Werkstatt saw the LAN only from the box, never from the phone that could
not print. The app gets one diagnostic, and only this one
(homes ADR 0006):

1. **`laib messen <person-oder-geraet> <art> [<ziel>]`**, a door verb of
   tier `read` that laib-haushalt serves (ADR 0026), asks one phone for
   one measurement from a fixed list: `ping`, `tcp` (with `--tls` the
   certificate), `dns`, `mdns`, `http` (GET or `--kopf` HEAD), `ipp`
   (Get-Printer-Attributes), `netinfo`. Targets are the LAN, the box's
   own names and the Internet; one target and one port per measurement,
   at most 30 per 10 minutes per phone, no request body, no credentials,
   a redirect only to http(s), a body back only from the LAN.
2. **Only `claude` and `human` ask.** laib-haushalt refuses every other
   hand by name, although the tier is `read`: what a person's phone sees
   is hers, not the box's.
3. **The person decides on her phone, every time:** „Die Werkstatt
   möchte vom Telefon aus prüfen: … · Erlauben / Ablehnen“, with „Für
   10 Minuten alle Messungen erlauben“ kept on the phone only. The result
   is shown to her too. Nothing is measured without that yes, and an app
   that does not run (screen off: no stream, §2) hears nothing; the
   request expires and Laib says so.
4. **It changes this ADR's shape by one notification and nothing else:**
   the consent question and its result are the app's fourth
   notification (channel `messung`); no service, job, alarm, poll or
   wakelock is added, and the request arrives on the live stream that
   already runs while the screen is on. „No diagnostics“ above stays the
   rule for everything else.

What leaves the phone is the result only (`docs/DATA.md` flow 36).
Homes keeps it in `messungen.json` for the admins' Box page; Laib's
journal keeps the request and its one-line outcome, never a body.

**Note 2026-12-05** (laib#1359, owner 2026-12-04 „Laib muss sicher und
stabil sein“): `laib messen` is gone from Laib. The Werkstatt asks Homes'
`/intern/messen` itself with its own key (`werkstatt messen`, same
arguments and answers); points 2 to 4 hold unchanged, now enforced by
Homes and by which container holds the key: the Werkstatt's dev container
only. Laib's journal no longer keeps the request; Homes' `messungen.json`
does (ADR 0026, amendment 2026-12-05).
