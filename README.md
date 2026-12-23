# OVOS-Persona

`PersonaPipeline` adds multi-persona management to OpenVoiceOS (OVOS). Personas are configurable virtual assistants: each one assigns its own set of solver plugins to answer queries, so you can customize how OVOS handles a conversation.

See [docs/set-up-personas.md](docs/set-up-personas.md) for setups with measured runs, and [docs/index.md](docs/index.md) for the architecture and API reference.

---

## Quick Start

1. Install or update the core and the plugin. The `openai` extra installs `ovos-openai-plugin`, which connects a persona to a chat model:
   ```bash
   pip install --pre -U ovos-core "ovos-persona[openai]"
   ```
   A persona does not need any skills.
2. If the ChatGPT fallback skill is installed, remove it. `ovos-persona` replaces it, and the two do not install together:
   ```bash
   pip uninstall skill-ovos-fallback-chatgpt
   ```
3. Edit `mycroft.conf`. This is the default pipeline of `ovos-config` with two added entries, `ovos-persona-pipeline-plugin-high` and `ovos-persona-pipeline-plugin-low`. If you changed your pipeline, add only these two entries to it.
   ```json
   {
     "intents": {
       "ovos-persona-pipeline-plugin": {
         "handle_fallback": true,
         "default_persona": "Remote Llama"
       },
       "pipeline": [
         "ovos-stop-pipeline-plugin-high",
         "ovos-converse-pipeline-plugin",
         "ovos-ocp-pipeline-plugin-high",
         "ovos-padatious-pipeline-plugin-high",
         "ovos-adapt-pipeline-plugin-high",
         "ovos-persona-pipeline-plugin-high",
         "ovos-m2v-pipeline-high",
         "ovos-ocp-pipeline-plugin-medium",
         "ovos-fallback-pipeline-plugin-high",
         "ovos-stop-pipeline-plugin-medium",
         "ovos-padatious-pipeline-plugin-medium",
         "ovos-adapt-pipeline-plugin-medium",
         "ovos-fallback-pipeline-plugin-medium",
         "ovos-persona-pipeline-plugin-low",
         "ovos-fallback-pipeline-plugin-low"
       ]
     }
   }
   ```
   `Remote Llama` is a persona that `ovos-openai-plugin` supplies. It sends each question to a public demo server. To use your own server, see [Creating a Persona](#creating-a-persona).
4. Restart OVOS.
5. Check the logs to confirm that the persona loaded without errors:
   ```bash
   grep -i persona ~/.local/state/mycroft/skills.log
   ```
6. Say "what personas are available". See [Persona Intents](#persona-intents) for the other voice commands.

---

## Features

- **Multiple personas**: manage a list of personas, each with its own solver plugins.
- **Dynamic switching**: activate a different persona at any time.
- **Per-session state**: the active persona and conversation memory are tracked per session, so concurrent conversations stay isolated.
- **Short-term memory**: a default short-term memory ships with `ovos-persona` and is always available. Swap it for any `opm.agents.memory` plugin through the `memory_module` config key. See [docs/memory.md](docs/memory.md).
- **Conversational**: personas can handle utterances directly, without a matching skill.
- **Personalize**: create a persona with a simple `.json` file. See [docs/defining-personas.md](docs/defining-personas.md).

---

## Installation

```bash
pip install --pre "ovos-persona[openai]"
```

The `openai` extra installs [ovos-openai-plugin](https://github.com/OpenVoiceOS/ovos-openai-plugin). It connects a persona to any server with an OpenAI-compatible API, and it supplies the `Remote Llama` persona, which uses a public demo server. Leave the extra out if your personas use other plugins only.

---

## Persona Intents

The persona service supports voice intents for managing persona interactions: listing personas, checking the active persona, activating a persona, asking a persona a single question, and stopping the conversation. Each intent corresponds to a messagebus event.

See the [OVOS technical manual: Persona Pipeline](https://openvoiceos.github.io/beta-technical-manual/persona-pipeline/) for the full list of example utterances and bus events.

---

## Pipeline Configuration

Where you place `"ovos-persona-pipeline-plugin-high"` in the pipeline decides whether the active persona gets full control of an utterance, or only handles it after high-confidence skills fail to match. `"ovos-persona-pipeline-plugin-low"` handles utterances as a fallback even when no persona is explicitly active, replacing [OpenVoiceOS/ovos-skill-fallback-chatgpt](https://github.com/OpenVoiceOS/ovos-skill-fallback-chatgpt).

See the [OVOS technical manual: Persona Pipeline](https://openvoiceos.github.io/beta-technical-manual/persona-pipeline/) for the pipeline configuration strategies and example `mycroft.conf` snippets.

---

## Creating a Persona

Personas are configured with JSON files. A persona can come from:
1. a plugin (for example, the [OpenVoiceOS/ovos-openai-plugin](https://github.com/OpenVoiceOS/ovos-openai-plugin)), or
2. a user-defined JSON file in `~/.config/ovos_persona`.

A persona has an ordered list of handlers. Each handler is an [agent or solver plugin](https://openvoiceos.github.io/beta-technical-manual/agent-plugins/). The persona tries them in sequence until one answers.

Example: a persona that uses an OpenAI-compatible server. Save this as `~/.config/ovos_persona/llm.json`, and change `api_url`, `key` and `model` to those of your own server:
```json
{
  "name": "My Local LLM",
  "handlers": [
    "ovos-chat-openai-plugin"
  ],
  "ovos-chat-openai-plugin": {
    "api_url": "https://llama.smartgic.io/v1",
    "key": "sk-xxxx",
    "system_prompt": "You are a helpful assistant who gives very short and factual answers in maximum twenty words and you don't use emojis",
    "model": "llama3.1:8b"
  }
}
```

A persona does not need an LLM. Simpler handlers work too, even without a GPU.

Example: OldSchoolBot, a persona without an LLM. Install its handlers first. A persona with a handler that is not installed does not load.
```bash
pip install --pre ovos-wikipedia-plugin ovos-ddg-plugin ovos-wolfram-alpha-plugin ovos-wordnet-plugin ovos-solver-rivescript-plugin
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
  "ovos-wolfram-alpha-plugin": {"appid": "Y7353-xxxxxx"}
}
```
Behavior:
- Searches Wikipedia, DuckDuckGo and Wolfram Alpha, in that order. Wolfram Alpha needs your own `appid`.
- Looks up words offline through WordNet when the online sources have no answer.
- Uses a local chatbot (RiveScript) when no source has an answer.
- Ends with the "failure" handler, which always answers with a fixed error sentence. The persona is never silent.

The order decides who answers. Wikipedia has an article for "hello, how are you", so it answers before the chatbot.

---

## HiveMind Integration

A separate package, [hivemind-persona-agent-plugin](https://github.com/JarbasHiveMind/hivemind-persona-agent-plugin), lets HiveMind satellites talk to a persona without an OVOS skills stack. See [docs/hivemind.md](docs/hivemind.md).

---

## Related Projects

- [OpenVoiceOS/ovos-persona-server](https://github.com/OpenVoiceOS/ovos-persona-server): standalone server for persona-based conversations.
- [OpenVoiceOS/ovos-persona-marketplace](https://github.com/OpenVoiceOS/ovos-persona-marketplace): a marketplace for sharing persona configurations.
- [JarbasHiveMind/hivemind-persona-agent-plugin](https://github.com/JarbasHiveMind/hivemind-persona-agent-plugin): HiveMind agent protocol plugin for `ovos-persona`.
- [OpenVoiceOS/ovos-openai-plugin](https://github.com/OpenVoiceOS/ovos-openai-plugin): chat plugin for OpenAI-compatible servers.

---

## Contributing

Found a bug or have an idea? Open an issue or submit a pull request.

---

## Credits

Developed by [TigreGótico](https://tigregotico.pt) for
[OpenVoiceOS](https://openvoiceos.org).

[![NGI0 Commons Fund](./ngi.png)](https://nlnet.nl/project/OpenVoiceOS)

This project was funded through the [NGI0 Commons Fund](https://nlnet.nl/commonsfund),
a fund established by [NLnet](https://nlnet.nl) with financial support from the
European Commission's [Next Generation Internet](https://ngi.eu) programme, under
the aegis of [DG Communications Networks, Content and Technology](https://commission.europa.eu/about-european-commission/departments-and-executive-agencies/communications-networks-content-and-technology_en)
under grant agreement No [101135429](https://cordis.europa.eu/project/id/101135429).
