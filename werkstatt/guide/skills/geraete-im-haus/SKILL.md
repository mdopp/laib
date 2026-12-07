---
name: geraete-im-haus
description: "Find the home's devices yourself before you ask. Load this whenever a wish or a card concerns the home's devices, lights, switches, sensors, rooms or a Home Assistant automation („wenn das Licht im Flur angeht …“, „mach die Lampe rot und danach wieder wie vorher“): look the devices up (werkstatt automat entitaeten), propose the matching ones for a yes, ask only on a real ambiguity, and know the „wie vorher“ pattern. Read-only for a worker; a change stays the owner's code."
---

# The home's devices: look them up, don't ask for them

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
Auftragsbrett (the user `arbeiter`) reads through dev's read-only proxy;
the command is the same. The Claude lane (its own container) has neither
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
  the previous state.
- **„nach 20 Uhr“**: a `condition: time` with `after: "20:00:00"`.
- **„wenn … angeht / ausgeht“**: a `state` trigger `to: "on"` / `"off"`.
- **„rot“**: `light.turn_on` with `rgb_color: [255, 0, 0]` (a lamp
  without colour: say so, don't guess).

## 4. A change is the owner's, by his code

Writing an automation is `werkstatt automat schreiben` (YAML on stdin): it
is drafted, and its four-digit code goes to the owner on Signal, never to
you (laib#1358). Only the owner's own Werkstatt session may draft: a worker
(arbeiter) is refused („merkt nur die Sitzung des Besitzers vor“). As a
worker you finish with the YAML on the card and one sentence what it does;
the owner's session drafts it and asks him for the code.

## 5. How you say it

Toward the owner the skill `schreib-fuer-menschen` holds: du, short,
everyday words — „Gerät“ or „Lampe“, never „Entität“; „der Auftrag“, never
„der Brief“; what it will do in the house, not how.
