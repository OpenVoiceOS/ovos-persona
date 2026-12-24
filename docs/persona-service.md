# PersonaService

**Module:** `ovos_persona.PersonaService`

`PersonaService` is simultaneously a `ConfidenceMatcherPipeline` plugin and an `OVOSAbstractApplication`. It acts as a pipeline stage that intercepts utterances, matches persona-management intents, and routes queries to the appropriate `Persona`.

---

## Constructor

```python
from ovos_persona import PersonaService

svc = PersonaService(bus=bus, config=config)
```

`ovos-core` passes the section `intents.ovos-persona-pipeline-plugin` of `mycroft.conf` as `config`. When `config` is empty or not given, the service reads the section `intents.persona`.

On construction:
1. Loads personas from `personas_path` (user JSON files) and from plugin entry points (`opm.plugin.persona`)
2. Trains padatious/padacioso intent matchers for all configured languages
3. Registers bus event handlers

---

## Persona Loading

```python
svc.load_personas(personas_path=None)
```

Two sources are merged, with user files taking priority:

1. **User-defined JSON files**: all `.json` files in `personas_path` (default: `~/.config/ovos_persona/`). If the JSON has a `"name"` field, it is used as the persona name. Otherwise the filename (without `.json`) is used.

2. **Plugin personas**: discovered through `find_persona_plugins()` (entry point group `opm.plugin.persona`). Skipped if `ignore_plugin_personas: true`, or if a user file with the same name was already loaded.

`persona_blacklist` skips personas from both sources. It compares the file name without `.json` for a user persona, and the entry point name for a plugin persona. It does not check the `name` field ([#271](https://github.com/OpenVoiceOS/ovos-persona/issues/271)).

```python
# Register/remove at runtime
svc.register_persona("MyBot", persona_config_dict)
svc.deregister_persona("MyBot")
```

---

## Intent Matching (Pipeline Integration)

`PersonaService` implements all three pipeline confidence levels:

### `match_high(utterances, lang, message)`

Runs the utterance through the language-appropriate padatious/padacioso container. Handles:

- **`summon.intent`** → `persona:summon`, if the persona name is in the match entities
- **`ask.intent`** → `persona:query`, if both the persona name and the query are present and the persona exists
- **`list_personas.intent`** → `persona:list`
- **`active_persona.intent`** → `persona:check`
- Release vocabulary → `persona:release`, if a persona is currently active
- **Active persona passthrough**: if a persona is active and no management intent matches, delegates to `match_low`

Minimum confidence is controlled by `min_intent_confidence` (default `0.6`).

### `match_medium(utterances, lang, message)`

Adapt-like keyword fallback for when padatious confidence is insufficient. Checks if any persona name appears in the utterance and combines it with `ask`/`opinion` or `summon` vocabulary matches to produce intent matches.

### `match_low(utterances, lang, message)`

Routes directly to the active persona (or default persona if `handle_fallback: true`). It tries `match_medium` first. It returns `None` when the active `persona_id` of the session is not a loaded persona. It also returns `None` when there is no active persona and `handle_fallback` gives no default persona. Otherwise it matches every utterance, so use it as a last-resort stage only.

---

## Persona Name Fuzzy Matching

```python
svc.match_persona("ChatGPT")   # → closest registered persona name
```

An exact persona name wins first, then a name that differs only in letter case. Otherwise the match uses `MatchStrategy.PARTIAL_TOKEN_SET_RATIO` with a minimum score of `0.7`. When two names share the best score, the one with the higher `MatchStrategy.TOKEN_SET_RATIO` score wins. Returns `None` if no persona is close enough or the name is empty.

---

## Change the Default Persona While Running

Write the name of a loaded persona to `default_persona` in the persona section of the device configuration. The next utterance uses it. A restart is not necessary.

```json
{"intents": {"persona": {"default_persona": "Bob"}}}
```

`PersonaService.default_persona` reads the option each time. It uses the section `intents.ovos-persona-pipeline-plugin`. When that section is absent or empty, it uses `intents.persona`.

The value arrives through `ovos-config`:

| Change | Applies in |
|---|---|
| Edit of a watched configuration file, for example `mycroft.conf` or `runtime.conf` | `ovos-core`, which starts the file watcher |
| `configuration.patch` on the bus | A process that calls `Configuration.set_config_update_handlers(bus)`. `ovos-core` does not call it |

A `configuration.patch` payload replaces the whole `intents` key of earlier patches. Send the complete value of that key.

These rules apply:

- A session with a `persona_id` keeps its persona. Only a session without one gets the new default.
- A name that matches no loaded persona gives no default persona. The service does not use a different persona in its place.
- The service reads the persona files at startup only. Send `ovos.persona.register` to add a persona while the service runs.
- Restart the service after a change to another option in the section, `handle_fallback` included.
- A `PersonaService` that gets its own `config` dictionary from an embedding program uses that dictionary. It ignores the device configuration.

---

## Session Management

`PersonaService` supports the OVOS `can_stop` / `stop_session` interface:

```python
svc.can_stop(message)       # True while a streaming response is in progress
svc.stop_session(session)   # Cancel an in-progress streaming query
```

Per-session streaming state is tracked in `self._active_sessions`.

---

## Markup in Answers

An answer is text from a language model, a web page or another handler. `PersonaService.query()` removes its markup (`ovos_persona.markup`) before the service speaks it, sends it as `ovos.persona.answer` or records it in memory:

- tags are replaced by a space, also tags written as entities (`&lt;break/&gt;`) and tags cut between two pieces of a stream. A tag is a comment or declaration, a closing or self-closing tag, a single word in angle brackets, or a name followed only by attributes with values (`time="1s"`, or `time=1s` without spaces)
- entities are decoded (`&amp;` becomes `&`)
- a space goes into `[[` and `]]`, which a speech engine reads as raw phonemes, and after any other `<` that could open a tag (`a<b and c>d` becomes `a< b and c>d`)

Other writing is unchanged, including comparisons such as `a < b`. A piece that ends inside a tag or an entity waits for the next one, for at most 16 pieces or 500 characters.

The markup is removed after the [dialog transformers](defining-personas.md#dialog-transformers) of the persona, so markup that a transformer adds is removed too.

`Persona.stream()`, `Persona.chat()` and `QuestionSolversService` return the answer with its markup. Code that speaks their output can call `strip_markup()` or `strip_markup_stream()`; code that joins the pieces of a stream cleans the result once more.

---

## Memory Integration

`handle_persona_query` records the exchange it handled. When the answer is complete, it calls `Persona.remember(utterance, answer, sess)` on the persona that answered. This is one `update_history` call with the user message and the assistant message, keyed by the `session_id` of the query message. The answer is the spoken sentences joined with a space, after the dialog transformers of the persona.

The service does not listen to `recognizer_loop:utterance` or `speak`. The memory of a persona holds only the exchanges that persona answered. A reply from a skill, or a turn with another persona, never enters it. An answer that the user stopped, and a query that produced no answer, are not recorded. `PersonaService.query()` and the `ovos.persona.query` out-of-band request do not record.

A memory plugin receives a whole exchange per call. It does not need to buffer.

The handler records the exchange before it returns, so `ovos.utterance.handled` waits for the memory write. A text client that sends its next turn after that signal always finds the last exchange in memory. A backend that extracts facts with a language model adds its extraction time to the wait.

---

## Intent Files (Locale)

Built-in intents are loaded from `ovos_persona/locale/{lang}/`:

| File | Intent | Description |
|---|---|---|
| `summon.intent` | `persona:summon` | "activate {persona}", "switch to {persona}" |
| `ask.intent` | `persona:query` | "ask {persona} {utterance}" |
| `list_personas.intent` | `persona:list` | "what personas are available" |
| `active_persona.intent` | `persona:check` | "which persona is active" |

Templates use bracket expansion (`[word1|word2]`). Training uses padatious when installed, falling back to padacioso.

---

## Bus Events Handled

| Event | Handler | Description |
|---|---|---|
| `persona:query` | `handle_persona_query` | Send the question to the persona and speak the result. The question is `data.query` when the user named the persona, else `data.utterance` |
| `persona:summon` | `handle_persona_summon` | Set active persona |
| `persona:list` | `handle_persona_list` | Speak all persona names |
| `persona:check` | `handle_persona_check` | Speak currently active persona |
| `persona:release` | `handle_persona_release` | Clear active persona |
| `ovos.persona.query` | `handle_oob_query` | Out-of-band question (§8.5), answered on `ovos.persona.answer` |
| `ovos.persona.list` | `handle_persona_list_request` | The personas this service has (§8.7), answered on `ovos.persona.list.response` |
| `ovos.persona.register` | `handle_register_request` | Register a persona while running: `{persona_id, persona}` (a persona definition, as in a JSON file). Answered on `ovos.persona.register.response` `{persona_id, registered, error?}`. In memory only. A blacklisted name is refused. A `persona_id` that is already registered is refused and the registered persona stays; both checks ignore case |
| `ovos.persona.deregister` | `handle_deregister_request` | Remove a persona while running: `{persona_id}`, exact name (case-insensitive). Answered on `ovos.persona.deregister.response` `{persona_id, deregistered}` |

## Bus Events Emitted

All speech output uses `self.speak()` / `self.speak_dialog()` from `OVOSAbstractApplication`. Dialog keys:

| Dialog key | When |
|---|---|
| `activated_persona` | Persona summoned |
| `release_persona` | Persona released |
| `active_persona` | Responding to active persona check |
| `no_active_persona` | No persona is active |
| `unknown_persona` | Requested persona not found |
| `no_personas` | No personas are loaded |
| `list_personas` | Prefix before listing persona names |
| `persona_error` | Persona failed to produce an answer |

---
[Home](index.md) · [Persona →](persona.md)
