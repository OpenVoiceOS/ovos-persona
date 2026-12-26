# ovos-persona documentation

<!-- agent-hint
covers: the list of pages in reading order
source: docs/
generated: no
verify: python3 docs/check_examples.py
see: ../README.md
-->

Give OpenVoiceOS named personas, each with its own chain of chat, retrieval and solver plugins.

The [README](../README.md) gives the install and the configuration.

| Page | What you get there |
| :--- | :--- |
| [Defining personas](defining-personas.md) | the persona JSON format, examples with and without a language model, plugin personas |
| [Voice commands and matching](voice-commands.md) | the pipeline stages, what each one matches, and the languages |
| [Set up personas](set-up-personas.md) | memory, a persona for each device, several personas on one server, the port of a solver plugin |
| [Persona service](persona-service.md) | `PersonaService`: loading, the default persona, bus messages, markup and memory |
| [Persona class](persona.md) | ask a persona from Python |
| [Solvers](solvers.md) | how a persona runs its plugins, and what a failure does |
| [Memory](memory.md) | the short-term memory and other memory plugins |
| [HiveMind](hivemind.md) | answer HiveMind satellites from a persona |
