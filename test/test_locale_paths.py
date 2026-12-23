from collections import Counter
from pathlib import Path

import ovos_persona


def test_no_two_locale_files_differ_only_by_case():
    """uv refuses such a wheel on a filesystem that ignores case (macOS, Windows)."""
    root = Path(ovos_persona.__file__).parent / "locale"
    paths = Counter(str(p.relative_to(root)).lower() for p in root.rglob("*") if p.is_file())
    assert paths and [p for p, n in paths.items() if n > 1] == []
