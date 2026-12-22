"""Personas registered and removed over the bus while running
(ovos.persona.register / ovos.persona.deregister)."""
import gc
import json
import os
import tempfile
import weakref

import pytest
from ovos_bus_client.message import Message
from ovos_bus_client.session import Session
from ovos_utils.fakebus import FakeBus

from ovos_persona import PersonaService

FAILURE = {"solvers": ["ovos-solver-failure-plugin"]}


@pytest.fixture
def svc():
    folder = tempfile.mkdtemp()
    with open(os.path.join(folder, "Alice.json"), "w") as fh:
        json.dump(dict(FAILURE, name="Alice"), fh)
    return PersonaService(bus=FakeBus(), config={"personas_path": folder,
                                                 "ignore_plugin_personas": True,
                                                 "persona_blacklist": ["Mallory"]})


def ask(svc, msg_type, data):
    got = []
    svc.bus.on(msg_type + ".response", got.append)
    svc.bus.emit(Message(msg_type, data))
    svc.bus.remove(msg_type + ".response", got.append)
    assert got, f"no {msg_type}.response"
    return got[-1].data


def listed(svc):
    return [p["persona_id"] for p in ask(svc, "ovos.persona.list", {})["personas"]]


def test_register_adds_a_persona(svc):
    data = ask(svc, "ovos.persona.register", {"persona_id": "The house", "persona": FAILURE})
    assert data == {"persona_id": "The house", "registered": True}
    assert "The house" in svc.personas and svc.personas["The house"].name == "The house"
    assert listed(svc) == ["Alice", "The house"]


def test_register_again_is_refused(svc):
    ask(svc, "ovos.persona.register", {"persona_id": "The house", "persona": FAILURE})
    first = svc.personas["The house"]
    data = ask(svc, "ovos.persona.register", {"persona_id": "the HOUSE", "persona": FAILURE})
    assert data["registered"] is False and data["error"]
    assert svc.personas["The house"] is first
    assert listed(svc) == ["Alice", "The house"]


def test_register_does_not_replace_a_persona_from_disk(svc):
    alice = svc.personas["Alice"]
    data = ask(svc, "ovos.persona.register", {"persona_id": "Alice", "persona": FAILURE})
    assert data["registered"] is False
    assert svc.personas["Alice"] is alice


def test_a_bad_request_is_answered_not_raised(svc):
    assert ask(svc, "ovos.persona.register", {"persona_id": "x"})["registered"] is False
    assert ask(svc, "ovos.persona.register", {"persona": FAILURE})["registered"] is False
    data = ask(svc, "ovos.persona.register", {"persona_id": "Broken", "persona": {"solvers": ["not-installed"]}})
    assert data["registered"] is False and data["error"]
    assert "Broken" not in svc.personas


def test_blacklisted_is_refused(svc):
    data = ask(svc, "ovos.persona.register", {"persona_id": "Mallory", "persona": FAILURE})
    assert data["registered"] is False
    assert "Mallory" not in svc.personas


def test_blacklist_ignores_case(svc):
    data = ask(svc, "ovos.persona.register", {"persona_id": "mallory", "persona": FAILURE})
    assert data["registered"] is False
    assert "mallory" not in svc.personas


def test_deregister_removes_only_the_exact_name(svc):
    ask(svc, "ovos.persona.register", {"persona_id": "The house", "persona": FAILURE})
    assert ask(svc, "ovos.persona.deregister", {"persona_id": "house"})["deregistered"] is False
    assert "The house" in svc.personas
    assert ask(svc, "ovos.persona.deregister", {"persona_id": "the HOUSE"}) == \
        {"persona_id": "the HOUSE", "deregistered": True}
    assert listed(svc) == ["Alice"]


def test_a_registered_persona_answers_out_of_band(svc):
    ask(svc, "ovos.persona.register", {"persona_id": "The house", "persona": FAILURE})
    got = []
    svc.bus.on("ovos.persona.answer", got.append)
    svc.bus.emit(Message("ovos.persona.query", {"persona_id": "The house", "utterance": "hello"}))
    assert got and got[-1].data["persona_id"] == "The house"


def test_query_of_a_removed_persona_is_empty(svc):
    assert list(svc.query("hello", "Nobody", Session("s-removed"))) == []


def test_listing_survives_a_deregister_midway(svc):
    ask(svc, "ovos.persona.register", {"persona_id": "The house", "persona": FAILURE})
    spoken = []

    def speak(name):
        spoken.append(name)
        svc.bus.emit(Message("ovos.persona.deregister", {"persona_id": "The house"}))

    svc.speak_dialog = lambda *args, **kwargs: None
    svc.speak = speak
    svc.handle_persona_list()
    assert spoken == ["Alice", "The house"]
    assert listed(svc) == ["Alice"]


def session_message(session_id, persona_id, msg_type="recognizer_loop:utterance", data=None):
    sess = Session(session_id)
    sess.persona_id = persona_id
    return Message(msg_type, data or {}, {"session": sess.serialize()})


def match(svc, session_id, persona_id, utterance="what is the weather"):
    return svc.match_high([utterance], "en-US", session_message(session_id, persona_id))


def spoken(svc, message):
    """What the handler of ``message`` says."""
    got = []
    svc.bus.on("ovos.utterance.speak", got.append)
    svc.bus.emit(message)
    svc.bus.remove("ovos.utterance.speak", got.append)
    return [m.data["utterance"] for m in got]


def answering(svc, name, answer):
    """Register ``name`` as a persona that always says ``answer``."""
    ask(svc, "ovos.persona.register", {"persona_id": name, "persona": FAILURE})
    svc.personas[name].stream = lambda *args, **kwargs: iter([answer])


NOT_SERVED = pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-persona#273")


@NOT_SERVED
def test_deregistered_persona_keeps_serving_its_active_sessions(svc):
    answering(svc, "The house", "I am the house.")
    assert match(svc, "s-active", "The house") is not None
    ask(svc, "ovos.persona.deregister", {"persona_id": "The house"})
    assert listed(svc) == ["Alice"]
    found = match(svc, "s-active", "The house")
    assert found is not None and found.match_type == "persona:query"
    dispatch = session_message("s-active", "The house", found.match_type, found.match_data)
    assert spoken(svc, dispatch) == ["I am the house."]


@NOT_SERVED
def test_a_persona_with_a_similar_name_does_not_take_over(svc):
    answering(svc, "The house", "I am the house.")
    answering(svc, "The cook", "I am the cook.")
    match(svc, "s-similar", "The house")
    ask(svc, "ovos.persona.deregister", {"persona_id": "The house"})
    dispatch = session_message("s-similar", "The house", "persona:query",
                               {"utterance": "who are you", "persona": "The house"})
    assert spoken(svc, dispatch) == ["I am the house."]


@NOT_SERVED
def test_the_last_persona_keeps_serving_after_it_is_deregistered(svc):
    svc.personas["Alice"].stream = lambda *args, **kwargs: iter(["I am Alice."])
    match(svc, "s-last", "Alice")
    ask(svc, "ovos.persona.deregister", {"persona_id": "Alice"})
    assert listed(svc) == []
    dispatch = session_message("s-last", "Alice", "persona:query",
                               {"utterance": "who are you", "persona": "Alice"})
    assert spoken(svc, dispatch) == ["I am Alice."]


@NOT_SERVED
def test_a_session_that_only_summoned_the_persona_is_served(svc):
    answering(svc, "The house", "I am the house.")
    svc.bus.emit(session_message("s-summoned", "The house", "persona:summon", {"persona": "The house"}))
    ask(svc, "ovos.persona.deregister", {"persona_id": "The house"})
    assert match(svc, "s-summoned", "The house") is not None


@NOT_SERVED
def test_the_python_api_keeps_active_sessions_too(svc):
    answering(svc, "The house", "I am the house.")
    match(svc, "s-api", "The house")
    svc.deregister_persona("The house")
    assert match(svc, "s-api", "The house") is not None


def test_a_session_that_starts_after_the_deregister_is_declined(svc):
    answering(svc, "The house", "I am the house.")
    match(svc, "s-before", "The house")
    ask(svc, "ovos.persona.deregister", {"persona_id": "The house"})
    assert match(svc, "s-after", "The house") is None


def test_a_deregistered_persona_is_not_summoned(svc):
    answering(svc, "The house", "I am the house.")
    match(svc, "s-holder", "The house")
    ask(svc, "ovos.persona.deregister", {"persona_id": "The house"})
    svc.bus.emit(session_message("s-new", None, "persona:summon", {"persona": "The house"}))
    assert "s-new" not in svc.active_personas
    assert match(svc, "s-new", "The house") is None


def test_a_dismissed_session_is_not_served_again(svc):
    answering(svc, "The house", "I am the house.")
    match(svc, "s-dismiss", "The house")
    ask(svc, "ovos.persona.deregister", {"persona_id": "The house"})
    svc.bus.emit(session_message("s-dismiss", "The house", "persona:release", {"persona": "The house"}))
    assert match(svc, "s-dismiss", "The house") is None


def test_a_session_that_drops_the_persona_is_not_served_again(svc):
    """A client dismisses a named session by leaving out persona_id (§6)."""
    answering(svc, "The house", "I am the house.")
    match(svc, "s-omit", "The house")
    ask(svc, "ovos.persona.deregister", {"persona_id": "The house"})
    match(svc, "s-omit", None)
    assert match(svc, "s-omit", "The house") is None


def test_registering_the_name_again_serves_the_new_persona(svc):
    answering(svc, "The house", "I am the old house.")
    match(svc, "s-again", "The house")
    ask(svc, "ovos.persona.deregister", {"persona_id": "The house"})
    answering(svc, "The house", "I am the new house.")
    dispatch = session_message("s-again", "The house", "persona:query",
                               {"utterance": "who are you", "persona": "The house"})
    assert spoken(svc, dispatch) == ["I am the new house."]


def test_a_deregistered_persona_is_freed_with_its_last_session(svc):
    answering(svc, "The house", "I am the house.")
    freed = weakref.ref(svc.personas["The house"])
    for session_id in ("s-one", "s-two"):
        match(svc, session_id, "The house")
    ask(svc, "ovos.persona.deregister", {"persona_id": "The house"})
    match(svc, "s-one", None)
    match(svc, "s-two", None)
    gc.collect()
    assert freed() is None
