import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.build_public_review import alternate_tilde_carrier, transcription_version


ROOT = Path(__file__).resolve().parents[1]


class PublicReviewRegressionTests(unittest.TestCase):
    def test_reading_choices_are_exact_and_display_only(self):
        from scripts.build_public_review import add_reading_choices
        line = dict(id='l', text='¶ pẽr- iã aa õ', runs=[])
        page = dict(page_id='test', zones=[dict(lines=[line])])
        def add(match, alternative, source=None):
            add_reading_choices(page, [dict(line='l', source_text=source or line['text'],
                                            match=match, alternative=alternative)])
        add('pẽr-', 'par-', 'old')
        self.assertNotIn('reading_choices', line)
        with self.assertRaises(ValueError):
            add('a', 'x')
        add('pẽr-', 'par-')
        add('iã', 'ĩa')
        add('aa', 'aba')
        add('õ', 'o')
        self.assertEqual([c['indices'] for c in line['reading_choices']], [[3],[7,8],[10],[13,14]])
        self.assertEqual(line['text'], '¶ pẽr- iã aa õ')

    def test_new_pages_have_explicit_precommit_revisions_only_in_local_validation(self):
        from scripts.build_public_review import git_file_revisions
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'new.md'
            source.write_text('new page')
            with patch('scripts.build_public_review.subprocess.check_output', return_value=''):
                with patch.dict('os.environ', {}, clear=True):
                    with self.assertRaises(RuntimeError):
                        git_file_revisions(root, [source])
                with patch.dict('os.environ', {'NIPPO_PRECOMMIT_BUILD': '1'}, clear=True):
                    self.assertEqual(git_file_revisions(root, [source])['new.md'][0], 'uncommitted')
                with patch.dict('os.environ', {'NIPPO_PRECOMMIT_BUILD': '1', 'GITHUB_ACTIONS': 'true'}, clear=True):
                    with self.assertRaises(RuntimeError):
                        git_file_revisions(root, [source])

    def test_submission_message_cleanup_uses_payload_snapshot(self):
        script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const app = fs.readFileSync('site/app.js', 'utf8');
const context = {}; vm.createContext(context);
vm.runInContext(app.slice(app.indexOf('function clearSubmittedMessages('), app.indexOf('function markSubmissionOpened(')), context);
const edits = {a:{message:'sent', after:'change', note_after:'durable'}, b:{message:'new'}, c:{message:'not submitted'}, d:{second_opinion:true}};
context.clearSubmittedMessages(edits, {a:'sent', b:'old', missing:'sent'});
assert.equal(edits.a.message, undefined);
assert.equal(edits.a.after, 'change');
assert.equal(edits.a.note_after, 'durable');
assert.equal(edits.b.message, 'new');
assert.equal(edits.c.message, 'not submitted');
assert.equal(edits.d.second_opinion, true);
context.clearSubmittedMessages(edits, {});
assert.equal(edits.b.message, 'new');
"""
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_local_tilde_markers_resolve_once_and_reconcile(self):
        script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const app = fs.readFileSync('site/app.js', 'utf8');
const context = {}; vm.createContext(context);
vm.runInContext(app.slice(app.indexOf('function pageLineMap('), app.indexOf('function loadPageWorkspace(')), context);
const resolve = context.resolveTildeMarkers;
for (const [before, after] of [['*alguã','algũa'], ['algũa*','alguã'], ['não*','naõ'], ['*naõ','não'], ['[alguã*], {*não}.','[algũa], {naõ}.'], ['*ALGUÃ','ALGŨA'], ['*algu'+'a\u0303','algũa']]) {
  assert.equal(resolve(before), after);
  assert.equal(resolve(after), after); // Never swap twice on later saves.
}
for (const value of ['word*', '*ã', '*aão', '*ãõ', '*q̃', '*alguã*', '**alguã', '*']) assert.equal(resolve(value), value);
const page = {zones: [{lines: [{id:'x', text:'algũa', note:'note', transcription_version:'v2', runs:[{text:'algũa', typeface:'roman'}]}]}]};
const base = {before:'alguã', after:'*alguã', base_line_version:'v1', note_before:'note', note_after:'note', nasal_restorations:[{index:1}]};
assert.equal(Object.keys(context.reconcileEdits(page, {x:base}).reconciled).length, 0);
assert.equal(base.after, '*alguã'); // Reconciliation does not mutate source records.
const retained = context.reconcileEdits(page, {x:{...base, message:'Check this'}}).reconciled.x;
assert.equal(retained.after, 'algũa'); assert.equal(retained.message, 'Check this');
assert.equal(retained.nasal_restorations, undefined);
assert.equal(context.reconcileEdits(page, {x:{...base, after:'*word'}}).reconciled.x.after, '*word');
"""
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_selection_sweep_reconciles_unopened_pages_and_prunes_selection(self):
        script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const app = fs.readFileSync('site/app.js', 'utf8');
const pages = [1,2,3,4,5].map(leaf => ({leaf, page_id: `p${leaf}`, processed: true, transcription_version: 'v2', zones: [{lines: [{id: 'line', text: 'new', note: 'note', transcription_version: 'v2', runs: [{typeface: 'roman', text: 'new'}]}]}]}));
const storage = new Map();
const edit = {before: 'old', after: 'new', note_before: 'note', note_after: 'note', base_line_version: 'v1'};
storage.set('e:p1', {schema: 5, transcription_version: 'v1', edits: {line: edit}, dismissed_suggestions: ['keep']});
storage.set('e:p2', {schema: 5, transcription_version: 'v1', edits: {line: {...edit, second_opinion: true}}});
storage.set('e:p3', {schema: 5, transcription_version: 'v1', edits: {missing: edit}});
storage.set('s:p4', {schema: 5, transcription_version: 'v2', status: 'draft', reviewed_no_changes: true});
storage.set('s:p5', {schema: 5, transcription_version: 'v1', status: 'draft', reviewed_no_changes: true});
const state = {corpus: {pages}, byLeaf: new Map(pages.map(p => [p.leaf,p])), edits: {}, submissions: {}, suggestionDismissals: {}};
const selectedLeaves = new Set([1,2,3,4,5]);
const saved = [];
const context = {state, selectedLeaves, structuredClone, storageJSON: key => storage.get(key), localStorage: {setItem: (key, value) => storage.set(key, JSON.parse(value))}, editStorageKey: p => `e:${p.page_id}`, submissionStorageKey: p => `s:${p.page_id}`, saveWorkspace: p => {saved.push(p.page_id); storage.set(`e:${p.page_id}`, {schema:5, transcription_version:p.transcription_version, edits:structuredClone(state.edits[p.page_id])});}};
vm.createContext(context);
vm.runInContext(app.slice(app.indexOf('function savedCorrectionCount('), app.indexOf('function renderBatchControls(')) + app.slice(app.indexOf('function pageLineMap('), app.indexOf('function loadPageWorkspace(')), context);
const orphans = context.reconcileSavedWorkspaces();
assert.deepEqual(saved, ['p1','p2']); // untouched pages are not initialized
assert.equal(orphans[0].page_id, 'p3');
assert.equal(context.savedCorrectionCount(pages[0]), 0);
assert.equal(selectedLeaves.has(1), false); // incorporated correction is no longer pending
assert.equal(selectedLeaves.has(2), true);
assert.equal(selectedLeaves.has(4), true); // explicit no-change acknowledgment remains eligible
assert.equal(context.hasPendingSubmission(pages[3]), true);
assert.equal(selectedLeaves.has(5), false); // a changed baseline invalidates that acknowledgment
assert.equal(storage.get('s:p5').reviewed_no_changes, false);
assert.equal(state.edits.p2.line.second_opinion, true);
assert.equal(state.edits.p2.line.comment_review_needed, true);
assert.equal(state.suggestionDismissals.p1.has('keep'), true);
assert.equal(storage.get('e:p3').transcription_version, 'v1');
assert.equal(storage.get('e:p3').edits.missing.after, 'new');
// A later sweep must check in-memory edits too, rather than a loaded-page cache.
state.edits.p2.line = {...edit, before:'new', base_line_version:'v2'};
context.reconcileSavedWorkspaces([pages[1]]);
assert.equal(selectedLeaves.has(2), false);
assert.equal(context.savedCorrectionCount(pages[1]), 0);
"""
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rebase_clears_incorporated_edits_but_keeps_pending_annotations(self):
        script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const app = fs.readFileSync('site/app.js', 'utf8');
const source = app.slice(app.indexOf('function pageLineMap('), app.indexOf('function loadPageWorkspace('));
const context = {}; vm.createContext(context); vm.runInContext(source, context);
const line = {id: 'c1-l001', text: 'new', note: 'new note', transcription_version: 'v2', runs: [{text: 'new', typeface: 'roman'}]};
const page = {zones: [{lines: [line]}]};
const base = {before: 'old', after: 'new', note_before: 'old note', note_after: 'old note', base_line_version: 'v1'};
const reconcile = edit => context.reconcileEdits(page, {'c1-l001': edit}).reconciled;
// The migrated workspace always supplies note_after, even when never edited.
assert.equal(Object.keys(reconcile(base)).length, 0);
assert.equal(Object.keys(reconcile({...base, before: 'new', base_line_version: 'v2', base_changed: true})).length, 0);
assert.equal(Object.keys(reconcile({...base, note_after: 'new note'})).length, 0);
assert.equal(Object.keys(reconcile({...base, after: '[new]'})).length, 0);
for (const extra of [{message: 'Please check'}, {second_opinion: true}, {note_after: 'my independent note'}]) {
  const edit = reconcile({...base, ...extra})['c1-l001'];
  assert.equal(edit.before, 'new'); assert.equal(edit.after, 'new');
  assert.equal(edit.note_before, 'new note');
  assert.equal(edit.note_after, extra.note_after || 'new note');
  assert.equal(edit.comment_review_needed, true);
  for (const [key, value] of Object.entries(extra)) assert.equal(edit[key], value);
}
// Do not discard a requested italic change merely because plain text matches.
assert.equal(reconcile({...base, after: '{new}'})['c1-l001'].after, '{new}');
assert.equal(reconcile({...base, after: 'different'})['c1-l001'].after, 'different');
// Comment-only work must adopt upstream text, not restore the old text.
const comment = reconcile({...base, after: 'old', message: 'Check this'})['c1-l001'];
assert.equal(comment.after, 'new'); assert.equal(comment.message, 'Check this');
const mixed = context.reconcileEdits(page, {'c1-l001': base, missing: base});
assert.equal(Object.keys(mixed.reconciled).length, 0);
assert.equal(mixed.orphaned.missing.after, 'new');
assert.equal(reconcile({...base, base_line_version: 'v2', after: 'local'})['c1-l001'].after, 'local');
"""
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_commentary_stage_is_explicit_and_separate_from_human_counts(self):
        script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const app = fs.readFileSync('site/app.js', 'utf8');
const source = app.slice(app.indexOf('function reviewStageLabel('), app.indexOf('function shortBaselineDate('));
const context = {}; vm.createContext(context); vm.runInContext(source, context);
const label = context.reviewStageLabel;
assert.equal(label({processed: false}), 'Scan only');
assert.equal(label({processed: true, ai_checked: false}), 'Machine draft');
assert.equal(label({processed: true, ai_checked: true, notes: ['many notes'], corrections: {issues_applied: 3}}), 'AI checked');
assert.equal(label({processed: true, commentary_review: {completed_at: '2026-09-05'}, corrections: {issues_applied: 0}}), 'AI reviewed with commentary');
"""
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_public_corpus_exposes_ocr_candidates_without_promoting_them(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [
                    "python3",
                    str(ROOT / "scripts" / "build_public_review.py"),
                    "--output",
                    directory,
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            corpus = json.loads(
                (Path(directory) / "corpus.json").read_text(encoding="utf-8")
            )
            reference = (
                Path(directory) / "reference" / "cheat-sheet.html"
            ).read_text(encoding="utf-8")
        pages = {page["page_id"]: page for page in corpus["pages"]}
        self.assertIn("href='../reference.css'", reference)
        states = [page["data_state"] for page in corpus["pages"]]
        from scripts.build_public_review import ocr_candidate_sources
        canonical_ids = {p.stem for p in (ROOT / 'pilot/format-v1-trial/level1').glob('*.json')}
        candidate_ids = set(ocr_candidate_sources(ROOT)) - canonical_ids
        self.assertEqual({p['page_id'] for p in corpus['pages'] if p['data_state'] == 'canonical_level1'}, canonical_ids)
        self.assertEqual({p['page_id'] for p in corpus['pages'] if p['data_state'] == 'machine_provisional'}, candidate_ids)
        self.assertEqual({p['page_id'] for p in corpus['pages'] if p['data_state'] == 'scan_only'}, set(pages) - canonical_ids - candidate_ids)
        supplements = [page for page in corpus['pages'] if page.get('supplemental')]
        appendix = [page for page in corpus['pages'] if page.get('appendix')]
        self.assertEqual([p['page_id'] for p in appendix],
                         [f'supp-f{i:04d}{side}' for i in range(1,73) for side in 'rv'])
        self.assertEqual(corpus['pages'][-144:], appendix)
        for page in appendix:
            self.assertTrue(page['processed'])
            self.assertTrue(page['iiif_highres'].endswith('/appendix/'+page['page_id']+'-full.jpg'))
            self.assertFalse(page['supplemental'])
        expected_supplements = json.loads((ROOT / 'sources/supplemental-pages.json').read_text())['pages']
        self.assertEqual({p['page_id'] for p in supplements}, {p['id'] for p in expected_supplements})
        for page in supplements:
            for key in ('thumbnail', 'iiif_preview', 'iiif', 'iiif_highres'):
                self.assertTrue(page[key].startswith('https://nippo-jisho-images.pages.dev/supplements/'))
            self.assertEqual(page['ai_checked'], bool(page.get('commentary_review')))
        self.assertTrue(
            all(
                line.get("reading_hint_status") in {"available", "unavailable", "not_applicable"}
                for page in corpus["pages"] if page["processed"]
                for zone in page["zones"] for line in zone["lines"]
            )
        )

        for page in corpus["pages"]:
            if page["processed"]:
                self.assertRegex(page["baseline_commit"], r"^[0-9a-f]{40}$")
                self.assertIn("T", page["baseline_updated_at"])

    def test_external_ai_assignment_stays_concise_and_links_references(self):
        work = ROOT / "pilot" / "human-review" / "ai-geometry-work"
        readme = (work / "README.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(readme.splitlines()), 60)
        for name in ("FORMAT.md", "GEOMETRY-GUIDE.md", "IMPORT-LOG.md"):
            self.assertTrue((work / name).is_file())
            self.assertIn(f"]({name})", readme)

    def test_external_ai_behavioral_example_is_a_real_completed_review(self):
        review_root = ROOT / "pilot" / "human-review"
        example_guide = (
            review_root / "ai-geometry-examples" / "README.md"
        ).read_text(encoding="utf-8")
        reviewed_path = (
            review_root / "ai-geometry-work" / "bnf-f0053-reviewed.json"
        )
        reviewed = json.loads(reviewed_path.read_text(encoding="utf-8"))
        lines = [
            line
            for column in reviewed["columns"].values()
            for line in column["lines"]
        ]

        self.assertIn("../ai-geometry-work/bnf-f0053-reviewed.json", example_guide)
        self.assertEqual(
            reviewed["response_status"], "completed_independent_ai_line_review"
        )
        self.assertTrue(lines)
        self.assertTrue(all(line["observed_text"] is not None for line in lines))
        self.assertTrue(any(line["assessment"] == "uncertain" for line in lines))
        self.assertTrue(any("note" in line for line in lines))

    def test_tilde_carrier_swap_requires_exactly_two_adjacent_vowels(self):
        self.assertEqual(alternate_tilde_carrier("não", 1), "naõ")
        self.assertEqual(alternate_tilde_carrier("huã", 2), "hũa")
        self.assertEqual(alternate_tilde_carrier("poẽ", 2), "põe")
        self.assertIsNone(alternate_tilde_carrier("Gõye", 1))
        self.assertIsNone(alternate_tilde_carrier("casa", 1))

    def test_legacy_external_ai_archive_has_inputs_for_every_return(self):
        work = ROOT / "pilot" / "human-review" / "ai-geometry-work"
        returned = sorted(
            work.glob("bnf-f[0-9][0-9][0-9][0-9]-*.json")
        )
        self.assertTrue(returned)
        returned_pages = {path.name[:9] for path in returned}
        self.assertEqual(
            returned_pages,
            {f"bnf-f{number:04d}" for number in range(31, 126)},
        )
        base_pages = {
            path.stem
            for path in work.glob("bnf-f[0-9][0-9][0-9][0-9].json")
        }
        self.assertEqual(base_pages, returned_pages)
        for page_id in returned_pages:
            record = json.loads((work / f"{page_id}.json").read_text(encoding="utf-8"))
            self.assertEqual(record["page"], page_id)
            self.assertEqual(record["default_response_mode"], "geometry_and_text")

    def test_geometry_only_import_requires_explicit_opt_in(self):
        review = ROOT / "pilot" / "human-review" / "ai-geometry-work" / "bnf-f0042-reviewed.json"
        with tempfile.NamedTemporaryFile(suffix=".json") as geometry:
            geometry.write(
                (ROOT / "pilot" / "human-review" / "line-geometry.json").read_bytes()
            )
            geometry.flush()
            command = [
                "python3",
                str(ROOT / "scripts" / "import_ai_geometry_review.py"),
                str(review),
                "--geometry",
                geometry.name,
                "--reviewed-at",
                "2026-08-13",
            ]
            rejected = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("AI review is not complete", rejected.stderr)
            accepted = subprocess.run(
                [*command, "--allow-geometry-only"], capture_output=True, text=True
            )
            self.assertEqual(accepted.returncode, 0, accepted.stderr)

    def test_completed_review_requires_explicit_transcription_drift_opt_in(self):
        review = ROOT / "pilot" / "human-review" / "ai-geometry-work" / "bnf-f0053-reviewed.json"
        with tempfile.NamedTemporaryFile(suffix=".json") as geometry:
            geometry.write(
                (ROOT / "pilot" / "human-review" / "line-geometry.json").read_bytes()
            )
            geometry.flush()
            command = [
                "python3",
                str(ROOT / "scripts" / "import_ai_geometry_review.py"),
                str(review),
                "--geometry",
                geometry.name,
                "--reviewed-at",
                "2026-08-19",
            ]
            rejected = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn(
                "canonical transcription differs from the version reviewed by the AI",
                rejected.stderr,
            )
            accepted = subprocess.run(
                [*command, "--allow-transcription-drift"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(accepted.returncode, 0, accepted.stderr)

    def test_edited_lines_preserve_typeface_and_submission_state(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        document = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        self.assertIn("function styledVisualDiff(line, after)", app)
        self.assertIn("renderStyledSlice(line.runs", app)
        self.assertIn("persistSubmission(page, 'awaiting', record?.reviewed_no_changes", app)
        self.assertIn("persistSubmission(state.currentPage, 'submitted')", app)
        self.assertIn("Did you submit the GitHub Issue?", document)
        self.assertIn("Submit again", document)

    def test_line_editor_has_transcription_character_palette(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        styles = (ROOT / "site" / "styles.css").read_text(encoding="utf-8")
        for key, character in {
            "0": "ß", "1": "ſ", "2": "ç", "3": "◌̃", "4": "◌̀", "5": "◌́",
            "6": "ǒ", "7": "ǔ", "8": "ô", "9": "û",
        }.items():
            self.assertIn(f"'{key}': {{label: '{character}'", app)
        self.assertIn("function applyDecoration(area, mark)", app)
        self.assertIn("data-character-key", app)
        self.assertIn("Literal digits", app)
        self.assertIn("event.preventDefault()", app)
        self.assertIn(".character-palette", styles)

    def test_ligature_palette_button_precedes_long_s_and_inserts(self):
        script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const app = fs.readFileSync('site/app.js', 'utf8');
const context = {}; vm.createContext(context);
vm.runInContext(app.slice(app.indexOf('const TRANSCRIPTION_KEYS ='), app.indexOf('function saveEditor(')), context);
const html = context.paletteHTML();
assert(html.indexOf('data-character-key="0"') < html.indexOf('data-character-key="1"'));
assert(html.includes('<span>ß</span><kbd>0</kbd>'));
let inserted;
context.replaceSelection = (area, text) => { inserted = text; };
context.useTranscriptionKey({elements: {transcription: {}}}, '0');
assert.equal(inserted, 'ß');
"""
        subprocess.run(["node", "-e", script], cwd=ROOT, check=True)

    def test_automatic_kana_guide_is_build_generated_and_dictionary_aware(self):
        from scripts.kana_reading import (
            reading_hint,
            reading_hint_applicable,
            transliterate_token,
        )

        self.assertEqual(transliterate_token("Aqiraca"), "アキラカ")
        self.assertEqual(transliterate_token("Fanauo"), "ハナヲ")
        self.assertEqual(transliterate_token("cutçuuauo"), "クツワヲ")
        self.assertEqual(transliterate_token("Vmani"), "ウマニ")
        self.assertEqual(transliterate_token("Vôqina"), "オゥキナ")
        self.assertEqual(transliterate_token("vaqete"), "ワケテ")
        self.assertEqual(transliterate_token("Vaga"), "ワガ")
        self.assertEqual(transliterate_token("vonaji"), "オナジ")
        self.assertEqual(transliterate_token("vgoqu"), "ウゴク")
        self.assertEqual(transliterate_token("canaxij"), "カナシイ")
        self.assertEqual(transliterate_token("Xiraſagui"), "シラサギ")
        self.assertEqual(transliterate_token("Fague"), "ハゲ")
        self.assertEqual(transliterate_token("Fagi"), "ハヂ")
        self.assertEqual(transliterate_token("ji"), "ジ")
        self.assertEqual(transliterate_token("zu"), "ズ")
        self.assertEqual(transliterate_token("zzu"), "ヅ")
        self.assertEqual(transliterate_token("mizzu"), "ミヅ")
        self.assertEqual(transliterate_token("mizzuuo"), "ミヅヲ")
        self.assertEqual(transliterate_token("Zzǔ"), "ヅゥ")
        self.assertEqual(transliterate_token("Fagiuo"), "ハヂヲ")
        self.assertEqual(transliterate_token("Fagui"), "ハギ")
        self.assertEqual(transliterate_token("gigocu"), "ヂゴク")
        self.assertEqual(transliterate_token("Xeqigacuniua"), "セキガクニワ")
        self.assertEqual(transliterate_token("Fadauobiuo"), "ハダヲビヲ")
        self.assertEqual(transliterate_token("Facuvn"), "ハクウン")
        self.assertEqual(transliterate_token("Quacuran"), "クヮクラン")
        self.assertEqual(transliterate_token("Chinqua"), "チンクヮ")
        self.assertEqual(transliterate_token("Guaxin"), "グヮシン")
        self.assertEqual(transliterate_token("Nhôjet"), "ニョゥゼッ")
        self.assertEqual(transliterate_token("Nhôjetna"), "ニョゥゼッナ")
        self.assertEqual(transliterate_token("facufatuo"), "ハクハッヲ")
        self.assertEqual(transliterate_token("facufat"), "ハクハッ")
        self.assertEqual(transliterate_token("tçu"), "ツ")
        self.assertEqual(transliterate_token("Iixet"), "ジセッ")
        self.assertEqual(transliterate_token("Quǒguenuo"), "クオゥゲンヲ")
        self.assertEqual(transliterate_token("Inuuo"), "イヌヲ")
        self.assertEqual(transliterate_token("Inu"), "イヌ")
        self.assertEqual(transliterate_token("Reǒginno"), "リョゥヂンノ")
        self.assertEqual(transliterate_token("Reôri"), "リョゥリ")
        self.assertEqual(transliterate_token("Riǒ"), "リョゥ")
        self.assertEqual(transliterate_token("Meǒji"), "ミョゥジ")
        self.assertEqual(transliterate_token("reo"), "リョ")
        self.assertEqual(transliterate_token("ichinifiacqizzutçu"), "イチニヒャッキヅツ")
        self.assertEqual(transliterate_token("fiacqi"), "ヒャッキ")
        self.assertEqual(transliterate_token("mocco"), "モッコ")
        self.assertEqual(transliterate_token("cocca"), "コッカ")
        self.assertEqual(transliterate_token("coco"), "ココ")
        self.assertEqual(transliterate_token("cotogia"), "コトヂャ")
        self.assertEqual(transliterate_token("guio"), "ギョ")
        self.assertIsNone(transliterate_token("i"))
        self.assertIsNone(transliterate_token("Vt"))
        self.assertIsNone(transliterate_token("Yax"))
        self.assertIsNone(reading_hint([{"typeface": "roman", "text": "i."}]))
        self.assertFalse(
            reading_hint_applicable([
                {"typeface": "italic", "text": "¶ Itẽ, Hum grude que fazem de arroz."},
                {"typeface": "roman", "text": " X"},
                {"typeface": "italic", "text": "."},
            ])
        )
        self.assertTrue(
            reading_hint_applicable([{"typeface": "roman", "text": "i, Cami."}])
        )
        self.assertEqual(
            reading_hint([{"typeface": "roman", "text": "i, Cami."}]),
            "Cami/カミ",
        )
        self.assertEqual(
            reading_hint([
                {"typeface": "roman", "text": "Conriôno guio i. i. Vǒno gofucu."},
            ]),
            "Conriôno guio/コンリョゥノ ギョ, Vǒno gofucu/オゥノ ゴフク",
        )
        self.assertEqual(
            reading_hint([
                {"typeface": "roman", "text": "Facuran. Firoqu miru. "},
                {"typeface": "italic", "text": "Grande estudo, ou"},
            ]),
            "Facuran/ハクラン, Firoqu miru/ヒロク ミル",
        )
        self.assertEqual(
            reading_hint([
                {"typeface": "roman", "text": "qu."},
                {"typeface": "italic", "text": " Cuſpir. ¶"},
                {"typeface": "roman", "text": " Goncu, l, cuuo fa-"},
            ]),
            "qu/ク, Goncu cuuo fa/ゴンク クヲ ハ",
        )
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        self.assertIn("line.reading_hint", app)
        self.assertIn("Automatic reading unavailable", app)

    def test_kana_consonantal_i_is_lexically_scoped_and_preserves_source_label(self):
        from scripts.kana_reading import phrase_hint, transliterate_token

        self.assertEqual(phrase_hint("Ienuo cubaru"), "Ienuo cubaru/ゼンヲ クバル")
        self.assertEqual(phrase_hint("Jenuo cubaru"), "Jenuo cubaru/ゼンヲ クバル")
        self.assertEqual(phrase_hint("Ienuo"), "Ienuo/ゼンヲ")
        self.assertEqual(phrase_hint("Ienuo aguru"), "Ienuo aguru/ゼンヲ アグル")
        self.assertEqual(phrase_hint("Ienino coto"), "Ienino coto/ゼニノ コト")
        for token, expected in [("Iengo", "ゼンゴ"), ("Ientai", "ゼンタイ"),
                                ("Ien", "ゼン"), ("Ienno", "ゼンノ"),
                                ("Ieni", "ゼニ"), ("ienuo", "ゼンヲ")]:
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), expected)
                self.assertEqual(phrase_hint(token), f"{token}/{expected}")
        self.assertEqual(phrase_hint("Iye"), "Iye/イエ")
        self.assertEqual(phrase_hint("Iua"), "Iua/イワ")
        self.assertEqual(phrase_hint("Iuauo"), "Iuauo/イワヲ")
        self.assertEqual(phrase_hint("Ie"), "Ie/イエ")

    def test_kana_fragment_does_not_hide_neighboring_readable_words(self):
        from scripts.kana_reading import reading_hint

        self.assertEqual(
            reading_hint([{"typeface": "roman", "text": "i, Gunginga cuz-"}]),
            "Gunginga/グンヂンガ, cuz/[unconverted]",
        )
        self.assertEqual(
            reading_hint([{"typeface": "roman", "text": "cuz Gunginga"}]),
            "cuz/[unconverted], Gunginga/グンヂンガ",
        )
        self.assertIsNone(reading_hint([{"typeface": "roman", "text": "cuz-"}]))
        self.assertIsNone(reading_hint([{"typeface": "italic", "text": "Gunginga cuz-"}]))

    def test_collapsed_line_quick_edits_are_reversible_and_schema_neutral(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        helper = (ROOT / "site" / "quick-edit.js").read_text(encoding="utf-8")
        document = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        styles = (ROOT / "site" / "styles.css").read_text(encoding="utf-8")
        builder = (ROOT / "scripts" / "build_public_review.py").read_text(encoding="utf-8")
        workflow = (ROOT / "docs" / "human-review-workflow.md").read_text(encoding="utf-8")
        self.assertIn('<script src="quick-edit.js"></script>', document)
        self.assertIn('"quick-edit.js",', builder)
        self.assertIn("const DELETABLE = new Set([' ', '-', ',', '.'])", helper)
        self.assertIn("function applyQuickEdit(row, control)", app)
        self.assertIn('data-quick-action="restore"', app)
        self.assertIn(".quick-deleted", styles)
        self.assertIn("copied schema-2 correction JSON", workflow)

        script = r"""
const q = require('./site/quick-edit.js');
function equal(actual, expected) {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) {
    throw new Error(`${JSON.stringify(actual)} !== ${JSON.stringify(expected)}`);
  }
}
equal([q.nextSForm('s', 's'), q.nextSForm('ſ', 's')], ['ſ', 's']);
equal([q.nextSForm('ſ', 'ſ'), q.nextSForm('s', 'ſ'), q.nextSForm('f', 'ſ')], ['s', 'f', 'ſ']);
equal([q.nextSForm('f', 'f'), q.nextSForm('ſ', 'f')], ['ſ', 'f']);
equal([q.nextGQ('g'), q.nextGQ('q'), q.nextGQ('G'), q.nextGQ('Q')], ['q', 'g', 'Q', 'G']);
equal([q.nextNM('n'), q.nextNM('m'), q.nextNM('N'), q.nextNM('M')], ['m', 'n', 'N', 'M']);
equal(q.nextPostvocalicNasal('n', 'n', 'a', 't'), {kind: 'replace', value: 'm'});
equal(q.nextPostvocalicNasal('m', 'n', 'a', 't'), {kind: 'contract', value: 'ã'});
equal(q.nextPostvocalicNasal('m', 'm', 'e', 'b'), {kind: 'replace', value: 'n'});
equal(q.nextPostvocalicNasal('n', 'm', 'e', 'b'), {kind: 'contract', value: 'ẽ'});
equal(q.nextPostvocalicNasal('n', 'n', 'a', 'i'), {kind: 'replace', value: 'm'});
equal([q.nextCedilla('c'), q.nextCedilla('ç'), q.nextCedilla('C'), q.nextCedilla('Ç')], ['ç', 'c', 'C', 'Ç']);
for (const t of ['T', 't']) {
  const word = t + 'çu';
  const range = q.postTcedillaTypefaceRange(q.parse(word).characters, 1);
  equal(range, {start: 1, end: 2});
  const styles = ['italic', 'roman', 'roman'];
  const italicCedilla = q.toggleTypefaceRange(word, range.start, range.end, styles);
  equal(italicCedilla, t + '{ç}u');
  equal(q.postTcedillaTypefaceRange(q.parse(italicCedilla).characters, 1), range);
  equal(q.toggleTypefaceRange(italicCedilla, range.start, range.end, styles), word);
}
for (const word of ['açu', 'Tcu', 'T çu']) {
  equal(q.postTcedillaTypefaceRange(q.parse(word).characters, word.indexOf('ç')), null);
}
equal(['u', 'v', 'ũ', 'ù', 'ú', 'û', 'ǔ'].map(value => q.nextUV(value, 'u')), ['v', 'ũ', 'ù', 'ú', 'û', 'ǔ', 'u']);
equal(['v', 'u'].map(value => q.nextUV(value, 'v')), ['u', 'v']);
equal([q.nextUV('U', 'U'), q.nextUV('V', 'V')], ['U', 'V']);
equal(['i', 'j', 'ĩ', 'ì', 'í', 'î'].map(value => q.nextIJ(value, 'i')), ['j', 'ĩ', 'ì', 'í', 'î', 'i']);
equal(['j', 'i'].map(value => q.nextIJ(value, 'j')), ['i', 'j']);
equal([q.nextIJ('I', 'I'), q.nextIJ('J', 'J')], ['I', 'J']);
equal([q.nextVowel('o', 'o'), q.nextVowel('õ', 'o'), q.nextVowel('ò', 'o')], ['õ', 'ò', 'ó']);
equal(['ǒ', 'ô', 'o', 'õ', 'ò', 'ó'].map(value => q.nextVowel(value, 'ǒ')), ['ô', 'o', 'õ', 'ò', 'ó', 'ǒ']);
equal(['ô', 'ǒ', 'o', 'õ', 'ò', 'ó'].map(value => q.nextVowel(value, 'ô')), ['ǒ', 'o', 'õ', 'ò', 'ó', 'ô']);
equal(['ǔ', 'û', 'u', 'ũ', 'ù', 'ú'].map(value => q.nextVowel(value, 'ǔ')), ['û', 'u', 'ũ', 'ù', 'ú', 'ǔ']);
equal(['û', 'ǔ', 'u', 'ũ', 'ù', 'ú'].map(value => q.nextVowel(value, 'û')), ['ǔ', 'u', 'ũ', 'ù', 'ú', 'û']);
equal([q.nextVowel('Ǒ', 'Ǒ'), q.nextVowel('Ô', 'Ô')], ['Ô', 'Ǒ']);
equal(q.replace('[F]oo, bar.', 3, 4, ''), '[F]oo bar.');
equal(q.replace('[F]oo bar.', 3, 3, ',', null), '[F]oo, bar.');
const italicTer = ['italic', 'italic', 'italic'];
equal(q.initialCapitalTypefaceRange(q.parse('Ter').characters, 0, italicTer, 'T'), {start: 0, end: 1});
equal(q.toggleTypefaceRange('Ter', 0, 1, italicTer), '[T]er');
equal(q.initialCapitalTypefaceRange(q.parse('[T]er').characters, 0, italicTer, 'T'), {start: 0, end: 1});
equal(q.toggleTypefaceRange('[T]er', 0, 1, italicTer), 'Ter');
const mixedTer = ['roman', 'italic', 'italic'];
equal(q.initialCapitalTypefaceRange(q.parse('Ter').characters, 0, mixedTer, 'T'), {start: 0, end: 1});
equal(q.toggleTypefaceRange('Ter', 0, 1, mixedTer), '{T}er');
equal(q.toggleTypefaceRange('{T}er', 0, 1, mixedTer), 'Ter');
const romanTer = ['roman', 'roman', 'roman'];
equal(q.initialCapitalTypefaceRange(q.parse('Ter').characters, 0, romanTer, 'T'), {start: 0, end: 1});
equal(q.toggleTypefaceRange('Ter', 0, 1, romanTer), '{T}er');
equal(q.toggleTypefaceRange('{T}er', 0, 1, romanTer), 'Ter');
equal(q.initialCapitalTypefaceRange(q.parse('Ter').characters, 1, romanTer, 'e'), null);
equal(q.initialCapitalTypefaceRange(q.parse('Ter').characters, 0, ['italic', 'roman', 'roman'], 'T'), {start: 0, end: 1});
equal(q.initialCapitalTypefaceRange(q.parse('Ter').characters, 0, ['display', 'display', 'display'], 'T'), null);
equal(q.initialCapitalTypefaceRange(q.parse('aTer').characters, 1, Array(4).fill('italic'), 'T'), null);
equal(q.initialCapitalTypefaceRange(q.parse('ter').characters, 0, italicTer, 't'), null);
equal(q.initialCapitalTypefaceRange(q.parse('T.').characters, 0, ['italic', 'italic'], 'T'), null);
equal(q.initialCapitalTypefaceRange(q.parse('Água').characters, 0, Array(4).fill('italic'), 'Á'), null);
equal(q.initialCapitalTypefaceRange(q.parse('Agua').characters, 0, Array(4).fill('italic'), 'Á'), null);
equal(q.initialCapitalTypefaceRange(q.parse('¶ Ter').characters, 2, Array(5).fill('italic'), 'T'), {start: 2, end: 3});
equal(q.initialCapitalTypefaceRange(q.parse('X {Ter}').characters, 2, Array(5).fill('roman'), 'T'), {start: 2, end: 3});
const knownRoman = new Set(['Fotoqe', 'Dairi']);
equal(q.knownTypefaceTokenRange('do Fotoqe.', 3, knownRoman), {start: 3, end: 9});
equal(q.knownTypefaceTokenRange('do Fotoqe.', 7, knownRoman), {start: 3, end: 9});
equal(q.knownTypefaceTokenRange('do Unknown.', 4, knownRoman), null);
equal(q.typefaceTokenRange('i. l. word.', 0), {start: 0, end: 2});
equal(q.typefaceTokenRange('i. l. word.', 3), {start: 3, end: 5});
equal(q.typefaceTokenRange('i. l. word.', 1), null);
equal(q.typefaceTokenRange('word.', 0), null);
equal(q.typefaceTokenRange('i, l, word', 0), {start: 0, end: 1});
equal(q.typefaceTokenRange('i, l, word', 3), {start: 3, end: 4});
equal(q.typefaceTokenRange('word l', 5), {start: 5, end: 6});
equal(q.typefaceTokenRange('a, l', 0), null);
for (const label of ['Yax.', 'Taif.', 'Feiq.', 'Taiſ.']) {
  for (let i = 0; i < label.length - 1; i++) {
    equal(q.citationTypefaceTokenRange(label, i), {start: 0, end: label.length});
  }
  equal(q.citationTypefaceTokenRange(label, label.length - 1), null);
  const styles = Array(label.length).fill('italic');
  const toggled = q.toggleTypefaceRange(label, 0, label.length, styles);
  equal(toggled, '[' + label + ']');
  equal(q.toggleTypefaceRange(toggled, 0, label.length, styles), label);
}
equal(q.citationTypefaceTokenRange('Fazzukaxu.', 0), null);
equal(q.citationTypefaceTokenRange('Yax', 0), null);
for (const vowel of ['à', 'á', 'ã', 'è', 'é', 'ẽ', 'ì', 'ĩ', 'ô', 'ǒ', 'õ', 'ù', 'ũ', 'ǔ', 'À']) {
  equal(q.typefaceTokenRange(vowel + '.', 0), null);
  equal(q.typefaceTokenRange(vowel.normalize('NFD')[0] + '.', 0, vowel), null);
}
equal(q.typefaceTokenRange('word', 3), null);
equal(q.typefaceTokenRange('S. X. a.', 0), {start: 0, end: 2});
equal(q.typefaceTokenRange('S. X. a.', 3), {start: 3, end: 5});
equal(q.typefaceTokenRange('S. X. a.', 6), null);
equal(q.toggleTypefaceRange('S.', 0, 2, ['italic', 'italic']), '[S.]');
equal(q.toggleTypefaceRange('[S.]', 0, 2, ['italic', 'italic']), 'S.');
equal(q.toggleTypefaceRange('i.', 0, 2, ['roman', 'roman']), '{i.}');
equal(q.toggleTypefaceRange('{i.}', 0, 2, ['roman', 'roman']), 'i.');
equal(q.toggleTypefaceRange('l', 0, 1, ['roman']), '{l}');
equal(q.toggleTypefaceRange('{l}', 0, 1, ['roman']), 'l');
equal(q.align('foo, bar.', 'foo bar.').deletions.map(item => [item.character, item.currentIndex]), [[',', 3]]);
"""
        result = subprocess.run(
            ["node", "-e", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_page_status_and_typeface_shortcut_routing(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        helper = (ROOT / "site" / "quick-edit.js").read_text(encoding="utf-8")
        builder = (ROOT / "scripts" / "build_public_review.py").read_text(encoding="utf-8")
        styles = (ROOT / "site" / "styles.css").read_text(encoding="utf-8")
        self.assertIn("function renderReviewStatus(page)", app)
        self.assertIn("function checkCorpusFreshness()", app)
        self.assertNotIn("knownTypefaceTokenRange", app)
        self.assertIn("initialCapitalTypefaceRange", app)
        self.assertIn("citationTypefaceTokenRange", app)
        self.assertNotIn("isItalicWordInitial", app)
        self.assertNotIn("uppercasePeriodTokenRange", helper)
        self.assertIn("baseline_updated_at", builder)
        self.assertIn(".review-status", styles)

    def test_copy_entry_preserves_physical_lines_and_skips_nonbody_zones(self):
        script = r"""
const fs = require('fs'), assert = require('assert');
const app = fs.readFileSync('site/app.js', 'utf8');
const helpers = app.slice(app.indexOf('function entryPlainText('), app.indexOf('function continuousHTML('));
const NippoQuickEdit = require('./site/quick-edit.js');
const escapeHTML = text => text;
eval(helpers + `
const page = {zones: [
  {kind: 'column', lines: [{id: 'start', text: 'Tame. cõmum-', note: 'not copied', runs: []}]},
  {kind: 'running_header', lines: [{id: 'header', text: 'Not part of entry'}]},
  {kind: 'column', lines: [
    {id: 'next', text: 'mente. ¶ Vt,', indent: 1},
    {id: 'new', text: 'Tameire.', indent: 0}
  ]}
]};
assert.strictEqual(entryPlainText(page, 'start'), 'Tame. cõmum-\\nmente. ¶ Vt,');
assert.strictEqual(entryPlainText(page, 'next'), '');
assert.strictEqual(entryPlainText(page, 'header'), '');
assert.strictEqual(entryPlainText(page, 'new'), 'Tameire.');
assert.strictEqual(entryPlainText(page, 'start', {
  start: {after: '[Tame.] {comum-}', note_after: 'not copied'},
  next: {after: 'mente. ¶ Vt.', message: 'not copied'},
  new: {after: 'Outside the entry.'}
}), 'Tame. comum-\\nmente. ¶ Vt.');
assert.strictEqual(entryPlainText(page, 'new', {new: {after: '{invalid'}}), 'Tameire.');
assert.match(copyEntryButton(page.zones[0].lines[0]), /data-copy-entry="start"/);
assert.strictEqual(copyEntryButton(page.zones[2].lines[0]), '');
`);
"""
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_submission_omits_unchanged_durable_notes(self):
        script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const app = fs.readFileSync('site/app.js', 'utf8');
const helper = app.slice(app.indexOf('function correctionChange('), app.indexOf('async function submitSelectedPages('));
const edits = {
  unchanged: {before:'a', after:'b', note_before:'Keep me', note_after:'Keep me', message:'Please check'},
  modified: {before:'a', after:'a', note_before:'Old', note_after:'New'},
  deleted: {before:'a', after:'b', note_before:'Delete me', note_after:''},
  empty: {before:'a', after:'b', note_before:'', note_after:''},
  missing: {before:'a', after:'b'},
  absentAfter: {before:'a', after:'b', note_before:'Keep me'},
  added: {before:'a', after:'a', note_before:'', note_after:'Added'},
  silent: {before:'a', after:'a', note_before:'Keep', note_after:'Keep', second_opinion:true},
};
const context = {pageEdits:()=>edits, state:{corpus:{commit:'abc'}}};
vm.createContext(context); vm.runInContext(helper, context);
const payload = JSON.parse(JSON.stringify(context.correctionPayload({view:'f1',transcription_version:'v1'})));
const changes = Object.fromEntries(payload.changes.map(c=>[c.line,c]));
for (const key of ['unchanged','empty','missing','absentAfter']) {
  assert(!('note_before' in changes[key])); assert(!('note_after' in changes[key]));
}
assert.equal(changes.unchanged.message, 'Please check');
assert.equal(changes.modified.note_after, 'New');
assert.equal(changes.deleted.note_before, 'Delete me');
assert.equal(changes.deleted.note_after, '');
assert.equal(changes.added.note_after, 'Added');
assert.equal(changes.silent.second_opinion, true);
assert(!('message' in changes.silent));
assert(!('note_after' in changes.silent));
assert(!('second_opinion' in changes.unchanged));
assert(app.includes('const records = pages.map(correctionPayload)'));
assert(app.includes('JSON.stringify(correctionPayload(page), null, 2)'));
"""
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_status_position_tracks_wrapped_navigation_height(self):
        script = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const app = fs.readFileSync('site/app.js', 'utf8');
const helper = app.match(/function updateTopbarHeight\(\) \{[\s\S]*?\n\}/)[0];
let height = 52;
const properties = {};
const context = {document: {
  querySelector: () => ({getBoundingClientRect: () => ({height})}),
  documentElement: {style: {setProperty: (key, value) => properties[key] = value}}
}};
vm.createContext(context);
vm.runInContext(helper, context);
context.updateTopbarHeight();
assert.equal(properties['--topbar-height'], '52px');
height = 106;
context.updateTopbarHeight();
assert.equal(properties['--topbar-height'], '106px');
const css = fs.readFileSync('site/styles.css', 'utf8');
assert(css.includes('top:calc(var(--topbar-height, 6.5rem) + .5rem)'));
assert(!/\.review-status\{[^}]*bottom:/.test(css));
"""
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


    def test_line_editor_supports_paired_lightweight_typeface_spans(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        styles = (ROOT / "site" / "styles.css").read_text(encoding="utf-8")
        workflow = (ROOT / "docs" / "human-review-workflow.md").read_text(encoding="utf-8")
        self.assertIn("function parseTypefaceNotation(value)", app)
        self.assertIn("function proposalMatchesLine(line, annotatedText)", app)
        self.assertIn("function styledTypefaceDiff(line, proposal)", app)
        self.assertIn("function applyTypefaceSpan(area, typeface)", app)
        self.assertIn('data-action="typeface-span"', app)
        self.assertIn('data-typeface="roman"', app)
        self.assertIn('data-typeface="italic"', app)
        self.assertIn(".typeface-span-key", styles)
        self.assertIn("`[Fotoqe]`", workflow)
        self.assertIn("`{P.}`", workflow)

    def test_opening_another_line_saves_the_active_editor(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        workflow = (ROOT / "docs" / "human-review-workflow.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("function saveEditor(form)", app)
        self.assertIn("const activeForm = document.querySelector('.edit-form')", app)
        self.assertIn("if (!saveEditor(activeForm)) return", app)
        # Saving is required; rebuilding the whole column is not. The latter
        # discards overlay spacing and causes a scroll jump.
        self.assertIn("if (saveEditor(form))", app)
        self.assertIn("replaceRenderedLine(activeForm.closest('.line-row')", app)
        self.assertIn("Opening another line has the same save-and-collapse effect", workflow)

    def test_enter_confirms_the_physical_line_editor(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        workflow = (ROOT / "docs" / "human-review-workflow.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("if (event.key === 'Enter')", app)
        self.assertIn("if (saveEditor(area.form))", app)
        self.assertIn("Pressing **Enter** in the transcription field", workflow)

    def test_correction_submission_separates_notes_and_ai_messages(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        styles = (ROOT / "site" / "styles.css").read_text(encoding="utf-8")
        workflow = (ROOT / "docs" / "human-review-workflow.md").read_text(
            encoding="utf-8"
        )
        self.assertIn('name="note"', app)
        self.assertIn('name="message"', app)
        self.assertIn('name="second-opinion"', app)
        self.assertIn('Second opinion requested', app)
        self.assertNotIn('delete edit.second_opinion;', app)
        self.assertIn("note_before", app)
        self.assertIn("note_after", app)
        self.assertRegex(app, r"\{\s*schema: 3, page: page\.view")
        self.assertIn("Any nonempty message requires AI inspection", workflow)

    def test_collapsed_lines_show_messages_and_copy_full_references(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        styles = (ROOT / "site" / "styles.css").read_text(encoding="utf-8")
        self.assertIn('class="annotation-preview message-preview"', app)
        self.assertIn("<span>Message to AI</span>", app)
        self.assertIn("<span>Comment</span>", app)
        self.assertIn('data-copy-line-reference=', app)
        self.assertIn("const reference = `${page.view}/${line.id}`", app)
        self.assertIn("async function copyLineReference(control)", app)
        self.assertIn("void copyLineReference(referenceButton)", app)
        self.assertIn(".message-preview", styles)
        self.assertIn(".copy-line-reference", styles)

    def test_page_view_has_explicit_overview_control(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        document = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="back-to-overview"', document)
        self.assertIn("← All pages", document)
        self.assertIn("$('#back-to-overview').addEventListener('click', () => showOverview())", app)

    def test_column_views_have_continuous_top_and_bottom_navigation(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        document = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="column-nav-top"', document)
        self.assertIn("function columnSequence()", app)
        self.assertIn("← Previous column", app)
        self.assertIn("Next column →", app)
        self.assertIn("columnNavigationHTML('column-nav-bottom')", app)
        self.assertIn("[data-column-leaf][data-column-unit]", app)
        self.assertIn("window.scrollTo(0, 0)", app)

    def test_column_views_include_split_zone_names(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        self.assertIn("zone.id.includes(unit)", app)
        self.assertIn(
            "zonesFor(page, state.unit).filter(item => item.kind === 'column')",
            app,
        )











    def test_transcription_versions_and_rebase_controls(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        document = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        builder = (ROOT / "scripts" / "build_public_review.py").read_text(encoding="utf-8")
        self.assertIn('"transcription_version": transcription_version(zones)', builder)
        self.assertIn("const WORKSPACE_SCHEMA = 5", app)
        self.assertIn("function reconcileEdits(page, edits)", app)
        self.assertIn("comment_review_needed", app)
        self.assertIn("base_line_version", app)
        self.assertIn("base_transcription_version", app)
        self.assertIn("Saved corrections updated", document)
        self.assertIn("Copy orphaned corrections", document)
        self.assertIn("Discard orphaned corrections", document)

    def test_transcription_version_ignores_geometry_but_tracks_text_and_style(self):
        zones = [{"lines": [{
            "id": "c1-l001",
            "text": "Abc def",
            "runs": [
                {"typeface": "roman", "text": "Abc "},
                {"typeface": "italic", "text": "def"},
            ],
            "crop": [1, 2, 3, 4],
        }]}]
        baseline = transcription_version(zones)
        zones[0]["lines"][0]["crop"] = [9, 8, 7, 6]
        self.assertEqual(transcription_version(zones), baseline)
        zones[0]["lines"][0]["runs"][1]["typeface"] = "roman"
        self.assertNotEqual(transcription_version(zones), baseline)

    def test_transcription_version_tracks_large_initial_layout(self):
        zones = [{"lines": [{
            "id": "c1-l001",
            "text": "AFIru.",
            "runs": [
                {"typeface": "roman", "text": "A"},
                {"typeface": "roman", "text": "FIru."},
            ],
        }]}]
        baseline = transcription_version(zones)
        zones[0]["lines"][0]["runs"][0].update(
            {"layout": "large-initial", "line_span": 2}
        )
        self.assertNotEqual(transcription_version(zones), baseline)






if __name__ == "__main__":
    unittest.main()
