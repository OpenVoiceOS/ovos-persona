"""A legacy ``ChatMessageSolver`` reads each message as a dict with ``role`` and ``content``."""
from unittest.mock import patch

import pytest
from ovos_plugin_manager.templates.agents import AgentMessage, MessageRole
from ovos_plugin_manager.templates.solvers import ChatMessageSolver

from ovos_persona.solvers import QuestionSolversService


class DictSolver(ChatMessageSolver):
    def __init__(self):
        super().__init__(config={})
        self.received = []

    def continue_chat(self, messages, lang=None, units=None):
        self.received = [(m["role"], m["content"]) for m in messages]
        return "Paris"


CHAT = [AgentMessage(MessageRole.SYSTEM, "be brief"),
        AgentMessage(MessageRole.USER, "what is the capital of france?")]


@pytest.mark.parametrize("ask", [
    lambda svc: svc.chat_completion(CHAT, lang="en-US"),
    lambda svc: "".join(svc.stream_completion(CHAT, lang="en-US")),
], ids=["completion", "stream"])
def test_a_legacy_chat_solver_receives_dicts(ask):
    with patch("ovos_persona.solvers.get_utterance_handler_plugins", return_value={}):
        svc = QuestionSolversService(config={})
    solver = DictSolver()
    svc.loaded_modules, svc.sort_order = {"legacy": solver}, ["legacy"]
    assert ask(svc) == "Paris"
    assert solver.received == [("system", "be brief"),
                               ("user", "what is the capital of france?")]
