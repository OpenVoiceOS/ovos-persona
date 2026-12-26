# ovos-persona

<!-- agent-hint
covers: what the plugin does, how to install and configure it, the voice commands and one Python example
source: ovos_persona/__init__.py, ovos_persona/locale/en-US/, pyproject.toml
generated: no
verify: python3 docs/check_examples.py
see: docs/index.md
-->

`ovos-persona` is a pipeline plugin for [OpenVoiceOS](https://openvoiceos.org) that answers you with a persona.
A persona is a named JSON definition with an ordered list of chat, retrieval or solver plugins.
The persona tries the plugins in order until one answers.
The package also gives the `Persona` class for use from Python.

## Install

```bash
uv pip install --prerelease=allow ovos-persona
```

The stable release on PyPI is older than these pages, so `--prerelease=allow` is necessary.

Run the command in the environment that runs OpenVoiceOS, then restart OpenVoiceOS.
A persona does not need skills.

The ChatGPT fallback skill (`skill-ovos-fallback-chatgpt`) pins an `ovos-workshop` version that `ovos-persona` does not accept.
If you have that skill, remove it first. `ovos-persona` takes its place.

The install includes two plugins: `ovos-openai-plugin` for OpenAI-compatible chat servers, and
`ovos-solver-failure-plugin`, which answers with a fixed no-answer line.

## Configuration

Add the stage IDs `ovos-persona-pipeline-plugin-high` and `ovos-persona-pipeline-plugin-low`
to `intents.pipeline` in `mycroft.conf`.
The entry point name of the plugin is `ovos-persona-pipeline-plugin`.

This example is the default pipeline of the `ovos-config` prerelease with the two stages added.
A `pipeline` list in your file replaces the default list.
If you changed your pipeline, add only the two persona stages to your list.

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

`Remote Llama` is a persona that `ovos-openai-plugin` supplies.
It sends each question to the public demo server `llama.smartgic.io`.
To use your own server, [define a persona](docs/defining-personas.md).

With `handle_fallback` on and a loaded default persona, the `-low` stage takes the utterances that reach it,
so the stages after it do not get them.

The plugin reads these keys from the section `intents.ovos-persona-pipeline-plugin`.
When that section is absent or empty, it reads `intents.persona`.

| Key | Default | Effect |
| :--- | :--- | :--- |
| `default_persona` | the first persona loaded | the persona for a question when no persona is named or active |
| `handle_fallback` | `false` | the `-low` stage sends utterances to the default persona when no persona is active |
| `personas_path` | `~/.config/ovos_persona` | the directory of your persona JSON files. Write a full path: `~` does not expand in this key ([#270](https://github.com/OpenVoiceOS/ovos-persona/issues/270)) |
| `persona_blacklist` | `[]` | personas not to load: the file name without `.json`, or the entry point name of a plugin persona ([#271](https://github.com/OpenVoiceOS/ovos-persona/issues/271)) |
| `ignore_plugin_personas` | `false` | load only the JSON files |
| `min_intent_confidence` | `0.6` | the minimum score of a persona voice command in the `-high` stage |
| `intent_cache` | `~/.local/share/mycroft/intent_cache` | the cache of the `padatious` matcher |

The log of the service that runs the pipeline shows `Found persona` for each definition.
It shows `Failed to load` for a persona that did not load.

## Voice commands

| You say | Result | It answers |
| :--- | :--- | :--- |
| "What personas are available" | lists the loaded personas | "Here are the available personas", then each name |
| "Connect me to Remote Llama" | makes the persona active for your session | "Remote Llama has been activated." |
| "Which persona is active" | names the active persona | "The active persona is Remote Llama" |
| "Ask Remote Llama about the speed of light" | asks one question, and does not change the active persona | the answer of the persona |
| "Deactivate the chatbot" | releases the active persona | "Remote Llama has been deactivated" |

Each reply comes from a dialog file with several lines, and OVOS picks one.
In other languages, for example: "quero falar com Remote Llama" (pt-PT),
"laisse-moi parler avec Remote Llama" (fr-FR), "lass mich mit Remote Llama reden" (de-DE).
See [voice commands and matching](docs/voice-commands.md) for all languages.

## Python example

This persona needs no server and no network.

```python
from ovos_bus_client.session import Session
from ovos_persona import Persona

persona = Persona("Offline", {"handlers": ["ovos-solver-failure-plugin"]})
session = Session("demo", lang="en-US")
messages = persona.get_messages("hello", session)
print(persona.chat(messages, session))
```

After the log lines, the script prints one of the lines of the failure plugin:

```text
404 brain not found
please install a brain before asking me questions
critical error, brain not available
```

## Documentation

| Page | What you get there |
| :--- | :--- |
| [Defining personas](docs/defining-personas.md) | the persona JSON format, examples with and without a language model, plugin personas |
| [Voice commands and matching](docs/voice-commands.md) | the pipeline stages, what each one matches, and the languages |
| [Set up personas](docs/set-up-personas.md) | memory, a persona for each device, several personas on one server, the port of a solver plugin |
| [Persona service](docs/persona-service.md) | `PersonaService`: loading, the default persona, bus messages, markup and memory |
| [Persona class](docs/persona.md) | ask a persona from Python |
| [Solvers](docs/solvers.md) | how a persona runs its plugins, and what a failure does |
| [Memory](docs/memory.md) | the short-term memory and other memory plugins |
| [HiveMind](docs/hivemind.md) | answer HiveMind satellites from a persona |
| [Persona pipeline in the OVOS technical manual](https://openvoiceos.github.io/beta-technical-manual/persona-pipeline/) | pipeline strategies for a whole OVOS install |

## Related projects

- [ovos-persona-server](https://github.com/OpenVoiceOS/ovos-persona-server): serves personas over HTTP.
- [ovos-persona-marketplace](https://github.com/OpenVoiceOS/ovos-persona-marketplace): shares persona definitions.
- [hivemind-persona-agent-plugin](https://github.com/JarbasHiveMind/hivemind-persona-agent-plugin): answers HiveMind satellites from a persona.
- [ovos-openai-plugin](https://github.com/OpenVoiceOS/ovos-openai-plugin): chat plugin for OpenAI-compatible servers.

## Credits

Developed by [TigreGótico](https://tigregotico.pt) for
[OpenVoiceOS](https://openvoiceos.org).

[![NGI0 Commons Fund](./ngi.png)](https://nlnet.nl/project/OpenVoiceOS)

This project was funded through the [NGI0 Commons Fund](https://nlnet.nl/commonsfund),
a fund established by [NLnet](https://nlnet.nl) with financial support from the
European Commission's [Next Generation Internet](https://ngi.eu) programme, under
the aegis of [DG Communications Networks, Content and Technology](https://commission.europa.eu/about-european-commission/departments-and-executive-agencies/communications-networks-content-and-technology_en)
under grant agreement No [101135429](https://cordis.europa.eu/project/id/101135429).

## License

[Apache 2.0](LICENSE).
