# ADR 0030 — One assistant name, set once; no personas

Applies when you show or speak the assistant's name anywhere (the Bote, Haus,
the app, the speakers' Assist pipeline, a news line), when you are about to
give the house a character, a costume, a game or a second name, or when you
touch the wake word or the voice.

- **Status:** Accepted, 2026-11-02. Supersedes ADR 0020 (personas) and the
  parts of ADR 0021 that name the persona (rule 2, the glossary's persona
  and Joshua rows).
- **Deciders:** the owner (mdopp), 2026-11-02: the assistant is called
  „Homes“ (spoken like Holmes; the plural of home), set once, centrally;
  the wake word is „Hey Mycroft“ (Sherlock's brother), the pretrained model,
  no training; the games and WOPR's directory skin go; the colours stay as
  the one look (accent #3ddc84 on ground #0c120e, a green phosphor
  terminal), and so does the voice (Piper de_DE-thorsten-high). „Das Ganze
  wird schlanker.“

## Context

ADR 0020 made the house's character a package: name, display, languages,
wake-word phrase, voice, greeting, prompt, colours, gimmicks, style, an SVG
and a PNG icon, in Laib's builtin registry, the state repo or a registry
repo; one house persona plus a persona per Signal number (`chatPersonas`).
One persona was ever used, Joshua. What it cost:

- **Seven builtins** (`PERSONA`, `PERSONA_DISPLAY`, `PERSONA_PHRASE`,
  `PERSONA_WAKEWORD`, `PERSONA_VOICE`, `PERSONA_LANGUAGES`, `PERSONA_REV`), a
  loader that searched three places and checked PNG sizes, a rendered tree
  (`render/persona/<name>/`, `persona.json`, `chat.yml`) that Haus and the
  Bote mounted, and a script to make the icon.
- **A wake-word trainer** for a phrase nobody else ships: a GPU image
  (`laib-wakeword-trainer`, ~1,000 lines of Python), a retrain verb, a flash
  unit and verb that rebuilt the Voice PE's firmware, the family recording
  the phrase in Haus, false wakes kept as negatives. The first trained model
  woke twice in ten minutes on room talk (#825).
- **Games in the Bote** (tic-tac-toe, Global Thermonuclear War, WOPR's
  directory): code that answered nothing anyone asked.
- **A name in five places**, each read differently: the Bote's SOUL, Haus's
  persona.json, the app's `/napi/persona`, the HA pipeline's name, news lines.

## Decision

1. **One name, set once.** box.yml `assistant:` (one word of letters;
   „Homes“ when unset) is the name the family talks to. It reaches units as
   the builtin `${ASSISTANT}`, hooks as `LAIB_ASSISTANT`, and a news line's
   `${ASSISTANT}` on the card. Nothing else holds the name:
   - the Bote: `bote-directory` gets `ASSISTANT` (the prompt `HOMES>`, the
     help „Hallo, hier ist Homes.“); its post-deploy writes the SOUL's first
     line from `LAIB_ASSISTANT`;
   - Haus: `HAUS_ASSISTANT` (header, Sprechen, Willkommen, „Gemeinsam mit
     Homes“), and `GET /napi/assistent` → `{"name": …}` for the app;
   - the app: the name from `/napi/assistent`; its colours and icon are its
     own;
   - Home Assistant: the Assist pipeline is named `${ASSISTANT}`.
   Changing the name is a box.yml change like any other: a plan shows the
   services whose units carry it.
2. **No personas.** No packages, no `chatPersonas`, no style per person, no
   gimmicks, no per-persona icon or colours. The SOUL's style is fixed in
   the Bote's post-deploy next to the rules it always had.
3. **The wake word is „Okay Nabu“** (amended 2026-12-04, see below; it was
   „Hey Mycroft“, `hey_mycroft`, until then; since the second amendment of
   that day the default of box.yml `wakeword:`), the pretrained model the Voice
   PE's firmware runs by default (microWakeWord `okay_nabu`) and openWakeWord
   ships (`okay_nabu` in wyoming-openwakeword 2.x; `ok_nabu` before 2.0).
   Laib selects it on the satellites (stimme-names, home-assistant's
   post-deploy) and names it in the pipeline; it trains and flashes nothing.
   The trainer, its image and workflow, the retrain and flash units, the
   `retrain` and `flash` verbs, Haus's recording page and the negatives go.
4. **The look is fixed**: accent #3ddc84 on ground #0c120e, in Haus and the
   app, as constants there. **The voice is fixed**: Piper
   `de_DE-thorsten-high`, a literal in the stimme template. (Amended
   2026-12-29: Supertonic 3, voice M3. The owner chose it by ear among ten,
   „Thorsten“ sounded gloomy to him. Still one voice, still a literal, still
   on the box; „Timer“ and „ist“ are respelled for it by `stimme-aussprache`.)
5. **What the Bote needed that was no costume stays, renamed for what it
   does** (ADR 0021 rule 4): the directory of the Bote's tools, its levels
   and context, the plain help (#863), the admin-only box level and the
   Box-Aufgabe hand-off (#878) are the program `directory/` (image
   `laib-directory`, container `bote-directory`, tool and Hermes plugin
   `laib-directory`, data `bote/directory/`), with its own line budget.

## Consequences

- Slimmer: the persona loader and renderer, the builtin Joshua package,
  `persona-icon.sh`, the games, the trainer and its tests, the flash and
  retrain paths are deleted; the directory's cap drops from 990 to 530.
- The family hears and reads one name everywhere; changing it is one line in
  box.yml.
- A satellite whose firmware does not offer „Okay Nabu“ (not a Voice PE)
  shows up yellow in Stimme's status with what to do; Laib no longer builds
  firmware for a wake word.
- A box.yml `persona:` or `chatPersonas:` key from before is ignored (box.yml
  keys Laib does not know are not read); remove it when you next edit
  box.yml. `render/persona/`, `bote/persona/`, `stimme/micro/hey_joshua.*`,
  `stimme/recordings/` and `stimme/trainer/` stay on disk until the owner
  deletes them; nothing reads them.
- `laib-directory` is a new ghcr package: it must be public before the bote
  template update is applied, as `laib-persona` was.
- A box that ran 0.x keeps services naming the retired builtins until
  their template updates, which arrive only once 1.x runs: 1.x loads and
  renders them as 0.x did, Joshua's values, so its self-update changes
  nothing for them, and the plan leaves `render/persona/` on disk (#1024,
  ADR 0021 §8, until every builtin template was updated once on the box).
  The move to `${ASSISTANT}` and the wake word is each template update the
  owner approves.
- News lines from before that name `${PERSONA_DISPLAY}` count as their
  `${ASSISTANT}` form when a template update compares them (ADR 0021 §8,
  until every builtin template was updated once on the box).

## Amendment 2026-12-04: „Okay Nabu“ instead of „Hey Mycroft“

The owner (mdopp, 2026-12-04, in chat): the wake word changes from „Hey
Mycroft“ to „Okay Nabu“, everywhere, now, firmly, not as a trial. Measured
first: the only satellite, the Voice PE „Home Assistant Voice 0907c9“, was
already on its least sensitive setting („Slightly sensitive“,
`select.home_assistant_voice_0907c9_wake_word_sensitivity`) and woke four
times in three days, every time without a command (stimme-wakes: „ohne“ on
01.12., 03.12. 13:33, 04.12. 08:03 and 14:34 local). The owner on all four:
„Alles Fehlalarme“.

- „Okay Nabu“ is the Voice PE firmware's default microWakeWord model
  (`okay_nabu`) and openWakeWord's built-in `okay_nabu`: still nothing is
  trained or flashed; the rest of decision 3 stands.
- „Hey Mycroft“ is retired. A satellite still on it is moved to „Okay
  Nabu“, once, logged: by stimme-names (every 15 minutes) and by
  home-assistant's post-deploy (its next run); the pipeline's server wake
  word moves to `okay_nabu` where openWakeWord offers it. Any other word a
  person chose on a device stays, also through this change; only the
  retired word is moved, so choosing „Hey Mycroft“ by hand again is moved
  back.
- home-assistant's check names a satellite still on the retired word gelb,
  with `laib apply home-assistant`; another chosen word is no finding.

## Amendment 2026-12-04 (2): the wake word is a box setting

The owner (mdopp, 2026-12-04, after the change above): „Sollte das wake Word
(zumindest die fest eingebauten) nicht einfach eine Option … sein?“ Changing
the word had taken this ADR's amendment and code in four places of two
repos (stimme-names and stimme-wakes, home-assistant's post-deploy and
check, mdopp/laib#1329; Homes' constant, mdopp/homes#440).

- **box.yml `wakeword:`** is the wake word, like `assistant:` the name:
  `okay_nabu` („Okay Nabu“, the default, today's decision), `hey_jarvis`
  („Hey Jarvis“) or `hey_mycroft` („Hey Mycroft“) — the models both the
  Voice PE's firmware (microWakeWord: okay_nabu, hey_jarvis, hey_mycroft)
  and openWakeWord (built in: those three, alexa, hey_rhasspy) ship.
  Another value does not load. Still nothing is trained or flashed: a word
  outside the built-in models stays out of reach on purpose.
- It reaches units as the builtins `${WAKEWORD}` (the model's id) and
  `${WAKEWORD_PHRASE}` (as said, as a Voice PE's select offers it), hooks
  as `LAIB_WAKEWORD` and `LAIB_WAKEWORD_PHRASE`, Homes as `HOMES_WAKEWORD`
  (the phrase). stimme-names, stimme-wakes, home-assistant's check and its
  post-deploy read it; no template names a word any more.
- Changing it is an ordinary box.yml change: the plan shows the services
  whose units carry it (stimme, home-assistant, homes), one Inbox card.
- The one-time move generalises: home-assistant's post-deploy keeps the
  word Laib chose and the one before it in HA's config
  (`.laib-wakeword.json`, `{"wort", "vorher"}`); a satellite on the word
  Laib chose before moves to the new one, once, logged (post-deploy, and
  stimme-names every 15 minutes, which reads the same file); the word
  before stays „Laib's“ until the next change, so a device that was away
  moves when it is back. Any other word on a device is a person's and
  stays. Without the file (a box before this), „Hey Mycroft“ and „Okay
  Nabu“ count as Laib's, the two it chose so far. home-assistant's check
  names a satellite still on the word before gelb.
