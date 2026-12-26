# AGENTS.md

`ovos-persona` is an OpenVoiceOS pipeline plugin and library that answers utterances with named personas.
A persona is an ordered list of chat, retrieval and solver plugins.

## Map

| Path | Content |
| :--- | :--- |
| `ovos_persona/__init__.py` | `Persona`, and `PersonaService` (loading, matching, bus handlers) |
| `ovos_persona/solvers.py` | `QuestionSolversService`: runs the plugins of a persona |
| `ovos_persona/memory.py` | `BasicShortTermMemory` |
| `ovos_persona/markup.py` | `strip_markup` and `strip_markup_stream` |
| `ovos_persona/locale/` | intent, vocabulary and dialog files, one directory for each language |
| `ovos_persona/version.py` | the version. CI writes it, so do not edit it |
| `pyproject.toml` | dependencies and the two entry points |
| `test/` | pytest suite |
| `docs/` | user and developer pages, and `check_examples.py` |

## Setup and checks

```bash
uv venv
uv pip install --python .venv/bin/python --prerelease=allow -e '.[test]'
.venv/bin/python -m pytest test
uvx ruff@0.15.22 check
python3 docs/check_examples.py
```

The CI workflow files are in `.github/workflows/`:

| File | What it runs |
| :--- | :--- |
| `build-tests.yml` | the build, and the tests in `test/` with the `test` extra |
| `coverage.yml` | the coverage of `ovos_persona` |
| `lint.yml` | ruff, at the release that the shared workflow in `OpenVoiceOS/gh-automations` pins |
| `locale-check.yml` | a check of `ovos_persona/locale` |
| `opm-check.yml` | a check of the plugin entry points |
| `repo-health.yml`, `license_check.yml`, `pip_audit.yml` | the repository, the licenses and the dependency audit |

No workflow runs `docs/check_examples.py`. Run it after a change to a page or to a documented name.

## Rules that the tests enforce

- `test/test_docs.py`, links: each relative link and anchor in `README.md` and `docs/` resolves,
  and `docs/index.md` links each page.
- `test/test_docs.py`, names: each `ovos_persona.` path and `opm.` group that a page names exists,
  and each `json` block parses.
- `test/test_persona1_clauses.py` and `test/test_persona1_conformance.py` mark known defects as strict `xfail`
  with their issue number. A fix must remove the mark.
- `test/test_persona_id_session_resident.py`: a match returns a changed copy of the session
  and does not change the session that comes in.

## Documentation

- Write the pages in Simplified Technical English. State only what the code does.
- A limit that a user meets links its issue.
