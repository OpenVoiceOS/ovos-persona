"""``fallback_notice`` tells the user that a persona answers as fallback (#92, #99).

Most tests run the matcher and then the handler of the match it returns. The
last one sends the utterance through the whole pipeline. Only the handler chain
of the persona is replaced, by a fixed list of pieces.
"""
import json
from types import SimpleNamespace

import pytest
from ovos_bus_client.message import Message
from ovos_bus_client.session import Session
from ovos_utils.fakebus import FakeBus

from ovos_persona import PersonaService

QUESTION = "what is the speed of light"
ANSWER = ["Very fast.", "Nothing is faster."]
NOTICE = "fallback_notice"


@pytest.fixture
def make_service(tmp_path, monkeypatch):
    """Build a service with the persona Alice as the fallback persona."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    personas = tmp_path / "personas"
    personas.mkdir()
    (personas / "Alice.json").write_text(
        json.dumps({"name": "Alice", "solvers": ["ovos-solver-failure-plugin"]}))

    def make(pieces=ANSWER, **options):
        svc = PersonaService(FakeBus(), {"personas_path": str(personas),
                                         "ignore_plugin_personas": True,
                                         "default_persona": "Alice",
                                         "handle_fallback": True, **options})
        _fixed_answer(svc, pieces)
        spoken = []
        svc.bus.on("ovos.utterance.speak", spoken.append)
        return SimpleNamespace(svc=svc, spoken=spoken)

    return make


def _fixed_answer(svc, pieces=ANSWER):
    svc.personas["Alice"].solvers = SimpleNamespace(
        stream_completion=lambda messages, **kw: iter(pieces))


def _ask(service, matcher="match_low", utterance=QUESTION, persona_id=None, lang="en-US"):
    """Match one utterance and run the handler. Returns the match."""
    service.spoken.clear()
    session = Session("s1", lang=lang)
    session.persona_id = persona_id
    message = Message("recognizer_loop:utterance",
                      {"utterances": [utterance], "lang": lang},
                      {"session": session.serialize()})
    match = getattr(service.svc, matcher)([utterance], lang, message)
    # the orchestrator adds the utterance to the data it dispatches
    data = {"utterance": match.utterance, "lang": lang, **match.match_data}
    service.svc.handle_persona_query(message.forward(match.match_type, data))
    return match


def _dialogs(service):
    return [m.data.get("meta", {}).get("dialog") for m in service.spoken]


def _texts(service):
    return [m.data["utterance"] for m in service.spoken]


@pytest.mark.parametrize("options", [{}, {"fallback_notice": False}])
def test_default_output_is_unchanged(make_service, options):
    service = make_service(**options)
    match = _ask(service)
    assert match.match_data == {"utterance": QUESTION, "lang": "en-US", "persona": "Alice"}
    assert _texts(service) == ANSWER


def test_notice_is_spoken_once_before_the_answer(make_service):
    service = make_service(fallback_notice=True)
    _ask(service)
    assert _dialogs(service) == [NOTICE, None, None]
    assert "Alice" in _texts(service)[0]
    assert _texts(service)[1:] == ANSWER


def test_each_fallback_answer_has_its_notice(make_service):
    service = make_service(fallback_notice=True)
    for _ in range(2):
        _ask(service)
        assert _dialogs(service).count(NOTICE) == 1


def test_notice_comes_before_the_persona_is_asked(make_service):
    """A slow persona must not delay it."""
    service = make_service(fallback_notice=True)
    spoken_when_asked = []

    def stream_completion(messages, **kw):
        spoken_when_asked.extend(_dialogs(service))
        return iter(ANSWER)

    service.svc.personas["Alice"].solvers = SimpleNamespace(stream_completion=stream_completion)
    _ask(service)
    assert spoken_when_asked == [NOTICE]


@pytest.mark.parametrize("matcher", ["match_high", "match_low"])
def test_active_persona_gives_no_notice(make_service, matcher):
    service = make_service(fallback_notice=True)
    _ask(service, matcher, persona_id="Alice")
    assert _texts(service) == ANSWER


@pytest.mark.parametrize("matcher, utterance", [
    ("match_high", "ask Alice about the speed of light"),
    ("match_medium", "ask for the thoughts of Alice on the speed of light"),
])
def test_persona_asked_by_name_gives_no_notice(make_service, matcher, utterance):
    service = make_service(fallback_notice=True)
    match = _ask(service, matcher, utterance)
    assert match.match_type == "persona:query"
    assert _texts(service) == ANSWER


def test_out_of_band_answer_has_no_notice(make_service):
    service = make_service(fallback_notice=True)
    answers = []
    service.svc.bus.on("ovos.persona.answer", answers.append)
    service.svc.bus.emit(Message("ovos.persona.query",
                                 {"persona_id": "Alice", "utterance": QUESTION}))
    assert [m.data["response"] for m in answers] == [" ".join(ANSWER)]
    assert service.spoken == []


def test_notice_is_not_recorded_in_memory(make_service):
    service = make_service(fallback_notice=True)
    _ask(service)
    history = service.svc.personas["Alice"].memory.get_history("s1")
    assert [m.content for m in history] == [QUESTION, " ".join(ANSWER)]


def test_failed_answer_keeps_the_notice_and_the_error(make_service):
    service = make_service(pieces=[], fallback_notice=True)
    _ask(service)
    assert _dialogs(service) == [NOTICE, "persona_error"]


def test_user_dialog_replaces_the_text(make_service, tmp_path):
    """The text of the disclaimer is the user's choice (#99)."""
    folder = tmp_path / "data" / "mycroft" / "resources" / "persona.openvoiceos" / "en-US"
    folder.mkdir(parents=True)
    (folder / f"{NOTICE}.dialog").write_text("{persona} is an AI and can be wrong.\n")
    service = make_service(fallback_notice=True)
    _ask(service)
    assert _texts(service) == ["Alice is an AI and can be wrong.", *ANSWER]


def test_language_without_the_dialog_gives_only_the_answer(make_service, monkeypatch):
    """The renderer speaks the name of a dialog that it does not have."""
    service = make_service(fallback_notice=True)
    monkeypatch.delitem(service.svc.dialog_renderer.templates, NOTICE)
    _ask(service)
    assert _texts(service) == ANSWER


@pytest.mark.parametrize("enabled", [False, True])
def test_notice_through_the_pipeline(tmp_path, enabled):
    ovoscope = pytest.importorskip("ovoscope")
    (tmp_path / "Alice.json").write_text(
        json.dumps({"name": "Alice", "solvers": ["ovos-solver-failure-plugin"]}))
    croft = ovoscope.get_minicroft(
        skill_ids=[],
        default_pipeline=["ovos-persona-pipeline-plugin-high",
                          "ovos-persona-pipeline-plugin-low"],
        pipeline_config={"persona": {"personas_path": str(tmp_path),
                                     "ignore_plugin_personas": True,
                                     "default_persona": "Alice",
                                     "handle_fallback": True,
                                     "fallback_notice": enabled}})
    try:
        _fixed_answer(croft.intents.pipeline_plugins["ovos-persona-pipeline-plugin"])
        session = Session("notice-e2e", lang="en-US")
        capture = ovoscope.CaptureSession(croft, eof_msgs=["ovos.utterance.handled"])
        capture.capture(Message("recognizer_loop:utterance",
                                {"utterances": [QUESTION], "lang": "en-US"},
                                {"session": session.serialize()}), timeout=30)
        messages = capture.finish()
    finally:
        croft.stop()
    dialogs = [m.data.get("meta", {}).get("dialog") for m in messages
               if m.msg_type == "ovos.utterance.speak"]
    assert dialogs == ([NOTICE] if enabled else []) + [None, None]
