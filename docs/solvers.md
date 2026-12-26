# Solvers

<!-- agent-hint
covers: QuestionSolversService, the plugin types, the order, completion and failures
source: ovos_persona/solvers.py
generated: no
verify: python3 docs/check_examples.py
see: persona.md, defining-personas.md
-->

This page describes `ovos_persona.solvers.QuestionSolversService`, which runs the plugins of a persona.
It tries the plugins in order and stops at the first answer.

## Example

```python
from ovos_plugin_manager.templates.agents import AgentMessage, MessageRole
from ovos_persona.solvers import get_utterance_handler_plugins, QuestionSolversService

keep = "ovos-solver-failure-plugin"
config = {name: {"enabled": name == keep} for name in get_utterance_handler_plugins()}
service = QuestionSolversService(config=config, sort_order=[keep])
print(service.chat_completion([AgentMessage(MessageRole.USER, "hello")], lang="en-US"))
```

A `QuestionSolversService` that you make yourself loads each installed handler plugin that its `config` does not disable.
A `Persona` disables each plugin that its `handlers` list does not name.

`get_utterance_handler_plugins()` returns the installed plugins of the seven groups as `{name: class}`.

## Plugin types

| Entry point group | Base class | The plugin gets | Method that the service calls |
| :--- | :--- | :--- | :--- |
| `opm.agents.chat` | `ChatEngine` | all messages | `continue_chat`, or `stream_sentences` |
| `opm.agents.chat.multimodal` | `MultimodalChatEngine` | all messages | `continue_chat`, or `stream_sentences` |
| `opm.agents.retrieval` | `RetrievalEngine` | the last message | `query` with `k=1` |
| `opm.agents.retrieval.documents` | `DocumentIndexerEngine` | the last message | `query` with `k=1` |
| `opm.agents.retrieval.qa` | `QAIndexerEngine` | the last message | `query` with `k=1` |
| `opm.solver.chat` | `ChatMessageSolver` | all messages, as `AgentMessage` objects and not as dicts | `get_chat_completion`, or `stream_chat_utterances` |
| `opm.solver.question` | `QuestionSolver` | the last message | `spoken_answer`, or `stream_utterances` |

## Methods

`chat_completion(messages, session_id="default", lang=None, units=None)` returns the first answer that is not empty,
or `None`.

`stream_completion(messages, session_id="default", lang=None, units=None)` yields the sentences of the first plugin
that gives one. A retrieval plugin gives its first result as one piece.

An empty piece from a chat engine counts as an answer, so the next plugin does not run
([#312](https://github.com/OpenVoiceOS/ovos-persona/issues/312)).

## Order

`sort_order` gives the order. A persona sets it from its `handlers` list.
Each name in `sort_order` must be a loaded plugin.

With no `sort_order`, the service keeps the load order.
A plugin with a `priority` attribute sorts by it, lowest first, and a plugin without one sorts as 50.
`priority` is deprecated.

## Failures

When a plugin raises an error, the service tries the next one.
It logs the failure as information when a later plugin answers, and as an error when none does.
`last_error` holds the last error of the call, or `None`.

In a stream, an error after the first sentence cuts the answer short. No other plugin continues it.

## Configuration

`config` maps a plugin name to the configuration of that plugin.
A persona takes these from the blocks of its [definition](defining-personas.md).
A name in `config` that is enabled and not installed raises `ImportError`.

---
[← Prev](persona.md) · [Home](index.md) · [Next →](memory.md)
