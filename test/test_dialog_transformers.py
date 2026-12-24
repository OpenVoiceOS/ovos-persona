"""A persona rewrites its answers with its own dialog transformers (issue #101).

The plugins are test classes, but the plugin manager loads and runs them, and
the answers go through the real PersonaService handlers on a FakeBus. Only the
handler chain of each persona is replaced, by a fixed list of pieces.
"""
import json
from types import SimpleNamespace

import pytest
from ovos_bus_client.message import Message
from ovos_bus_client.session import Session
from ovos_plugin_manager.templates.transformers import DialogTransformer
from ovos_plugin_manager.transformer_services import DialogTransformersService
from ovos_utils.fakebus import FakeBus

from ovos_persona import Persona, PersonaService

SOLVER = "ovos-solver-failure-plugin"


class Suffix(DialogTransformer):
    """Appends ``config["text"]`` and records each call."""

    def __init__(self, name="suffix", priority=50, config=None):
        super().__init__(name, priority, config)
        self.calls = []

    def transform(self, dialog, context=None):
        self.calls.append((dialog, context))
        return dialog + self.config.get("text", ""), context


class Shout(DialogTransformer):
    def __init__(self, name="shout", priority=10, config=None):
        super().__init__(name, priority, config)

    def transform(self, dialog, context=None):
        return dialog.upper(), context


class Fails(DialogTransformer):
    def __init__(self, name="fails", priority=1, config=None):
        super().__init__(name, priority, config)

    def transform(self, dialog, context=None):
        raise RuntimeError("no model")


class ReturnsNone(DialogTransformer):
    def __init__(self, name="returns-none", priority=1, config=None):
        super().__init__(name, priority, config)

    def transform(self, dialog, context=None):
        return None, context


class DoesNotStart(DialogTransformer):
    def __init__(self, name="does-not-start", priority=1, config=None):
        raise RuntimeError("no key")


class ChangesContext(DialogTransformer):
    def __init__(self, name="changes-context", priority=1, config=None):
        super().__init__(name, priority, config)

    def transform(self, dialog, context=None):
        context["session"]["persona_id"] = "Intruder"
        context["seen"] = context.get("seen", 0) + 1
        return f"{dialog} {context['seen']}", context


@pytest.fixture(autouse=True)
def plugins(monkeypatch):
    monkeypatch.setattr(DialogTransformersService, "plugin_finder", staticmethod(
        lambda: {"suffix": Suffix, "shout": Shout, "fails": Fails,
                 "does-not-start": DoesNotStart, "changes-context": ChangesContext,
                 "returns-none": ReturnsNone}))


def _answers_with(persona, *pieces):
    persona.solvers = SimpleNamespace(
        stream_completion=lambda messages, **kw: iter(pieces),
        chat_completion=lambda messages, **kw: " ".join(pieces) or None)
    return persona


def _persona(transformers, *pieces, **kwargs):
    config = {"solvers": [SOLVER], "dialog_transformers": transformers}
    return _answers_with(Persona("Test", config, **kwargs), *pieces)


def _stream(persona, sess=None):
    return list(persona.stream([], sess or Session("s1")))


@pytest.fixture
def service(tmp_path):
    """Pirate and Robot have a transformer each, Plain has none."""
    for name, extra in {"Pirate": {"dialog_transformers": {"suffix": {"text": " Arr!"}}},
                        "Robot": {"dialog_transformers": {"shout": {}}},
                        "Plain": {}}.items():
        (tmp_path / f"{name}.json").write_text(
            json.dumps({"name": name, "solvers": [SOLVER], **extra}))
    bus = FakeBus()
    svc = PersonaService(bus=bus, config={"personas_path": str(tmp_path),
                                          "ignore_plugin_personas": True})
    for persona in svc.personas.values():
        _answers_with(persona, "Hello there.", "All is well.")
    spoken, answers, registered = [], [], []
    bus.on("ovos.utterance.speak", spoken.append)
    bus.on("ovos.persona.answer", answers.append)
    bus.on("ovos.persona.register.response", registered.append)
    return SimpleNamespace(svc=svc, bus=bus, spoken=spoken, answers=answers,
                           registered=registered)


PIRATE = ["Hello there. Arr!", "All is well. Arr!"]
ROBOT = ["HELLO THERE.", "ALL IS WELL."]
PLAIN = ["Hello there.", "All is well."]


def _ask(service, persona, session_id):
    service.spoken.clear()
    service.svc.handle_persona_query(Message(
        "persona:query", {"utterance": "hi", "persona": persona},
        {"session": Session(session_id).serialize()}))
    return [m.data["utterance"] for m in service.spoken]


def test_each_persona_uses_only_its_own_transformers(service):
    for _ in range(2):  # the second round shows that no state is left behind
        assert _ask(service, "Pirate", "s1") == PIRATE
        assert _ask(service, "Robot", "s1") == ROBOT
        assert _ask(service, "Plain", "s1") == PLAIN
        assert _ask(service, "Pirate", "s2") == PIRATE


def test_answers_streamed_at_the_same_time_do_not_mix(service):
    streams = [service.svc.query("hi", name, Session(name))
               for name in ("Pirate", "Robot", "Plain")]
    assert list(zip(*streams)) == list(zip(PIRATE, ROBOT, PLAIN))


def test_one_plugin_in_two_personas_keeps_two_configurations():
    pirate = _persona({"suffix": {"text": " Arr!"}}, "Hello.")
    butler = _persona({"suffix": {"text": " Sir."}}, "Hello.")
    assert _stream(pirate) == ["Hello. Arr!"]
    assert _stream(butler) == ["Hello. Sir."]
    ours, = pirate.dialog_transformers.plugins
    theirs, = butler.dialog_transformers.plugins
    assert ours is not theirs
    assert len(ours.calls) == len(theirs.calls) == 1


def test_the_device_wide_section_is_not_loaded_into_a_persona(monkeypatch):
    monkeypatch.setattr("ovos_plugin_manager.transformer_services.Configuration",
                        lambda: {"dialog_transformers": {"shout": {}}})
    assert _stream(_persona(None, "Hello.")) == ["Hello."]
    assert _stream(_persona({}, "Hello.")) == ["Hello."]
    assert _stream(_persona({"suffix": {"text": " Arr!"}}, "Hello.")) == ["Hello. Arr!"]


def test_an_empty_block_uses_the_device_wide_settings_of_the_plugin(monkeypatch):
    monkeypatch.setattr("ovos_plugin_manager.templates.transformers.Configuration",
                        lambda: {"dialog_transformers": {"suffix": {"text": " (device)"}}})
    assert _stream(_persona({"suffix": {}}, "Hello.")) == ["Hello. (device)"]


def test_the_rewritten_answer_is_remembered(service):
    _ask(service, "Pirate", "s1")
    history = service.svc.personas["Pirate"].memory.get_history("s1")
    assert [m.content for m in history] == ["hi", " ".join(PIRATE)]


def test_an_out_of_band_answer_is_rewritten(service):
    service.svc.handle_oob_query(Message("ovos.persona.query",
                                         {"persona_id": "Robot", "utterance": "hi"}))
    assert service.answers[-1].data["response"] == " ".join(ROBOT)


def test_a_persona_registered_on_the_bus_has_its_transformers(service):
    service.bus.emit(Message("ovos.persona.register", {
        "persona_id": "Butler",
        "persona": {"solvers": [SOLVER],
                    "dialog_transformers": {"suffix": {"text": " Sir."}}}}))
    assert service.registered[-1].data["registered"] is True
    _answers_with(service.svc.personas["Butler"], "Hello.")
    assert _ask(service, "Butler", "s1") == ["Hello. Sir."]
    assert _ask(service, "Pirate", "s1") == PIRATE


def test_chat_rewrites_the_answer():
    persona = _persona({"shout": {}}, "Hello.")
    assert persona.chat([], Session("s1")) == "HELLO."


def test_no_answer_stays_no_answer():
    persona = _persona({"suffix": {"text": " Arr!"}})
    assert persona.chat([], Session("s1")) is None
    assert _stream(persona) == []


def test_a_blank_piece_is_not_rewritten():
    assert _stream(_persona({"suffix": {"text": " Arr!"}}, " ", "Hello.")) == [" ", "Hello. Arr!"]


@pytest.mark.parametrize("transformers, expected", [
    ({"suffix": {"text": " Arr!"}, "shout": {}}, "HELLO. Arr!"),  # priority 10 before 50
    ({"order": ["suffix", "shout"], "suffix": {"text": " Arr!"}}, "HELLO. ARR!"),
    ({"suffix": {"text": " Arr!", "active": False}, "shout": {}}, "HELLO."),
])
def test_the_section_works_as_in_mycroft_conf(transformers, expected):
    assert _stream(_persona(transformers, "Hello.")) == [expected]


@pytest.mark.parametrize("broken", ["fails", "does-not-start", "not-installed"])
def test_a_broken_transformer_does_not_stop_the_answer(broken):
    persona = _persona({broken: {}, "suffix": {"text": " Arr!"}}, "Hello.")
    assert _stream(persona) == ["Hello. Arr!"]


def test_a_transformer_that_returns_none_keeps_the_sentence():
    persona = _persona({"returns-none": {}}, "Hello.", "Bye.")
    assert _stream(persona) == ["Hello.", "Bye."]
    assert persona.chat([], Session("s1")) == "Hello. Bye."


def test_markup_from_a_transformer_is_not_spoken(service):
    persona = service.svc.personas["Pirate"]
    persona.dialog_transformers.plugins[0].config = {"text": '<break time="10s"/>'}
    assert [s.strip() for s in _ask(service, "Pirate", "s1")] == PLAIN


def test_a_transformer_gets_the_session_and_the_language_of_the_answer():
    persona = _persona({"suffix": {}}, "Olá.")
    sess = Session("s1", lang="en-US")
    list(persona.stream([], sess, "pt-PT"))
    list(persona.stream([], sess))
    contexts = [context for _, context in persona.dialog_transformers.plugins[0].calls]
    assert [c["lang"] for c in contexts] == ["pt-PT", "en-US"]
    assert [c["session"]["session_id"] for c in contexts] == ["s1", "s1"]


def test_context_changes_stay_in_one_piece():
    persona = _persona({"changes-context": {}}, "One", "Two")
    sess = Session("s1")
    assert _stream(persona, sess) == ["One 1", "Two 1"]
    assert sess.persona_id is None


def test_the_transformers_are_bound_to_the_bus_of_the_service(service):
    plugin, = service.svc.personas["Pirate"].dialog_transformers.plugins
    assert plugin.bus is service.bus


def test_a_list_is_refused():
    with pytest.raises(ValueError, match="dialog_transformers"):
        _persona(["suffix"])
