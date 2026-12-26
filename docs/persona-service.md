# Persona service

<!-- agent-hint
covers: PersonaService construction, persona loading, the default persona, bus messages, markup, memory, stop
source: ovos_persona/__init__.py, ovos_persona/markup.py, pyproject.toml
generated: no
verify: python3 docs/check_examples.py
see: voice-commands.md, persona.md
-->

This page describes `ovos_persona.PersonaService`, the object that the pipeline runs.
It is a `ConfidenceMatcherPipeline` plugin and an `OVOSAbstractApplication` with the skill id `persona.openvoiceos`.

## Example

```python
from ovos_persona import PersonaService
from ovos_utils.fakebus import FakeBus

svc = PersonaService(bus=FakeBus(), config={"personas_path": "/home/ovos/personas",
                                            "ignore_plugin_personas": True})
for sentence in svc.query("what is the speed of light", "MyChatBot"):
    print(sentence)
```

`MyChatBot` is a persona file in that directory (see [defining personas](defining-personas.md)).

## Entry points

| Group | Name | Object |
| :--- | :--- | :--- |
| `opm.pipeline` | `ovos-persona-pipeline-plugin` | `ovos_persona:PersonaService` |
| `opm.agents.memory` | `ovos-agents-short-term-memory-plugin` | `ovos_persona.memory:BasicShortTermMemory` |

## Construction

`PersonaService(bus=None, config=None)` loads the personas, builds the intent matchers and subscribes to the bus.
With no `bus`, it makes a `FakeBus`.

`ovos-core` gives it the section `intents.ovos-persona-pipeline-plugin` of `mycroft.conf` as `config`.
With an empty or absent `config`, it reads `intents.persona`.
The keys are in the [README](../README.md#configuration).

## Persona loading

The service loads two sources:

1. The `.json` files in `personas_path`. It makes the directory if it does not exist.
2. The plugin personas of the `opm.plugin.persona` entry point group.

Your files win over a plugin persona with the same name.
The rules for the files are in [defining personas](defining-personas.md).

`load_personas(personas_path=None)` does the same from Python.
`register_persona(name, config)` adds a persona, or replaces the one with that name.
It raises an error when the definition does not load.
`deregister_persona(name)` removes a persona.
It resolves the name like a spoken name, so a near name also removes a persona.
The service keeps these changes in memory only.

## Default persona

`default_persona` names a persona for a question when no persona is named or active.
The service resolves the value like a spoken name.
With no value, the first loaded persona is the default.
A value that is near no loaded persona gives no default persona.

A service that `ovos-core` loads reads `default_persona` at each use.
Thus a change applies at the next utterance, with no restart:

```json
{"intents": {"ovos-persona-pipeline-plugin": {"default_persona": "Bob"}}}
```

The value arrives through `ovos-config`:

| Change | Applies in |
| :--- | :--- |
| an edit of a configuration file that the process watches | `ovos-core`, which starts the file watcher |
| `configuration.patch` on the bus | a process that calls `Configuration.set_config_update_handlers(bus)` |

A `configuration.patch` replaces the whole `intents` key of earlier patches, so send the complete key.

A session with a `persona_id` keeps its persona.
A change to another key needs a restart.
A service that gets a `config` of its own from a program uses that dictionary and ignores the device configuration.

## Which persona answers

For a `persona:query` message, the service takes the first of these:

1. The `persona` value of the message data, resolved like a spoken name.
2. The `persona_id` of the session.
3. The persona that the service activated for that session id.
4. The default persona.

The question is `data.query` when the message has it, else `data.utterance`.
The language is the language of the message.

## Query from Python

`query(utterance, persona_id, sess=None, lang=None)` gives the answer of one persona in pieces.
`persona_id` must be the exact name of a loaded persona, else the result is empty.
With no `lang`, it uses the language of the session.
It reads the memory of the session, and it does not record the exchange.

## Bus messages

The service handles these messages:

| Message | Payload | Effect |
| :--- | :--- | :--- |
| `persona:query` | `utterance`, or `query`. Optional: `persona`, `lang` | asks the persona and speaks each sentence |
| `persona:summon` | `persona` | activates the persona for the session |
| `persona:list` | | speaks the persona names |
| `persona:check` | | speaks the name of the active persona |
| `persona:release` | | releases the active persona |
| `ovos.persona.query` | `persona_id`, `utterance` | answers one question outside the pipeline. The session does not change |
| `ovos.persona.list` | | lists the personas |

The service also handles `ovos.persona.register` and `ovos.persona.deregister`.
They add and remove a persona in memory.
The code and the [persona specification](https://github.com/OpenVoiceOS/architecture/blob/dev/persona.md)
differ on these two messages.

It sends these messages:

| Message | Payload |
| :--- | :--- |
| `ovos.persona.answer` | `persona_id`, `utterance`, `response`. The `response` is `null` when the persona is unknown or gives no answer ([#279](https://github.com/OpenVoiceOS/ovos-persona/issues/279)) |
| `ovos.persona.list.response` | `pipeline_id` (`persona.openvoiceos`) and `personas`, a list of `{persona_id, name}` |
| `ovos.persona.activated` | `persona_id`, `session_id`. Sent after a summon |
| `ovos.persona.dismissed` | `persona_id`, `session_id`. Sent after a release |

`ovos.persona.query` resolves `persona_id` like a spoken name.

It speaks through OVOS with these dialogs:

| Dialog | When |
| :--- | :--- |
| `activated_persona` | a persona becomes active |
| `release_persona` | a persona is released |
| `active_persona` | the answer to "which persona is active" |
| `no_active_persona` | no persona is active |
| `unknown_persona` | the persona is not loaded |
| `no_personas` | no persona is loaded |
| `list_personas` | before the persona names |
| `persona_error` | the persona gave no answer |

## Markup in answers

An answer can come from a language model or a web page. `query()` removes its markup with
`ovos_persona.markup`, so a speech engine does not read it as SSML or as phonemes:

- Tags become a space, also tags written as entities and tags cut between two pieces of a stream.
- Entities become their characters. For example, `&amp;` becomes `&`.
- A space goes inside `[[` and `]]`, and after each other `<` that could open a tag.

Comparisons such as `a < b` do not change.
A piece that ends inside a tag or an entity waits for the next one, for at most 16 pieces or 500 characters.

`Persona.chat()`, `Persona.stream()` and `QuestionSolversService` return the text as the plugin wrote it.
Before you speak that text, use `strip_markup()` or `strip_markup_stream()`.

## Memory

The `persona:query` handler records each exchange that it answers, in the memory of the persona that answered.
It records the question and the spoken sentences as one pair, keyed by the `session_id`.
It does not record a stopped answer, a question with no answer, `query()` or `ovos.persona.query`.

The service does not listen to `recognizer_loop:utterance` or `speak`.
A skill reply does not go into the memory of a persona.

The handler records the exchange before it returns, so the memory write ends before the handler is done.

## Stop and shutdown

`can_stop(message)` is `True` while an answer is in progress for the session.
`stop_session(session)` stops that answer.
When a handler raises an error during an answer, the service can keep the session marked as answering
([#145](https://github.com/OpenVoiceOS/ovos-persona/issues/145)).
The other limits of stop are in [voice commands](voice-commands.md#stop).

`shutdown()` removes the bus subscriptions of the service.

---
[← Prev](set-up-personas.md) · [Home](index.md) · [Next →](persona.md)
