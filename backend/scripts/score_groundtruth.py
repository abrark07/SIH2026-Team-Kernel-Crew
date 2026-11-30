"""Unblind a visual ground-truth round and report hit rates with Wilson intervals.

Joins reviewer verdicts to the sealed blinding key and reports, per arm:
  - the share of chips where industrial infrastructure was visible
  - a 95% Wilson score interval (exact-ish for small n, unlike normal approx)
  - the control arm as a measured false-negative floor for the reviewer

Run only after verdicts are recorded.  Reading the key earlier voids the round.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import pandas as pd


def wilson(k: int, n: int, z: float = 1.959963985) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, centre - half), min(1.0, centre + half))


def report_arm(name: str, df: pd.DataFrame) -> dict:
    n = len(df)
    yes = int((df.industrial_visible == "yes").sum())
    no = int((df.industrial_visible == "no").sum())
    unclear = int((df.industrial_visible == "unclear").sum())
    decided = yes + no
    lo, hi = wilson(yes, decided)
    lo_all, hi_all = wilson(yes, n)
    print(f"\n{name}  (n = {n})")
    print(f"  industrial visible : {yes:>3}")
    print(f"  not visible        : {no:>3}")
    print(f"  unclear/obscured   : {unclear:>3}")
    print(f"  hit rate, decided chips only : {yes}/{decided} = {yes / decided:6.1%}"
          f"   95% CI [{lo:.1%}, {hi:.1%}]")
    print(f"  hit rate, unclear counted as miss : {yes}/{n} = {yes / n:6.1%}"
          f"   95% CI [{lo_all:.1%}, {hi_all:.1%}]")
    return {"arm": name, "n": n, "yes": yes, "no": no, "unclear": unclear,
            "rate_decided": yes / decided if decided else 0.0,
            "ci_lo": lo, "ci_hi": hi}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verdicts", required=True, type=Path)
    ap.add_argument("--key", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    v = pd.read_csv(args.verdicts)
    k = pd.read_csv(args.key)
    df = k.merge(v, on="chip_id", how="inner", validate="one_to_one")
    df["industrial_visible"] = df.industrial_visible.str.strip().str.lower()

    missing = set(k[k.imagery_ok].chip_id) - set(v.chip_id)
    if missing:
        print(f"WARNING: {len(missing)} chips have imagery but no verdict: "
              f"{sorted(missing)}", file=sys.stderr)

    print("=" * 72)
    print("GeoSentinel - blinded visual ground-truth, round 1")
    print("=" * 72)
    rows = [
        report_arm("REGISTER CANDIDATES  (industrial signature, no OSM match)",
                   df[df.arm == "register_candidate"]),
        report_arm("CONTROLS  (industrial signature, matched to an OSM facility)",
                   df[df.arm == "osm_control"]),
    ]

    cand, ctrl = rows[0], rows[1]
    print("\n" + "-" * 72)
    print("INTERPRETATION")
    print("-" * 72)
    gap = ctrl["rate_decided"] - cand["rate_decided"]
    print(f"  control arm hit rate       : {ctrl['rate_decided']:.1%}  "
          f"(reviewer's measured ceiling - these are known facilities)")
    print(f"  candidate arm hit rate     : {cand['rate_decided']:.1%}")
    print(f"  gap (control - candidate)  : {gap:+.1%}")
    overlap = not (cand["ci_hi"] < ctrl["ci_lo"] or ctrl["ci_hi"] < cand["ci_lo"])
    print(f"  95% CIs overlap            : {'yes' if overlap else 'no'}"
          f"  -> {'no evidence the arms differ' if overlap else 'arms differ'}")

    # feature breakdown of the candidate arm -- what the register actually contains
    seen = df[(df.arm == "register_candidate") & (df.industrial_visible == "yes")]
    if len(seen):
        print("\n  what the unmapped register actually contains:")
        for feat, cnt in seen.feature_type.value_counts().items():
            print(f"    {cnt:>3}  {feat}")

    if args.out:
        df.to_csv(args.out, index=False)
        print(f"\nunblinded join written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
