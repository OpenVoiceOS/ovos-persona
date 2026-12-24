"""``persona_blacklist`` blocks a user persona by its file name and by its ``name`` field."""
import json

import pytest
from ovos_utils.fakebus import FakeBus

from ovos_persona import PersonaService


@pytest.mark.parametrize("entry, loaded", [
    ("Display", []),
    ("file", []),
    ("other", ["Display"]),
])
def test_the_blacklist_blocks_the_file_name_and_the_name_field(tmp_path, entry, loaded):
    persona = {"name": "Display", "handlers": ["ovos-solver-failure-plugin"]}
    (tmp_path / "file.json").write_text(json.dumps(persona))
    svc = PersonaService(bus=FakeBus(), config={"personas_path": str(tmp_path),
                                                "persona_blacklist": [entry],
                                                "ignore_plugin_personas": True})
    assert list(svc.personas) == loaded
