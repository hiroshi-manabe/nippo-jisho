# Reader commentary for human-reviewed pages

## First campaign

The [approved pilot](commentary-pilot.md) sets the editorial direction.
The [coverage ledger](commentary-coverage.tsv) records a first editorial
pass over the 549 pages with applied Issues at baseline `baadf05d`
(f13–558, f573–574 and bodleian-f0090r). Counts are for line notes only.
The separate [source credits](commentary-sources.md) accompany these notes.

This pass used automated filtering and matching, original notes, selected
entry-level rewrites and spot checks. It is **not** certification that
each explanation has been individually verified against the scan. The
baseline commit retains the full working notes, including earlier readings
and observations omitted from the reader edition. Consult it when checking
uncertain print. The ledger is historical, not a live measure of completeness.

## Editorial purpose

Explain the dictionary, not the process of transcribing it. Write concise
English notes for someone reading the printed text alongside the scan.
The current human-reviewed Level 1 transcription is the baseline.

## Scope

Read every entry on every human-reviewed page, including pages that have
never had comments. On the opening pages, write new notes from the text and
scan. Elsewhere, evaluate existing notes against the current reading, fill
gaps and remove obsolete material. Apply the same editorial standard to both.

This is a separate pass **after** proofreading. The detailed line-by-line
notes required by the [AI review procedure](shared-ai-review-procedure.md)
serve a different purpose. Read every line, but do not require a published
note on every line. A page without notes is not necessarily unreviewed, and
a narrowly targeted correction Issue alone does not prove full-page review.
Record campaign coverage separately from note counts and Issue counts.

## What belongs in a note

- Identify a Japanese word with kana or likely kanji where useful. Explain
  historical forms, inflections, pronunciation, or a sense that differs from
  modern usage. Do not simply repeat the automatic reading hint.
- Explain unfamiliar Portuguese words, constructions and abbreviations.
  Give a modern equivalent when it clarifies the definition or example.
- Explain how a quotation, example or cross-reference bears on the entry.
  Mention typography or layout when it changes how the passage is read.
- Preserve evidence of damaged print, possible misprints, ambiguous readings
  and differences between copies. Identify the witness and location when
  known. Distinguish visible text, a reading supplied from another copy,
  and a conjecture. Preserve substantive human observations and citations.

Read through line, column and page breaks before writing. Put an entry-wide
note on its opening line and a local observation on the line it concerns.
Avoid repeating the same explanation on continuation lines. Prefer one or
two sentences; give difficult passages the space they need. State uncertainty
directly. Do not invent a rationale for a human reading or present a possible
kanji identification as established fact.

## What to remove

Delete routine accounts of OCR errors, review passes, confidence scores,
editorial conversations and corrections to typeface, spacing, hyphens or
punctuation. For example, omit “Changed S. to italic.” If the abbreviation
itself needs explaining, explain its function instead. Rewrite notes that
discuss a superseded reading as though it were still the text. Retain an
alternative only when it remains informative and is supported by evidence.

## Sources

Use the [NINJAL headword data record](headword-data.md) for full credits,
version, source link and CC BY 4.0 terms. Keep that record accessible from
the published commentary and any export that relies on it. Use a compact
reference such as “NINJAL, entry …” for a borrowed identification or a
meaningful comparison; identify adaptations where applicable. Do not repeat
license boilerplate in individual notes. NINJAL helps identify the word;
it does not establish what the type on this page looks like.

Keep other sources traceable too. Before shortening an old note, make sure
its unique evidence or source locator is not lost.

## Pilot and safeguards

1. Pilot the policy on an early page without comments, a middle page with
   existing notes and a later page with substantial human corrections.
   Include a passage checked against another copy. Compare before and after
   with the human editor before scaling up.
2. Start each batch from the latest applied human corrections. Defer pages
   with pending changes. Read the complete entries, consult the scans and
   references as needed, then reread the revised notes against the text.
3. Change only persistent line notes. Do not edit transcriptions, typefaces,
   line IDs, geometry, reading hints, review status or Issue history. Report
   suspected transcription errors separately for human judgment.
4. Recompile and regenerate the derived views. Compare the parsed records
   before and after with only line notes removed; require exact equality.
   Check that no new edits arrived during the batch, inspect the rendered
   notes and record the covered page IDs, including pages left without notes.
