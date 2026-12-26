# Persona class

<!-- agent-hint
covers: the Persona class, its constructor, methods and memory behaviour
source: ovos_persona/__init__.py
generated: no
verify: python3 docs/check_examples.py
see: defining-personas.md, solvers.md
-->

This page shows how to ask a persona from Python, without the pipeline.
The class is `ovos_persona.Persona`.

## Example

```python
from ovos_bus_client.session import Session
from ovos_persona import Persona
from ovos_persona.markup import strip_markup_stream

persona = Persona("MyChatBot", {
    "handlers": ["ovos-chat-openai-plugin"],
    "ovos-chat-openai-plugin": {"api_url": "http://localhost:8080/v1", "model": "my-model"},
})
session = Session("kitchen", lang="en-US")

messages = persona.get_messages("what is a mesh network", session)
answer = []
for sentence in strip_markup_stream(persona.stream(messages, session)):
    print(sentence)
    answer.append(sentence)
if answer:
    persona.remember("what is a mesh network", " ".join(answer), session)
```

## Constructor

`Persona(name, config, blacklist=None)`

| Parameter | Meaning |
| :--- | :--- |
| `name` | the persona name |
| `config` | the persona definition, as in a [JSON file](defining-personas.md) |
| `blacklist` | plugin names not to load. Do not give a name that `handlers` lists, because the persona then fails at the first question |

The constructor raises `ValueError` when the definition lists no handler.
It raises `ImportError` when a listed handler is not installed.
It raises the error of a memory plugin that does not start.

## Methods

| Method | Result |
| :--- | :--- |
| `get_messages(utterance, sess)` | the messages for the plugins: the memory context, or only the question when there is no memory |
| `chat(messages, sess, lang=None)` | the first complete answer, or `None` when no plugin answers |
| `stream(messages, sess, lang=None)` | the answer of one plugin, in sentences as they arrive |
| `remember(utterance, answer, sess)` | records one question and answer in the memory of the session |

`chat` and `stream` use the language of the session when you give no `lang`.
They give the unit system of the session to the plugins.
`chat` and `stream` do not record. Call `remember` after the answer.

The plugins run in the order of `handlers` (see [solvers](solvers.md)).
When no plugin answers, `persona.solvers.last_error` holds the last error that a plugin raised, or `None`.

## Memory

`memory_module` names a plugin of the `opm.agents.memory` group.
The default is the [short-term memory](memory.md) of this package.
An empty value or `null` turns memory off.

When the memory plugin is not installed, the persona answers without memory.
It looks for the plugin again at each question and logs a warning.
After you install the plugin, the next question uses it, with no restart.
If a plugin that arrives this way does not start, the persona answers without memory and tries again later.

---
[← Prev](persona-service.md) · [Home](index.md) · [Next →](solvers.md)
