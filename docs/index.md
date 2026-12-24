# ovos-persona

`ovos-persona` is a pipeline plugin that routes utterances to named AI "personas": configurable combinations of LLM, solver, and retrieval plugins. A persona gives OVOS an alternative response personality, beyond normal intent matching.

---

## Concepts

- **Persona**: a named configuration that specifies an ordered list of utterance handler plugins (LLMs, solvers, RAG engines). Each persona has its own handler priority order, optional short-term memory and optional dialog transformers.
- **PersonaService**: the pipeline stage that loads all personas, matches persona-management intents (`persona:summon`, `persona:query`, `persona:list`, `persona:check`, `persona:release`), and routes utterances to the active persona.
- **Active persona**: when a user summons a persona by name, the persona claims every later utterance in that session that reaches a persona stage, until it is released. The position of the stage in the pipeline decides what the skills get first. An utterance that an earlier stage matches goes to the skill.
- **Default persona**: a fallback persona used when `handle_fallback: true` is set in config, allowing the persona system to act as the last-resort pipeline stage.

---

## Architecture

```
Pipeline (ConfidenceMatcherPipeline)
    │
    └── PersonaService
            │
            ├── match_high()     ← padatious/padacioso intent matching
            │       ├── persona:summon / persona:query / persona:list / persona:check / persona:release
            │       └── active persona: delegates to match_low()
            │
            ├── match_medium()   ← keyword/voc matching fallback
            │
            └── match_low()      ← active persona passthrough (or default persona if handle_fallback)
                    │
                    └── persona:query → Persona.stream()
                            └── QuestionSolversService
                                    ├── ChatEngine / MultimodalChatEngine   (LLMs)
                                    ├── ChatMessageSolver                    (chat solvers)
                                    ├── QuestionSolver                       (Q&A solvers)
                                    └── RetrievalEngine / DocumentIndexer    (RAG)
```

---

## Navigation

| Document | Contents |
|---|---|
| [set-up-personas.md](set-up-personas.md) | Set up memory, a persona per device, several personas on one server, and the move from solvers, with measured runs |
| [persona-service.md](persona-service.md) | `PersonaService`: pipeline integration, intent matching, bus events |
| [persona.md](persona.md) | `Persona` class: solvers, memory, chat/stream API |
| [solvers.md](solvers.md) | `QuestionSolversService`: plugin types, ordering, completion |
| [memory.md](memory.md) | `BasicShortTermMemory`: session history, context building |
| [hivemind.md](hivemind.md) | Answer HiveMind satellites from a persona with `hivemind-persona-agent-plugin` |
| [defining-personas.md](defining-personas.md) | Persona JSON format, file locations, plugin entry points |

---

## Quick Start

```python
from ovos_persona import PersonaService
from ovos_utils.fakebus import FakeBus

svc = PersonaService(bus=FakeBus(), config={
    "default_persona": "Remote Llama"
})

# Query a persona directly
for sentence in svc.query("what is the speed of light", "Remote Llama"):
    print(sentence)
```

`Remote Llama` is a persona that `ovos-openai-plugin` supplies.

---

## Entry Points

| Entry point group | Name | Class |
|---|---|---|
| `opm.pipeline` | `ovos-persona-pipeline-plugin` | `PersonaService` |
| `opm.agents.memory` | `ovos-agents-short-term-memory-plugin` | `BasicShortTermMemory` |

---

## Package Layout

```
ovos_persona/
├── __init__.py    # Persona, PersonaService
├── solvers.py     # QuestionSolversService, get_utterance_handler_plugins
├── memory.py      # BasicShortTermMemory
├── markup.py      # strip_markup, strip_markup_stream
└── locale/        # intents, vocabulary and dialogs
```

---

## Configuration (`mycroft.conf`)

```json
{
  "intents": {
    "ovos-persona-pipeline-plugin": {
      "personas_path": "/home/ovos/.config/ovos_persona",
      "default_persona": "MyChatBot",
      "handle_fallback": false,
      "ignore_plugin_personas": false,
      "persona_blacklist": [],
      "min_intent_confidence": 0.6,
      "intent_cache": "~/.local/share/mycroft/intent_cache"
    }
  }
}
```

The service also reads the section `intents.persona`, but only when `intents.ovos-persona-pipeline-plugin` is absent or empty.

| Key | Default | Description |
|---|---|---|
| `personas_path` | XDG config `ovos_persona/` | Directory for user-defined persona JSON files. Write the full path: `~` does not expand ([#270](https://github.com/OpenVoiceOS/ovos-persona/issues/270)) |
| `default_persona` | first loaded | Persona to use when none is active |
| `handle_fallback` | `false` | If `true`, route all unmatched utterances to the default persona |
| `ignore_plugin_personas` | `false` | If `true`, only load user-defined JSON personas |
| `persona_blacklist` | `[]` | Personas to skip when loading: the file name without `.json` for a user persona, the entry point name for a plugin persona. The `name` field is not checked ([#271](https://github.com/OpenVoiceOS/ovos-persona/issues/271)) |
| `min_intent_confidence` | `0.6` | Minimum padatious score to act on an intent match |
| `intent_cache` | XDG data `intent_cache/` | Directory for padatious intent cache |
