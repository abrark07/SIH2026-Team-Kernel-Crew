# Visual Ground-Truth Validation

**Round 1 · 36 sites · blinded · Esri World Imagery**

---

## 1. Why this round exists

Every number in `docs/VALIDATION.md` is measured against the NASA FIRMS `type`
field. That is a defensible reference — it is produced independently of our
model — but it is still a *model output*, not an observation. Agreement with
FIRMS establishes that GeoSentinel reproduces NASA's persistence mask. It does
not establish that a flagged thermal source is really an industrial facility.

There is exactly one way to settle that question: look at the ground.

This round takes pipeline events, fetches high-resolution daytime satellite
imagery centred on each event centroid, and asks a reviewer a single question
per site — *is industrial infrastructure visible here?* — without telling them
which sites are which.

## 2. Design

| Element | Choice | Reason |
|---|---|---|
| **Candidate arm** | 24 events classified `Industrial` with **no** OSM facility match | The "unmapped source register" — the claim under test |
| **Control arm** | 12 events classified `Industrial` **with** an OSM facility match | Measures the reviewer's own ceiling |
| **Blinding** | Arm labels sealed in `blinding_key.csv`; reviewer reads only `chip_id`, `lat`, `lon` | Prevents the reviewer finding a kiln in a ploughed field |
| **Imagery** | Esri World Imagery, zoom 16 (≈2.4 m/px at 20° N), 3×3 tile mosaic ≈1.7 km across | Brick kilns (~120 m) and flare stacks are clearly resolved |
| **Ordering** | Shuffled with a fixed seed (20262026) | Reproducible, but not in arm order |
| **Verdict scale** | `yes` / `no` / `unclear` | `unclear` is a valid answer; forcing a binary manufactures signal |

**The control arm is the methodological core.** Without it, a high hit rate on
the candidate arm proves nothing — a generous reviewer scores everything `yes`.
The controls are sites we already know are industrial, so they measure how
often this reviewer, with this imagery, at this zoom, *fails to see* a facility
that is definitely there. The candidate rate is only meaningful relative to it.

## 3. Results

```
REGISTER CANDIDATES  (industrial signature, no OSM match)      n = 24
  industrial visible : 19      not visible : 3      unclear : 2
  hit rate (decided chips)          19/22 = 86.4%   95% CI [66.7%, 95.3%]
  hit rate (unclear counted as miss) 19/24 = 79.2%  95% CI [59.5%, 90.8%]

CONTROLS  (industrial signature, matched to an OSM facility)   n = 12
  industrial visible : 10      not visible : 2      unclear : 0
  hit rate (decided chips)          10/12 = 83.3%   95% CI [55.2%, 95.3%]
```

Intervals are Wilson score intervals, which behave correctly at small *n* where
the normal approximation does not.

### The finding

> **Register candidates: 86.4%. OSM-matched controls: 83.3%. Gap: −3.0 points.
> The 95% confidence intervals overlap substantially — there is no evidence the
> two arms differ.**

An event that GeoSentinel calls industrial on thermal behaviour alone, with no
corroborating map feature anywhere near it, is **as likely to show real
industrial infrastructure** as one we can match to a mapped facility.

That is the whole argument for the register, and it is now measured rather than
asserted.

### A second finding, unplanned

Two of the twelve OSM-matched controls showed **no** industrial infrastructure
at the crosshair. OSM attribution carries roughly a 17% error rate in this
sample — a mapped facility nearby does not guarantee the thermal source is that
facility. This independently supports the decision recorded in
`docs/DECISION_LOG.md` to demote OSM proximity from a classifier input to an
attribution-and-confidence signal only.

### What the register actually contains

Of the 19 confirmed candidate sites:

| Count | Feature type |
|---:|---|
| 3 | Cement plant |
| 2 | Sponge-iron plant |
| 2 | Open-cast mine / coal workings |
| 2 | Coke / steel works |
| 1 each | Coal washery, steel stockyard, mill complex, power or cement plant, chemical/tank site, industrial estate, factory compound, heavy-industry complex, misc. industrial sheds |

These are **large, permanent, high-emission facilities** — not transient
anomalies. Several occupy more than a square kilometre of imagery. They are
absent from OSM, not from the landscape.

## 4. Honest limitations

These bound the claim, and the write-up states them before a judge has to ask.

1. **Single reviewer.** One pass, no second rater, so there is no inter-rater
   agreement statistic. `verdicts_TEMPLATE.csv` exists so a second reviewer can
   score the identical chips blind; κ can then be computed.
2. **The reviewer was an AI model** (Claude Opus 5), reviewing blind under the
   protocol above. This is disclosed, not hidden. A human round over the same
   36 chips is the obvious next step and requires no new tooling.
3. **Small n.** 24 and 12. The intervals are correspondingly wide; the
   conclusion drawn is deliberately weak ("no evidence the arms differ") rather
   than strong ("the arms are equal").
4. **Imagery epoch ≠ detection epoch.** Esri World Imagery is a composite of
   varying dates; detections are January 2024. A facility built or demolished
   between the two would be misread. This cuts both ways and is not corrected.
5. **"Unmapped" is not "unregistered" and is certainly not "illegal."** OSM is a
   volunteer map with uneven rural coverage in India. Absence from OSM is
   evidence about *the map*, not about a facility's legal standing. Upgrading
   "unmapped" to "unregistered" requires cross-referencing an authoritative
   state registry, which this round does not do.
6. **Visible infrastructure ≠ the heat source.** The crosshair marks the VIIRS
   centroid at 375 m resolution; a visible plant within the chip is consistent
   with, but does not prove, that plant being the emitter.

## 5. Reproducing this

```bash
cd backend

# 1. generate the blinded sheet (imagery is cached; reruns are free)
python scripts/build_groundtruth_sheet.py \
    --candidates /tmp/register_candidates.csv \
    --controls   /tmp/control_mapped.csv \
    --out-dir    docs/groundtruth \
    --n-candidates 24 --n-controls 12

# 2. a reviewer fills in docs/groundtruth/verdicts_TEMPLATE.csv
#    WITHOUT opening blinding_key.csv

# 3. unblind and score
python scripts/score_groundtruth.py \
    --verdicts docs/groundtruth/verdicts_round1.csv \
    --key      docs/groundtruth/blinding_key.csv \
    --out      docs/groundtruth/round1_unblinded.csv
```

Artefacts in `docs/groundtruth/`:

| File | Contents |
|---|---|
| `chips/S###.png` | Annotated imagery chip per site (crosshair, scale bar, blinded id) |
| `review_sheet_p1.jpg`, `p2.jpg` | Printable contact sheets, 18 chips per page |
| `verdicts_TEMPLATE.csv` | Empty form for an independent reviewer |
| `verdicts_round1.csv` | Round-1 verdicts |
| `blinding_key.csv` | Sealed key: chip → arm, coordinates, event features |
| `round1_unblinded.csv` | Verdicts joined to key |
| `manifest.json` | Zoom, mosaic, seed, tile counts, attribution |

324 imagery tiles were fetched with zero failures. Tiles are cached outside the
repository and no imagery is redistributed.

## 6. Attribution

Imagery: **Esri, Maxar, Earthstar Geographics, and the GIS User Community**,
accessed via the ArcGIS World Imagery service for manual visual verification
only. No imagery is used as model input, and none is redistributed in this
repository.
