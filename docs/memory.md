# Memory

**Module:** `ovos_persona.memory.BasicShortTermMemory`

`BasicShortTermMemory` is the default memory implementation for personas. It maintains per-session conversation history in RAM and provides it as context when querying a solver.

---

## Overview

```python
from ovos_persona.memory import BasicShortTermMemory

memory = BasicShortTermMemory(config={"max_history": 10, "system_prompt": "You are helpful."})
```

Registered as entry point `ovos-agents-short-term-memory-plugin` in the `opm.agents.memory` group. Loaded by `Persona.__init__` via `load_memory_plugin()`.

To use a different memory backend, set `memory_module` in the persona config to any installed `opm.agents.memory` plugin entry point.

---

## Configuration

| Key | Default | Description |
|---|---|---|
| `max_history` | `5` | Maximum number of messages to retain per session. One exchange is two messages. The persona writes the question and the answer as a pair. When the limit cuts an exchange in two, the context drops the answer that has no question |
| `system_prompt` | `""` | System prompt prepended to every context, as a system message. `ovos-chat-openai-plugin` sends it only with `allow_system_prompts: true` |

---

## Session History

History is stored as `{session_id: List[AgentMessage]}`.

Each `AgentMessage` has a `role` (`USER`, `ASSISTANT`, or `SYSTEM`) and `content` (string).

### `update_history(new_messages, session_id)`

Appends messages to the session history with two normalisation rules:

- **Hanging user messages**: if the last stored message is `USER` and the next message is also `USER`, the last one is dropped (e.g. an utterance that produced no response).
- **Consecutive assistant messages**: if both the last stored and the next message are `ASSISTANT`, they are merged into a single message with a newline separator (e.g. a caller that records an answer in several calls).

After appending, history is truncated to the most recent `max_history` messages.

### `get_history(session_id) → List[AgentMessage]`

Returns a copy of the session's message list. Returns `[]` for unknown sessions.

---

## `build_conversation_context(utterance, session_id) → List[AgentMessage]`

Produces the full message list to pass to a solver:

1. Retrieve history for the session
2. Drop any trailing `USER` messages without a matching `ASSISTANT` response
3. Drop any leading `ASSISTANT` messages, whose question is out of the window
4. If `system_prompt` is non-empty, prepend `AgentMessage(SYSTEM, system_prompt)` at position 0
5. Append `AgentMessage(USER, utterance)` at the end

```python
context = memory.build_conversation_context("what is the capital of France?", "sess-123")
# → [
#     AgentMessage(SYSTEM, "You are a helpful assistant."),
#     AgentMessage(USER,   "what is 2+2?"),
#     AgentMessage(ASSISTANT, "4"),
#     AgentMessage(USER,   "what is the capital of France?")
# ]
```

---

## Memory Plugin Interface

`BasicShortTermMemory` extends `AgentContextManager` from `ovos-plugin-manager`. Third-party memory plugins (e.g. persistent database-backed, vector-store-based) implement the same interface:

| Method | Description |
|---|---|
| `get_history(session_id)` | Return message history for a session |
| `update_history(new_messages, session_id)` | Append new messages to session history |
| `build_conversation_context(utterance, session_id)` | Produce the full message list for a solver query |

Install a third-party plugin and set `memory_module` in the persona config to its entry point name to use it.

---

## Default plugin and per-session isolation

`ovos-persona` ships and registers `BasicShortTermMemory` itself, as the entry point
`ovos-agents-short-term-memory-plugin` in the `opm.agents.memory` group. A default
short-term memory is therefore always available, with no extra package required.
Every `Persona` loads it automatically, unless `memory_module` is set to another
plugin or to a falsy value that disables memory. If a configured `memory_module` is
unavailable, the persona loads with memory disabled instead of failing to load.

History is isolated per session. All storage and retrieval are keyed by
`session_id` (`session2history[session_id]`), so concurrent conversations on
different sessions never see each other's context. With per-session active
personas, each session's turns are recorded against the persona active for that
session.

---
[← Solvers](solvers.md) · [Home](index.md) · [HiveMind →](hivemind.md)
