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
  `ABS_MA_TOKEN` (its user `musicassistant`'s API key), Hörbücher
  play on the speakers. A podcast comes from Homes, as its episode's address. A new key sets the source up again.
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
- **The button „Party“ in Homes** (owner 2026-12-27: „Party über Musik
  Assistent brauchen wir selten“). With `PARTY: "off"`, the normal case, an
  administrator opens the party in the app, at home only, and closes it there;
  forgotten, it ends at 6 in the morning. `music-assistant-party.py` is the
  door (port 8793, `lan: false`, bearer `MA_PARTY_KEY`, lent to Homes): on,
  off, the join link, nothing else of MA's. The end is kept in
  `check/laib-party.json`, so an apply in the middle leaves the party alone.
  With `PARTY: "on"` it is always open and the button only shows the code.
- **The party's picture, and Google's app otherwise** (owner 2026-12-27: „Und
  die direkte Anzeige sonst von Google war doch OK“): `TV_BILD: "on"` (off by
  default). `music-assistant-tv.py` runs beside MA and owns its setting „Use
  Music Assistant Cast App“ of every Cast device.
  - **No party**: every Cast device plays with Google's own receiver app. A
    phone's cast controls name that one, not Music Assistant, and the screen
    shows what Google's app shows. No picture of MA's.
  - **A party** (Homes' button, or `PARTY: "on"`): devices with a screen play
    with MA's receiver app, and its party view comes up where music plays:
    the cover as background, the title, the next songs, the QR code. Music
    that runs already is resumed there once, a short gap. When the party ends
    the picture goes within seconds and the music plays on; the next start is
    in Google's app again.
  - **The code changes by itself.** One lives 8 hours from when it was made
    (`party_duration` in `music-assistant-party.py`), a guest's session 24 hours from joining;
    neither is ever extended, and a restart changes neither: both ends are
    fixed dates in MA's database, checked at every use (read in MA 2.11.2,
    `controllers/webserver/auth.py`: `_exchange_join_code`, `create_token`).
    MA's page asks for the code only when it loads, so the helper opens the
    picture again within seconds of a change.
  - Once per playback: a picture someone closed while it played stays closed
    until the music was off for five minutes. After those five minutes (a
    pause counts) the picture goes, unless somebody else opened another one.
  - The party view chooses its room itself. While it would show another room
    than the TV's, the TV gets MA's „now playing“ of its own player instead:
    cover, title and time, no next songs and **no QR code**.
  - Only a Cast device with a screen that plays by itself. Not groups, pairs
    or speakers, and not a TV that plays by AirPlay or DLNA: opening the
    picture there would cut the music.
  - Seen on a real screen (2026-12-27): the picture comes by itself. Not yet:
    the change of the app when a party opens while music plays.
