"""``default_persona`` follows the device configuration without a restart (#116).

The service is loaded the way ovos-core loads it, from a user configuration file
that the tests then edit. No network (``ovos-solver-failure-plugin`` only).
"""
import json

import pytest
from ovos_bus_client.message import Message
from ovos_bus_client.session import Session
from ovos_config.config import Configuration
from ovos_config.models import DefaultConfig, LocalConf
from ovos_plugin_manager.pipeline import OVOSPipelineFactory
from ovos_utils.fakebus import FakeBus

from ovos_persona import PersonaService

PLUGIN = "ovos-persona-pipeline-plugin"


class Device:
    """A user configuration file and the personas next to it."""

    def __init__(self, folder):
        self.conf = folder / "mycroft.conf"
        personas = folder / "personas"
        personas.mkdir()
        for name in ("Alice", "Bob"):
            (personas / f"{name}.json").write_text(json.dumps(
                {"name": name, "solvers": ["ovos-solver-failure-plugin"]}))
        self.options = {"personas_path": str(personas),
                        "ignore_plugin_personas": True,
                        "handle_fallback": True}

    def write(self, intents):
        """Save the ``intents`` section and reload, as the file watcher does."""
        self.conf.write_text(json.dumps({"intents": intents}))
        Configuration.reload()

    @staticmethod
    def load():
        return OVOSPipelineFactory.load_plugin(PLUGIN, FakeBus())


@pytest.fixture
def device(tmp_path, monkeypatch):
    dev = Device(tmp_path)
    dev.conf.write_text("{}")
    # merging can write into the layers, so give each test its own
    monkeypatch.setattr(Configuration, "default", DefaultConfig())
    monkeypatch.setattr(Configuration, "assistant", LocalConf(str(tmp_path / "runtime.conf")))
    monkeypatch.setattr(Configuration, "xdg_configs", [LocalConf(str(dev.conf))])
    yield dev
    Configuration.patch_clear(None)


def _answers(svc, session):
    """The persona that would answer an utterance no skill claimed."""
    message = Message("recognizer_loop:utterance", {}, {"session": session.serialize()})
    match = svc.match_low(["what is the speed of light"], "en-US", message)
    return match.match_data["persona"]


@pytest.mark.xfail(strict=True, reason="ovos-persona#116")
@pytest.mark.parametrize("section", ["persona", PLUGIN])
def test_new_default_applies_without_restart(device, section):
    device.write({section: {**device.options, "default_persona": "Alice"}})
    svc = device.load()
    session = Session("no-persona")
    assert _answers(svc, session) == "Alice"

    device.write({section: {**device.options, "default_persona": "Bob"}})
    assert svc.default_persona == "Bob"
    assert _answers(svc, session) == "Bob"


@pytest.mark.xfail(strict=True, reason="ovos-persona#116")
def test_new_default_applies_from_a_bus_patch(device):
    options = {**device.options, "default_persona": "Alice"}
    device.write({"persona": options})
    svc = device.load()

    Configuration.patch(Message("configuration.patch", {
        "config": {"intents": {"persona": {**options, "default_persona": "Bob"}}}}))
    assert svc.default_persona == "Bob"
    assert _answers(svc, Session("no-persona")) == "Bob"


@pytest.mark.xfail(strict=True, reason="ovos-persona#116")
def test_first_default_ever_configured_applies_without_restart(device):
    svc = device.load()  # no persona section exists yet
    svc.personas = {"Alice": object(), "Bob": object()}
    assert svc.default_persona == "Alice"

    device.write({"persona": {"default_persona": "Bob"}})
    assert svc.default_persona == "Bob"


def test_session_keeps_its_explicit_persona(device):
    device.write({"persona": {**device.options, "default_persona": "Alice"}})
    svc = device.load()
    summoned = Session("summoned")
    summoned.persona_id = "Alice"

    device.write({"persona": {**device.options, "default_persona": "Bob"}})
    assert _answers(svc, summoned) == "Alice"
    assert summoned.persona_id == "Alice"
    assert _answers(svc, Session("no-persona")) == "Bob"


@pytest.mark.xfail(strict=True, reason="ovos-persona#116")
def test_unknown_default_is_not_answered_by_another_persona(device):
    device.write({"persona": {**device.options, "default_persona": "Alice"}})
    svc = device.load()

    device.write({"persona": {**device.options, "default_persona": "Zork"}})
    assert svc.default_persona is None


def test_config_given_by_an_embedder_ignores_the_device(device):
    svc = PersonaService(FakeBus(), {**device.options, "default_persona": "Alice"})

    device.write({"persona": {**device.options, "default_persona": "Bob"}})
    assert svc.default_persona == "Alice"
