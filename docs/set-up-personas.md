# Set up personas

<!-- agent-hint
covers: conversation memory, a persona for each device, several personas on one server, the port of a solver plugin
source: ovos_persona/__init__.py, ovos_persona/memory.py, ovos_persona/solvers.py
generated: no
verify: python3 docs/check_examples.py
see: memory.md, defining-personas.md
-->

This page gives the steps for four setup tasks:

- [Make a persona remember what you said](#make-a-persona-remember-what-you-said)
- [Give each device its own persona](#give-each-device-its-own-persona)
- [Run several personas on one server](#run-several-personas-on-one-server)
- [Move from solver plugins to agent engines](#move-from-solver-plugins-to-agent-engines)

The scripts use a `personas` directory in the working directory.
Change `api_url`, `key` and `model` to the values of your own OpenAI-compatible server.

## Make a persona remember what you said

Use the default short-term memory. It keeps the last messages of each session in RAM.

1. Save the persona as `personas/helper.json`:

    ```json
    {
      "name": "helper",
      "handlers": ["ovos-chat-openai-plugin"],
      "ovos-chat-openai-plugin": {
        "api_url": "http://localhost:8080/v1",
        "key": "sk-none",
        "model": "my-model",
        "system_prompt": "You are a home assistant. Answer in one sentence."
      },
      "memory_module": "ovos-agents-short-term-memory-plugin",
      "ovos-agents-short-term-memory-plugin": {"max_history": 6}
    }
    ```

    `max_history` counts messages, not exchanges. Each exchange is a question and an answer.
    A value of `6` gives the model the last three exchanges and the question to answer.

2. Ask the persona from two sessions. The script records each exchange, as the pipeline does:

    ```python
    import json

    from ovos_bus_client.session import Session
    from ovos_persona import Persona

    with open("personas/helper.json") as f:
        persona = Persona("helper", json.load(f))


    def say(text, device):
        session = Session(device, lang="en-US")
        messages = persona.get_messages(text, session)
        answer = persona.chat(messages, session)
        if answer:
            persona.remember(text, answer, session)
        print(f"{device}> {text}\n  {answer}")


    say("My name is Rita. I parked on level 3.", "living-room")
    say("Which level did I park on?", "living-room")
    say("Which level did I park on?", "garage")
    ```

The second question of the living room gets the first exchange as context.
The garage is another session, so its context has no history.

A restart clears the short-term memory. For memory that survives a restart, set `memory_module` to a plugin of
[ovos-memory-plugins](https://github.com/OpenVoiceOS/ovos-memory-plugins/blob/dev/docs/set-up-memory.md).
Those plugins add system messages, so set `"allow_system_prompts": true` in the `ovos-chat-openai-plugin` block.

| Problem | Cause | Fix |
| :--- | :--- | :--- |
| The persona forgets after one or two exchanges | `max_history` is too small | increase it: each exchange is two messages |
| The persona forgets everything after a restart | the default memory is in RAM | use a memory plugin that writes to disk |
| A memory plugin has no effect | `allow_system_prompts` is off | set `"allow_system_prompts": true` |

## Give each device its own persona

A summon command sets `persona_id` on the session of the device that heard it.
Other devices keep their own persona, or none.

1. Save two personas, `personas/ada.json` and `personas/bo.json`. This is `ada.json`.
   In `bo.json`, the name is `bo`:

    ```json
    {
      "name": "ada",
      "handlers": ["ovos-chat-openai-plugin"],
      "ovos-chat-openai-plugin": {
        "api_url": "http://localhost:8080/v1",
        "key": "sk-none",
        "model": "my-model",
        "system_prompt": "Your name is Ada."
      }
    }
    ```

2. Send the commands of two devices through the matcher. The script needs `en-US` as the configured language:

    ```python
    from ovos_bus_client.message import Message
    from ovos_bus_client.session import Session
    from ovos_persona import PersonaService
    from ovos_utils.fakebus import FakeBus

    svc = PersonaService(bus=FakeBus(), config={"personas_path": "personas",
                                                "ignore_plugin_personas": True})


    def heard(text, session):
        message = Message("recognizer_loop:utterance", {"utterances": [text]},
                          {"session": session.serialize()})
        match = svc.match_high([text], "en-US", message)
        return match.updated_session if match and match.updated_session else session


    kitchen = heard("talk to ada", Session("kitchen"))
    bedroom = heard("talk to bo", Session("bedroom"))
    for session in (kitchen, bedroom, Session("hall")):
        print(session.session_id, session.persona_id)
    kitchen = heard("stop talking", kitchen)
    print(kitchen.session_id, kitchen.persona_id)
    ```

The kitchen session gets the persona `ada`, and the bedroom session gets `bo`.
The hall session has no persona. The last command releases the persona of the kitchen.

The persona is part of the session. A device that sends its session with each message keeps its persona
until a release command. A client can also set `persona_id` in the session that it sends, with no voice command.

| Problem | Cause | Fix |
| :--- | :--- | :--- |
| All devices change persona together | the devices share one session id | give each device its own session id |
| The summon does nothing | the name is not near a loaded persona | say the name of the persona, and search the log for `Failed to load` |

## Run several personas on one server

`ovos-persona-server` serves several personas over HTTP, with the APIs of OpenAI, Ollama and others.
The `model` field of a request selects the persona.
With `CHAT_MEMORY=transparent`, the OpenAI `user` field selects the memory of one caller.
See [several personas on one server](https://github.com/OpenVoiceOS/ovos-persona-server/blob/dev/docs/multi-persona.md).

## Move from solver plugins to agent engines

A `QuestionSolver` plugin loads and answers.
A `ChatMessageSolver` plugin gets `AgentMessage` objects, not the dicts that its class declares.
A plugin that reads them as dicts raises an error, and the persona tries the next plugin.
Each solver plugin logs a deprecation warning.

Write an agent engine instead. The classes are in `ovos-plugin-manager`, in
`ovos_plugin_manager.templates.agents`.

| Solver base class | Agent base class | Methods to implement |
| :--- | :--- | :--- |
| `QuestionSolver` | `ChatEngine` | `continue_chat(messages, session_id, lang, units, tools)` |
| `ChatMessageSolver` | `ChatEngine` | `continue_chat(messages, session_id, lang, units, tools)` |
| `CorpusSolver` | `DocumentIndexerEngine` | `ingest_corpus(corpus)` with a list of texts, and `query(query, lang, k)` |
| `QACorpusSolver` | `QAIndexerEngine` | `ingest_corpus(corpus)` with a dict of question to answer, and `query(query, lang, k)` |

This script holds a solver and its port side by side:

```python
from typing import List, Optional

from ovos_plugin_manager.templates.agents import AgentMessage, ChatEngine, MessageRole
from ovos_plugin_manager.templates.solvers import QuestionSolver


class EchoSolver(QuestionSolver):
    def get_spoken_answer(self, query, lang=None, units=None):
        return f"you said {query}"


class EchoEngine(ChatEngine):
    def continue_chat(self, messages: List[AgentMessage], session_id: str = "default",
                      lang: Optional[str] = None, units: Optional[str] = None,
                      tools=None) -> AgentMessage:
        return AgentMessage(MessageRole.ASSISTANT, f"you said {messages[-1].content}")


print("solver:", EchoSolver().spoken_answer("hello", lang="en-US"))
reply = EchoEngine().continue_chat([AgentMessage(MessageRole.USER, "hello")], session_id="kitchen")
print("engine:", reply.content)
```

A `ChatEngine` gets the full message list, so it can use the persona memory.
A `QuestionSolver` gets only the last question.

---
[← Prev](voice-commands.md) · [Home](index.md) · [Next →](persona-service.md)
