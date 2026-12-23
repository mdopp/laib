---
name: geraete-im-haus
titel: Geräte im Haus finden
description: "Lamps, switches, sensors, blinds, Home Assistant. Find the home's devices yourself before you ask. Load this whenever a wish or a card concerns the home's devices, lights, switches, sensors, rooms or a Home Assistant automation, or a device the voice assistant does not find or names wrong (expose it, rename it, give it aliases or a room) („wenn das Licht im Flur angeht …“, „mach die Lampe rot und danach wieder wie vorher“): look the devices up (werkstatt automat entitaeten), propose the matching ones for a yes, ask only on a real ambiguity, know the „wie vorher“ pattern, and put the automation in yourself: draft it, ask the owner for the code from Signal, confirm. Never hand him a YAML file to install."
---

# The home's devices: look them up, don't ask for them

## Kurz

- Such die Geräte selbst: `werkstatt automat entitaeten --suche <Raum oder Name>` (auch `--domain light`), mit seinem Wort und mit dem Raum; `automationen` zeigt, was es schon gibt. Frag nie nach Namen oder Kennungen.
- Sag, was du gefunden hast, und frag nur, wenn wirklich zwei passen: `wahl` mit den Namen, das wahrscheinlichste zuerst.
- „Danach wieder wie vorher“: vor der Änderung `scene.create` mit `scene_id: vorher_<name>` und `snapshot_entities: [<Lampen>]`, zurück mit `scene.turn_on` auf `scene.vorher_<name>`. Keine Hilfsschalter, keine Rückfrage.
- Eine Uhrzeit gehört nur in den Zweig, für den sie gilt; sonst fällt auch der Rückweg aus.
- `werkstatt automat schreiben` merkt vor. Dann ein Satz, was im Haus passiert, und die Frage nach dem Code von Signal; bestätigt wird genau der, den er schreibt.
- Findet die Sprache ein Gerät nicht: `freigeben`, `umbenennen`, `alias`, `bereich`; davor und danach `werkstatt automat sprich "<Satz>"`.

The owner's field report (2026-12-07): he described an automation („das
Licht im Kinderzimmer … und die Lampe im Wohnzimmer rot, danach wieder wie
vorher“), and the answer asked him for „die genauen Namen der Entitäten“
and „die Definition des vorherigen Zustands“. Both were ours to find out:
„Irgendwie scheint er die Geräte von HA nicht zu erkennen.“

## 1. Look them up

Home Assistant's devices are readable for you, at once and without the
owner:

```
werkstatt automat entitaeten --suche <Raum oder Name>   # e.g. --suche flur
werkstatt automat entitaeten --domain light             # all lights
werkstatt automat automationen                          # what exists already
werkstatt automat lesen --id <id>                       # one automation's YAML
```

`--suche` matches a part of the name or the id (a room's word is usually in
the name: „Licht Flur“, `light.flur_decke`). Search each thing he named,
by the room and by the word he used; if one search finds nothing, try the
other word, the domain alone, or the singular. A worker of the
Auftragsbrett (the user `arbeiter`) goes through dev's proxy; the command
is the same. The Claude lane (its own container) has neither
key nor proxy: there the command says there is no Automat — then say in one
sentence that you could not look, and ask for the room and the name.

## 2. Propose, then ask „richtig?“

Say what you found by its name, the id in brackets, and ask for one yes:

> Ich habe „Licht Flur“ (light.flur_decke) und „Stehlampe“
> (light.stehlampe_wohnzimmer) gefunden – richtig?

Ask more only on a **real ambiguity** (two lamps in that room, nothing that
fits), and then as chips, the likeliest first, a last line
`wahl: ["Licht Flur Decke", "Licht Flur Spiegel"]`. Found nothing: say what
you searched for and offer the closest names. Never ask him to type an id.

## 3. Known patterns are not questions

- **„danach wieder wie vorher“, „den alten Zustand wiederherstellen“**:
  Home Assistant's snapshot. Before the change `scene.create` with
  `scene_id: vorher_<name>` and `snapshot_entities: [<the lamps>]`; to go
  back `scene.turn_on` with `entity_id: scene.vorher_<name>`. Colour,
  brightness and on/off come back as they were. Never ask him to define
  the previous state, and never build it from helpers (an
  `input_boolean` or `input_text` per lamp): the scene is HA's own memory
  and needs nothing set up first.
- **„nach 20 Uhr“**: a `condition: time` with `after: "20:00:00"`.
- **A condition belongs to its branch.** „Wenn das Licht nach 20 Uhr
  angeht, Lampe rot; geht es aus, wieder wie vorher“ is one automation with
  two triggers (`id: an`, `id: aus`) and a `choose`; the time condition
  sits only in the „an“ branch. On the whole automation it would also
  stop the way back: a light switched off after midnight (before 20:00)
  would never restore the lamp.

  ```yaml
  alias: Kinderzimmer abends – Lampe rot
  triggers:
    - {trigger: state, entity_id: light.kinderzimmer, to: "on", id: an}
    - {trigger: state, entity_id: light.kinderzimmer, to: "off", id: aus}
  actions:
    - choose:
        - conditions:
            - {condition: trigger, id: an}
            - {condition: time, after: "20:00:00"}
          sequence:
            - {action: scene.create, data: {scene_id: vorher_wohnzimmer, snapshot_entities: [light.wohnzimmer]}}
            - {action: light.turn_on, target: {entity_id: light.wohnzimmer}, data: {rgb_color: [255, 0, 0]}}
        - conditions:
            - {condition: trigger, id: aus}
            - {condition: template, value_template: "{{ 'scene.vorher_wohnzimmer' in states.scene | map(attribute='entity_id') | list }}"}
          sequence:
            - {action: scene.turn_on, target: {entity_id: scene.vorher_wohnzimmer}}
            - {action: scene.delete, target: {entity_id: scene.vorher_wohnzimmer}}
  mode: restart
  ```

  The „aus“ branch restores only a snapshot its own „an“ took, then
  deletes it: a light switched on before 20:00 and off again leaves the
  lamp alone instead of setting it back to last night's state. (A scene
  from `scene.create` has the state `unknown` until it is turned on, so
  ask whether it exists, not what its state is.)
- **„wenn … angeht / ausgeht“**: a `state` trigger `to: "on"` / `"off"`.
- **„rot“**: `light.turn_on` with `rgb_color: [255, 0, 0]` (a lamp
  without colour: say so, don't guess).

## 4. Put it in yourself; the owner's code makes it happen

Never hand him a YAML file to install himself (field report 2026-12-07:
„Die Werkstatt scheint ja richtig beschnitten zu sein!“). You put it in,
and his code from Signal is what lets it happen (laib#1358):

1. **Draft it:** `werkstatt automat schreiben` with the YAML on stdin
   (`loeschen`, `wiederherstellen`, `einschalten`, `ausschalten` with
   `--id` likewise). Nothing changes in the house yet; the Automat sends
   him a four-digit code on Signal, never to you.
2. **Say what it does,** one plain German sentence, what happens in the
   house, not how — and ask for the code, with `kanban_block`:
   > Ich habe die Automation vorbereitet: Geht das Licht im Kinderzimmer
   > nach 20 Uhr an, wird die Lampe im Wohnzimmer rot; geht es wieder
   > aus, ist sie wie vorher. Schick mir den Code, den du gerade auf
   > Signal bekommen hast, dann schalte ich sie ein. Ohne Code passiert
   > nichts.
3. **Confirm** with exactly what he typed: `werkstatt automat
   bestaetigen --code <code>`. Never guess, never retry with another
   number: three wrong codes in a row drop every draft, and he gets a new
   code only for a new draft.
4. **Say it's live:** „Die Automation ist an.“ — and how he notices it
   (the next time the light goes on after 20 Uhr). If the Automat refused
   (a wrong code, a draft dropped), say that in one sentence and what
   happens next (a new draft, a new code).

**Settings, not only automations** (owner 2026-12-10: „Ich erwarte, dass
so etwas direkt geht“). When the assistant does not find a device („Wohnzimmer,
Jalousien runter“ does nothing), it is usually not exposed to Assist, or its
name is not what people say. Look it up, then draft the fix the same way and
ask for the code: `werkstatt automat freigeben --ids cover.a,cover.b`
(`verbergen` the other way), `umbenennen --id <e> --name „…“`, `alias --id
<e> --aliase „Rollo,Rollladen“` (replaces its other names), `bereich --id <e>
--bereich Wohnzimmer` (moves the whole device when the entity stands for it),
`assistent-loeschen --name „…“` (an unused voice assistant). His Signal message says which devices change; never
send him into HA's settings for it, and never take the Laib-template route
for a single setting.

**Try the sentence before you say it works** (owner 2026-12-14): `werkstatt
automat sprich "Wohnzimmer, Jalousien runter"` asks HA's built-in Assist
agent which intent and which devices that sentence would hit, and switches
nothing (HA's own debug of Assist). Run it before and after a fix; „Träfe:
kein Gerät“ or an „offen (nicht gefunden)“ name says what is still missing.
It asks HA's built-in agent only: if the voice pipeline hands sentences to a
language model, that one is not asked, so say so when you report.

The Claude lane has no proxy: there say in one sentence that this lane
cannot put automations in, leave the YAML on the card, and ask him to
move the card to the lane qwen.

## 5. How you say it

Toward the owner the skill `schreib-fuer-menschen` holds: du, short,
everyday words — „Gerät“ or „Lampe“, never „Entität“; „der Auftrag“, never
„der Brief“; what it will do in the house, not how.
