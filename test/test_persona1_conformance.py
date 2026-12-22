"""OVOS-PERSONA-1 clauses that no other test of this repository checks.

- §8.3 a prompt that awaits a reply carries ``listen: true``
- §8.5 an out-of-band query does not change ``session.persona_id``
- §12  ``Match.skill_id`` is the ``pipeline_id`` of the plugin (xfail, #275)
- §12  ``Match.lang`` is the language of the match (xfail, #276)

§9 (a deregistered persona keeps serving) is in ``test_register_events.py``.
"""
import json
from importlib.metadata import entry_points

import pytest
from ovos_bus_client.message import Message
from ovos_bus_client.session import Session, SessionManager
from ovos_utils.fakebus import FakeBus

from ovos_persona import PersonaService

PIPELINE_ID = "ovos-persona-pipeline-plugin"


@pytest.fixture
def svc(tmp_path):
    for name in ("Alice", "Bob"):
        persona = {"name": name, "solvers": ["ovos-solver-failure-plugin"]}
        (tmp_path / f"{name}.json").write_text(json.dumps(persona))
    return PersonaService(bus=FakeBus(), config={"personas_path": str(tmp_path),
                                                 "ignore_plugin_personas": True})


@pytest.fixture
def default_session():
    yield SessionManager.reset_default_session()
    SessionManager.reset_default_session()


def message(msg_type, data=None, persona_id=None, session_id="s1"):
    sess = Session(session_id)
    sess.persona_id = persona_id
    return Message(msg_type, data or {}, {"session": sess.serialize()})


def emitted(svc, msg_type, request):
    got = []
    svc.bus.on(msg_type, got.append)
    svc.bus.emit(request)
    svc.bus.remove(msg_type, got.append)
    return got


def matches(svc):
    """One match of each kind the plugin returns."""
    def high(utterance, persona_id=None):
        return svc.match_high([utterance], "en-US", message("recognizer_loop:utterance", persona_id=persona_id))

    found = {
        "persona:summon": high("summon Alice"),
        "persona:release": high("stop talking to alice", "Alice"),
        "persona:list": high("list personas"),
        "persona:check": high("which persona is active"),
        "persona:query": high("the sky is blue today", "Alice"),
    }
    assert {kind: match and match.match_type for kind, match in found.items()} == {kind: kind for kind in found}
    return found


# §8.3 -----------------------------------------------------------------------

@pytest.mark.parametrize("msg_type,data,persona_id", [
    ("persona:query", {"utterance": "hello"}, "Alice"),
    ("persona:query", {"utterance": "hello"}, "Nobody"),
    ("persona:summon", {"persona": "Bob"}, None),
    ("persona:summon", {"persona": "Zebedee"}, None),
    ("persona:list", {}, None),
    ("persona:check", {}, "Alice"),
    ("persona:check", {}, None),
    ("persona:release", {"persona": "Alice"}, "Alice"),
])
def test_a_prompt_that_awaits_a_reply_carries_listen(svc, msg_type, data, persona_id):
    """No handler asks for a reply. One that starts to must also send ``listen``."""
    spoken = emitted(svc, "ovos.utterance.speak", message(msg_type, data, persona_id))
    assert spoken
    for speak in spoken:
        assert bool(speak.data.get("listen")) == bool(speak.data.get("expect_response"))


# §8.5 -----------------------------------------------------------------------

@pytest.mark.parametrize("asked", ["Alice", "Nobody"])
@pytest.mark.parametrize("active", [None, "Alice", "Bob"])
def test_out_of_band_query_keeps_the_persona_of_a_named_session(svc, active, asked):
    request = message("ovos.persona.query", {"persona_id": asked, "utterance": "hello"}, active)
    [answer] = emitted(svc, "ovos.persona.answer", request)
    assert answer.context["session"].get("persona_id") == active
    assert SessionManager.get(request).persona_id == active
    assert svc.active_personas == {}


@pytest.mark.parametrize("asked", ["Alice", "Nobody"])
@pytest.mark.parametrize("active", [None, "Bob"])
def test_out_of_band_query_keeps_the_persona_of_the_default_session(svc, default_session, active, asked):
    default_session.persona_id = active
    [answer] = emitted(svc, "ovos.persona.answer",
                       Message("ovos.persona.query", {"persona_id": asked, "utterance": "hello"}))
    assert SessionManager.get_default_session().persona_id == active
    assert svc.active_personas == {}


# §12 ------------------------------------------------------------------------

def test_the_pipeline_id_is_the_entry_point_name():
    """The name that ovos-core loads the plugin under and stamps on a dispatch."""
    names = {entry.name for entry in entry_points(group="opm.pipeline")
             if entry.value == "ovos_persona:PersonaService"}
    assert names == {PIPELINE_ID}


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-persona#275")
def test_match_skill_id_is_the_pipeline_id(svc):
    assert {match.skill_id for match in matches(svc).values()} == {PIPELINE_ID}


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-persona#276")
def test_match_carries_its_language(svc):
    assert {getattr(match, "lang", None) for match in matches(svc).values()} == {"en-US"}
