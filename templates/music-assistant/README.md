# music-assistant

Music Assistant drives the speakers for Home Assistant Assist (ADR 0015).
`laib.yml` and `post-deploy` say what the hook sets up: onboarding with
Laib's administrator, Jellyfin (account `musicassistant`, the music
libraries only) and Radio Browser as sources, the token for Home
Assistant (#526).

- **The house's radio stations** (#646): every station of the share's
  `radio/*.m3u` (name and logo from `#EXTINF`) and `radio/*.strm` is added
  once through MA's builtin provider and made a favourite, and leaves MA
  when it left the folder: the family changes the list in Homes (owner
  2026-12-25), `music-assistant-sender.py` follows every five minutes. A
  station the family removes in MA stays removed there
  (`check/laib-sender.json`); a stream MA cannot open is named in the log
  and tried again. Die Sender
  aus dem alten Jellyfin-„Radio" spielen so auf den Lautsprechern.
- **Audiobookshelf as a source** (#646): once audiobookshelf hands over
  `ABS_MA_TOKEN` (its user `musicassistant`'s API key), Hörbücher and
  Podcasts play on the speakers. A new key sets the source up again.
- Jellyfin libraries on `/media/podcasts`, `/media/radio` or
  `/media/audiobooks` are not given to MA's Jellyfin account: they are
  not music.
- **The party view** (owner 2026-12-26, a trial): `PARTY: "on"` in
  values.yml opens MA's own party plugin to guests. The screen (menu
  „Party“, on a TV through its button „Dashboard anzeigen“) shows what
  plays, what comes next and a QR code; a guest who scans it looks for
  songs and adds them to the running queue: five at once, then one every
  three minutes, one „Boost“ every 20 minutes, no skipping. post-deploy
  sets this at every apply, so a limit changed in MA's page goes back.
  `PARTY: "off"` (the default) closes it at every apply too, and MA then
  revokes every code and session of its guests.
  - **Only at home.** The code leads to `https://musik.<domain>`, which
    Caddy answers from private addresses alone; MA's remote access stays
    off, Laib never switches it on. Whoever photographs the code can use it
    in the house's Wi-Fi for eight hours, and a guest's session lasts a day,
    unless the party is closed first.
  - **No approval per guest**: everyone with the code shares one account
    `party_guest`, beside Homes' own guests (homes ADR 0007).
  - The route has `auth: none` for this: a guest and the TV cannot pass
    Authelia. Without a login or a code MA answers only its login page and
    API manual, `/info` (version, name, addresses) and a cover whose 64-digit
    id one knows; no music, no names, no control.
  - The TV runs MA's cast app, which Google starts from the internet; that
    app then opens the house's own address. A TV that asks a DNS server of
    its own instead of the house's gets the public address and may be
    refused.
