# HiveMind Integration

A HiveMind server can answer its satellites from a persona, without an OVOS skills stack. The package [hivemind-persona-agent-plugin](https://github.com/JarbasHiveMind/hivemind-persona-agent-plugin) does this. `ovos-persona` contains no HiveMind code.

---

## Setup

1. Install the server and the plugin:

    ```bash
    pip install --pre hivemind-core hivemind-persona-agent-plugin
    ```

2. Save a persona, for example as `/home/ovos/.config/ovos_persona/assistant.json`. The format is the same as for `PersonaService`. See [Defining Personas](defining-personas.md).

    ```json
    {
      "name": "MyAssistant",
      "handlers": ["ovos-chat-openai-plugin"],
      "ovos-chat-openai-plugin": {
        "api_url": "https://llama.smartgic.io/v1",
        "key": "sk-none",
        "model": "qwen2.5:7b",
        "system_prompt": "Answer in one word."
      }
    }
    ```

3. Select the plugin in `~/.config/hivemind-core/server.json`. `persona` is the path of the persona file, or the persona definition itself:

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

A satellite can send only the message types that its credential allows. The [plugin README](https://github.com/JarbasHiveMind/hivemind-persona-agent-plugin#readme) gives the command that adds a satellite, and the [configuration reference](https://github.com/JarbasHiveMind/hivemind-persona-agent-plugin/blob/dev/docs/configuration.md).

---

## What the plugin uses

The plugin registers `PersonaAgentProtocol` in the `hivemind.agent.protocol` entry point group. It uses the public `Persona` API, not `PersonaService`:

- `Persona.get_messages()` builds the context from the memory of the persona. The HiveMind session id is the key, so each satellite session has its own history. For a HiveMind `QUERY` or `CASCADE`, `hivemind-core` gives the plugin no session id, so the persona answers each one without history.
- `Persona.stream()` gives the answer. The plugin sends one `speak` message for each sentence.

The voice commands that summon and release a persona belong to `PersonaService`, so they do not apply here. The server has one persona, and that persona answers every utterance.

---
[← Memory](memory.md) · [Home](index.md) · [Defining Personas →](defining-personas.md)
