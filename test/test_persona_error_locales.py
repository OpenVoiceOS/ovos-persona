"""A persona that cannot answer says a sentence, not the name of a dialog.

Without a persona_error.dialog for the session's language, speak_dialog speaks
the key itself: it-IT, eu-ES and hi-IN households heard "persona_error".
"""
import os

import pytest
from ovos_workshop.resource_files import SkillResources

PACKAGE_DIR = os.path.join(os.path.dirname(__file__), "..", "ovos_persona")


@pytest.mark.parametrize("lang", ["it-IT", "eu-ES", "hi-IN"])
def test_every_variant_is_a_sentence_naming_the_persona(lang):
    path = os.path.join(PACKAGE_DIR, "locale", lang, "persona_error.dialog")
    with open(path, encoding="utf-8") as handle:
        lines = [line for line in handle.read().splitlines() if line.strip()]
    assert len(lines) >= 5
    for line in lines:
        assert line.count("{persona}") == 1, line
        assert line.endswith((".", "।")), line


@pytest.mark.parametrize("lang", ["it-IT", "eu-ES", "hi-IN", "it", "eu", "hi"])
def test_the_dialog_renders_for_the_language(lang):
    renderer = SkillResources(PACKAGE_DIR, lang).dialog_renderer
    said = renderer.render("persona_error", {"persona": "Marie"})
    assert "Marie" in said, said
    assert "{" not in said and said != "persona_error"
