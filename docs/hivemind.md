# HiveMind

<!-- agent-hint
covers: how a HiveMind server answers its satellites from a persona
source: ovos_persona/__init__.py
generated: no
verify: python3 docs/check_examples.py
see: defining-personas.md
-->

A HiveMind server can answer its satellites from a persona, with no OVOS skills.
The package [hivemind-persona-agent-plugin](https://github.com/JarbasHiveMind/hivemind-persona-agent-plugin) does this.
`ovos-persona` contains no HiveMind code.

## Setup

1. Install the server and the plugin. The features on this page are in prereleases, so keep the flag:

    ```bash
    uv pip install --prerelease=allow hivemind-core hivemind-persona-agent-plugin
    ```

2. Save a persona, for example as `/home/ovos/.config/ovos_persona/assistant.json`.
   The format is the format of [defining personas](defining-personas.md).

    ```json
    {
      "name": "MyAssistant",
      "handlers": ["ovos-chat-openai-plugin"],
      "ovos-chat-openai-plugin": {
        "api_url": "http://localhost:8080/v1",
        "key": "sk-none",
        "model": "my-model",
        "system_prompt": "Answer in one sentence."
      }
    }
    ```

3. Select the plugin in `~/.config/hivemind-core/server.json`.
   `persona` is the path of the persona file, or the persona definition itself:

    ```json
    {
      "agent_protocol": {
        "module": "hivemind-persona-agent-plugin",
        "hivemind-persona-agent-plugin": {
          "persona": "/home/ovos/.config/ovos_persona/assistant.json"
        }
      }
    }
    ```

4. Start the server with `hivemind-core listen`.

A satellite can send only the message types that its credential allows.
The [plugin README](https://github.com/JarbasHiveMind/hivemind-persona-agent-plugin#readme) gives the command that adds a satellite.

## What the plugin uses

The plugin registers in the `hivemind.agent.protocol` entry point group.
It uses the [`Persona` class](persona.md), not `PersonaService`:

- `Persona.get_messages()` builds the context from the memory of the persona.
  The HiveMind session id is the key, so each session has its own history.
  For a HiveMind `QUERY` or `CASCADE`, `hivemind-core` gives the plugin no session id,
  so the persona answers each one without history.
- `Persona.stream()` gives the answer. The plugin sends one `speak` message for each sentence.

The voice commands that summon and release a persona are part of `PersonaService`, so they do not apply here.
The server has one persona.

---
[← Prev](memory.md) · [Home](index.md)
