# Defining personas

<!-- agent-hint
covers: the persona JSON format, file locations, handler types, plugin personas
source: ovos_persona/__init__.py, ovos_persona/solvers.py
generated: no
verify: python3 docs/check_examples.py
see: persona.md, solvers.md
-->

This page shows how to write a persona.
A persona comes from a JSON file of yours, or from an installed package.

## Example

Save this file as `~/.config/ovos_persona/mychatbot.json`.
Change `api_url`, `key` and `model` to the values of your own OpenAI-compatible server.

```json
{
  "name": "MyChatBot",
  "handlers": ["ovos-chat-openai-plugin"],
  "ovos-chat-openai-plugin": {
    "api_url": "https://api.openai.com/v1",
    "key": "sk-...",
    "model": "gpt-4o-mini",
    "system_prompt": "You give short and factual answers."
  }
}
```

Restart the service that runs the persona pipeline. Then say "connect me to MyChatBot".

The service reads each `.json` file of the directory when it starts.
The key `personas_path` selects another directory (see [configuration](../README.md#configuration)).
The persona name is the `name` field, or the file name without `.json`.

## A persona without a language model

A persona can use retrieval plugins and a scripted chatbot, with no GPU.
Install the plugins first, because a persona with a handler that is not installed does not load.

```bash
uv pip install --prerelease=allow ovos-wikipedia-plugin ovos-ddg-plugin ovos-wolfram-alpha-plugin ovos-wordnet-plugin ovos-solver-rivescript-plugin
```

```json
{
  "name": "OldSchoolBot",
  "handlers": [
    "ovos-wikipedia-plugin",
    "ovos-ddg-plugin",
    "ovos-wolfram-alpha-plugin",
    "ovos-wordnet-plugin",
    "ovos-solver-rivescript-plugin",
    "ovos-solver-failure-plugin"
  ],
  "ovos-wolfram-alpha-plugin": {"appid": "YOUR-APPID"}
}
```

The persona asks Wikipedia, DuckDuckGo and Wolfram Alpha, in that order.
Wolfram Alpha needs your own `appid`.
Then it looks up the words in WordNet, and then it asks the RiveScript chatbot.
The last handler, `ovos-solver-failure-plugin`, answers with a fixed no-answer line, so the persona is not silent.

## Memory

A persona uses the [short-term memory](memory.md) unless you set `memory_module`.
This persona keeps ten messages for each session and adds a system prompt to the context:

```json
{
  "name": "Researcher",
  "handlers": ["ovos-chat-openai-plugin", "ovos-wikipedia-plugin"],
  "memory_module": "ovos-agents-short-term-memory-plugin",
  "ovos-agents-short-term-memory-plugin": {
    "max_history": 10,
    "system_prompt": "You are a research assistant. Answer with facts."
  },
  "ovos-chat-openai-plugin": {
    "api_url": "https://api.openai.com/v1",
    "key": "sk-...",
    "allow_system_prompts": true
  }
}
```

The system prompt of the memory, and the context of other memory plugins, reach the chat model as system messages.
`ovos-chat-openai-plugin` removes system messages unless `allow_system_prompts` is `true`, and it logs a warning.

To use no memory, set `memory_module` to `null` or `""`:

```json
{
  "name": "Stateless",
  "handlers": ["ovos-chat-openai-plugin"],
  "memory_module": null
}
```

To use another memory, install a plugin of the `opm.agents.memory` group and name its entry point.
This example uses a plugin of [ovos-memory-plugins](https://github.com/OpenVoiceOS/ovos-memory-plugins):

```json
{
  "name": "LongMemory",
  "handlers": ["ovos-chat-openai-plugin"],
  "ovos-chat-openai-plugin": {
    "api_url": "http://localhost:8080/v1",
    "key": "sk-none",
    "model": "my-model",
    "allow_system_prompts": true
  },
  "memory_module": "ovos-memory-plugin-longterm",
  "ovos-memory-plugin-longterm": {
    "api_url": "http://localhost:8080/v1",
    "model": "my-model",
    "backend": "sqlite",
    "db_path": "~/.local/share/mycroft/persona_memory.db"
  }
}
```

## Keys

| Key | Required | Effect |
| :--- | :--- | :--- |
| `name` | no | the persona name. The file name when absent |
| `handlers` | yes | the plugin entry point names, in the order to try them |
| `solvers` | no | the same as `handlers`. The persona reads it when `handlers` is absent or empty |
| `memory_module` | no | the memory plugin. `ovos-agents-short-term-memory-plugin` when absent |
| `<plugin name>` | no | the configuration of that plugin |

Do not set `"enabled": false` in the block of a plugin that `handlers` lists.
The persona then fails at the first question. To turn a plugin off, remove its name from `handlers`.

## Handler types

`handlers` can name a plugin of these entry point groups:

| Entry point group | Example | What it does |
| :--- | :--- | :--- |
| `opm.agents.chat` | `ovos-chat-openai-plugin`, `ovos-solver-rivescript-plugin`, `ovos-solver-failure-plugin` | a chat engine: a language model, a scripted chatbot or a fixed line |
| `opm.agents.chat.multimodal` | | a multimodal chat engine |
| `opm.agents.retrieval` | `ovos-wolfram-alpha-plugin`, `ovos-wikipedia-plugin` | a retrieval engine |
| `opm.agents.retrieval.documents` | | a document index |
| `opm.agents.retrieval.qa` | | a question and answer index |
| `opm.solver.question` | | a question solver, with no chat history |
| `opm.solver.chat` | | a chat solver |

The solver groups are deprecated in `ovos-plugin-manager`.
To port one, see [set up personas](set-up-personas.md#move-from-solver-plugins-to-agent-engines).

## Plugin personas

A Python package can supply a persona in the `opm.plugin.persona` entry point group:

```toml
[project.entry-points."opm.plugin.persona"]
"My Persona" = "my_package:my_persona_config"
```

`my_persona_config` is a `dict` with the keys of the JSON file.
The entry point name is the persona name. The service does not read the `name` field of a plugin persona.

The service loads your files first. It ignores a plugin persona that has the name of one of your personas.
`ignore_plugin_personas: true` turns all plugin personas off.

## When a persona does not load

The service logs `Failed to load` with the reason and skips the persona. These are the usual reasons:

- A name in `handlers` is not installed.
- `handlers` is absent or empty.
- The memory plugin raises an error when it starts.

A file that is not valid JSON stops the whole persona service from loading.
Check each file, for example with `python3 -m json.tool FILE`.

Two files with the same `name` give one persona, and the file that the service reads last wins
([#288](https://github.com/OpenVoiceOS/ovos-persona/issues/288)).

---
[Home](index.md) · [Next →](voice-commands.md)
