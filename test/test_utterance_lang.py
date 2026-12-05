"""The solvers answer in the language of the utterance, not the session language.

OVOS-SESSION-1 §3.2.7: the resolved language travels with the utterance;
§3.2.1: session.lang stays stable. The tests run the pipeline entry point and
the handler of the match it returns; a fake solver records the ``lang`` it gets.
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
    svc = PersonaService(bus=FakeBus(), config={"personas_path": personas,
                                                "ignore_plugin_personas": True,
                                                "default_persona": "Talker",
                                                "handle_fallback": True})
    seen = []

    def stream_completion(messages, lang=None, **kw):
        seen.append(lang)
        return iter(["ok"])

    svc.personas["Talker"].solvers = SimpleNamespace(stream_completion=stream_completion)
    return SimpleNamespace(svc=svc, seen=seen)


def _solver_lang(service, session_lang, utterance_lang):
    service.seen.clear()
    session = Session("s1")
    session.lang = session_lang
    message = Message("recognizer_loop:utterance",
                      {"utterances": ["hello"], "lang": utterance_lang},
                      {"session": session.serialize()})
    match = service.svc.match_low(["hello"], utterance_lang, message)
    service.svc.handle_persona_query(
        Message(match.match_type, match.match_data, message.context))
    assert len(service.seen) == 1
    return service.seen[0]


def test_utterance_language_reaches_the_solver(service):
    assert _solver_lang(service, "nl-NL", "en-US") == "en-US"


def test_same_language_is_unchanged(service):
    assert _solver_lang(service, "nl-NL", "nl-NL") == "nl-NL"


def test_out_of_band_query_uses_the_message_language(service):
    service.seen.clear()
    session = Session("oob")
    session.lang = "nl-NL"
    service.svc.handle_oob_query(
        Message("ovos.persona.query",
                {"persona_id": "Talker", "utterance": "hi", "lang": "en-US"},
                {"session": session.serialize()}))
    assert service.seen == ["en-US"]
