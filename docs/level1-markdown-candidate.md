# Level 1 Markdown Format, Version 1

## Status and priority

This is the adopted human-authoring format for Level 1 diplomatic transcription. Adoption follows a six-page, 526-line corpus test and a timed two-page production simulation on previously untranscribed consecutive pages.

The design priority is faithful, readable, and efficient Level 1 work. Later structural layers are a secondary compatibility concern: Level 1 retains stable references and does not discard visible evidence, but ordinary transcription is not made more complex merely to anticipate a complete Level 2 schema.

Level 1 may be read with the full help of historical Japanese, Jesuit romanization, and Portuguese context. Those perspectives belong in later review passes and can identify a likely visual error, but every resulting correction must be confirmed against the scan. What remains outside Level 1 is the added analysis—morpheme boundaries, normalized Japanese, grammatical interpretation, and translation—not the knowledge used to read the type.

An automatic kana rendering of probable Japanese spans is therefore permitted as a **derived review aid**, but it is not Level 1 data. It must not be written into the compact Markdown or generated page JSON, submitted as a correction, or used to change the diplomatic transcription silently. Its purpose is to externalize a reader's mental conversion and expose implausible romanized forms for renewed comparison with the scan. The rendering may be regenerated or improved at any time without creating a new Level 1 version.

## Source of truth and generated data

External-review interchange can also represent provisional candidates with
`lineation: unchecked`, preserving `physical_lineation_checked: false` through
export/parse. This does not certify them or publish them as canonical pages.
After a complete validated review the importer sets lineation checked and
creates canonical Markdown/JSON, retaining the original provisional wrapper.
Inter-run space font ownership may be normalized by Markdown; visible text and
all non-space glyph typography/layout must remain unchanged during conversion.

Human editors work in `pilot/format-v1-trial/level1-source/*.md`. The compiler validates these files and generates `level1/*.json` for machine interchange and the existing page renderer. The JSON is not edited independently.

Run from the repository root:

```sh
python3 scripts/compile_level1_markdown.py compile \
  pilot/format-v1-trial/level1-source \
  pilot/format-v1-trial/level1
```

Use `--check` to verify that committed JSON is current without rewriting it.

## Example

```markdown
---
format: nippo-level1-markdown
version: 1
id: bnf-f0248
source: BnF Gallica
view: f248
url: https://gallica.bnf.fr/ark:/12148/bpt6k852354j/f248.item
sha256: 013dfec07420703620440be7d1d7e5ac07ba8327e4d21ea78217904949793aa8
scope: full_dictionary_text_and_furniture
origin: direct_from_scan
wikisource: false
lineation: checked
status: scan_confirmed
---

## column-1 [column] Column 1

[c1-l021] Gǒyen. Tçuyoi yen. *Grande, & poderoſa*
[c1-l022 >] *amizade. Vt,* Gǒyẽuo motte tanomu.
...
[c1-l037 >] *gũ ſenhor principal.* || {mark} *(* || {word}*grande.*
[c1-l038] Gozadocoro. *Lugar onde eſtá algum ſenhor*
```

The file is ordinary Markdown except for a small line-prefix and placement vocabulary.

## Minimal syntax

| Form | Meaning |
| --- | --- |
| `## zone-id [kind] Label` | Begin a physical page zone. |
| `> Note` | Attach a non-transcribed note to the current zone. |
| `[c1-l001] text` | Record one physical line with a stable ID. |
| `[c1-l002 >] text` | Record relative indentation level 1. |
| `[catch-l001 >>] text` | Place the whole line at the far right. |
| `[c1-l001 initial=2] AFIru.` | Mark the first visible character as an enlarged initial spanning two physical lines. |
| `*text*` | Printed italic type. Roman is the default. |
| `**text**` | Printed display type. |
| `main || far right` | Put the following segment at the far right of the same physical line. |
| `{word}text` | Give an exceptional far-right segment a local stable name. |

Zone kinds and metadata values are explicit strings rather than hidden filename conventions. Blank lines are for readability and have no documentary meaning.

## What remains explicit

The compact form retains:

- canonical source URL and master-image checksum;
- review provenance and page scope;
- physical page zones and their order;
- stable physical-line identifiers;
- visible text in physical order;
- roman, italic, and display type;
- relative indentation;
- exceptional far-right placement;
- enlarged initials and their physical line span;
- optional named spans only where a smaller stable target is actually needed;
- non-textual notes for ornaments, later stamps, and similar copy features.

It does not encode entry boundaries, normalize abbreviations, join divided words, reassign displaced text, or translate the source.

The `status` field records review maturity:

- `visual_draft`: the initial scan-derived transcription and physical lineation exist;
- `context_reviewed`: Japanese/romanization and Portuguese-context passes are complete;
- `scan_confirmed`: all flags have been adjudicated, every line and the page's confusable glyphs have been audited at useful enlargement, and a fresh complete sweep has produced no new correction candidate;
- `human_checked`: a named human reviewer has compared both columns and the page furniture with the current generated view.

The legacy `trial_reviewed` value is accepted only for existing pilot pages whose earlier history does not map cleanly onto these production states. New work must use the production vocabulary. Human review progress is recorded independently at column granularity until all three units qualify the page for `human_checked`. The procedure is maintained in the [Provisional Transcription Reading Guide](transcription-reading-guide.md#review-passes).

## Exceptional spans and later compatibility

Named spans are optional and should remain rare. The six-page adoption corpus needs them only for the physical `(grande.` and `(o homem.` cases:

```markdown
[c1-l037 >] *gũ ſenhor principal.* || {mark} *(* || {word}*grande.*
```

This preserves the mark and displaced word independently without asserting their meaning. The existing compatibility check can refer to `c1-l037@mark` or `c1-l037@word`, but such later use is not the reason ordinary lines carry IDs.

A label names the entire cell, not a single typeface run. Use normal inline markup inside it: `|| {word}*diz,* Vototoxi.` is one labelled cell containing italic and roman text. A label may appear only once per physical line.

The production simulation reused the same syntax without modification:

```markdown
[c2-l028 >] *guerra.* || {mark} *(* || {word}*o homem.*
```

The working rule is: preserve what a later layer may need, but postpone deciding what that layer will mean.

## Enlarged initials across physical lines

Internal alphabetical sections regularly begin with an enlarged first letter that extends beside following physical lines. The 59-page corpus contains twenty-one confirmed examples: `ADA` on `f18`; `AFIru` and `AGAme` on `f19`; `AI` on `f21`; `AMA` on `f25`; `AN` on `f29`; `APPare` and `AQE` on `f31`; `ARA` on `f33`; `ASA` on `f36`; `ATA` on `f38`; `AVA` on `f41`; `AXE` on `f43`; `AYA` on `f45`; `AZA` on `f46`; the decorated `BA` on `f47`; `BE` on `f53`; `BI` on `f55`; `BO` on `f58`; `BV` on `f62`; and `GV` on `f248`. This is observable recurring typography, not inferred entry structure.

The annotation remains on the line to which the character belongs textually:

```markdown
[c1b-l001 initial=2] AFIru. *Adem.*
[c1b-l002] Afǒ. i. Vtçuqe. *Paruo, tollo.*
```

The compiler preserves the ordinary plain text `AFIru.` while splitting its first character into a run with `layout: "large-initial"` and `line_span: 2`. The value is observational rather than fixed: f47 uses `initial=4` for its four-line decorated `B`. The compiler does not merge physical lines or attempt facsimile reconstruction. Review-image geometry gives the owning line a taller crop containing the complete initial; overlap with following lines is intentional.

## Deliberate limits

- Exact compositor spacing remains available in the scan; the transcription records word separation, indentation level, and exceptional placement rather than pixel geometry.
- Literal asterisks and the literal delimiter ` || ` have not yet occurred in the sample. An escaping convention must be defined if the wider corpus contains them.
- The current files contain no reading that remains materially unresolved after enlargement and contextual review. A lightweight uncertainty notation will be added in a compatible revision only when a real case requires it.
- The compiler supports the indentation and placement patterns observed in the six-page adoption corpus. New syntax should be added from evidence, not pre-emptively.

## Evaluation criterion

The format was adopted because editors can read and correct the Markdown directly, regenerate identical validated page data, and preserve all evidence needed for later re-evaluation. Full entry extraction and continuous-text modelling remain outside Level 1 requirements; only a small compatibility check is retained to guard against obvious information loss.

Across the six-page adoption corpus, the human-authored files occupy 724 lines and 29,594 bytes. Their generated pretty-printed JSON occupies 6,926 lines and 155,958 bytes. Size alone is not an adoption criterion, but the reduction reflects how much repetitive machine syntax editors no longer have to navigate. The decisive production evidence is recorded in the [f249–f250 simulation](../pilot/production-simulation/f0249-f0250.md).
