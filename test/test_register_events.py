"""Personas registered and removed over the bus while running
(ovos.persona.register / ovos.persona.deregister)."""
import json
import os
import tempfile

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


@pytest.mark.xfail(strict=True, reason="OVOS-PERSONA-1 §9: a deregistered persona must keep "
                                       "serving the sessions that have it active until they dismiss it")
def test_deregistered_persona_keeps_serving_its_active_sessions(svc):
    ask(svc, "ovos.persona.register", {"persona_id": "The house", "persona": FAILURE})
    sess = Session("s-active")
    sess.persona_id = "The house"
    message = Message("recognizer_loop:utterance", {}, {"session": sess.serialize()})
    assert svc.match_high(["what is the weather"], "en-US", message) is not None
    ask(svc, "ovos.persona.deregister", {"persona_id": "The house"})
    assert listed(svc) == ["Alice"]
    match = svc.match_high(["what is the weather"], "en-US", message)
    assert match is not None and match.match_type == "persona:query"
