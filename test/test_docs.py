"""The README and docs pages name only files, modules and entry-point groups that exist."""
import importlib
import json
import re
from pathlib import Path

import pytest
from ovos_plugin_manager.utils import PluginTypes

ROOT = Path(__file__).parent.parent
PAGES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
GROUPS = {t.value for t in PluginTypes}

pages = pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)


def _anchors(page: Path) -> set:
    headings = re.findall(r"^#+ (.+)$", page.read_text(), re.M)
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in headings}


@pages
def test_relative_links_resolve(page):
    for link in re.findall(r"\]\((?!https?:)([^)\s]+)\)", page.read_text()):
        name, _, anchor = link.partition("#")
        target = page.parent / name if name else page
        assert target.exists(), link
        assert not anchor or anchor in _anchors(target), link


def test_index_links_every_page():
    index = (ROOT / "docs" / "index.md").read_text()
    for page in PAGES[1:]:
        assert page.name == "index.md" or f"]({page.name})" in index, page.name


@pages
def test_modules_exist(page):
    for path in set(re.findall(r"\bovos_persona(?:\.\w+)+", page.read_text())):
        module, _, attribute = path.rpartition(".")
        assert hasattr(importlib.import_module(module), attribute), path
    for path in re.findall(r"^[├└]── (\w+\.py)", page.read_text(), re.M):
        assert (ROOT / "ovos_persona" / path).exists(), path


@pages
def test_entry_point_groups_exist(page):
    for group in set(re.findall(r"\bopm(?:\.[a-z_]+)+", page.read_text())):
        assert group in GROUPS, group


@pages
def test_json_examples_parse(page):
    for block in re.findall(r"```json\n(.*?)```", page.read_text(), re.S):
        json.loads(block)
