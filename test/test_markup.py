"""``ovos_persona.markup``: no markup left, ordinary writing untouched."""
import html
import re
import time
from types import SimpleNamespace

import pytest
from ovos_plugin_manager.templates.tts import TTS

from ovos_persona.markup import strip_markup, strip_markup_stream

# what a speech engine could read as a tag or as raw phonemes
_MARKUP_LEFT = re.compile(r"<(?:[a-z!?]|/[a-z])|\[\[|\]\]", re.IGNORECASE)


def assert_no_markup(text):
    # as sent, after a decoder has read the entities, and after a tag stripper
    # such as the one in ovos-plugin-manager has removed every "<...>"
    for seen in (text, html.unescape(text), html.unescape(html.unescape(text)),
                 re.sub("<[^>]*>", "", text)):
        assert not _MARKUP_LEFT.search(seen), (text, seen)


def words(text):
    return " ".join(text.split())


TAGGED = [
    "<speak>one</speak>",
    '<break time="10s"/>one',
    "<break time='10s' />one",
    "<break time=10s>one",
    '<prosody\nrate="x-slow" volume="silent">one</prosody>',
    '<sub alias="a>b">one</sub>',
    '<amazon:effect name="whispered">one</amazon:effect>',
    "<say-as interpret-as=\"digits\">one</say-as >",
    '<phoneme alphabet="ipa" ph="wʌn">one</phoneme>',
    "<SPEAK>one<BR></SPEAK>",
    '<?xml version="1.0"?><!DOCTYPE speak><!-- c -->one',
    "<!-- it's a > b -- c -->one",
    "&lt;!-- a > b --&gt;one",
    '<a href="https://example.com/?a=1&b=2">one</a>',
    "&lt;speak&gt;one&lt;/speak&gt;",
    "&LT;speak&GT;one",
    "&#60;speak&#62;one",
    "&#x3C;speak&#X3e;one",
    "&#0000000000060;speak&#x000000000003e;one",
    "&amp;lt;speak&amp;gt;one",
    "&amp;amp;amp;lt;speak&amp;amp;gt;one",
    "&&#35;60;speak&#38;gt&#59;one",
    "<<b>/speak>one",
    "<\u017fpeak>one</\u017fpeak>",
]


@pytest.mark.parametrize("text", TAGGED)
def test_tags_are_removed(text):
    cleaned = strip_markup(text)
    assert_no_markup(cleaned)
    # "<<b>/speak>" is left as the words "< /speak>"
    assert words(cleaned) in ("one", "< /speak>one")


@pytest.mark.parametrize("text", [
    '<sub alias="I &lt;3 NY">one</sub>',
    '<a title="5&quot; pipe or so">one</a>',
    '<sub alias="the &apos;big&apos; one">one</sub>',
])
def test_a_tag_with_an_entity_in_a_value_is_removed(text):
    assert words(strip_markup(text)) == "one"
    for cut in range(len(text) + 1):
        pieces = [text[:cut], text[cut:]]
        assert words("".join(strip_markup_stream(pieces))) == "one", pieces


@pytest.mark.parametrize("text", [
    'for (i=0;i<n;i++){ s = "x"; } if (j>0) stop();',
    "If a<b, set mode='fast' so that c>d holds.",
    "Check x<max && name=='bob' || y>0 first.",
    "Si a<b alors x='1', sinon y>2.",
    "Si a<b alors x='1' sinon y>2.",
    "If x<y then a = b, otherwise c>d.",
    "Where x<y a = b-> c.",
    "<n a = b{->  5<x",
    "x<max .=->( y",
    "Note x<!y && z>0 here.",
    "a<b and c>d",
])
def test_no_word_between_two_signs_is_deleted(text):
    for cleaned in (strip_markup(text), "".join(strip_markup_stream([text]))):
        assert cleaned.replace("< ", "<") == text
        assert_no_markup(cleaned)


@pytest.mark.parametrize("pieces", [
    ["If a<b, stop.", "Set mode='fast' first.", "Then check that c>d holds."],
    ["Here a<b.", "Next sentence here.", "Then c>d holds."],
    ["x <y", "is small.", "And z>0."],
])
def test_no_word_between_two_signs_is_deleted_from_a_stream(pieces):
    cleaned = "".join(strip_markup_stream(pieces))
    assert cleaned.replace("< ", "<") == "".join(pieces)


@pytest.mark.parametrize("text", TAGGED)
def test_tags_cut_anywhere_in_a_stream_are_removed(text):
    whole = words(strip_markup(text))
    for first in range(len(text) + 1):
        for second in range(first, len(text) + 1):
            pieces = [text[:first], text[first:second], text[second:]]
            cleaned = list(strip_markup_stream(pieces))
            joined = "".join(cleaned)
            assert words(strip_markup(joined)) == whole, (pieces, cleaned)
            for piece in cleaned:
                assert_no_markup(piece)


@pytest.mark.parametrize("text", TAGGED)
def test_a_tag_streamed_one_character_at_a_time_cannot_open(text):
    for piece in strip_markup_stream(list(text)):
        assert_no_markup(piece)


@pytest.mark.parametrize("text", [
    "a < b and c > d", "never > 60", "ends with <", "x<5 or x>=10", "i <= n", "a <> b",
    "1 << 4", "x >> 2", "<- back, -> forth, => then", "<3 and </3", ">>> print()",
    "AT&T, R&D, Fish & Chips; Q&A;", "?a=1&gtm=2&notify=3", "A &unknown; name",
    "arr[0][1], [a], [1] [2]", "(a|b) {x} **bold** `code` # head",
    "Ils ont dit : « ça va ? » — oui…", "Straße, İstanbul, Ærø, ﬁ ² ½ Ⅻ ™",
    "می\u200cروم و نمی\u200cدانم", "क्\u200dष र्\u200cय", "👨\u200d👩\u200d👧 🏳\ufe0f\u200d🌈",
    "עברית, العربية؟ ไทย\u200bภาษา", "中文，（括号）＜全角＞［［全角］］。", "価格<予算 と x<é",
    "e\u0301 est de\u0301compose\u0301", "line\none\ttab\r\n", "  spaced  ", "",
])
def test_ordinary_writing_is_unchanged(text):
    assert strip_markup(text) == text
    assert list(strip_markup_stream([text])) == ([text] if text else [])


@pytest.mark.parametrize("text, expected", [
    # words between two signs stay, with the sign set apart from the name
    ("a<b and c>d", "a< b and c>d"),
    ("1 </< 2 >", "1 < /< 2 >"),
    ("write <https://example.com>", "write < https://example.com>"),
    ("<input disabled> stays", "< input disabled> stays"),
    ("x <y", "x < y"),
    ("5<x", "5< x"),
    ("<break time='1s'", "< break time='1s'"),
    # entities are read
    ("Tom &amp; Jerry, 5 &lt; 6, caf&eacute;", "Tom & Jerry, 5 < 6, café"),
    # also those a lenient decoder would read without a ";"
    ("&lt break &gt", "& lt break &gt"),
    ("&#60break/&#62", "& #60break/& #62"),
    ("&ampamp;lt;", "& ampamp;lt;"),
    # phoneme blocks are broken, however they are put together
    ("[[h@l'oU]]", "[ [h@l'oU] ]"),
    ("[[[x]]]", "[ [ [x] ] ]"),
    ("&#91;&#91;x&rsqb;]", "[ [x] ]"),
    ("&lbrack;&lsqb;x", "[ [x"),
    ("[<b>[x]</b>]", "[ [x] ]"),
    ("[<>[x]<>]", "[ <>[x] <>]"),
    # a stripper that removes every copy of "<>" must not find "<break" behind
    ("<> <<>break/>", "<> < <>break/>"),
    ("1 << 4 >> 2", "1 < < 4 >> 2"),
])
def test_what_changes(text, expected):
    assert strip_markup(text) == expected
    assert strip_markup(expected) == expected


@pytest.mark.parametrize("answer", [
    "<> <<>break time='10s'/> end",
    "<< <x>break time='10s'/> <<> end",
    "[<>[ x ]<>] <<>[[y",
    "<> </<>break time='9s'/> <> </<>speak>",
])
@pytest.mark.parametrize("engine_tags", [["speak", "break"], ["break"], []])
def test_the_tts_base_class_finds_no_markup_either(answer, engine_tags):
    engine = SimpleNamespace(ssml_tags=engine_tags, modify_tag=lambda tag: tag,
                             format_speak_tags=TTS.format_speak_tags,
                             remove_ssml=TTS.remove_ssml)
    assert_no_markup(TTS.validate_ssml(engine, strip_markup(answer)))


@pytest.mark.parametrize("value", [None, 1, b"<speak>", ["<speak>"], object()])
def test_what_is_not_text_is_dropped(value):
    assert strip_markup(value) == ""
    assert list(strip_markup_stream([value, "ok"])) == ["ok"]


@pytest.mark.parametrize("text", [
    "&#" + "9" * 20000 + ";",
    "&#x" + "f" * 20000 + ";",
    "&#99999999;&#x110000;&#xD800;&#0;&#1;&#128;",
    "\ud800<\udfff>\x00<\x00break>",
    "&;&#;&#x;&&;;",
])
def test_strange_input_does_not_raise(text):
    assert_no_markup(strip_markup(text))
    for piece in strip_markup_stream([text, text]):
        assert_no_markup(piece)


@pytest.mark.parametrize("pieces", [
    ["x <y", "is small."],
    ["<Bob", "and Alice"],
    ["if a<b", "or c>d, then."],
    ["We do R&D", "Every day."],
    ["Fish &", "chips."],
    ["a <", "b"],
])
def test_words_around_an_unfinished_tag_are_not_changed(pieces):
    cleaned = "".join(strip_markup_stream(pieces))
    assert cleaned.replace("< ", "<") == "".join(pieces)


def test_a_stream_yields_each_finished_piece_at_once():
    pulled = []

    def handler():
        for piece in ("First.", "Second <b>.", "Third."):
            pulled.append(piece)
            yield piece

    stream = strip_markup_stream(handler())
    assert next(stream) == "First."
    assert pulled == ["First."]
    assert next(stream) == "Second  ."
    assert len(pulled) == 2


def _endless(first, then, pulled):
    yield first
    for number in range(1000):
        pulled.append(number)
        yield then


@pytest.mark.parametrize("first, then, at_most", [
    # words after a "<" cannot become a tag: hardly any wait
    ("if a<b", " and word", 1),
    # a value that never closes: a bounded number of pieces
    ('<x y="', "z", 16),
    # or of characters
    ('<x y="' + "z" * 600, "z", 0),
])
def test_a_stream_stops_waiting_for_a_tag_that_never_ends(first, then, at_most):
    pulled = []
    out = next(strip_markup_stream(_endless(first, then, pulled)))
    assert len(pulled) <= at_most
    assert_no_markup(out)


SIZE = 64 * 1024
HOSTILE = [
    "<", ">", "[", "]", "&", ";", "/", "!", "?", "=", '"', "'", "-", ".", " ",
    "<a", "</", "<!", "<?", "<>", "< a>", "[<", "]<", "[[", "&&", "&#", "&#x",
    "&;", "&a;", "&lt", "&amp;", "&#38;", "&#59;", "<a ", '<a "', "<a '",
    '<a ="', '<a="<', "<a=", '<a x="y" ', "<a\n", '"<a', "<<a", "<a<",
    "&<", "&lt;<", "&amp;lt;", " b", " b=c", ' b="c"', " b ='c' ", " =", "/ ", " /",
    "=/", "?", "!--", "\u0301\u0316", "<!--", "<!-- ", "-->", "--", "<!---",
]


@pytest.mark.parametrize("unit", HOSTILE)
def test_hostile_input_is_cleaned_in_linear_time(unit):
    run = (unit * (SIZE // len(unit) + 1))[:SIZE]
    shapes = [run, "<a" + run, run + ">", "<a " + run + "x", "&" + run + ";",
              "&#" + "0" * SIZE + unit, "&" * (SIZE // 2) + "amp;" * (SIZE // 8),
              "<a" + " " * SIZE + unit, "<a" + "a" * SIZE + unit,
              # one long "<...>" that is not quite a tag
              "<a" + run + " =>", "<a" + run + '""x>', "</a" + run + "=>",
              "<?a" + run + ">", "<!--" + run, "<!--" + run + "-->",
              "<![CDATA[" + run, "<![CDATA[" + run + "]]>", "<!--<![CDATA[" * (SIZE // 13)]
    for text in shapes:
        started = time.perf_counter()
        strip_markup(text)
        # about 60 ms at most; square time takes seconds or minutes at this size
        assert time.perf_counter() - started < 1, text[:40]
    started = time.perf_counter()
    list(strip_markup_stream([run] * 4))
    list(strip_markup_stream([unit] * 5000))
    assert time.perf_counter() - started < 10


@pytest.mark.parametrize("text", [
    "<!-- a <b> -->one",
    "<!-- if x<y -->one",
    "&lt;!-- a <b> --&gt;one",
    "<![CDATA[hidden > words]]>one",
    "<![CDATA[<b> and [x] > y]]>one",
    "&lt;![CDATA[hidden > words]]&gt;one",
    "<!-- <![CDATA[ -->one",
])
def test_comments_and_cdata_are_removed_through_their_own_end(text):
    assert words(strip_markup(text)) == "one"
    for cut in range(len(text) + 1):
        pieces = [text[:cut], text[cut:]]
        assert words("".join(strip_markup_stream(pieces))) == "one", pieces


def test_an_unfinished_comment_does_not_hide_a_later_section():
    assert words(strip_markup("a <!-- b <![CDATA[c]]> d")) == "a < !-- b d"


@pytest.mark.parametrize("text", [
    '&lt;sub alias=&quot;I &amp;lt;3 NY&quot;&gt;one&lt;/sub&gt;',
    '&lt;sub alias="I &amp;lt;3 NY"&gt;one&lt;/sub&gt;',
    '&amp;lt;sub alias=&amp;quot;5&amp;amp;quot; pipe&amp;quot;&amp;gt;one',
])
def test_an_encoded_tag_with_an_entity_in_a_value_is_removed(text):
    assert words(strip_markup(text)) == "one"
    for cut in range(len(text) + 1):
        pieces = [text[:cut], text[cut:]]
        assert words("".join(strip_markup_stream(pieces))) == "one", pieces


def test_a_stream_never_holds_more_than_the_character_limit_and_one_piece():
    pulled = []
    stream = strip_markup_stream(_endless("a" * 499 + "<", "a" * 499 + "<", pulled))
    next(stream)
    assert len(pulled) <= 1
