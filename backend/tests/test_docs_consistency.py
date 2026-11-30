"""Checks that the validation document agrees with its own arithmetic.

Section 2.4 of docs/VALIDATION.md carried a confusion matrix labelled "(final)"
that was in fact the matrix from *before* the identity-vs-incident split.  It
went unnoticed because the headline metrics table had been updated and the
matrix had not, and nothing related the two.

The giveaway was arithmetic: the stale matrix implied precision 196/263 =
74.52% and recall 196/1046 = 18.74%, which are exactly the "before" figures
quoted in the identity-vs-incident decision later in the same document -- while
the headline claimed 72.73% and 19.12%.

These tests recompute the headline metrics from the published matrix.  They need
no database, no model and no imagery; they are pure arithmetic over the document,
and they would have failed the moment the two drifted apart.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

VALIDATION = Path(__file__).resolve().parents[2] / "docs" / "VALIDATION.md"
TOL = 0.05  # percentage points

INDUSTRIAL, NATURAL, UNCERTAIN, TOTAL = 0, 1, 2, 3


@pytest.fixture(scope="module")
def doc() -> str:
    assert VALIDATION.exists(), f"missing {VALIDATION}"
    return VALIDATION.read_text(encoding="utf-8")


def _matrix(text: str) -> dict[str, list[int]]:
    lines = text.splitlines()
    starts = [i for i, l in enumerate(lines) if "Confusion matrix (final)" in l]
    assert starts, "docs/VALIDATION.md no longer contains a 'Confusion matrix (final)' heading"
    rows: dict[str, list[int]] = {}
    for line in lines[starts[0]: starts[0] + 15]:
        m = re.match(r"\|\s*\*\*(.+?)\*\*\s*\|(.+)\|\s*$", line)
        if not m:
            continue
        cells = [c.replace("*", "").replace(",", "").strip() for c in m.group(2).split("|")]
        nums = [int(c) for c in cells if re.fullmatch(r"\d+", c)]
        if len(nums) == 4:
            rows[m.group(1).strip().lower()] = nums
    return rows


def _headline(text: str, metric: str) -> float:
    m = re.search(rf"\|\s*{metric}\s*\|[^|]*\|\s*\*\*([\d.]+)\s*%\*\*", text)
    assert m, f"could not find the headline {metric} in docs/VALIDATION.md"
    return float(m.group(1))


def test_matrix_rows_and_columns_add_up(doc):
    rows = _matrix(doc)
    for name in ("static land source", "vegetation fire", "total"):
        assert name in rows, f"confusion matrix is missing the '{name}' row"
        cells = rows[name]
        assert sum(cells[:TOTAL]) == cells[TOTAL], (
            f"'{name}' row does not sum to its own total: "
            f"{cells[:TOTAL]} -> {sum(cells[:TOTAL])}, stated {cells[TOTAL]}"
        )
    for col, label in ((INDUSTRIAL, "Industrial"), (NATURAL, "Natural Fire"),
                       (UNCERTAIN, "Uncertain"), (TOTAL, "total")):
        got = rows["static land source"][col] + rows["vegetation fire"][col]
        assert got == rows["total"][col], (
            f"'{label}' column does not sum to the total row: {got} vs {rows['total'][col]}"
        )


def test_headline_metrics_match_the_published_matrix(doc):
    rows = _matrix(doc)
    static, totals = rows["static land source"], rows["total"]

    precision = 100.0 * static[INDUSTRIAL] / totals[INDUSTRIAL]
    recall = 100.0 * static[INDUSTRIAL] / static[TOTAL]
    f1 = 2 * precision * recall / (precision + recall)

    for metric, computed in (("Precision", precision), ("Recall", recall), ("F1", f1)):
        stated = _headline(doc, metric)
        assert abs(stated - computed) < TOL, (
            f"{metric} in the headline table is {stated:.2f}%, but the confusion "
            f"matrix in section 2.4 implies {computed:.2f}%. One of them is stale "
            f"-- regenerate with scripts/validate_against_firms_type.py."
        )


def test_uncertain_static_count_is_consistent(doc):
    """The register headline ('N static sources routed to Uncertain') is the
    matrix cell, and the percentage is that cell over all static sources."""
    rows = _matrix(doc)
    static = rows["static land source"]
    m = re.search(r"\*\*The ([\d,]+) static sources we route to Uncertain", doc)
    assert m, "the Uncertain-routing sentence changed shape; update this test"
    stated = int(m.group(1).replace(",", ""))
    assert stated == static[UNCERTAIN], (
        f"prose says {stated} static sources routed to Uncertain, matrix says "
        f"{static[UNCERTAIN]}"
    )
