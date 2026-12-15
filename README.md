# Nippo Jisho Project

> **Relay retirement (2026-12-13).** Use Astra directly in interactive Codex sessions for new work. Do not queue ZIPs or wait for relay pickup. Keep blind reviews in separate sessions with only the permitted review materials. Preserve the existing validation and approval steps. Relay instructions below are historical.

The current [external AI review experiment](docs/external-ai-review-experiment.md)
uses the [shared review procedure](docs/shared-ai-review-procedure.md), with a
blind historical evaluation before any live imports.

This project aims to create a reusable, openly available edition of the *Vocabulario da Lingoa de Iapam* (1603–1604), commonly known in Japanese as the *Nippo Jisho* (日葡辞書).

The current page-by-page transcription and correction interface is published at [Nippo Jisho · Human Review](https://hiroshi-manabe.github.io/nippo-jisho/).

Stable copies of all 651 Gallica scan leaves are served from the separate [Cloudflare Scan-Image Mirror](https://nippo-jisho-images.pages.dev/). The mirror and its reproducible local deployment procedure are documented in [Cloudflare scan-image mirror](docs/image-mirror.md). Source gallica.bnf.fr / Bibliothèque nationale de France.

The work will proceed from scans of the original dictionary and other public-domain source material. Existing transcriptions may be used where their terms permit, but every imported reading should remain verifiable against a specific page of the original. The project will not reproduce a modern copyrighted Japanese translation; it will produce a new transcription, restoration, and translation.

## Why the project is layered

Completing every entry from transcription through polished translation before moving to the next would make an unfinished project difficult to reuse. Instead, the dictionary will be developed in successive, publishable stages. Each stage should cover as much of the dictionary as possible and remain useful even if later work is delayed or never completed.

The four stages are:

1. **Source package and diplomatic transcription** — page images, stable references, and a faithful transcription of the printed text.
2. **Structured dictionary data** — entries and their components represented as searchable, machine-readable data.
3. **Japanese-readable edition** — Japanese-script restoration of the romanized Japanese and a new Japanese translation of the Portuguese.
4. **Annotated public edition** — editorial notes, cross-references, search, and a reader-friendly presentation.

The complete plan, including deliverables and completion criteria, is described in the [Four-Stage Project Roadmap](docs/four-stage-roadmap.md). Current activity is recorded in [Project Status](STATUS.md).

The [Source and Image Policy](docs/source-policy.md) defines the Gallica/BnF copy as the canonical image source, Wikimedia Commons as a mirror, and Wikisource as an evaluated but rejected production transcription base.

The complete high-resolution source cache can be obtained with the resumable procedure in [Gallica Source Acquisition](docs/source-acquisition.md).

The [missing-leaf supplementation plan](docs/missing-leaf-supplementation.md)
maps Bodleian scans for all seven missing folio pairs and prepares them as
separately attributed, AI-unreviewed OCR drafts.

The current high-resolution reading experiment is described in [Tiled Visual Review](docs/tiled-visual-review.md).

The [line-clipping repair campaign](docs/clipping-repair-campaign.md) records the
new complete-column coverage audit, beginning with the f121–f145 pilot.

The adopted [Level 1 page-transcription format](docs/page-transcription-format-v1-candidate.md) and its [229-page corpus](pilot/format-v1-trial/README.md) now cover 22,380 physical lines. The [compact Level 1 Markdown format](docs/level1-markdown-candidate.md) is the human-readable authoring form and regenerates the validated machine representation. Adoption evidence and timing are recorded in the [f249–f250 production simulation](pilot/production-simulation/f0249-f0250.md); sequential production reports now run from [`f15`](pilot/production-review/bnf-f0015.md) through [`f237`](pilot/production-review/bnf-f0237.md).

The [dictionary-wide human review interface](pilot/human-review/README.md) navigates all 651 acquired Gallica leaves and distinguishes 229 canonical Level 1 pages, 402 editable machine-provisional OCR candidates, and 20 scan-only leaves. Provisional display never promotes a candidate or claims that its physical lineation has been checked. The public implementation follows the [Human Review and Correction Workflow](docs/human-review-workflow.md): a thumbnail overview, compact line editing, adaptive complete-glyph crops from one mirrored Gallica page image, an in-context two-level transcription reference, clipboard-to-Issue submission, and correction-history measures that do not claim final verification.

Daily linguistic review now begins with the compact [Transcription Cheat Sheet](docs/transcription-cheat-sheet.md). Its claims, qualifications, and source provenance are developed in the [Historical Language Notes](docs/historical-language-notes.md); scan-adjudicated mistakes from the pilot remain in the [Provisional Transcription Reading Guide](docs/transcription-reading-guide.md).

The project has also acquired NINJAL's CC BY 4.0 [Nippo Jisho Headword Data](docs/headword-data.md), a 32,878-record external reference for post-checkpoint coverage validation and provisional entry scaffolding.

The private [experimental recognition engine](docs/ocr-model.md) turns reviewed `f13`–`f150` line images into a page-disjoint training benchmark. Its selected book-specific Calamari model reaches 3.30% diplomatic character error on untouched test pages, improving substantially on the earlier TrOCR experiments while still requiring scan-based human review. The calibrated [OCR-Assisted Reading Policy](docs/ocr-assisted-reading.md) uses locally aligned feature evidence rather than treating whole-line OCR as an authority.

The [Calamari Page-Draft Pipeline](docs/calamari-page-drafts.md) tests that recognizer in a genuinely page-first setting: blind line segmentation, native-scan line crops, raw OCR drafts, and a comparison layer opened only after inference. The audited [OCR-to-Level-1 bridge](docs/ocr-page-data.md) now uses those independent drafts as the provisional reading baseline for human-unreviewed f161–f237 while retaining stable structure, browser geometry, explicit quarantines, and mandatory human review.

The [dictionary-wide OCR layout evidence plan](docs/ocr-layout-evidence.md)
preserves raw baselines, polygons, recognition, and scan provenance separately
from both Level 1 text and human-review rectangles.  It is the reproducible
input to the geometry-improvement campaign, especially for `f171`–`f237` and
older reconstructed geometry.

The experimental [Scan-first Level 1 Bootstrap](docs/ocr-scan-bootstrap.md) now supplies the missing step for leaves with no existing structure. Its dictionary-wide run generated all 392 requested candidates for f251–f642 and passed a 14-page held-out gate at 99.92% body-row recall, 99.61% precision, and 97.14% diplomatic character accuracy. Together with the earlier f238–f247 batch, all previously unstructured dictionary leaves in that span now have self-contained machine-provisional page data. Page furniture, enlarged initials, complete line geometry, and the transcription itself remain mandatory visual-review gates before those candidates can enter the canonical corpus.

## Working principles

- **Evidence remains visible.** Every reading should point back to its page and location in the source.
- **Source and interpretation remain distinct.** Transcription, Japanese restoration, and translation are stored separately.
- **Uncertainty is recorded.** Difficult readings are marked with confidence or editorial notes rather than silently resolved.
- **Every stage is publishable.** A release does not have to wait for the final annotated edition.
- **Corrections are traceable.** Later improvements should not erase earlier evidence or obscure editorial decisions.

## Initial approach

The completed [Transcription-Format Pilot](docs/transcription-format-pilot.md) surveyed varied pages and established version 1 of the page-transcription format. The project is now preparing bounded Stage 1 production with a human column-review checkpoint. A smaller end-to-end pilot will separately take representative material through all four stages to test the wider data model.

## Current status

The project is currently in **Level 1 production validation**. The format has been adopted, `f14` has completed human review, sequential canonical transcription runs through `f237`, and machine-provisional scan-first candidates now cover the remaining ordinary dictionary span through `f642`. See [Project Status](STATUS.md) for the current focus and the distinction between generated candidates and reviewed canonical pages.
