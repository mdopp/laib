# ADR 0041 — The box adds entries to a template's list: a new model is one card

Applies when the box needs one more item of a list a template ships — a
model preset of llama above all — and the item would otherwise need a pull
request, a Laib release and a template update; when you write or change a
template's `entries:`; when you add a field to llama's presets.

- **Status:** Accepted, 2026-12-09.
- **Deciders:** the owner (mdopp), 2026-12-09: „Was für ein bescheidener
  Architekt verlangt ein System-Upgrade, um ein neues Modell hinzuzufügen?
  Das ist unendlich dumm.“ The goal he set: adding or changing a model
  preset is one Inbox card, applied in minutes, with no Laib release. His
  request counts as his yes for the kernel's lines (as for the apps' list
  the same day).
- **Builds on:** ADR 0004 (templates are contracts; values.yml is the
  box's), ADR 0011 (the model role), ADR 0019 §4 and 0034 (new software only
  on a tap), ADR 0038 (the Werkstatt proposes, Laib changes the box), #364
  (a value is an output of its service), #185 (a value is text).

## Context

llama's presets live in `templates/llama/presets.json`, a built-in
template's file. A new model or quant was a PR to mdopp/laib, a release,
`laib template update llama` and its card: hours, and a release of the
whole control plane for one line of data. The box could already keep its
own edit of a template file across updates (#511, a three-way merge), but
only by `--patch`, unchecked, and a JSON list merges badly.

What the box changes about a service is values.yml: kept by every template
update, one key per setting, set by `laib propose --set`, shown on a card
before → after, a change of it a change of the service that reruns its
hooks (#364), handed to the hooks as environment. A value is one line of
text (#185).

## Decision

1. **An entry is a value.** A template names a prefix in `laib.yml`
   `entries:`; each values.yml key under it holds one entry as a JSON
   object on one line. llama's prefix is `PRESET_`: `PRESET_QWEN5_27B:
   '{"alias": "qwen5-27b", "label": "Qwen 5 27B (Test)", "repo": …,
   "file": …, "ctx": 98304, …}'`. The key's rest is the entry's name field
   (`alias`) upper-cased, every other sign `_`, so one name is one key and
   „alias unique“ needs no further rule. An empty value is no entry; that
   is how one is removed.
2. **The template declares the rules, the kernel checks them at load.**
   `entries.<prefix>` names the fields and their kind (`text` one line,
   `name` `[a-z0-9._-]`, `pfad` a relative path without `..`, `zahl` a
   whole number, `ja/nein`, a literal word such as `auto`, several joined by
   `|`), the required ones and a number's least value. `state.Load` checks
   every entry and fails with a German sentence per fault (an unknown field
   with the fields the template knows, a wrong kind, a missing field, a
   number below its least, the wrong key). `laib propose` loads the
   proposed state, so a wrong entry never becomes a card; plan and apply
   load too, so a hand edit is held the same way. Nothing runs to check:
   no hook, no container, no model. The kinds keep the words of the
   proposer out of the places they land: no line break into `presets.ini`,
   no `..` into the models folder.
3. **The template's hook merges.** llama's pre-start reads its `PRESET_*`
   environment: an alias `presets.json` has is replaced whole, a new one is
   appended; household, modes and voice units stay the template's. It
   writes the merged list to `presets.ini` (the router) and to the lease's
   copy, which `laden.py` (post-deploy and `llama-laden.service`) also
   reads. So `/v1/models`, the lease's `full` window, `werkstatt modelltest`
   and the Auftragsbrett's model choice — all reading llama's `/models` —
   see a box preset like a shipped one.
4. **A changed entry is a person's card.** Values otherwise apply
   themselves (`autonomy.values: auto`). The content review marks a
   changed entry as a human's call (new weights from the internet are new
   software, ADR 0034: „nur auf deinen Tipp“), and the card says it in
   words — „Sprachmodell: Modell „Qwen 5 27B (Test)“ kommt dazu“ (`word`
   and the `label` field), the template's `note` as what it brings („Die
   Box lädt die Gewichte im Hintergrund herunter …“), the JSON under
   Details. „Zurücknehmen“ brings the value back, like any value.
5. **llama's rules.** `alias`, `label`, `repo`, `file`, `ctx` required;
   `ctx` at least 64000, because every preset of the box is offered to the
   Auftragsbrett's workers and to `werkstatt modelltest`'s agentic runs,
   which refuse less (Hermes' minimum). A preset that is never agentic and
   needs less stays a template preset. A field pre-start reads is in
   `entries` in the same change (`test_laib_knows_every_key_pre_start_reads`),
   and every shipped preset passes the rules as a box preset would
   (`TestEveryShippedPresetIsAValidBoxPreset`).
6. **The Werkstatt's `laib` carries the JSON.** The MCP's `args` string
   honours `\"` as a quote inside a word, and `laibctl` writes it so; the
   MCP's own `service`/`key`/`value` parameters never needed it.

The one line a new model is, from the Werkstatt:

```
laib propose "Qwen 5 27B zum Testen" --set 'services/llama/values.yml:PRESET_QWEN5_27B={"alias":"qwen5-27b","label":"Qwen 5 27B (Test)","repo":"unsloth/Qwen5-27B-GGUF","file":"Qwen5-27B-Q4_K_M.gguf","ctx":98304,"cacheK":"q8_0","cacheV":"q8_0","flashAttn":true,"mtp":true}'
```

7. **Taking one away is an entry too** (owner 2026-12-11: „Und Modell löschen
   sollte auch noch möglich sein.“). An empty `PRESET_` value removes only a
   box preset, and only from the list. llama's second prefix `ENTFERNT_`
   (`{"alias", "label"}`) takes any preset off the box, the template's or the
   box's, never the household's; pre-start leaves it out of the merged list
   and the modes and deletes its files that no other preset and not the
   embedding model read. `says:` gives an entry's card its own words where
   „kommt dazu“ would be wrong: „Modell „Qwen 4 Q3“ wird von der Box
   gelöscht“, and taken back „kommt zurück“ (then llama-laden fetches the
   weights again). The Werkstatt files it from the page Modelltest's
   „Entfernen“ (`werkstatt modelltest sofort`), one card per model:

```
laib propose "Das Modell „Qwen 4 Q3 (Test)“ kommt von der Box, …" --set 'services/llama/values.yml:ENTFERNT_QWEN4_Q3={"alias":"qwen4-q3","label":"Qwen 4 Q3 (Test)"}'
```

## Consequences

- A new model, another quant or window is minutes: the card, the yes, a
  restart of llama; the weights then come in the background as before
  (`llama-laden`, every 30 minutes). No PR, no release, no template update.
- What was there and which is better (CLAUDE.md, #246): before, a preset
  was reviewed as a PR and shipped to every box; now a box's preset is the
  box's alone, reviewed by its owner on a card, and checked by machine. A
  preset worth keeping for every box still goes into `presets.json` by PR,
  and its `PRESET_` value then comes off the box (empty value).
- A box preset that replaces a shipped alias shadows it: what a later
  template changes about that alias does not reach the box until the value
  goes. The README says so.
- A template update that drops a field from `entries` while the box uses
  it does not load, so it is refused at propose with the sentence naming
  the field; the template keeps the field or the box's value changes
  first.
- The kernel grows by the check, the review's words and the card's line
  (`internal/state/entries.go`, about 145 lines with the rest); the cap
  rises with this ADR's reason.
- `entries` is generic: another template with a list the box extends
  (a model of the speech service, a feed) declares its own prefix, and
  nothing in the kernel names llama.
