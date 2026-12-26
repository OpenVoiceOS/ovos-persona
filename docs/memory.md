# Memory

<!-- agent-hint
covers: BasicShortTermMemory, its configuration and the interface of a memory plugin
source: ovos_persona/memory.py, ovos_persona/__init__.py
generated: no
verify: python3 docs/check_examples.py
see: defining-personas.md, set-up-personas.md
-->

This page describes the memory of a persona.
The package supplies `ovos_persona.memory.BasicShortTermMemory`, which keeps the history of each session in RAM.
Its entry point name is `ovos-agents-short-term-memory-plugin`, in the `opm.agents.memory` group.

## Example

```python
from ovos_persona.memory import BasicShortTermMemory
from ovos_plugin_manager.templates.agents import AgentMessage, MessageRole

memory = BasicShortTermMemory(config={"max_history": 10, "system_prompt": "You are helpful."})
memory.update_history([AgentMessage(MessageRole.USER, "what is 2+2?"),
                       AgentMessage(MessageRole.ASSISTANT, "4")], "kitchen")
for message in memory.build_conversation_context("and 3+3?", "kitchen"):
    print(message.role, message.content)
```

The context has four messages: the system prompt, the stored question, the stored answer and the question to answer.

## Configuration

Put these keys in the block `ovos-agents-short-term-memory-plugin` of a persona definition.

| Key | Default | Effect |
| :--- | :--- | :--- |
| `max_history` | `5` | the number of messages that the memory keeps for each session. One exchange is two messages. Use 1 or more: `0` keeps all messages |
| `system_prompt` | `""` | a system message at the start of each context |

## History

`update_history(new_messages, session_id)` adds messages to the history of the session:

- A question replaces a stored question that has no answer.
- An answer after a stored answer joins it, with a line break between them.
- The memory then keeps the last `max_history` messages.

`get_history(session_id)` returns a copy of the history, or an empty list for an unknown session.

## Context

`build_conversation_context(utterance, session_id)` returns the messages for the plugins:

1. It takes the history of the session.
2. It drops questions at the end that have no answer.
3. It drops answers at the start whose question is out of the window.
4. It puts the system prompt first, when there is one.
5. It puts the question to answer last.

Two sessions never share a history.
Each persona has its own memory object.

## Other memory plugins

A memory plugin is a subclass of `AgentContextManager` from `ovos-plugin-manager`, with these methods:
`get_history`, `update_history` and `build_conversation_context`.

To use one, install it and set `memory_module` in the [persona definition](defining-personas.md#memory).
The persona calls `update_history` once for each answered question, with the question and the answer.

---
[← Prev](solvers.md) · [Home](index.md) · [Next →](hivemind.md)
