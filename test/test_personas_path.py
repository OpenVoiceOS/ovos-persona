"""The ``personas_path`` config key names the directory of the user persona files."""
import json

import pytest
from ovos_utils.fakebus import FakeBus

from ovos_persona import PersonaService

PERSONA = {"name": "Display", "handlers": ["ovos-solver-failure-plugin"]}


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A home directory with one persona file, and an empty working directory."""
    home = tmp_path / "home"
    (home / "personas").mkdir(parents=True)
    (home / "personas" / "file.json").write_text(json.dumps(PERSONA))
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(cwd)
    return home


def _personas(path):
    svc = PersonaService(bus=FakeBus(), config={"personas_path": path,
                                                "ignore_plugin_personas": True})
    return list(svc.personas)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-persona#270")
def test_personas_path_expands_home(home):
    assert _personas("~/personas") == ["Display"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-persona#270")
def test_no_directory_named_tilde_is_created(home, tmp_path):
    _personas("~/personas")
    assert list((tmp_path / "cwd").iterdir()) == []


def test_absolute_personas_path(home):
    assert _personas(str(home / "personas")) == ["Display"]


def test_relative_personas_path(home, monkeypatch):
    monkeypatch.chdir(home)
    assert _personas("personas") == ["Display"]
