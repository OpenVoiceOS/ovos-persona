"""Keep markup in a handler's answer away from the speech engine.

An answer is text somebody else wrote: a language model, a web page. A speech
engine reads tags in it as SSML (``<break time="10s"/>``, ``<audio src=...>``)
and ``[[...]]`` as raw phonemes. ``strip_markup`` removes the tags, also when
they are written as entities, and puts a space into whatever could still open a
tag or a phoneme block. Other writing stays as it is, in every language: nothing
is normalised, and "a < b", "<3" and "AT&T" are not touched.

A handler can send anything, so every expression here, and the entity reader,
takes time in proportion to the length of the text.
"""
import re
from collections.abc import Iterable, Iterator
from html import unescape
from html.entities import html5

# Case is ignored as XML-minded readers ignore it, so "<\u017fpeak>" (long s) is a tag.
_FLAGS = re.IGNORECASE
_NAME = r"[a-z][\w:.-]*"
_ATTRIBUTE = r"[a-z_:][\w:.-]*"  # an attribute's name
# a quoted value, or an unquoted one written tight: "a = b" is not an attribute
_QUOTED = r"""\s*=\s*(?:"[^<"]*"|'[^<']*')"""
_VALUE = rf"""(?:{_QUOTED}|=[^\s"'=<>`]+)"""
# a comment or a CDATA section may hold ">", "<" and quotes, which a tag below
# may not: each ends only at its own terminator
_SECTION = re.compile(r"<!(?:--|\[CDATA\[)", _FLAGS)
# "<...>" with no other "<" inside; a quoted value may hold ">"
_TAG = re.compile(r"""<(?=[a-z!?]|/[a-z])[^<>"']*(?:(?:"[^<"]*"|'[^<']*')[^<>"']*)*>""", _FLAGS)
# Which of those are markup, to be removed: a comment or declaration, a closing
# tag, a name alone, a self-closing tag, or a name followed by nothing but
# attributes with values. Anything else may be words between two comparison
# signs ("If x<y then a = b, otherwise c>d."), which must not be deleted
_MARKUP = re.compile(
    rf"<(?:!(?:--|DOCTYPE|\[CDATA\[).*"
    rf"|\?[a-z].*\?"  # nothing between that and ".*" may match the same characters
    rf"|/{_NAME}\s*"
    rf"|{_NAME}(?:\s+{_ATTRIBUTE}{_VALUE})*\s*/?"
    rf"|{_NAME}(?:\s+{_ATTRIBUTE}(?:{_VALUE})?)*\s*/)>", _FLAGS | re.DOTALL)
# the beginning of such a tag, which a later piece of a stream may finish
# (a comment or CDATA section is looked for by _open_section)
_PARTIAL_TAG = re.compile(
    rf"""<(?:!--(?:[^<-]|-(?!->))*|[!?][^<>]*|/(?:{_NAME}\s*)?"""
    rf"""|(?:{_NAME}(?:\s+{_ATTRIBUTE}{_VALUE})*"""
    rf"""(?:\s+{_ATTRIBUTE}(?:\s*=(?:\s*(?:"[^<"]*|'[^<']*))?)?)?\s*/?)?)""", _FLAGS)
# a "<" that can still be read as the start of a tag
_OPENER = re.compile(r"<(?=[a-z!?]|/[a-z])", _FLAGS)
# a "<" before another one: a stripper that removes every copy of a "<...>" it
# found, as ovos-plugin-manager does, can pull the first one against a word
_DOUBLED_OPENER = re.compile(r"<(?=/?<)")
# an entity without its ";" which a lenient decoder still reads as "<", "&" or a number
_LOOSE_ENTITY = re.compile(r"&(?=#[0-9xX]|lt|LT|amp|AMP)")
# eSpeak NG reads "[[...]]" as phonemes. A bracket before "<" counts too: a
# later tag stripper that removes "<...>" would join the brackets around it
_BRACKET = re.compile(r"\[(?=[\[<])|\](?=[\]<])")
_NUMERIC_ENTITY = re.compile(r"&#(?:[xX]0*([0-9A-Fa-f]{1,8})|0*([0-9]{1,8}));")
_UNFINISHED_ENTITY = re.compile(r"&(?:#(?:[xX][0-9A-Fa-f]*|[0-9]*)|[A-Za-z][A-Za-z0-9]*)?")
_ENTITY = re.compile(r"&(?:#[xX]?[0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]*);")
# how many layers of entities are read one at a time, with tags removed between
_ENTITY_LAYERS = 4

# a stream waits for the end of a tag over this many characters and pieces
_MAX_HELD_CHARS = 500
_MAX_HELD_PIECES = 16


def _read_entity(entity: str) -> str | None:
    """What ``entity`` ("&...;") stands for, or None when it is not one."""
    if not entity.startswith("&#"):
        return html5.get(entity[1:])
    number = _NUMERIC_ENTITY.fullmatch(entity)
    if number is None:
        return None
    hexadecimal, decimal = number.groups()
    return unescape(f"&#x{hexadecimal};" if hexadecimal else f"&#{decimal};")


def _read_entities(text: str) -> str:
    """``text`` with its entities read until none is left, in one pass.

    What one entity stands for can finish another: "&amp;lt;" is "&lt;", which
    is "<". Decoding the whole text again until it stops changing would take
    time with the square of its length.
    """
    if "&" not in text:
        return text
    out: list[str] = []
    starts: list[int] = []  # where in `out` an "&" can still open an entity
    for source in text:
        pending = [source]
        while pending:
            char = pending.pop()
            out.append(char)
            if char == "&":
                starts.append(len(out) - 1)
            elif char == ";" and starts:
                read = _read_entity("".join(out[starts[-1]:]))
                if read is None:
                    starts.clear()  # this ";" is in the way of every earlier "&"
                else:
                    del out[starts.pop():]
                    pending.extend(reversed(read))
    return "".join(out)


def _read_one_layer(text: str) -> str:
    """``text`` with each entity written in it read once."""
    def read(entity: re.Match) -> str:
        stands_for = _read_entity(entity[0])
        return entity[0] if stands_for is None else stands_for

    return _ENTITY.sub(read, text)


def _remove_sections(text: str) -> str:
    """``text`` with each comment and CDATA section replaced by a space."""
    out: list[str] = []
    done = 0
    never_ends: set[str] = set()  # so that no terminator is searched for twice
    for start in _SECTION.finditer(text):
        end = "-->" if start[0] == "<!--" else "]]>"
        if start.start() < done or end in never_ends:
            continue
        found = text.find(end, start.end())
        if found < 0:
            never_ends.add(end)
            continue
        out.append(text[done:start.start()])
        out.append(" ")
        done = found + len(end)
    out.append(text[done:])
    return "".join(out)


def _remove_tags(text: str) -> str:
    text = _remove_sections(text)
    return _TAG.sub(lambda tag: " " if _MARKUP.fullmatch(tag[0]) else tag[0], text)


def strip_markup(text: str) -> str:
    """The words of ``text``, safe to hand to a speech engine.

    Args:
        text: what a handler answered.

    Returns:
        ``text`` with its entities read, each tag replaced by a space, and a
        space after every remaining "<" that could open a tag and between the
        brackets of "[[" and "]]". "" when ``text`` is not a string. Joined
        with others, the result needs cleaning again.
    """
    if not isinstance(text, str):
        return ""
    # one layer of entities at a time, tags removed before each: a quote or "<"
    # written as an entity inside a value would break the tag once it is read
    text = _remove_tags(text)
    for _ in range(_ENTITY_LAYERS):
        decoded = _read_one_layer(text)
        if decoded == text:
            break
        text = _remove_tags(decoded)
    text = _remove_tags(_read_entities(text))  # whatever is nested deeper
    text = _OPENER.sub("< ", text)
    if ">" in text:
        text = _DOUBLED_OPENER.sub("< ", text)
    text = _LOOSE_ENTITY.sub("& ", text)
    return _BRACKET.sub(r"\g<0> ", text)


def _open_section(text: str) -> bool:
    """Whether ``text`` ends inside a comment or a CDATA section."""
    tail = text[-_MAX_HELD_CHARS:]
    for start in _SECTION.finditer(tail):
        end = "-->" if start[0] == "<!--" else "]]>"
        if tail.find(end, start.end()) < 0:
            return True
    return False


def _is_unfinished(text: str) -> bool:
    """Whether ``text`` ends inside a tag or an entity."""
    text = text[-4 * _MAX_HELD_CHARS:]  # only the end matters
    # as written too: a quote written as an entity breaks the tag once read
    layers = [text]
    for _ in range(_ENTITY_LAYERS):
        layers.append(_read_one_layer(layers[-1]))
    for seen in (*dict.fromkeys(layers), _read_entities(text)):
        if _open_section(seen):
            return True
        tag = seen.rfind("<")
        if tag >= 0 and len(seen) - tag <= _MAX_HELD_CHARS and _PARTIAL_TAG.fullmatch(seen, tag):
            return True
    text = _read_entities(text)
    entity = text.rfind("&")
    return (entity >= 0 and len(text) - entity <= _MAX_HELD_CHARS
            and _UNFINISHED_ENTITY.fullmatch(text, entity) is not None)


def _release(held: list[str]) -> list[str]:
    """The held pieces, cleaned: one by one, unless something crossed from one
    into another, which only cleaning them as one text removes."""
    apart = [strip_markup(piece) for piece in held]
    if len(held) > 1:
        together = strip_markup("".join(held))
        if together != "".join(apart):
            return [together]
    return apart


def strip_markup_stream(pieces: Iterable[str]) -> Iterator[str]:
    """``strip_markup`` for an answer that arrives in pieces.

    A piece that ends inside a tag or an entity waits for the next ones, so a tag
    cut between two pieces is removed whole. The wait is bounded; what is still
    unfinished then, or when the answer ends, is cleaned as it is and cannot open
    a tag. Other pieces pass through one by one, as soon as they arrive. No more
    than 500 characters are kept back, or a single longer piece until the next.

    Args:
        pieces: the answer, as a handler streams it. Anything that is not a
            non-empty string is skipped.

    Yields:
        The cleaned pieces. A piece of nothing but markup comes out blank.
    """
    held: list[str] = []
    for piece in pieces:
        if not isinstance(piece, str) or not piece:
            continue
        held.append(piece)
        # one long piece may still wait for the end of its last tag
        short = len(held) == 1 or sum(map(len, held)) <= _MAX_HELD_CHARS
        if len(held) < _MAX_HELD_PIECES and short and _is_unfinished("".join(held)):
            continue
        yield from _release(held)
        held = []
    yield from _release(held)
