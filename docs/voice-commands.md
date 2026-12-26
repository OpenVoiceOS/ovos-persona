# Voice commands and matching

<!-- agent-hint
covers: the pipeline stages, what each one matches, the match results, persona names, release and stop, languages
source: ovos_persona/__init__.py, ovos_persona/locale/
generated: no
verify: python3 docs/check_examples.py
see: persona-service.md
-->

This page shows which utterances the persona pipeline takes, and what each match does.

## Example

A persona with the name `Wordy` is loaded. The user says:

```text
ask Wordy about what are the hyponyms of dog
```

The `-high` stage returns the match `persona:query` with `persona` set to `Wordy` and `query` set to `what are the hyponyms of dog`.
The persona gets only the question.

## Stages

The plugin has three stages. Put them in `intents.pipeline` (see [configuration](../README.md#configuration)).

| Stage ID | What it matches |
| :--- | :--- |
| `ovos-persona-pipeline-plugin-high` | a release phrase, a voice command of the intent files, and each utterance of a session with an active persona. In a language that is near none of the configured languages, it can match only a release phrase |
| `ovos-persona-pipeline-plugin-medium` | a release phrase, and a loaded persona name together with summon words, or with ask words and opinion words |
| `ovos-persona-pipeline-plugin-low` | the matches of `-medium`, each utterance of a session with an active persona, and, with `handle_fallback`, each other utterance |

This is the order of the `-high` stage:

```mermaid
flowchart TD
    U[Utterance] --> R{Persona active and<br/>release phrase?}
    R -- yes --> REL[persona:release]
    R -- no --> G{Language near a<br/>configured language?}
    G -- no --> N
    G -- yes --> I{Intent file match<br/>at or above min_intent_confidence?}
    I -- yes --> CMD[persona:summon, persona:query,<br/>persona:list or persona:check]
    I -- no --> A{Persona active?}
    A -- no --> N[no match]
    A -- yes --> L{Persona loaded?}
    L -- no --> N
    L -- yes --> LOW[the match of the -low stage]
```

The position of a stage decides what the skills get first.
An utterance that an earlier stage matches does not reach the persona.

An active persona is the `persona_id` of the session.
When the session has no `persona_id`, the service also looks at the persona that it activated for that session id.

## Voice commands

| Intent file | English example | Match | Session |
| :--- | :--- | :--- | :--- |
| `summon.intent` | "Start a conversation with Remote Llama" | `persona:summon` | sets `persona_id` when the name is a loaded persona |
| `ask.intent` | "Ask Remote Llama about the speed of light" | `persona:query` | no change |
| `list_personas.intent` | "What personas can I use" | `persona:list` | no change |
| `active_persona.intent` | "Who is currently active" | `persona:check` | no change |
| `Release.voc` | "Enough talking" | `persona:release` | clears `persona_id` |

A match does not change the session that comes in. It returns a changed copy in `Match.updated_session`.
`Match.skill_id` is `persona.openvoiceos`.

The `-medium` stage looks for the exact persona name in the utterance, with no case difference.
A question that this stage matches goes to the persona as the whole utterance.
An example is "ask Wordy for their thoughts on what are the hyponyms of dog".

A match gives these values in `match_data`:

| Match | Values |
| :--- | :--- |
| `persona:summon` | `persona` |
| `persona:query` from an intent file | `persona`, `query`, `lang` |
| `persona:query` from the `-medium` stage | `persona`, `lang` |
| `persona:query` from the `-low` stage | `persona`, `utterance`, `lang` |
| `persona:list`, `persona:check` | `lang` |
| `persona:release` | `persona` |

## Persona names

A spoken name goes to a loaded persona in this order:

1. The exact name.
2. The same name with another letter case.
3. The nearest name, with a partial token set score of 0.7 or more. The token set score decides between names with an equal score.

With no name that is near enough, the service speaks the `unknown_persona` dialog after a summon.
An `ask` command with such a name gives no `ask` match.

## Release phrases

While a persona is active, the pipeline searches each utterance for a phrase of `Release.voc`.
The phrase can be anywhere in the utterance.
In English, `stop`, `halt`, `remove`, `release`, `terminate`, `bye`, `turn off` and `switch off` are phrases.
Thus "how do I turn off the water" releases the persona, and the persona does not get the question.
The full list is in [Release.voc](../ovos_persona/locale/en-US/Release.voc).

## Stop

A stop while a persona answers ends the answer. The persona stays active.
These limits apply:

- A stop does not clear `persona_id` ([#286](https://github.com/OpenVoiceOS/ovos-persona/issues/286)).
- With an active persona and no answer in progress, the service declines the stop ping ([#285](https://github.com/OpenVoiceOS/ovos-persona/issues/285)).
- A stop does not interrupt a plugin that waits for its next sentence ([#287](https://github.com/OpenVoiceOS/ovos-persona/issues/287)).
- A stopped answer can speak again when the same session asks another question ([#289](https://github.com/OpenVoiceOS/ovos-persona/issues/289)).
- After a voice summon, a client that removes `persona_id` does not release the persona ([#290](https://github.com/OpenVoiceOS/ovos-persona/issues/290)).

## Languages

The service builds intent matchers for the `lang` and the `secondary_langs` of the configuration.
It uses `ovos-padatious` when it is installed, else `padacioso`.
It takes the locale directory nearest to each language.

| Language | Directory | Voice commands | Example |
| :--- | :--- | :--- | :--- |
| pt-PT | `pt-PT` | all | "quero falar com Remote Llama" |
| pt-BR | `pt-BR` | all | "quero falar com Remote Llama" |
| es-CO | none | the files of a Spanish directory | |
| fr-FR | `fr-FR` | all | "laisse-moi parler avec Remote Llama" |
| it-IT | `it-IT` | only the active persona question and release. Both have no Italian answer, so OVOS speaks the name of the dialog file | "con chi sto parlando" |
| de-DE | `de-DE` | all | "lass mich mit Remote Llama reden" |
| nl-NL | `nl-NL` | all, but 3 of the 8 `ask` sentences give no question | "praten met Remote Llama" |
| da-DK | `da-DK` | all | "jeg vil tale med Remote Llama" |
| kab | none | not supported | |
| hi-IN | `hi-IN` | not supported: only the error reply | |
| bn-IN | none | not supported | |
| mwr | none | not supported | |
| ca-ES | `ca-ES` | summon and ask only with the persona name, see below | "Quines personalitats estan disponibles" |
| en-US | `en-US` | all | "connect me to Remote Llama" |
| es-ES | `es-ES` | all | "quiero hablar con Remote Llama" |
| eu-ES | `eu-ES` | not supported: only the error reply | |
| gl-ES | `gl-ES` | summon and ask only with the persona name, see below | "que personaxes podo usar" |

In `ca-ES` and `gl-ES`, the service does not load `summon.intent` and `ask.intent`.
Summon and ask work only through the match of the `-medium` stage, which needs the exact persona name.
The `-low` stage includes that match.

To see all locale directories, run:

```bash
ls ovos_persona/locale
```

---
[← Prev](defining-personas.md) · [Home](index.md) · [Next →](set-up-personas.md)
