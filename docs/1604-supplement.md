# 1604 supplement: machine drafts

The supplement is a separate sequence after the Gallica pages. It is not
the set of 28 Bodleian sides inserted at gaps in the main dictionary.
The [Oxford copy](https://digital.bodleian.ox.ac.uk/objects/462146c4-dadb-4aa5-b324-2d45e30e5ddd/)
(Bodleian Library, Arch. B d.13) ends the main dictionary on o2r, followed by
a blank verso. The supplement runs from p1r through ii4v inclusive. Its
IDs count leaves **relative to p1**, not the printed foliation:

- `supp-f0001r` and `supp-f0001v`: title and introductory matter.
- `supp-f0002r`: beginning of the dictionary entries.
- `supp-f0072v`: end of the entries and the full-width closing note.

The stable lookup is `sources/appendix.json` (canvas, signature, IIIF image,
dimensions and digest). Images: © Bodleian Libraries, University of Oxford,
[CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/).

## Reproduction

Run from the repository root. Use the native Kraken and Calamari Python
environments respectively for the two model steps. On Apple Silicon launch
the ARM interpreter natively, including its recognition subprocess.

1. `python3 scripts/acquire_appendix.py` fetches original images and verifies
   the IIIF boundary labels, image decoding and distinct hashes.
2. `arch -arm64 .cache/ocr-model/venv-kraken-arm64/bin/python scripts/segment_appendix.py`
   saves Kraken geometry and rectified crops. Optional `--part 0/4` through
   `--part 3/4` partition the work. Use `--follow` only during acquisition.
3. `arch -arm64 .cache/ocr-model/venv-calamari-arm64/bin/python scripts/recognize_appendix.py`
   uses `nippo-calamari-v2-styled`. Use `--follow` during segmentation.
4. Run `scripts/split_appendix_final.py` with the same Calamari interpreter
   to re-recognize the three cross-gutter detections above FINIS.
5. `python3 scripts/prepare_appendix.py` previews the available results;
   `--publish` is a **one-time** initialization of the Level 1 Markdown,
   compiled views and review geometry. It requires all 144 pages and
   refuses to replace existing records. Ordinary site and mirror builds
   include the supplement; deploy the mirror before publishing the UI.

The original scans are in `.cache/sources/bodleian/supplements/`. Keep
`.cache/ocr-model/appendix-v1/` for comparison: the segmentation, line images,
and model output precede the editable Markdown. These local files are not
distributed with the site. Compare a retrained model in a separate run on
the same crops; do not overwrite edits with the new output.

Machine draft does not imply visual or linguistic review. Header and body
separation is inferred, and split lines, decorative initials, asterisks,
display type and the closing matter need particular attention. The ornaments
on the introductory sides are not transcribed as words.
