"""Guards the one claim GeoSentinel must never make.

Absence from OpenStreetMap is evidence about *the map*.  It says nothing about
whether a facility is registered, licensed or lawful.  Calling an unmapped
thermal source "unregistered" asserts a fact about a legal register we have
never consulted, and calling it "illegal" is worse.

The project repeatedly drifted into that wording -- it had reached the UI, the
ML evidence chain and two documents before it was caught -- so the discipline is
enforced here rather than left to reviewer memory.

Scope is deliberately limited to text a user can actually see: API payloads,
evidence strings and UI copy.  Prose documentation is written by a human who can
hold a caveat in the same paragraph; `docs/GROUND_TRUTH.md` states the
distinction explicitly and should keep doing so.

A deliberate exception can be marked with a trailing `lang-ok` comment.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCANNED = [REPO / "backend" / "app", REPO / "frontend" / "src"]
SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx"}

# Words that assert a legal or administrative status we cannot observe.
FORBIDDEN = re.compile(r"\b(unregistered|illegal|unlicen[sc]ed|unauthoris(ed|ing))\b", re.I)
ALLOW_MARKER = re.compile(r"lang-ok")


def _is_test_file(path: Path) -> bool:
    """Test files assert *about* user-facing copy; they do not produce it.

    This scan caught its own sibling `ui.test.jsx` on the first run, because that
    file names the forbidden word in order to assert the rendered DOM never
    contains it.  Excluding tests is the correct scope, not an escape: the rule
    is about text a user can read, and a test that proves the word is absent is
    the opposite of an overclaim.
    """
    parts = set(path.parts)
    return (
        "test" in parts or "tests" in parts
        or ".test." in path.name or ".spec." in path.name
        or path.name == "conftest.py"
    )


def _source_files() -> list[Path]:
    files: list[Path] = []
    for root in SCANNED:
        if not root.exists():
            continue
        files.extend(
            p for p in root.rglob("*")
            if p.suffix in SUFFIXES
            and "node_modules" not in p.parts
            and not _is_test_file(p)
        )
    return files


def test_scan_covers_something():
    """A scanner that silently finds no files would pass forever."""
    files = _source_files()
    assert len(files) > 20, f"language scan only found {len(files)} files -- paths wrong?"


@pytest.mark.parametrize("path", _source_files(), ids=lambda p: str(p.name))
def test_no_legal_status_claims(path: Path):
    offences = [
        (n, line.strip())
        for n, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1)
        if FORBIDDEN.search(line) and not ALLOW_MARKER.search(line)
    ]
    assert not offences, (
        f"{path.relative_to(REPO)} claims a legal status the data cannot support:\n"
        + "\n".join(f"  line {n}: {text}" for n, text in offences)
        + "\n\nSay 'unmapped'.  Absence from OpenStreetMap is evidence about the map, "
          "not about registration or legality.  If a use is genuinely justified, "
          "append a 'lang-ok' comment on that line."
    )
