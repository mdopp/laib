# home-assistant

Home Assistant, Z-Wave JS UI and the Matter server on the host network.
What belongs here from ADR 0015, configured in HA after install: MQTT
for mosquitto. The rest is not clicked together. The Wyoming integrations
for Stimme (Whisper 10300, Piper 10200, openWakeWord 10400 on
`STIMME_HOST`, default `127.0.0.1`; Whisper through stimme-wakes on 10301
when that answers, which counts the wakes and keeps a false one's audio,
#825, else Whisper itself, so a Whisper entry on 10300 from before stays
beside the new one): post-deploy adds an entry for each
server that answers, once, found by host and port in HA's
`.storage/core.config_entries` (the REST API does not show an entry's data,
and HA's Wyoming flow would take a server twice); an entry from before on
one of those ports is kept and reloaded when it had given up (#540). An
Assist pipeline part (speech to text, text to speech, wake word,
conversation agent) whose entity is gone or unavailable is pointed at
Stimme's or Frage's when that one works and speaks the pipeline's
language; a part that works, or a legacy provider, stays the owner's
choice. Nothing is deleted: an entry whose server is gone is the owner's to
delete, and the check names it („… antwortet nicht“). Home Assistant
restarting under the apply (`laib add stimme`) is waited for, at most
`HA_WAIT_SECONDS` (300), and the step runs once more; Wyoming entries still
not set up make post-deploy red after its other steps, never green with a
„NOT set up“ line (#557, #588). The CalDAV
integration for Radicale (#495) and Music Assistant (#526, below) come from
post-deploy too. Frage
as the conversation agent is not clicked together: post-deploy adds Home
Assistant's Ollama integration on `FRAGE_URL` (default
`http://127.0.0.1:8710`, Frage speaks Ollama's `/api/tags` and `/api/chat`)
and its conversation agent "Frage" (model `frage`, no HA tools: HA's own
intents answer commands; its prompt names the devices, #760 below), once Frage answers there (#491). HA 2026.10 has no
built-in integration for an OpenAI server with its own URL; Solaris took the
same path for `conversation.solaris`. Which Assist pipeline uses Frage stays
the owner's choice, unless a pipeline's agent is gone (above); a pipeline
whose agent is Frage gets `prefer_local_intents: true` (ADR 0015, #557):
„Mach Bambi aus“ is HA's intent in about a second, not a web search. Without Frage the hook says so and stays green; `laib
diag` lists „Frage als Gesprächsagent: fehlt“.

**The time.** The prompt's fourth line, `Jetzt: …`, is the house's weekday, date and
time: Frage answers „wie spät ist es“ from it without a search when HA's own sentence
missed it, and knows today's date in every summary.

**A wake nobody meant** (owner 2026-11-14). Frage's prompt has a third line,
`Satellit: …`: HA renders the asking device into it when that device has an
`assist_satellite` entity (`device_entities`), else nothing (typed, or the
phone app's voice, which could hear no tone). Frage judges a sentence from a satellite
(frage/gate.go); when nobody meant it, it answers no words (HA skips the
speech for an empty answer) and calls `assist_satellite.announce` on that
device with `media_id: /local/laib/falsch.wav`, `preannounce: false`, as the
non-admin user `frage` (`FRAGE_HA_TOKEN`, minted here). pre-start writes the
tone, a quiet falling „düü-doow“ of 0.4 s, computed, into `www/laib/`; HA
serves `www/` at `/local/` only when the folder was there at its start.

## The assistant's Assist pipeline (#634)

One Assist pipeline is Laib's, named after the assistant (box.yml
`assistant`, ADR 0030; „Homes“), in German:
Frage with `prefer_local_intents` (HA's own agent while Frage is not
there), Stimme's Whisper and speaking (`tts_voice` empty: the one voice Stimme
speaks with), and a wake word. Post-deploy creates it once Stimme
answers, sets those parts again when they drifted, makes it preferred, and
points every Assist satellite's „Assistent“ select at it (a Voice PE, found
by HA's translation key `pipeline`; a second slot only when it was on a
pipeline that goes). The name comes from `LAIB_ASSISTANT`; the check's unit
carries it (`${ASSISTANT}`), so a new name applies this hook again.

- **Wake word.** box.yml `wakeword:` (ADR 0030, amended 2026-12-04):
  `okay_nabu` („Okay Nabu“, the default), `hey_jarvis` or `hey_mycroft`, the
  models both openWakeWord and the Voice PE's firmware ship; it reaches the hook
  as `LAIB_WAKEWORD` and `LAIB_WAKEWORD_PHRASE`, the check's unit as
  `${WAKEWORD}` and `${WAKEWORD_PHRASE}`, so a new word applies this hook again.
  Built into Stimme's openWakeWord (`wake_word/info`; an id `okay_nabu_v0.1`
  counts as the same); while openWakeWord does not offer it, the one the
  preferred pipeline had, if offered; else none, never a wake word nobody can
  say. A satellite still on the word Laib chose before is moved to the box's
  word, once, where its „Aktivierungswort“ select offers it; another word on a
  device is a person's choice and stays (stimme-names selects the box's word
  once on a device that first offers it); a device without it keeps its own,
  or `VOICE_WAKE_FALLBACK`. Which word Laib chose and the one before it are in
  HA's `.laib-wakeword.json`, written here, read by the check and by
  stimme-names (without the file: „Hey Mycroft“ until 2026-12-04, then „Okay
  Nabu“).
- **End of speech.** `VOICE_VAD` (default `default`; `aggressive` cut sentences at a breath) is every satellite's
  „Sprechpausen-Erkennung“: how much silence ends a sentence — `default`
  0.7 s, `relaxed` 1.25 s, `aggressive` 0.25 s (HA's assist_pipeline/vad.py).
  Empty leaves it as set in HA. Without speech ending, HA records until its
  15 s timeout.
- **The old pipelines.** `VOICE_OLD_PIPELINES` (default `Sol,Solaris`, the
  Solaris era's) and always „Joshua“ (named after the persona before ADR 0030) are deleted once nothing uses them; one that a select still
  shows, or a file under HA's config names by id (its YAML, `.storage`), is
  renamed „… (alt)“ and the hook says who names it.

The check measures it without switching anything: the pipeline is there and
preferred; HA's local intents recognize „Wie spät ist es“ in its language
(`conversation/agent/homeassistant/debug`: recognized, never executed); the
wake word is box.yml wakeword's or the status says which one wakes until then;
each satellite is on the pipeline and none still on the word Laib chose before. One line in the status, e.g. „Sprache:
lokale Befehle aktiv (HassGetCurrentTime in 40 ms) · Weckwort nur am Gerät,
bis okay_nabu da ist“. It does not measure the microphone, the end of
speech or Whisper: a spoken test on the device does.

## The household's printers (owner 2026-11-14)

HA's `ipp` integration finds IPP printers by zeroconf, but a discovery is
an entry only once someone confirms it. `home-assistant-drucker.py` (timer
every 15 minutes, inside HA's container, with `HA_NAMES_TOKEN`: config
flows are admin-only) reads the druck service's `ha-drucker.json` and, for
every printer on it that no ipp entry has yet (by uuid, else host and path;
an ignored one counts as had), confirms its waiting discovery or starts a
flow with its host, port and path. A network printer goes in by its own
name (its ink levels are its own), a printer only the box reaches by the
box's queue (`127.0.0.1:631/printers/<queue>`); the box's re-share of a
network printer is never on the list, so nothing goes in twice. A printer
that does not answer leaves no flow behind, and no entry is ever deleted:
one whose printer is gone for good is the owner's to remove. Without the
druck service it does nothing.

## Radio and music by voice (#933)

The first box result of ADR 0015's five intents was 3 of 5: „Spiele
Einslive“ and „Spiele Musik von Queen“ were not recognized. Home
Assistant's own German media sentences (`HassMediaSearchAndPlay`) without a
named player need the area of the satellite that heard them; the check
sends text without one, and Music Assistant's players have no area in Home
Assistant, so even a satellite's sentence would have found no player there.
pre-start therefore writes Laib's own sentences, a file Laib owns whole,
`custom_sentences/de/laib_medien.yaml`:

- **LaibRadio**: „Spiel(e) [den Sender | das Radio | Radio] <Sender>“, the
  stations being the house's, as Music Assistant takes them from the
  share's `radio/` (#646, the `.strm` names and the `.m3u` `#EXTINF`
  names), each also as it is said: digits as words, apart and joined
  („1LIVE“: „eins live“, „Einslive“), no brackets („Deutschlandfunk“).
  In a file of its own, `laib_sender.yaml`, by `home-assistant-sender.py`:
  its timer looks every five minutes, because the family adds stations in
  Homes and takes them out there (owner 2026-12-25), and has Home
  Assistant read its sentences again when something changed.
- **LaibMusik**: „Spiel(e) Musik | Lieder | Songs | etwas von <Künstler>“,
  the artist a wildcard: Whisper writes an English name as it sounds in
  German („Air“ came as „Er“, and Music Assistant played the first name with
  those letters in it, owner 2026-12-29). So `home-assistant-sender.py` also
  keeps `custom_templates/laib_baender.jinja`: every artist of Music
  Assistant's library under how it sounds, read every five minutes with
  `MA_TOKEN`, and the macro `laib_band` picks the one that sounds like what was
  heard. None does: „Ich finde keine Band, die wie Er klingt.“, and nothing plays.
- **LaibWetter**: „Wie wird das Wetter [heute | morgen]?“, answered from Home
  Assistant's own weather for today and tomorrow. It fires the event
  `homes_zeigen` with the satellite's room, and Homes shows today, tomorrow and
  the week on that room's displays for 15 seconds.

`packages/laib_medien.yaml` answers them with an `intent_script`: Music
Assistant's `play_media` (radio by name, artist by name) on the room's
**standard speaker** first, else Music Assistant's player in the
satellite's area, else the one named like the area
(`media_player.wohnzimmer_2` for the Wohnzimmer), else none, and then the
answer says „Ich finde hier keinen Lautsprecher.“

The standard speaker (owner 2026-11-12) is Home Assistant's label
**„Standard-Lautsprecher“** on a Music Assistant player in the satellite's
area (`label_entities` ∩ Music Assistant's players ∩ `area_entities`).
It lives in Home Assistant, where anyone can see and change it
(ADR 0017): Homes' Geräte page sets it per room for the admins (the label,
made once, moved from the room's other players; a Music Assistant player
with no area gets the room's), and Einstellungen → Bereiche, Labels does
the same by hand. A label on a player Music Assistant does not play is
not taken: `music_assistant.play_media` could not play there. Only the
music moves: the satellite's answer („Ich spiele Einslive.“) and its
timers stay on the satellite. An automation that mutes the speaker while
the satellite listens (a soundbar beside a Voice PE) does not get in the
way: the intent runs after the satellite stopped listening, when such an
automation lifts the mute, and a mute never stops what plays, so even a
late unmute only lets the first second be silent. Not measured: that the
station plays, and that a box's own mute automation lifts on that state. When pre-start
changed either file it leaves `.laib-sentences-changed`; post-deploy then
reloads conversation and intent_script once, or restarts Home Assistant
when intent_script was not set up at its start. The check counts the two
sentences only when Laib's intents take them. What it does not measure: that
the station plays, and on which speaker.

## Volume, podcasts and quiet while listening (#1272)

On the box, 2026-11-19, with the soundbar playing through Music Assistant:
„Lautstärke auf 10 %“ was taken by Home Assistant's own volume intent, which
set three players of the room that were unavailable and not the one that
played; „Spiele die aktuelle Lage der Nation“ matched no sentence; and the
box's own automation muted one named player while the satellite listened.
What was there before: #933's two intents above, and that hand-written
automation in the box's `automations.yaml`. pre-start now renders three
more things into the same two files.

- **LaibLautstaerke**, the volume to a value: „[Stell(e)] [die] Lautstärke
  auf <0–100> [Prozent | %]“, „Mach(e) [es] auf <0–100> Prozent | %“; and by
  a step: „[Mach(e)] [es | die Musik] lauter | leiser“ (ten points),
  „[Die] Lautstärke um <n> [Prozent | %] erhöhen | reduzieren | verringern“.
  It goes to the media players in the area of the satellite that heard it
  whose state is `playing`, never a satellite's own players. A speaker is
  often there twice, as Music Assistant's player and as a cast player: when
  one of Music Assistant's plays, only those are set, so a step counts
  once. Nothing plays: the room's standard speaker, picked as for
  LaibRadio. None: „Ich finde hier keinen Lautsprecher.“ The answer says
  the value, „Lautstärke 25 Prozent.“ (the first player's after a step);
  values are held to 0–100.
- **LaibPodcast**: „Spiel(e) [den] Podcast <Name>“ and „Spiel(e) die | den
  aktuelle(n) | neueste(n) | letzte [Folge [von | vom Podcast]] <Name>“. The
  names are the podcasts the household follows in Homes (owner 2026-12-27:
  „Homes ist unsere neue Podcasts App.“): Homes keeps them, each with the
  address of its newest episode, in `.podcasts.json` in the share's `radio/`,
  and `home-assistant-sender.py` puts them beside the stations in
  `laib_sender.yaml`, by their whole name and by what they are called („Lage
  der Nation - der Politik-Podcast …“ is „Lage der Nation“). Music Assistant
  gets the address, so it is always the newest episode, from its publisher,
  from the start. A podcast nobody follows is no sentence of Laib's.
- **Quiet while listening**: the automation `laib_stumm_beim_zuhoeren` in
  `packages/laib_medien.yaml`. When a satellite goes to `listening`, every
  media player in its area that sounds (`playing`, `on` or `buffering`: a
  soundbar under a TV says `on`; `idle`, `paused` and `off` are left), is not
  muted and is not a satellite's own is muted, each with its own call; when the satellite
  leaves `listening`, or after 20 s, exactly those are unmuted. The players
  are found when it triggers, none is named. The satellites are named: a
  state trigger takes entities, not a domain, so pre-start lists the
  `assist_satellite` entities of Home Assistant's entity registry
  (`.storage/core.entity_registry`, the ones not disabled). **A new
  satellite is in the automation after the next `laib apply
  home-assistant`** (an update of this template is one); until then it
  mutes nothing. No satellite, no automation.

A satellite's own players are those of a device with an `assist_satellite`
entity, and the media players named after that device (a Voice PE's
speaker is there once more as Music Assistant's player, on a device of its
own); a satellite whose device is named like an area has no such twin,
the room's players keep that name.

post-deploy's one reload after a change now also calls `automation.reload`,
with the same restart when Home Assistant does not know the service.
`home-assistant-check` asks „Stelle die Lautstärke auf 20 Prozent“ and
„Spiele den Podcast …“ with one the household follows as text as it does the five: another
intent taking one, or none, is a yellow finding; they are not in the count
of five. Stimme's prompt for Whisper ends its verbs with „Spiele den
Podcast, Lautstärke auf 20 Prozent“.

**The box's own automation must go** once this is on the box: the
hand-written one in the box's `automations.yaml` (`laib_soundbar_…`) mutes
and unmutes the same soundbar a second time. It is not Laib's file; the
owner removes it.

Not measured, all of it only the box and a person at the speaker can say:

- that Home Assistant accepts the rendered package, and what its template
  engine makes of the expressions (the tests read the rendered text; they
  were run once by hand under plain Jinja2 with stand-ins for Home
  Assistant's functions, and the sentences under hassil; neither runs in
  CI);
- that the volume of the playing speaker changes, and that a Music
  Assistant player follows `media_player.volume_set`;
- that Whisper writes a podcast's name as one of its forms, and that Music
  Assistant plays the publisher's address on every speaker;
- that every muted player comes back, and that 20 s is enough: a player
  that became unavailable while muted stays muted until someone unmutes it;
- that Whisper writes the new sentences better with the two verbs in its
  prompt.

## Short: a room by its name, and a bare „aus“ (owner 2026-11-29)

On the box, 2026-11-29 13:33, one wake and two follow-ups: Whisper wrote
„Schalte Wohnzimmer nicht aus.“, „Schalte Esszimmerlicht aus. Ach, das ist
auch nur Blut, oh Gott.“ and „Stopp!“. None matched a local intent (Home
Assistant's German needs „Licht“ beside a room, and there is no
„Esszimmerlicht“), so Frage answered each, repeating what it heard and
ending with „welches Gerät meinst du?“. A question mark keeps the satellite
listening, and Home Assistant then hands the next sentence to that agent
alone (`continue_conversation_agent`, its own intents are skipped): the
right command, said then, could not switch, and „Stopp!“ went to the web
search. The owner: „Das Ding redet ohne Ende … Ein Ton, der sagt ‚ne, nicht
verstanden‘, hätte gereicht. Oder kurz und bündig ‚Meinst du X oder Y?‘“

pre-start writes `custom_sentences/de/laib_licht.yaml`, a file Laib owns
whole, for Home Assistant's own intents (no intent_script: nothing of
Laib's switches):

- **A room by its name** (`HassTurnOff`/`HassTurnOn`, domain light, HA's
  `{area}` list): „Wohnzimmer aus“, „Schalte Wohnzimmer aus“, „Licht
  Wohnzimmer aus“, „Wohnzimmer Licht an“, „Licht im Wohnzimmer an“. Every
  light in that area; a room is an area in Home Assistant, so a room that
  is not one (an Esszimmer inside the Wohnzimmer) is first made one there.
- **„Alles aus“**, „Schalte alles aus“: every light (`light_all`).
- **„Aus“ alone**, „Mach aus“, „Schalte es aus“: `HassGetState` for the
  lights that are on, answered „Meinst du Bambi oder Sofalicht?“ (at most
  three names; four or more: „5 Lichter sind an. Sag: alles aus.“; none:
  „Es ist kein Licht an.“). **„An“ alone** asks the same about the lights
  that are off in the satellite's room. HassGetState reads only what is
  exposed to Assist and switches nothing.
- **A light's name alone** toggles it (`HassToggle`, „Erledigt.“): that is
  the answer to the question above, which Home Assistant's own intents hear,
  since they asked it; the lights it named are on after „aus“, off after
  „an“.
- **A light's colour by its name** (`HassLightSet`, owner 2026-12-10: „der
  Speaker kann immer noch nicht Bambi schalten“): Whisper heard „Mache Bambi
  weiß“ and „Bambi auf weißes Licht“ right; Home Assistant's German takes
  „Bambi weiß“, „Bambi auf weiß“ and „Setze Bambi auf weiß“, but no „mach“
  before a colour and no colour with an ending, so both went to Frage, which
  never switches. Laib's sentences add a verb (mach, schalte, stell, setz,
  dreh, färb), „auf“/„in“, the ending (weiße, weißes) and „Licht“, for a
  colour (`{color}`) and a white (`{color_temperature_names}`: Warmweiß,
  Kaltweiß, Tageslicht, Kerzenlicht), both Home Assistant's own lists, and
  only for a light (`requires_context: domain light`, as its own colour
  sentences). Checked by hand under hassil 3.13.1 and
  home-assistant-intents 2026.12.1 (HA 2026.12.1); the test reads the
  rendered sentences with those lists copied in.
- **A timer by a compound** (`laib_timer.yaml`, owner 2026-12-29): „Stelle
  einen Nudeltimer auf 8 Minuten“, „Stopp den Nudeltimer“, „Wie lange läuft
  der Nudeltimer noch?“. Home Assistant's German takes „einen Timer namens
  Nudeln“ and read the compound as the volume. Its own timer intents keep
  them. Checked by hand under hassil with home-assistant-intents.
- **„Nein“, „Danke“, „Schon gut“** end the conversation silently
  (`HassNevermind`). „Stopp“ stays Home Assistant's: it pauses what plays
  in the satellite's room.

What still misses goes to Frage, which now never repeats the sentence and
never ends with a question mark: a near name in at most three
(„Meinst du „Esszimmertischlicht“ oder „Esszimmerwandlicht“.“), else on a
satellite only the tone `falsch.wav`, typed „Nicht verstanden.“ (frage
`device.go`). The check measures it (`Kurz: N von 5` on the status line):
the first room's „<Raum> aus“, „Licht <Raum> an“ and „Alles aus“ recognized,
never executed; „Aus“ by Home Assistant's own agent and „Schalte die
Quarkleuchte aus“ by the pipeline's agent (Frage), as text through
`conversation/process` (HassGetState and Frage: nothing switches), each
answered in at most eight words, Frage's without asking back. Not a
pipeline run: Homes counts those as the family's (#266). Not measured: the
tone on the device, how Whisper writes a room, the pipeline's choice
between the two agents, and the acknowledgement beep Home Assistant plays
instead of words when every light it switched is in the satellite's room.

## The names as Whisper writes them (#760)

„Schalte Sofa-Licht aus“ was heard right and missed HA's own intents: the
light is named „Sofalicht“, and an intent matches a name or an alias,
not another spelling of it. Whisper writes a German compound
hyphenated or split, whatever its initial prompt says.

- **The aliases.** `home-assistant-names.py` (its timer every 15 minutes,
  post-deploy once per apply, with `HA_NAMES_TOKEN`) gives every entity
  exposed to Assist the other spellings of each compound in its name and
  its aliases: „Sofalicht“ → „Sofa-Licht“, „Sofa Licht“; „Sofa-Licht“ →
  „Sofalicht“, „Sofa Licht“. A compound is a word ending in one of the
  device nouns in the script's `SUFFIXES` (Licht, Lampe, Leuchte,
  Strahler, Kette, Leiste, Dimmer, Steckdose, Stecker, Schalter, Rollo,
  Rollladen, Jalousie, Markise, Heizung, Thermostat, Fenster, Tür,
  Ventilator, Lüfter, Radio, Lautsprecher, Fernseher, and their plurals)
  after at least three letters with a vowel; the longest noun decides. Two
  words are never joined („Rote Lampe“ stays), nothing else is guessed: a
  name the rule does not split gets an alias by hand (Einstellungen →
  Sprachassistenten → Freigeben → the entity → Aliase).
- **Only its own.** The owner's aliases are never changed or removed. What
  Laib added is listed in `.laib-aliases.json` in HA's config folder; only
  those are updated (a renamed entity) or removed (no longer exposed). One
  the owner deletes is remembered and not added again. HA's logbook names
  „Laib-Namen“ for each change.
- **Stimme** counts „Sofa-Licht“ and „Sofalicht“ as one name in Whisper's
  initial prompt: the spellings cost its 200 tokens nothing.
- **A command that still misses** goes to Frage. Frage's prompt carries a
  line „Geräte: …“, a template HA renders on each request with the names of
  what Assist switches (lights, switches, covers, …); Frage answers a
  sentence shaped like a command („Schalte …“, „… aus“) without a search:
  „„Sofa-Dicht“ kenne ich nicht. Meinst du „Sofalicht“?“, or „… habe ich
  nicht gefunden: welches Gerät meinst du?“. It never switches (ADR 0015).
  post-deploy sets that prompt on the agent Frage when it has Laib's old
  one; a prompt the owner wrote stays, and Frage names no nearest device
  then. The agent gets no LLM API on purpose: with one, HA hands its
  GetState and media intents to the agent instead of answering them itself.

## Its home comes from box.yml zuhause (#561)

The household's address lives once in box.yml (`zuhause`, docs/STATE.md);
the unit carries `${ZUHAUSE_REV}`, so a move applies Home Assistant again,
and post-deploy gets the `ZUHAUSE_*` values. With latitude and longitude
set it compares them, the elevation, the country and box.yml's time zone
with HA's core config (`GET /api/config`) and, where one differs, sets them
through `config/core/update`; HA's home zone follows. The same home twice
is no update. Without coordinates HA keeps the location it has (set in its
onboarding or by hand) and the hook says why: Laib never looks an address
up, the coordinates come from whoever enters the address (Homes's form: a
map pin, or a lookup the person starts knowingly). No value reaches the
hook's log. To change the address: `laib zuhause set …`, a proposal the
owner approves.

## The tokens Laib mints (#349), each on its own user (#591)

Nobody clicks a long-lived token together in HA's UI. post-deploy logs in
through Home Assistant's own login flow as its administrator, makes one HA
user per consumer, mints that consumer's long-lived token over HA's
WebSocket API (`auth/long_lived_access_token`) and hands it back into
`secrets.age` (`laib-secret:`). A machine never switches as a person: HA's
logbook says „Homes hat … eingeschaltet“, not the name of whoever onboarded
HA (#591). HA mints a token only for the user of the session that asks, so
each of these users has a homeassistant login with a generated password
that only post-deploy uses:

| secret | HA user (login, password) | administrator | for |
|---|---|---|---|
| `HA_TOKEN` | „Laib-Prüfung“ (`laib-pruefung`, `HA_CHECK_PASSWORD`) | no | the checklist below: config entries and states, which every user may read |
| `HOMES_HA_TOKEN` | „Homes“ (`homes`, `HA_HOMES_PASSWORD`) | yes: voice counting reads Assist's debug runs, admin-only (below) | Homes's pages and widgets, voice counting |
| `BOTE_AUTOMAT_HA_TOKEN` | „Bote-Automat“ (`bote-automat`, `HA_BOTE_AUTOMAT_PASSWORD`) | yes: HA's automation config API is admin-only | the Bote's Automat; every write it makes needs the admin's approval code |
| `BOTE_HA_TOKEN` | „Bote“ (`bote`, `HA_BOTE_PASSWORD`) | no | the Bote's `ha` tool, on HA's Assist API: whoever chats with the Bote reaches no admin API |
| `MUSIC_ASSISTANT_HA_TOKEN` | „Music Assistant“ (`music-assistant`, `HA_MUSIC_ASSISTANT_PASSWORD`) | yes: MA reads HA's users (`config/auth/list`) for the family's login | Music Assistant's Home Assistant plugin; only once Music Assistant is there |
| `STIMME_HA_TOKEN` | „Stimme“ (`stimme`, `HA_STIMME_PASSWORD`) | no | Stimme's `stimme-names`: the entity, area and floor registries, which every user may list, for the names Whisper hears |
| `HA_NAMES_TOKEN` | „Laib-Namen“ (`laib-namen`, `HA_NAMES_PASSWORD`) | yes: `config/entity_registry/update` is admin-only | `home-assistant-names`: the spellings Whisper writes, as aliases (#760, below) |

Each token is named `laib: <consumer>` under its user's Security tab and
revocable on its own. A user that is missing is created through HA's API
(`config/auth/create`, `config/auth_provider/homeassistant/create`); one
someone moved into the other group is moved back on the next apply.

On every apply: a token that works, on its own user and of its kind, is
kept; any other is replaced. The apply that mints also restarts what uses
the tokens (Laib re-applies every service that declares a handed-back
secret, #349): Homes and the Bote have theirs in the same apply, and Home
Assistant restarts once, for the check's unit. A consumer added later finds
its token already there. Tokens and passwords are only ever on the
`laib-secret:` lines, never on argv or in a log line (#214).

**Moving a box from before #591.** There `HA_TOKEN`, `HOMES_HA_TOKEN`,
`BOTE_AUTOMAT_HA_TOKEN` and `MUSIC_ASSISTANT_HA_TOKEN` live on the
administrator, a person's user. Nothing goes dark on the way:

1. post-deploy creates the four users and mints a new token on each; the
   old token still works and is handed back in `HA_RETIRED_TOKENS`, the new
   one in its secret. Music Assistant's plugin gets the new one at once.
2. Laib stores both and re-applies the consumers (Bote, Homes) with the new
   tokens, then Home Assistant, whose post-deploy runs again.
3. That run finds each new token working on its own user and revokes the
   old one it replaced, with the old token's own session
   (`auth/refresh_tokens` → the current one → `auth/delete_refresh_token`),
   and only when its name is `laib: …`: a token Laib did not mint is left
   to the owner. `HA_RETIRED_TOKENS` is handed back empty.

A new token that does not work yet keeps its old one retired until a later
apply verifies it. Re-running changes nothing.

**Who else is in Home Assistant** is one line of post-deploy's output (the
apply's detail): every user that is not one of the machines above, whether
it is the owner or an administrator, whether it is `HA_ADMIN_USER`, and the
names of its long-lived tokens, read from HA's `.storage/auth` (names only).
Users from before (ServiceBay's or Solaris' administrator and its bridge
token, a second user of a person's name) show there; nothing is deleted,
that is the owner's decision.

**The administrator login.** `HA_ADMIN_USER` (value, default `laib`) with
`HA_ADMIN_PASSWORD` (secret):

- A fresh Home Assistant: post-deploy onboards it as that user with the
  generated password (the onboarding API: user, core config, analytics,
  integrations; time zone from the box), so the first start needs no
  wizard. The family signs in with "Login with Familienkonto" (below); the
  account `laib` is Laib's. Location and country are HA's settings
  (Settings → System → General).
- A box from ServiceBay: ServiceBay onboarded HA as `OSCAR_HA_ADMIN_USERNAME`
  (`oscar`) with a generated `OSCAR_HA_ADMIN_PASSWORD`; migration day
  carried the password as `HA_ADMIN_PASSWORD` and set `HA_ADMIN_USER=oscar`.
- Neither (HA onboarded by hand): set `HA_ADMIN_USER` to an HA
  administrator and type its password once, `laib secret set
  HA_ADMIN_PASSWORD`. Until then the apply is red and says so.

Once the tokens exist the password is used only when no administrator
token works any more: a password changed in HA later does not lock Laib
out.

## Music Assistant, both ways (#526)

music-assistant's post-deploy onboards Music Assistant (its built-in
administrator `laib` is break-glass), adds Jellyfin and Radio Browser and
hands back `HA_MUSIC_ASSISTANT_TOKEN`, a long-lived MA token. This template
declares it and renders it into the check's unit, so the same apply
re-applies Home Assistant (one restart), and this post-deploy then

- connects MA's **Home Assistant plugin** with `MUSIC_ASSISTANT_HA_TOKEN`
  on `https://home.<domain>` (`HA_PUBLIC_URL`). Not `127.0.0.1:8123`:
  that plugin's URL is where MA sends a browser for "Mit Home Assistant
  anmelden", so the family signs in Authelia → Home Assistant → Music
  Assistant, and MA makes their user on the first login (HA
  administrators become MA administrators);
- adds the **Music Assistant integration** on `http://127.0.0.1:8095`
  (`MA_URL`): its config flow's browser step takes the token as the code
  MA's login page would return, and HA exchanges it for its own
  long-lived MA token. An entry that asks to sign in again (MA's tokens
  last a year) is answered the same way on the next apply.

Without Music Assistant the hook says so and stays green. The checklist
below turns yellow until Music Assistant is onboarded, has its Jellyfin
source with titles, knows at least one player and has the plugin.

## The weather (owner 2026-12-29)

With `WETTER: "on"` post-deploy adds Home Assistant's Met.no integration
once, unless a weather entity is there already. Met.no (the Norwegian
weather service, no account) is asked about once an hour for the house's
latitude and longitude rounded to two decimals, about a kilometre, and its
elevation. Homes shows it on the displays. Empty: nothing goes out.

## An extension the marketplace does not know (owner 2027-01-02)

`ERWEITERUNGEN: "<domain>=<tag archive .tar.gz>#<SHA-256>"`, several with
commas: pre-start installs exactly that archive's
`custom_components/<domain>` before Home Assistant starts. An update is a
values change, so a person approves each version. Another archive, or none,
leaves what is there; Home Assistant starts and post-deploy is red. Off the
list, it is removed (its folder carries `.laib-erweiterung`); one the
marketplace installed is never touched. The packages its manifest requires
Home Assistant fetches itself, at the version named there.

## Homes in Home Assistant's menu (homes ADR 0014, owner 2027-01-02)

With `HOMES_MENUE: "on"` Home Assistant's menu gets Homes' everyday pages,
and the archive and Laib as links that open their own page with their own
login; `"aussehen"` gives Home Assistant Homes' look too, `"ganz"` also takes its own
Medien, To-do-Listen, Verlauf and Logbuch out of the menu (an admin can show
them again, and they are back when the entry goes). „Zuhause“ switches lamps,
blinds and sockets, at home only. pre-start fetches
the extension from Homes on this box (`127.0.0.1:8653`, a key the two
share), post-deploy makes its one entry. Each person says once, in Homes,
which user of Home Assistant they are. Empty again: the entry goes, and with
it the pages. Whoever is an administrator of Home Assistant can act there as
any of its users, and so see what these pages show of somebody who said yes.

## The robot vacuum through Bumper (laib#1598)

With `ECOVACS_BUMPER` set (Bumper's host, `127.0.0.1`: the laib-apps
template `bumper`, which stands in for the Ecovacs cloud), post-deploy adds
HA's Ecovacs integration once, mode „Self-hosted“: REST
`http://<host>:8007`, MQTT `mqtt://<host>:1884` (Bumper's plain MQTT,
published on loopback only; HA's flow offers to skip certificate checks
only after a failed first try), country from box.yml zuhause, and a
made-up account: Bumper takes any. An entry of domain `ecovacs` that is
there is left alone, whatever it points at; to move it, delete it in HA
and apply. A refusal (Bumper not answering: `cannot_connect`) turns the
apply red with HA's reason. Empty: nothing.

## The checklist on the Box page (#55, #309)

With `HA_TOKEN`, `home-assistant-check.service` reads the config entries and
writes `.laib-status.json` into HA's config folder: which of the
integrations above are still missing. The Box page and `laib diag` show it
with its age ("geprüft vor 12 min"). Looking at either re-checks a result
older than five minutes in the background, the Box page has "jetzt prüfen",
and a timer re-checks once an hour so the morning report reads a fresh one.

## Updates: extensions and firmware (#528)

The same check reads Home Assistant's `update.*` entities that are on.
Each extension (HACS, a custom integration) is an info finding `Update:
<name> <installed> → <latest>` with its release notes; the installable ones
together are one finding whose fix is a value proposal, `HA_INSTALL=
update.x=<version>,…`. The Operator's weekly `aktualisierung` files it as it
stands; the review makes it a person's decision (a service with a
database), Laib snapshots Home Assistant before the approval applies, and
post-deploy installs each extension still offered at that version, then
restarts Home Assistant once. The snapshot stops Home Assistant, so the
hook first waits (`HA_WAIT_SECONDS`) until HACS has set its update entity
up again: before, `/api/states/<entity>` is 404, and the first version of
this read that as "installiert: None, angeboten: None". It waits again
until HACS has downloaded the extension (HA's service call returns
before), then checks that every custom integration lies where Home
Assistant loads it, `custom_components/<domain>/manifest.json`: HACS 2.0.5
unpacked marq24/ha-senec-v3 one level too deep (`custom_components/senec/
senec/`, a dummy `__init__.py` on top, "Integration not found"). One whose
manifest lies one level down is moved up, on every apply, and what lay on
top is kept in `.laib-<domain>-sicherung/<time>/`; one with no manifest at
all, an entity Home Assistant never shows and a download that does not end
make the hook red, never a quiet "nichts zu installieren". A manifest with
another version than the approved one is said (HACS downloads what it
thinks newest). The check names a folder without a manifest as a finding
too, so an update from Home Assistant's own page is not missed.

Home Assistant's marketplace installs only for a user who accepted its
warning, each user for themselves (`components/marketplace/update.py`,
`warning_accepted(user_id)`), and the hook installs as Laib's own
administrator, so the owner's click in Home Assistant does not count for it
(#1209: `update.install` answered 500, „Open the Marketplace and read the
warning first“). The owner's approval of the card is that consent, and the
card says so. Before the first install the hook asks `marketplace/info`
whether Laib's user accepted the warning's current version and, only when
not, records it with `marketplace/warning/accept`, the WebSocket command
Home Assistant's own page sends; `.storage` is never written. A Home
Assistant without the marketplace asks nobody. Where Home Assistant
refuses, nothing is installed and the hook prints `laib-wartet: …`: Laib
turns the card into a Box-Aufgabe for the admins and holds the same change,
approved in advance, until the task is done.

Device firmware is `Firmware: …`. The firmware Home Assistant can install
comes as its own proposal, `HA_FIRMWARE=update.x=<version>,…` (finding
"Neue Firmware für Geräte einspielen: …"), never folded into the
extensions' approval: a flash stays on the device whatever „Zurücknehmen“
does, and the card says so. After the yes, post-deploy starts each flash
still offered at that version, before the extensions (whose restart would
cut a Zigbee flash short), and waits `HA_WAIT_SECONDS` for each. A flash
that runs longer, a device that is away, a version no longer offered are
said and never make the hook red: a rollback brings no firmware back, and
a flash that did not take shows in the check again and comes again as a
proposal. Firmware Home Assistant cannot install stays `(nur gemeldet)`.
Both appear in laib-notify's weekly "Was ist veraltet". Home Assistant's own image (`stable`) moves by a
proposal pinned to the registry's digest (`laib updates`).

## The family's login (#253)

"Login with Familienkonto" signs a family member in through Authelia with
their LLDAP account, as on ServiceBay; Home Assistant's own login stays as
the fallback. pre-start installs `christiaangoossens/hass-oidc-auth` from the
tag archive pinned in `values.yml` (`AUTH_OIDC_ARCHIVE`, `AUTH_OIDC_SHA256`: an
update is a values change) and writes `packages/laib_auth_oidc.yaml`, which
Laib owns whole: client `homeassistant`, users linked by name, a person
created per user, `admins` → administrator, `family` → user. The client
secret is not in it: the unit hands it over as `AUTH_OIDC_SECRET`, so a
rotation restarts Home Assistant with the new one. A top-level `auth_oidc:`
block of your own in `configuration.yaml` would be a duplicate key beside the
package: leave the login to the package.

## Failed logins and HA's own ban (#703)

Home Assistant logs every failed login ("Login attempt or request with
invalid authentication from … (<address>)", no user name) and every ban it
sets, in its unit's journal; the auth template's counter reads them and
tells the owner (templates/auth/README.md, "Anmeldungen melden"). That
needs nothing here: HA logs the line whether or not it bans.

HA's own ban is `HA_LOGIN_SPERRE` in values.yml: a number bans an address
after that many failed logins, `aus` never, empty (the default) leaves HA
as it is. It needs the proxy trust below (HA would otherwise see Caddy for
every login from outside and ban everyone), and post-deploy sets both in
one go.

## Caddy is a trusted proxy (#724)

Caddy, on the host, forwards `home.<domain>` to `127.0.0.1:8123` with
`X-Forwarded-For`. HA answers a forwarded request from a proxy it does not
trust with 400, and without `use_x_forwarded_for` logs every client as
127.0.0.1. Since 2026.8 HA keeps its HTTP settings (`use_x_forwarded_for`,
`trusted_proxies`, `ip_ban_enabled`, `login_attempts_threshold`) in its own
store (`.storage/http`) and ignores a YAML `http:` block, so post-deploy
sets them through HA's `http/config`, `http/config/configure` and
`http/config/promote` (the commands ServiceBay set the proxy trust with, its
#2573). HA restarts into a new HTTP config on trial and reverts an
unpromoted one after five minutes; post-deploy waits for it and promotes.

Laib owns `trusted_proxies` (#729). Every apply reads the store; the
wanted list is exactly `127.0.0.1/32` and `::1/128` plus the entries of
`HA_TRUSTED_PROXIES` in values.yml (comma-separated addresses or CIDRs, a
bare address is a /32; empty by default), with `use_x_forwarded_for` on.
Anything else in the list is removed: HA is on the host network, and a
trusted LAN range lets any device there talk to 8123 directly and claim
another address in `X-Forwarded-For` (and steer the login alerts of
#703). A box from ServiceBay carries `192.168.0.0/16`, `10.0.0.0/8` and
`172.16.0.0/12` in that list; its next apply reduces it to loopback, one
HA restart. When the list already is the wanted set (in any order),
nothing is written and HA is not restarted. A proxy of the owner's own (a
second reverse proxy in the LAN) goes into `HA_TRUSTED_PROXIES`, never into
HA's UI: the next apply would remove it. A value that is no address or
network is refused: the apply is red, HA's list stays as it is (only
loopback is added where HA did not trust Caddy at all). Where post-deploy
cannot set them the apply is red after the other steps ran.

**Why it is off by default:** HA bans by address, and the box's own
consumers (the check, Homes, the Bote, Stimme) all come from 127.0.0.1. A
token that went stale makes the same failed-login line; after the threshold
HA bans 127.0.0.1, and all of them lose Home Assistant until someone
deletes the line in `ip_bans.yaml` and restarts HA. The counter tells the
owner of such a ban at once. Turning it on is the owner's call.

## Z-Wave JS and Matter stay off the LAN (#231)

Z-Wave JS's server websocket (3000; 3001 on a box migrated from
ServiceBay) and the Matter server's (5580) have no login: whoever reaches
them includes and excludes nodes, reads the network keys and opens locks.
They are declared `lan: false`, so `laib.nft` drops them on the wired and
wireless interfaces; Z-Wave JS UI itself listens on loopback
(`HOST=127.0.0.1`), Caddy serves it as `zwave.<domain>` behind Authelia.
Home Assistant is on the host network too and reaches the servers on
loopback, which the drop does not touch: the Z-Wave JS integration's URL
is `ws://localhost:3000` (or `:3001`), the Matter one's
`ws://localhost:5580/ws`.

## The Z-Wave stick under SELinux, and when it is red (#417)

`home-assistant-zwave.container` passes the stick (`ZWAVE_DEVICE`) with
`AddDevice=` and `SecurityLabelDisable=true`: under SELinux enforcing a
`container_t` process may not open a USB serial device, and with the label
on the stick gives `EACCES` while the node is `crw-rw-rw-`. ServiceBay ran
this container privileged; disabling the label is the narrower switch.

`home-assistant-check` asks zwave-js-ui's `/health/zwave` every 15
minutes (and when someone looks). Without a ready controller it writes a
red finding ("Z-Wave: kein Controller …") and the check unit fails, so
`laib status` shows home-assistant red. Home Assistant answering 200 says
nothing about the radio.

## Messages to people (#177, ADR 0022 §3)

pre-start writes `packages/laib_mitteilung.yaml` with
`rest_command.mitteilung`, and adds the packages include to
`configuration.yaml` once: under an existing plain `homeassistant:` block,
or as one; a `packages:` that points elsewhere is red, with the line to add.
An automation's action is then

```yaml
action: rest_command.mitteilung
data: {an: mama, text: "Die Waschmaschine ist fertig."}
```

It reaches the Bote's `bote-notify` on `127.0.0.1:8645` (`BOTE_NOTIFY_URL`)
with the bearer from `BOTE_NOTIFY_AUTH` in the container's environment,
rendered from `BOTE_NOTIFY_TOKEN`; the Bote generates that token, and
without the Bote the call is refused. On a fresh box pre-start writes Home
Assistant's default `configuration.yaml` with the include before the first
start, so both packages load at once.

## Voice: what Assist understood, and what not (#266)

Counted by Homes, not by a custom component or an automation: Home
Assistant keeps the last 10 Assist pipeline runs per pipeline in memory
(`assist_pipeline/pipeline_debug/list|get` on its WebSocket API; verified
in HA core `homeassistant/components/assist_pipeline`, 2026-10-16), each
with the sentence (`intent-start` `intent_input`), whether HA's own intents
handled it (`intent-end` `processed_locally`) and the response type
(`error`, e.g. `no_intent_match`). Homes reads them every minute with
its `HOMES_HA_TOKEN` and counts into usage-metrics (app `stimme`):
`erkannt` (HA's own intents), `weitergereicht` (answered by the fallback
conversation agent) and `nicht-erkannt` (an error); the sentence of a
`nicht-erkannt` run goes to `/miss` (`source: stimme`) without device,
satellite or conversation id, kept 30 days.

**What you switch on in Home Assistant:** nothing new. Those debug calls are
admin-only; `HOMES_HA_TOKEN` is the user „Homes“'s, an administrator, minted
above (#349, #591). A token set by hand that is not that user's is replaced
on the next apply. Known limits: more than 10 commands on one pipeline
within a minute, or an HA restart in between, lose those runs' counts.

## Who switched: the person behind an action (#591)

HA's logbook names the user of the token (`context.user_id`): with the
tokens above that is „Homes“, „Bote“ or „Bote-Automat“, never a person. Who
was signed in to Homes, wrote to the Bote or spoke to a satellite is
recorded once, in Laib's journal, by the hand that acted, with HA's context
id so the logbook row and the journal row meet:

```
laib_note  kind: watch
           text: "ha person=<user> service=<domain>.<service> entity=<entity_id>[,<entity_id>…] context=<HA context id>"
```

- `person`: Homes's `Remote-User` (Authelia), the Bote's person id from
  box.yml people; `-` when nobody is known (a voice satellite).
- `context`: the `context.id` HA returns for the call: the WebSocket
  `call_service` result carries `{"context": {"id": …}}`; over REST, each
  state in the answer of `POST /api/services/<domain>/<service>` carries
  it. HA's logbook and `GET /api/logbook` show the same id per row.
- Only what a person asked for; nothing for reads, nothing for the
  Automat's own triggers (HA's automation is the actor there).

The journal row is `actor=homes` (or `bote`) by the token that wrote it,
`verb=note`, `reason=watch`; `laib journal` lists it. The homes hand may
`note` from this release on (`state.DefaultPolicy`); a box from before gets
that verb as one policy proposal the owner approves (#575). The Bote's hand
has no verb list and may note already.

Who writes it:

- **Homes**, for a signed-in person's call (mdopp/homes).
- **The Bote** (Signal, Telegram), with its plugin `laib-journal` (bote
  README, „Who switched“). `person` is the box.yml people name whose
  `signal:`/`telegram:` id wrote the turn, else `-`. `service` is
  `intent.<HassName>` for HA's Assist intents (`intent.HassTurnOn`), since
  the Bote calls intents, not services; for the Automat's
  `automation_schalten` it is `automation.turn_on|turn_off`; a sentence
  HA's own intents switched before the model (#520, `laib-directory` sends
  every message to `/api/conversation/process` first) is
  `conversation.process`. `context` is
  read from the entity's state when it changed in the last 30 s, else `-`,
  because HA's MCP answer has no context id.
- **Voice**: a satellite talks to HA's Assist pipeline, not to the Bote,
  so nothing notes it yet. Homes's Sprechen field reaches the Bote over its
  API server and is noted as `person=-`.

Why not one HA user per resident whose token Homes uses: HA mints a token
only for the session's own user, and residents sign in through
Familienkonto (auth_oidc) without a password; Laib would have to give each
person's account a second login it holds, residents who are HA
administrators would hand Homes administrator tokens in their name again,
and the per-person tokens would be a secret that changes with people. The
journal row reaches Homes, the Bote and voice alike and needs no new
identity in HA.
