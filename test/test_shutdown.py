"""``shutdown()`` takes the service off the bus.

ovos-core replaces a pipeline plugin while the bus stays up. An old instance
that keeps its handlers answers next to the new one.
"""
import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from ovos_persona import PersonaService

CONFIG = {"ignore_plugin_personas": True}


def _persona_listeners(bus):
    return sorted(str(t) for t in bus.ee.event_names()
                  if str(t).startswith(("persona:", "ovos.persona.")) for _ in bus.ee.listeners(t))


@pytest.fixture
def bus(tmp_path):
    CONFIG["personas_path"] = str(tmp_path)
    return FakeBus()


def test_no_handler_stays(bus):
    service = PersonaService(bus, CONFIG)
    assert _persona_listeners(bus) == [
        "ovos.persona.deregister", "ovos.persona.list", "ovos.persona.query", "ovos.persona.register",
        "persona:check", "persona:list", "persona:query", "persona:release", "persona:summon"]
    service.shutdown()
    assert _persona_listeners(bus) == []


@pytest.mark.parametrize("topic, answer", [
    ("persona:list", "speak"),                                 # the user hears it
    ("ovos.persona.list", "ovos.persona.list.response"),
])
def test_only_the_new_instance_answers(bus, topic, answer):
    old = PersonaService(bus, CONFIG)
    new = PersonaService(bus, CONFIG)
    answers = []
    bus.on(answer, answers.append)
    old.shutdown()
    bus.emit(Message(topic))
    assert len(answers) == 1
    new.shutdown()
    answers.clear()
    bus.emit(Message(topic))
    assert answers == []
