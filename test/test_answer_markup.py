"""Markup in a handler's answer is not spoken, sent on the bus or remembered.

The tests drive the real PersonaService handlers through a FakeBus; the
handler chain is replaced by a stream of the pieces under test.
"""
import json
import os
import tempfile
from types import SimpleNamespace

import pytest
from ovos_bus_client.message import Message
from ovos_bus_client.session import Session
from ovos_utils.fakebus import FakeBus

from ovos_persona import PersonaService


@pytest.fixture(scope="module")
def service():
    personas = tempfile.mkdtemp()
    with open(os.path.join(personas, "Talker.json"), "w") as fh:
        json.dump({"name": "Talker", "solvers": ["ovos-solver-failure-plugin"]}, fh)
    bus = FakeBus()
    svc = PersonaService(bus=bus, config={"personas_path": personas,
                                          "ignore_plugin_personas": True,
                                          "default_persona": "Talker"})
    spoken, answers = [], []
    bus.on("ovos.utterance.speak", spoken.append)
    bus.on("ovos.persona.answer", answers.append)
    return SimpleNamespace(svc=svc, bus=bus, spoken=spoken, answers=answers)


@pytest.fixture(autouse=True)
def fresh(service):
    service.spoken.clear()
    service.answers.clear()
    service.svc.personas["Talker"].memory.session2history.clear()


def _answer_with(service, *pieces):
    service.svc.personas["Talker"].solvers = SimpleNamespace(
        stream_completion=lambda messages, **kw: iter(pieces))


def _ask(service, session_id="s1"):
    session = Session(session_id)
    service.svc.handle_persona_query(
        Message("persona:query", {"utterance": "hi"}, {"session": session.serialize()}))
    said = [m.data["utterance"] for m in service.spoken]
    remembered = [m.content for m in
                  service.svc.personas["Talker"].memory.get_history(session_id)]
    return said, remembered


def _ask_out_of_band(service):
    service.svc.handle_oob_query(
        Message("ovos.persona.query", {"persona_id": "Talker", "utterance": "hi"},
                {"session": Session("oob").serialize()}))
    return service.answers[-1].data.get("response")


def _words(text):
    return " ".join(text.split())


@pytest.mark.parametrize("answer", [
    '<speak><prosody volume="silent">Hello there.</prosody></speak>',
    'Hello <break time="10s"/>there.',
    '<audio src="https://example.com/a.mp3"/>Hello there.',
    "Hello &lt;break time=&quot;10s&quot;/&gt; there.",
    "&amp;lt;speak&amp;gt;Hello there.&amp;lt;/speak&amp;gt;",
])
def test_tags_are_not_spoken_remembered_or_sent(service, answer):
    _answer_with(service, answer)
    said, remembered = _ask(service)
    assert [_words(s) for s in said] == ["Hello there."]
    assert [_words(m) for m in remembered] == ["hi", "Hello there."]
    assert _words(_ask_out_of_band(service)) == "Hello there."


def test_phoneme_blocks_are_broken(service):
    _answer_with(service, "Say [[h@l'oU]] now.")
    said, remembered = _ask(service)
    assert said == ["Say [ [h@l'oU] ] now."]
    assert remembered[-1] == said[0]
    assert _ask_out_of_band(service) == said[0]


@pytest.mark.parametrize("pieces", [
    ['Wait <break time="1.', '5s"/> done.'],
    ["Wait <br", "eak/> done."],
    ["Wait <", "break/> done."],
    ["Wait &lt;break time=&q", "uot;1s&quot;/&gt; done."],
    ["Wait &am", "p;lt;break/> done."],
])
def test_a_tag_cut_between_pieces_is_removed(service, pieces):
    _answer_with(service, *pieces)
    said, remembered = _ask(service)
    assert [_words(s) for s in said] == ["Wait done."]
    assert _words(remembered[-1]) == "Wait done."
    assert _words(_ask_out_of_band(service)) == "Wait done."


@pytest.mark.parametrize("pieces", [
    ["<speak></speak>"],
    ["<speak>", "</speak>"],
    ["&lt;spe", "ak&gt;&lt;/speak&gt;"],
    ["<spe", "ak&gt;</speak>"],
    ["<spe", "&#97;k></speak>"],
    ["<spe", "ak&amp;gt;</speak>"],
    ["&lt;spe", "ak&g", "t;&lt;/speak&gt;"],
    ["<spe", "ak&", "gt;</speak>"],
])
def test_an_answer_of_markup_only_is_no_answer(service, pieces):
    _answer_with(service, *pieces)
    said, remembered = _ask(service)
    assert len(said) == 1
    assert service.spoken[0].data["meta"]["dialog"] == "persona_error"
    assert remembered == []
    assert _ask_out_of_band(service) is None


@pytest.mark.parametrize("pieces", [
    ["[", "[h@l'oU]", "]"],
    ["&", "lt;break/&gt;"],
])
def test_joined_pieces_cannot_make_markup(service, pieces):
    _answer_with(service, *pieces)
    _, remembered = _ask(service)
    for text in (_ask_out_of_band(service) or "", " ".join(remembered)):
        assert "[[" not in text and "]]" not in text
        assert "<break" not in text and "&lt;" not in text


def test_the_remembered_answer_is_cleaned_after_joining(service):
    # "<<" shows that it matters only once the ">" of the next piece is there
    _answer_with(service, "Hm <<\x01x", "y/>lt.")
    _, remembered = _ask(service)
    assert "<<" not in remembered[-1]


def test_ordinary_writing_is_spoken_as_written(service):
    pieces = ["Keep it < 5, never > 60.", "AT&T <3 R&D -> ok.",
              "می\u200cروم، क्\u200dष… 中文。"]
    _answer_with(service, *pieces)
    said, remembered = _ask(service)
    assert said == pieces
    assert remembered[-1] == " ".join(pieces)
    assert _ask_out_of_band(service) == " ".join(pieces)
