"""Conversion fixtures, not assertions that the diplomatic source is infallible."""
import json
from pathlib import Path
import unittest

from scripts.kana_reading import transliterate_token, phrase_hint, reading_hint, reading_hint_applicable


class KanaCorpusTests(unittest.TestCase):
    def test_ui_with_or_without_printed_hyphen(self):
        for token in ('Vi', 'vi', 'V-i', 'v-i'):
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), 'ウイ')
                self.assertEqual(phrase_hint(f'{token}.'), f'{token}/ウイ')

    def test_word_initial_ui_hyphen_stays_inside_headword(self):
        for token in ('V-icamuri', 'v-icamuri'):
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), 'ウイカムリ')
                self.assertEqual(phrase_hint(f'{token}.'), f'{token}/ウイカムリ')

    def test_voi_is_japanese_not_a_label(self):
        for token in ('Voi', 'voi'):
            self.assertEqual(transliterate_token(token), 'オイ')
        self.assertEqual(phrase_hint('Voi vxinǒ'), 'Voi vxinǒ/オイ ウシノゥ')
        self.assertTrue(reading_hint_applicable([{'typeface': 'roman', 'text': 'Voi'}]))

    def test_italic_initial_stays_with_roman_japanese_hint(self):
        for prefix in ['R', 'Victoria. ¶ R']:
            runs = [{'typeface': 'italic', 'text': prefix}, {'typeface': 'roman', 'text': 'iun.'}]
            self.assertEqual(reading_hint(runs), 'Riun/リウン')
            self.assertTrue(reading_hint_applicable(runs))
        self.assertIsNone(reading_hint([{'typeface': 'italic', 'text': 'Rainha.'}]))
        self.assertEqual(reading_hint([
            {'typeface': 'italic', 'text': 'Rainha'}, {'typeface': 'roman', 'text': ' inu.'}
        ]), 'inu/イヌ')

    def test_mixed_typeface_cedilla_stays_in_japanese_word(self):
        for parts in [
            [('roman', 'T'), ('italic', 'ç'), ('roman', 'uitachi')],
            [('italic', 'Tç'), ('roman', 'uitachi')],
            [('italic', 'T'), ('roman', 'çuitachi')],
            [('roman', 'Tçuitachi')],
        ]:
            runs = [{'typeface': face, 'text': text} for face, text in
                    [*parts, ('italic', '. Primeiro dia da lũa.')]]
            self.assertEqual(reading_hint(runs), 'Tçuitachi/ツイタチ')
        self.assertEqual(reading_hint([
            {'typeface': 'roman', 'text': 'mit'},
            {'typeface': 'italic', 'text': 'ç'},
            {'typeface': 'roman', 'text': 'u.'},
        ]), 'mitçu/ミツ')

    def test_unmarked_reo_is_short_contracted_o(self):
        for token, expected in [('reo', 'リョ'), ('Reoſô', 'リョソゥ'),
                                ('Reocacu', 'リョカク'), ('Reochi', 'リョチ'),
                                ('Reǒginno', 'リョゥヂンノ'), ('Reôri', 'リョゥリ'),
                                ('Rei', 'レイ'), ('Xinreo', 'シンリョ'), ('meo', 'メオ')]:
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), expected)

    def test_nu_vowel_sequences_and_particle_boundaries(self):
        for token, expected in [('Nui', 'ヌイ'), ('Nuiague', 'ヌイアゲ'),
                                ('Nuiauaxe', 'ヌイアワセ'), ('nue', 'ヌエ'),
                                ('nuu', 'ヌウ'), ('Quǒguenuo', 'クオゥゲンヲ'),
                                ('Riunua', 'リウンワ'), ('Inuuo', 'イヌヲ'),
                                ('Vnuǒ', 'ウンヲゥ'), ('Cunuǒ', 'クンヲゥ')]:
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), expected)

    def test_gvi_and_default_gui_reading(self):
        for token, expected in [('tagvi', 'タグイ'), ('Tagvi', 'タグイ'),
                                ('tagviuo', 'タグイヲ'), ('Vôgvi', 'オゥグイ'),
                                ('Cusurigvi', 'クスリグイ'), ('Rogvi', 'ログイ'),
                                ('Tçumamigvi', 'ツマミグイ'),
                                ('Amayegui', 'アマエギ'), ('Iaregui', 'ジャレギ'),
                                ('iaregui', 'イアレギ'),
                                ('Xiraſagui', 'シラサギ'), ('Catagui', 'カタギ'),
                                ('guẽzai', 'ゲンザイ'), ('guĩ', 'ギン'),
                                ('guê', 'ゲェ'), ('guẽ', 'ゲン'),
                                ('guio', 'ギョ'), ('giu', 'ヂュ')]:
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), expected)
        self.assertEqual(phrase_hint('Narucono tagvi'), 'Narucono tagvi/ナルコノ タグイ')

    def test_initial_ie_rule_without_word_list(self):
        for token, expected in [('ien', 'ゼン'), ('iengo', 'ゼンゴ'),
                                ('ientai', 'ゼンタイ'), ('ienbu', 'ゼンブ'),
                                ('iengi', 'ゼンヂ'), ('ie', 'イエ'),
                                ('Ie', 'イエ'), ('miye', 'ミエ')]:
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), expected)

    def test_unmarked_iu_is_separate_vowels(self):
        for token, expected in [('Riun', 'リウン'), ('Riunuo', 'リウンヲ'),
                                ('qiu', 'キウ'), ('niu', 'ニウ'),
                                ('fiu', 'ヒウ'), ('biu', 'ビウ'),
                                ('piu', 'ピウ'), ('miu', 'ミウ'),
                                ('guiu', 'ギウ'), ('riu', 'リウ'),
                                ('riǔ', 'リュゥ'), ('riû', 'リュゥ'),
                                ('qiǔ', 'キュゥ'), ('qiû', 'キュゥ'),
                                ('xu', 'シュ'), ('ju', 'ジュ'), ('giu', 'ヂュ'),
                                ('rio', 'リョ'), ('qio', 'キョ'),
                                ('riuo', 'リヲ'), ('qiuo', 'キヲ')]:
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), expected)

    def test_palatalized_long_o_before_object_particle(self):
        for token, expected in [('Qiǒuo', 'キョゥヲ'), ('Qiôuo', 'キョゥヲ'),
                                ('niua', 'ニワ'), ('biuo', 'ビヲ')]:
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), expected)

    def test_capital_i_as_j_before_different_vowels(self):
        for token, kana in [('Iacǒno', 'ジャコゥノ'), ('Iitai', 'ジタイ'),
                            ('Iun', 'ジュン'), ('Iuiqi', 'ジュイキ'),
                            ('Iuit', 'ジュイッ'), ('Ienxùs', None),
                            ('Ienxǔ', 'ゼンシュゥ'), ('Iô', 'ジョゥ'),
                            ('Ie', 'イエ'), ('Iua', 'イワ'),
                            ('Iuauo', 'イワヲ'), ('Iye', 'イエ')]:
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), kana)
        self.assertEqual(phrase_hint('Iacǒno feſo'), 'Iacǒno feſo/ジャコゥノ ヘソ')

    def test_initial_v_before_u_keeps_its_mora(self):
        for token, kana in [('vuo', 'ウヲ'), ('Vuo', 'ウヲ'),
                            ('uo', 'ヲ'), ('vma', 'ウマ'),
                            ('vaqete', 'ワケテ'), ('vonaji', 'オナジ')]:
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), kana)
        self.assertEqual(phrase_hint('vuo curuximu'), 'vuo curuximu/ウヲ クルシム')

    def test_nasal_vowels_survive_word_splitting(self):
        for token, expected in [('Fã', 'ハン'), ('Fĩ', 'ヒン'),
                                ('Fũ', 'フン'), ('Fẽ', 'ヘン'), ('Fõ', 'ホン'),
                                ('Fẽbẽ', 'ヘンベン')]:
            with self.subTest(token=token):
                self.assertEqual(phrase_hint(token), f'{token}/{expected}')
        self.assertEqual(phrase_hint('Fe\u0303be\u0303'), 'Fẽbẽ/ヘンベン')
        self.assertEqual(reading_hint([
            {'typeface': 'italic', 'text': 'Vt, '},
            {'typeface': 'roman', 'text': 'Fẽbẽ ſurù.'},
        ]), 'Fẽbẽ ſurù/ヘンベン スルゥ')

    def test_accented_words_do_not_collide_with_labels(self):
        for token in ['xǔ', 'Xǔ', 'xu\u030c', 'xû']:
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), 'シュゥ')
        self.assertEqual(phrase_hint('xǔ gozatte'), 'xǔ gozatte/シュゥ ゴザッテ')
        self.assertTrue(reading_hint_applicable([{'typeface': 'roman', 'text': 'xǔ'}]))
        for label in ['X', 'x', 'i', 'S', 'Feiq']:
            with self.subTest(label=label):
                self.assertIsNone(transliterate_token(label))
                self.assertIsNone(phrase_hint(label))
                self.assertFalse(reading_hint_applicable([{'typeface': 'roman', 'text': label}]))

    def test_initial_ii_is_consonantal(self):
        cases = {'Iitai': 'ジタイ', 'iitai': 'ジタイ', 'Jitai': 'ジタイ',
                 'Iiguiuo': 'ジギヲ', 'Iiji': 'ジジ', 'Iiyoni': 'ジヨニ',
                 'Iibucu': 'ジブク', 'Iibucuuo': 'ジブクヲ', 'Iin': 'ジン'}
        for token, expected in cases.items():
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), expected)

    def test_internal_ii_and_vocalic_iy_are_unchanged(self):
        for token, expected in [('mochiiru', 'モチイル'),
                                ('catariidaita', 'カタリイダイタ'),
                                ('curiidaſu', 'クリイダス'), ('Iy', 'イイ')]:
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), expected)

    def test_attested_spelling_patterns(self):
        cases = json.loads((Path(__file__).parent / 'fixtures/kana-corpus-cases.json').read_text())
        for case in cases:
            with self.subTest(reference=case['ref'], token=case['text']):
                self.assertEqual(transliterate_token(case['text']), case['kana'])

    def test_neighboring_rules_and_unresolved_forms(self):
        for token, expected in [('yama', 'ヤマ'), ('yǔ', 'ユゥ'), ('yô', 'ヨゥ'),
                                ('ye', 'エ'), ('ji', 'ジ'), ('faji', 'ハジ'),
                                ('mame', 'マメ'), ('fumi', 'フミ'),
                                ('xiroi', 'シロイ'), ('coco', 'ココ')]:
            with self.subTest(token=token):
                self.assertEqual(transliterate_token(token), expected)
        # Do not conceal fragments or Portuguese plurals to boost coverage.
        for token in ['cuz', 'Fotoqes', 'c', 'jnaya']:
            with self.subTest(token=token):
                self.assertIsNone(transliterate_token(token))

    def test_vocalic_rules_do_not_override_existing_doubled_consonants(self):
        # Compatibility guards only; these provisional later-page spellings
        # still need contextual review, not silent reinterpretation here.
        self.assertEqual(transliterate_token('Iyyari'), 'イッヤリ')
        self.assertEqual(transliterate_token('Xijjô'), 'シッジョゥ')
