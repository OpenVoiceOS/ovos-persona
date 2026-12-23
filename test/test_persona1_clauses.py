"""OVOS-PERSONA-1 clauses on stop, dismissal, the persona registry, the fallback entry and speech.

- §6     the stop ping and the stop dispatch of an active persona (xfail, #285 and #286)
- §8.6   a stop ends a running answer (xfail, #287 and #289)
- §9     a second registration of a ``persona_id`` is refused (xfail at load time, #288)
- §12    only the fallback entry claims when no persona is active (xfail after a client dismiss, #290)
- §12    each speech message derives from the dispatch message
"""
import json
import threading

import pytest
from ovos_bus_client.message import Message
from ovos_bus_client.session import Session, SessionManager
from ovos_utils.fakebus import FakeBus
from ovos_utils.log import LOG

import ovos_persona
from ovos_persona import PersonaService

SOLVERS = ["ovos-solver-failure-plugin"]
NEUTRAL = "the sky is blue today"


def _service(path, files, **config):
    for name, persona in files.items():
        (path / f"{name}.json").write_text(json.dumps(persona))
    return PersonaService(bus=FakeBus(), config={"personas_path": str(path),
                                                 "ignore_plugin_personas": True, **config})


@pytest.fixture
def svc(tmp_path):
    files = {name: {"name": name, "solvers": SOLVERS} for name in ("Alice", "Bob")}
    return _service(tmp_path, files, handle_fallback=True, default_persona="Bob")


def _session(session_id, persona_id=None):
    session = Session(session_id)
    session.persona_id = persona_id
    return session


def _message(msg_type, session, data=None, **context):
    return Message(msg_type, data or {}, {"session": session.serialize(), **context})


def _replies(svc, request, topic):
    replies = []
    svc.bus.on(topic, replies.append)
    svc.bus.emit(request)
    svc.bus.remove(topic, replies.append)
    return replies


def _stop_pong(svc, session):
    pongs = _replies(svc, _message("ovos.stop.ping", session), "ovos.stop.pong")
    return next(p.data["can_handle"] for p in pongs if p.data["skill_id"] == svc.skill_id)


def _in_thread(svc, message):
    thread = threading.Thread(target=svc.bus.emit, args=(message,), daemon=True)
    thread.start()
    return thread


# §6 -- stop

def test_stop_ping_is_affirmed_while_a_persona_answers(svc):
    session = _session("answering", "Alice")
    pongs = []

    def query(*args, **kwargs):
        pongs.append(_stop_pong(svc, session))
        yield "answer"

    svc.query = query
    svc.bus.emit(_message("persona:query", session, {"utterance": "hello"}))
    assert pongs == [True]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-persona#285")
def test_stop_ping_is_affirmed_for_an_idle_active_persona(svc):
    assert _stop_pong(svc, _session("idle", "Alice")) is True


def test_stop_ping_is_declined_without_a_persona(svc):
    assert _stop_pong(svc, _session("no-persona")) is False


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-persona#286")
def test_stop_dispatch_clears_the_session_persona(svc):
    session = _session("dismissed-by-stop", "Alice")
    svc._active_sessions[session.session_id] = True
    svc.active_personas[session.session_id] = "Alice"
    stop = _message(f"{svc.skill_id}.stop", session)
    responses = _replies(svc, stop, f"{svc.skill_id}.stop.response")
    assert responses[-1].data["result"] is True
    assert SessionManager.get(responses[-1]).persona_id is None
    assert svc.get_active_persona(responses[-1], include_default=False) is None


# §8.6 -- stop during generation

@pytest.fixture
def blocked(svc):
    """A persona that says "first", then waits for ``release`` before it says "second"."""
    svc.release, svc.spoken = threading.Event(), []
    first_spoken = threading.Event()

    def query(utterance, *args, **kwargs):
        if utterance != "long question":
            yield "other answer"
            svc.release.set()
            svc.handler.join(3)
            return
        yield "first"
        svc.release.wait(5)
        yield "second"

    def record(message):
        svc.spoken.append(message.data["utterance"])
        first_spoken.set()

    svc.query = query
    svc.bus.on("ovos.utterance.speak", record)
    session = _session("stopped", "Alice")
    svc.handler = _in_thread(svc, _message("persona:query", session, {"utterance": "long question"}))
    assert first_spoken.wait(3)
    svc.bus.emit(_message(f"{svc.skill_id}.stop", session))
    yield svc
    svc.release.set()
    svc.handler.join(3)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-persona#287")
def test_a_stopped_handler_returns_while_the_solver_is_blocked(blocked):
    blocked.handler.join(0.5)
    assert not blocked.handler.is_alive()


def test_a_stopped_answer_says_nothing_more(blocked):
    blocked.release.set()
    blocked.handler.join(3)
    assert not blocked.handler.is_alive()
    assert blocked.spoken == ["first"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-persona#289")
def test_a_stopped_answer_stays_stopped_during_the_next_question(blocked):
    session = _session("stopped", "Alice")
    blocked.bus.emit(_message("persona:query", session, {"utterance": "next question"}))
    assert blocked.spoken == ["first", "other answer"]


# §9 -- one persona for each persona_id

def test_a_refused_registration_leaves_the_original_persona_claiming(svc):
    original = svc.personas["Alice"]
    request = Message("ovos.persona.register",
                      {"persona_id": "Alice", "persona": {"solvers": SOLVERS}})
    response = _replies(svc, request, "ovos.persona.register.response")[-1].data
    assert response["registered"] is False
    assert response["error"]
    assert svc.personas["Alice"] is original
    match = svc.match_high([NEUTRAL], "en-US", _message("utterance", _session("claimed", "Alice")))
    assert match.match_type == "persona:query"
    assert match.match_data["persona"] == "Alice"


def test_a_plugin_persona_does_not_replace_a_persona_from_disk(tmp_path, monkeypatch):
    monkeypatch.setattr(ovos_persona, "find_persona_plugins",
                        lambda: {"Alice": {"solvers": SOLVERS, "origin": "plugin"}})
    files = {"Alice": {"name": "Alice", "solvers": SOLVERS, "origin": "disk"}}
    svc = _service(tmp_path, files, ignore_plugin_personas=False)
    assert svc.personas["Alice"].config["origin"] == "disk"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-persona#288")
def test_a_second_file_with_the_same_name_is_refused_and_reported(tmp_path, monkeypatch):
    listdir, reports = ovos_persona.os.listdir, []
    monkeypatch.setattr(ovos_persona.os, "listdir", lambda path: sorted(listdir(path)))
    for level in ("warning", "error"):
        monkeypatch.setattr(LOG, level, lambda text, *args, **kwargs: reports.append(str(text)))
    svc = _service(tmp_path, {"a": {"name": "Alice", "solvers": SOLVERS, "origin": "a"},
                              "b": {"name": "Alice", "solvers": SOLVERS, "origin": "b"}})
    assert svc.personas["Alice"].config["origin"] == "a"
    assert any("Alice" in text for text in reports)


# §12 -- the main entry and the fallback entry with no active persona

@pytest.mark.parametrize("persona_id", [None, ""])
def test_only_the_fallback_entry_claims_without_an_active_persona(svc, persona_id):
    message = _message("utterance", _session("neutral", persona_id))
    assert svc.match_high([NEUTRAL], "en-US", message) is None
    assert svc.match_medium([NEUTRAL], "en-US", message) is None
    match = svc.match_low([NEUTRAL], "en-US", message)
    assert match.match_type == "persona:query"
    assert match.match_data["persona"] == "Bob"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-persona#290")
@pytest.mark.parametrize("persona_id", [None, ""])
def test_the_main_entry_declines_after_the_client_dismisses(svc, persona_id):
    svc.bus.emit(_message("persona:summon", _session("client"), {"persona": "Alice"}))
    message = _message("utterance", _session("client", persona_id))
    assert svc.match_high([NEUTRAL], "en-US", message) is None


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-persona#290")
@pytest.mark.parametrize("persona_id", [None, ""])
def test_a_client_dismissal_reaches_the_fallback_entry_and_the_check_command(svc, persona_id):
    svc.bus.emit(_message("persona:summon", _session("client"), {"persona": "Alice"}))
    session = _session("client", persona_id)
    match = svc.match_low([NEUTRAL], "en-US", _message("utterance", session))
    [spoken] = _replies(svc, _message("persona:check", session), "ovos.utterance.speak")
    assert match.match_data["persona"] == "Bob"  # the default persona
    assert spoken.data["meta"]["dialog"] == "no_active_persona"


# §12 -- speech derives from the dispatch message (OVOS-MSG-1 §5)

def test_speech_keeps_the_session_and_the_routing_of_the_dispatch(svc):
    svc.query = lambda *args, **kwargs: iter(["one", "two"])
    dispatch = _message("persona:query", _session("satellite-session", "Alice"), {"utterance": "hello"},
                        source="satellite", destination=["skills"], utterance_id="round-1", custom="kept")
    spoken = _replies(svc, dispatch, "ovos.utterance.speak")
    assert [m.data["utterance"] for m in spoken] == ["one", "two"]
    for message in spoken:
        context = message.context
        assert context["session"]["session_id"] == "satellite-session"
        assert context["session"]["persona_id"] == "Alice"
        assert (context["source"], context["destination"]) == ("satellite", ["skills"])
        assert (context["utterance_id"], context["custom"]) == ("round-1", "kept")
