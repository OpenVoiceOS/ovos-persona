# Persona

**Module:** `ovos_persona.Persona`

`Persona` is the runtime representation of a single named AI personality. It holds the ordered solver pipeline for answering queries and optionally a memory plugin for maintaining conversation history.

---

## Constructor

```python
from ovos_persona import Persona

persona = Persona(name="MyChatBot", config={...}, blacklist=[], bus=bus)
```

| Parameter | Description |
|---|---|
| `name` | Display name of the persona |
| `config` | Persona config dict (from JSON file or plugin) |
| `blacklist` | List of solver plugin names to never load for this persona |
| `bus` | Optional message bus for the dialog transformers. `PersonaService` passes its own bus. Without it, a transformer that listens to bus events does not receive them |

Raises `ValueError` if the config provides no handler plugins.

---

## Configuration Keys

| Key | Description |
|---|---|
| `handlers` | Ordered list of utterance handler plugin entry point names (preferred key) |
| `solvers` | Alias of `handlers` |
| `memory_module` | Entry point name of the memory plugin (default: `ovos-agents-short-term-memory-plugin`) |
| `dialog_transformers` | Dialog transformer plugins that rewrite the answers of this persona, as `{plugin_name: config}` |
| `<plugin_name>` | Per-plugin configuration dict passed to each handler |

```json
{
  "name": "MyChatBot",
  "handlers": [
    "ovos-chat-openai-plugin",
    "ovos-wolfram-alpha-plugin"
  ],
  "ovos-chat-openai-plugin": {
    "api_url": "https://api.openai.com/v1",
    "key": "sk-..."
  },
  "memory_module": "ovos-agents-short-term-memory-plugin"
}
```

---

## Memory

If `memory_module` is set (and not empty), the plugin is loaded via `load_memory_plugin()`. The default is `BasicShortTermMemory` from this package.

If the plugin is not installed, the persona answers without memory and looks for the plugin again on each question, logging a warning each time. Installing it takes effect on the next question, with no restart. If a plugin found this way raises in its constructor, the question is still answered without memory and the next question tries again.

This applies only to a plugin that was missing at startup. A constructor that raises while the persona is being created stops that persona from loading: `PersonaService.load_personas` logs the error and skips it, and `register_persona` raises it.

Set `memory_module` to `null` or `""` to disable memory entirely:

```json
{
  "name": "Stateless",
  "handlers": ["ovos-chat-openai-plugin"],
  "memory_module": null
}
```

Without memory, each utterance is sent to the solver as a single `USER` message with no history context.

---

## Dialog Transformers

`chat()` and `stream()` rewrite the answer with the plugins of the `dialog_transformers` section. `stream()` rewrites each piece separately, and `chat()` rewrites the full answer in one call. A blank piece is not rewritten. See [Defining Personas](defining-personas.md#dialog-transformers) for the format.

A transformer receives a context with two keys: `session`, a serialized copy of the session, and `lang`, the language of the utterance. The context is new for each call. Changes to it do not reach the session or the bus.

`persona.dialog_transformers` is the `DialogTransformersService` of the persona, or `None` without the section. Code that calls `persona.solvers` directly gets the answer without the rewrite.

---

## Key Methods

### `get_messages(utterance, sess) → List[AgentMessage]`

Build the message list to send to the solver:
- **With memory**: calls `memory.build_conversation_context(utterance, sess.session_id)` — prepends system prompt and prior history
- **Without memory**: returns `[AgentMessage(MessageRole.USER, utterance)]`

### `chat(messages, sess, lang=None) → str`

Single-shot completion. Returns the first complete answer as a string, or `None` when no handler answers.

### `stream(messages, sess, lang=None) → Iterable[str]`

Streaming completion. Yields response sentences as they are produced. `PersonaService.handle_persona_query()` uses it to speak answers incrementally, and so does [hivemind-persona-agent-plugin](hivemind.md).

Both methods delegate to `QuestionSolversService`, passing `lang` and `sess.system_unit`. `lang` is the language of the utterance. When it is omitted, the methods use `sess.lang`.

---

## Repr

```python
repr(persona)
# → "Persona(MyChatBot:['ovos-wolfram-alpha-plugin', 'ovos-chat-openai-plugin'])"
```

---
[← PersonaService](persona-service.md) · [Home](index.md) · [Solvers →](solvers.md)
