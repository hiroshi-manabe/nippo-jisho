"""Derived katakana hints for reviewing Nippo Jisho romanized Japanese."""

from __future__ import annotations

import re
import unicodedata
from itertools import groupby


LABELS = {"ad", "adu", "aduer", "aduerb", "alicubi", "bup", "fab", "fei", "feiq", "fox", "i", "item", "l", "lib", "melius", "mon", "nome", "p", "permet", "s", "tac", "taif", "ut", "vt", "x", "xix"}
VOWELS = {"a": "ア", "i": "イ", "u": "ウ", "e": "エ", "o": "オ"}
LABELS.add("yax")  # Citation label, not Japanese running text (f169).
ROWS = {
    "k": "カキクケコ", "g": "ガギグゲゴ", "s": "サシスセソ", "z": "ザジズゼゾ",
    "t": "タチツテト", "d": "ダヂヅデド", "n": "ナニヌネノ", "h": "ハヒフヘホ",
    "b": "バビブベボ", "p": "パピプペポ", "m": "マミムメモ", "r": "ラリルレロ",
    "y": "ヤイユエヨ", "w": "ワヰウヱヲ",
}
INDEX = {letter: index for index, letter in enumerate("aiueo")}
MARKED = {
    "à": ("a", "ァ"), "á": ("a", "ァ"), "â": ("a", "ァ"), "ǎ": ("a", "ァ"),
    "ì": ("i", "ィ"), "í": ("i", "ィ"), "î": ("i", "ィ"), "ǐ": ("i", "ィ"),
    "ù": ("u", "ゥ"), "ú": ("u", "ゥ"), "û": ("u", "ゥ"), "ǔ": ("u", "ゥ"),
    "è": ("e", "ェ"), "é": ("e", "ェ"), "ê": ("e", "ェ"), "ě": ("e", "ェ"),
    "ò": ("o", "ォ"), "ó": ("o", "ォ"), "ô": ("o", "ゥ"), "ǒ": ("o", "ゥ"),
}
NASAL = {"ã": "a", "ĩ": "i", "ũ": "u", "ẽ": "e", "õ": "o"}
# ẽ (U+1EBD) lies outside the Latin ranges above; keep all supported nasal
# vowels in a word instead of splitting e.g. Fẽbẽ into F and b.
TOKEN_LETTERS = r"[A-Za-zÀ-žǍ-ǔſç" + "".join(NASAL) + r"]"
TOKEN_RE = re.compile(rf"(?<!{TOKEN_LETTERS})[Vv]-[Ii]{TOKEN_LETTERS}*|{TOKEN_LETTERS}+")


def normalized(value: str) -> str:
    return unicodedata.normalize("NFC", value).lower()


def vowel_at(text: str, index: int) -> tuple[str, str] | None:
    if index >= len(text):
        return None
    character = text[index]
    if character in VOWELS:
        return character, ""
    if character in MARKED:
        return MARKED[character]
    if character in NASAL:
        return NASAL[character], "ン"
    return None


def transliterate_token(token: str) -> str | None:
    # Compare the complete spelling: deleting accented letters makes xǔ
    # collide with the editorial label X and silently loses Japanese text.
    key = normalized(token)
    if not token or key in LABELS:
        return None
    # Both spellings of ui are attested; the hyphen makes the hiatus explicit.
    if key == "vi":
        return "ウイ"
    text = key.replace("ſ", "s")
    # Capital I also supplies J before other vowels (Iacǒno, Iun, Iô).
    # Preserve the established vowel forms Ie, Iua (i-wa), and Iuo (i-wo).
    # Iui is consonantal, as in Iuiqi (juiki) and Iuit (juit).
    # alongside Iy and internal ii. Initial ie + consonant is consonantal
    # regardless of case; standalone ie retains its vowel reading.
    capital_consonantal_i = (
        token.startswith("I") and vowel_at(text, 1)
        and text != "ie"
        and not (text.startswith("iu") and vowel_at(text, 2)
                 and vowel_at(text, 2)[0] != "i")
    )
    initial_ie_before_consonant = (
        text.startswith("ie") and len(text) > 2 and not vowel_at(text, 2)
    )
    if capital_consonantal_i or text.startswith("ii") or initial_ie_before_consonant:
        text = "j" + text[1:]
    explicit_ui = text.startswith("v-i")
    output: list[str] = ["ウイ"] if explicit_ui else []
    index = 3 if explicit_ui else 0
    while index < len(text):
        orthographic_u_after_g = False
        doubled_z = False
        if text.startswith("gvi", index):
            # The dictionary's key explicitly distinguishes Tagvi from gui
            # read as ギ: v preserves the pronounced /u/ in グイ.
            output.append("グイ")
            index += 3
            continue
        if (text[index] == "y" and not vowel_at(text, index + 1)
                and text[index + 1:index + 2] != "y"):
            # Vocalic y: taguy, ytçucuximi; retain consonantal ya/yu/yo.
            output.append("イ"); index += 1; continue
        if (text[index] == "j" and index > 0 and vowel_at(text, index - 1)
                and not vowel_at(text, index + 1) and text[index + 1:index + 2] != "j"):
            # Long i/j is also used internally: ijta, qijta, Chijſai.
            output.append("イ"); index += 1; continue
        if text[index] == "m" and text[index + 1:index + 2] in ("b", "p"):
            output.append("ン"); index += 1; continue
        if text.startswith("qua", index):
            output.append("クヮ")
            index += 3
            continue
        if text.startswith("gua", index):
            output.append("グヮ")
            index += 3
            continue
        if text[index] == "u" and (following := vowel_at(text, index + 1)):
            output.extend((ROWS["w"][INDEX[following[0]]], following[1]))
            index += 2
            continue
        if text.startswith(("nua", "nuo", "nuǒ"), index):
            # In forms such as ``Quǒguenuo``, the n closes the preceding
            # Japanese word and ``uo`` is the following particle: -n-uo,
            # not the syllables nu-o. But nu + ua/uo keeps its own vowel:
            # Inuuo = inu-uo, not in-u-uo. Do not extend this boundary
            # rule to nui: Nui (sewing) is nu-i, not n-ui. Long uǒ
            # uses the same boundary in Vn-uǒ and Cun-uǒ.
            output.append("ン")
            index += 1
            continue
        if text.startswith(("cq", "cc", "xx"), index):
            # cc/cq double k; xx doubles sh (Bexxo = ベッショ).
            output.append("ッ")
            index += 1
            continue
        if text[index] == "n" and not text.startswith("nh", index) and (index + 1 == len(text) or not vowel_at(text, index + 1)):
            output.append("ン")
            index += 1
            continue
        consonant = ""
        if text.startswith("tç", index): consonant, index = "t", index + 2
        elif text[index] == "t" and (not vowel_at(text, index + 1) or vowel_at(text, index + 1)[0] in "iu"):
            # Sino-Japanese checked -t is written as a bare coda in Jesuit
            # romanization. Small ッ is an editorial display convention for
            # that closed syllable, not a claim of ordinary modern gemination.
            # chi/tçu spell チ/ツ; bare ti/tu retain the coda boundary:
            # xit-in, giqisat-ua, facufat-uo. The next loop reads the vowel
            # or ua/uo. ta/te/to remain ambiguous.
            output.append("ッ"); index += 1; continue
        elif text.startswith("zz", index):
            consonant, index = "z", index + 2
            doubled_z = True
        elif text.startswith("nh", index): consonant, index = "ny", index + 2
        elif text.startswith("ch", index): consonant, index = "ch", index + 2
        elif text[index] == "x": consonant, index = "sh", index + 1
        elif text[index] == "q":
            consonant, index = "k", index + 1
            if index + 1 < len(text) and text[index] == "u" and text[index + 1] in "ie": index += 1
        elif text[index] == "c": consonant, index = "k", index + 1
        elif text[index] == "ç": consonant, index = "s", index + 1
        elif text[index] == "f": consonant, index = "h", index + 1
        elif text[index] == "j":
            if index + 1 == len(text): output.append("イ"); index += 1; continue
            consonant, index = "j", index + 1
        elif text[index] == "v":
            if index == 0 and (following := vowel_at(text, index + 1)):
                # Initial ``v`` is not uniform in the Jesuit spelling. Before
                # ``a`` it represents the surviving /w/ of forms such as
                # ``vare`` and ``vaqete``; before ``o`` it normally belongs to
                # forms such as ``vonaji`` and is not rendered as /w/.
                if following[0] == "a":
                    consonant, index = "w", index + 1
                elif text[index + 1] == "u":
                    # In vuo (fish), initial v supplies ウ and the following
                    # uo supplies ヲ. Do not collapse the two into plain uo.
                    output.append("ウ")
                    index += 1
                    continue
                else:
                    index += 1
                    continue
            else:
                if index == 0 or not vowel_at(text, index + 1):
                    output.append("ウ"); index += 1; continue
                consonant, index = "w", index + 1
        elif text[index] in ROWS:
            consonant, index = text[index], index + 1
            # As in contemporary Portuguese spelling, the u in Japanese
            # ``gue``/``gui`` is normally orthographic rather than a separate
            # vowel, including marked e/i: guẽzai is ゲンザイ.
            if (consonant == "g" and text[index:index + 1] == "u"
                    and (after_u := vowel_at(text, index + 1)) and after_u[0] in "ei"):
                index += 1
                orthographic_u_after_g = True
        elif (vowel := vowel_at(text, index)):
            output.extend((VOWELS[vowel[0]], vowel[1])); index += 1; continue
        else:
            return None
        if index < len(text) and text[index] == consonant and len(consonant) == 1:
            output.append("ッ"); index += 1
        if (index < len(text) and consonant in "kgnhbpmr"
                and (text[index] == "i" or
                     (text[index] == "e" and
                      (text[index + 1:index + 2] in ("ǒ", "ô") or
                       (consonant == "r" and text[index + 1:index + 2] == "o"))))):
            # eǒ/eô also mark palatalized long-o syllables (Reǒginno).
            # Unmarked reo is the short contraction (Reosô = 旅僧), not re-o.
            # Hints intentionally merge the open/closed long-o distinction.
            following = vowel_at(text, index + 1)
            # Unmarked riu/qiu/etc. have separate vowels (Riun = リウン).
            # Marked riǔ/riû/etc. retain the long contracted syllable.
            # Bare giu belongs to the voiced palatal series, unlike guiu;
            # keep that rule, but still separate gi + ua/uo.
            if (text[index + 1:index + 2] == "u"
                    and (consonant != "g" or orthographic_u_after_g
                         or vowel_at(text, index + 2))):
                following = None
            small = {"a": "ャ", "u": "ュ", "o": "ョ"}.get(following[0] if following else "")
            if small:
                # Jesuit ``gi`` before another vowel represents the
                # historical voiced palatal series, as in ``cotogia``
                # (ことぢゃ), rather than modern Hepburn-style gi + a/u/o.
                # Plain ``gio`` belongs to the historical voiced palatal
                # series represented here as ヂョ, but Portuguese-style
                # ``guio`` has an orthographic silent u and represents ギョ.
                base = "ヂ" if consonant == "g" and not orthographic_u_after_g else ROWS[consonant][1]
                output.extend((base, small, following[1])); index += 2; continue
        vowel = vowel_at(text, index)
        if not vowel:
            return None
        special = {
            "sh": {"a": "シャ", "i": "シ", "u": "シュ", "e": "セ", "o": "ショ"},
            "ch": {"a": "チャ", "i": "チ", "u": "チュ", "e": "チェ", "o": "チョ"},
            "j": {"a": "ジャ", "i": "ジ", "u": "ジュ", "e": "ゼ", "o": "ジョ"},
            "ny": {"a": "ニャ", "i": "ニ", "u": "ニュ", "e": "ニェ", "o": "ニョ"},
        }
        rendered = special.get(consonant, {}).get(vowel[0])
        if doubled_z and vowel[0] == "u":
            # Preserve the printed yotsugana distinction: zzu = ヅ, zu = ズ.
            rendered = "ヅ"
        if consonant == "g" and vowel[0] == "i" and not orthographic_u_after_g:
            # Bare gi belongs to the voiced palatal series (Fagi = はぢ).
            # Portuguese-style gui retains hard g (Fagui = はぎ).
            rendered = "ヂ"
        if rendered is None:
            rendered = ROWS[consonant][INDEX[vowel[0]]]
        output.append(rendered)
        output.append(vowel[1]); index += 1
    return "".join(output) or None


def reading_tokens(text: str) -> list[str]:
    tokens = TOKEN_RE.findall(unicodedata.normalize("NFC", text))
    return [token for token in tokens if normalized(token) not in LABELS]


def phrase_hint(text: str) -> str | None:
    tokens = reading_tokens(text)
    readings = [transliterate_token(token) for token in tokens]
    if not tokens or all(reading is None for reading in readings):
        return None
    if any(reading is None for reading in readings):
        # A damaged token or a physical line-end fragment must not hide the
        # readable words beside it. Do not guess how the fragment continues.
        return ", ".join(
            f"{token}/{reading if reading is not None else '[unconverted]'}"
            for token, reading in zip(tokens, readings)
        )
    phrase = " ".join(tokens)
    return f"{phrase}/{' '.join(readings)}"


def roman_review_texts(runs: list[dict]):
    """Treat mixed-type initials and tç as part of a Roman Japanese word."""
    texts = [run.get("text", "") for run in runs]
    text = "".join(texts)
    faces = [run.get("typeface") for run, part in zip(runs, texts) for _ in part]
    include = [face == "roman" for face in faces]
    for match in re.finditer(r"[^\W\d_]+", text):
        start, end = match.span()
        # Keep wholly Italic words out: these are usually Portuguese glosses.
        if not any(include[start:end]):
            continue
        for index in range(start, end):
            if faces[index] != "italic":
                continue
            if (index == start and text[index].isupper()
                    and index + 1 < end and text[index + 1].islower()):
                include[index] = True
            elif index > start and text[index] == "ç" and include[index - 1] and text[index - 1] in "Tt":
                include[index] = True
    for included, chars in groupby(zip(include, text), key=lambda pair: pair[0]):
        if included:
            yield "".join(char for _, char in chars)


def reading_hint(runs: list[dict]) -> str | None:
    hints: list[str] = []
    for text in roman_review_texts(runs):
        for phrase in re.split(r"[.¶]+", text):
            phrase = phrase.strip(" ,;:-")
            if phrase and (hint := phrase_hint(phrase)):
                hints.append(hint)
    return ", ".join(hints) or None


def reading_hint_applicable(runs: list[dict]) -> bool:
    """Return whether roman runs contain anything other than known labels."""
    return any(
        reading_tokens(phrase.strip(" ,;:-"))
        for text in roman_review_texts(runs)
        for phrase in re.split(r"[.¶]+", text)
    )
