# Build Log

**GeoSentinel** · SIH 2026 · PS 26162 · Team Kernel Crew (141733)

A running record of the post-ground-truth build: what was planned for each
phase, what was actually found while doing it, what was decided, and what was
tested before moving on. Findings that contradicted the plan are kept.

Phases are gated: **no phase begins until the previous one's tests pass.**

| Phase | Scope | Status |
|---|---|---|
| 0 | Language correctness and documentation integrity | ✅ complete |
| 1 | Unmapped-source register as a first-class product surface | ⬜ next |
| 2 | Second operating point and precision/recall curve | ⬜ |
| 3 | Ground truth scaled to ~150 sites with human raters | ⬜ |
| 4 | New-source detection (the register diff) | ⬜ |

---

## Phase 0 — Language correctness and documentation integrity

**Planned.** Replace "unregistered" with "unmapped" in the one UI string and
three documents identified during the strategy review. Estimated one hour.

**Actual.** Two findings turned a cosmetic edit into a correctness phase.

### Finding 0.1 — The overclaim had spread further than the strategy review found

A systematic audit across `*.py`, `*.jsx`, `*.js`, `*.md`, `*.sql` and `*.json`
for `unregistered|illegal|unlicens|unauthoriz|unauthoris|non-compliant|clandestine`
found the word in **four** real locations, including one the earlier review had
missed:

| Location | Text |
|---|---|
| `backend/app/ML/decision.py:225` | `"No OSM match - candidate unmapped or unregistered facility"` |
| `frontend/src/pages/FacilityDetail.jsx:311` | *"This may be an unregistered facility…"* |
| `docs/IDEATION.md:90, 93` | *"Which thermal sources are unregistered?"*, *"The unregistered-facility use case…"* |
| `docs/VALIDATION.md:146` | *"candidate unmapped or unregistered industrial sites"* |

One match was a **false positive** and was deliberately left alone:
`services/firms_service.py:128` tests for the string `"unauthorized"` when
parsing an HTTP error body from the FIRMS API. That is a protocol keyword, not
a claim about a facility.

The significant part is that `decision.py:225` writes into the **evidence
chain** — the per-event justification returned by the API and rendered in the
UI. The overclaim was not merely documentation; it was a machine-generated
assertion attached to every unmapped event the system produced.

**Decision:** ADR-014. Enforce by test, not review — the wording appeared
independently in four places precisely because nobody was reviewing for it.

### Finding 0.2 — The published confusion matrix was the *pre-split* matrix

While correcting the wording in `VALIDATION.md`, the confusion matrix in §2.4
— labelled "(final)" — was found to disagree with the live validation script:

| | Industrial | Natural Fire | Uncertain | total |
|---|---|---|---|---|
| **published** | 196 / 67 / 263 | 358 / 932 / 1,290 | 492 / 2,793 / 3,285 | 1,046 / 3,792 / 4,838 |
| **actual** | 200 / 75 / 275 | 358 / 932 / 1,290 | 488 / 2,785 / 3,273 | 1,046 / 3,792 / 4,838 |

Both versions sum correctly in every row and column, which is why nothing had
caught it.

The diagnosis came from arithmetic. The published matrix implies:

```
precision = 196 / 263 = 74.52%
recall    = 196 / 1046 = 18.74%
```

while the document's own headline table claims **72.73%** and **19.12%** — and
200/275 = 72.73%, 200/1046 = 19.12% exactly. Those stale figures, 74.52% and
18.74%, are not arbitrary: they are precisely the **"before"** column of the
identity-vs-incident trade-off table in ADR-009, later in the same document.

So the matrix was not drifting slowly. It was a **snapshot from before the
identity/incident split**, left in place and relabelled "(final)" when the
headline numbers were updated. A reader checking the matrix against the
headline would have concluded one of them was a typo; in fact the table was
describing a different version of the system.

**Why this matters beyond the fix.** This is the most dangerous class of
documentation error for a judged project: every number is individually
plausible, the table is internally consistent, and only a cross-check between
two distant sections exposes it. A judge who recomputes 196/263 and gets 74.52%
against a stated 72.73% has found an apparent fabrication.

**Decision:** ADR-015. A test recomputes the headline from the published matrix.

### Tests added, and verified to fail

A guard that cannot fail is worth nothing, so each was tested against the real
defect it is meant to catch.

| Test | Guards | Negative check |
|---|---|---|
| `tests/test_language_discipline.py` | 67 source files in `backend/app/` + `frontend/src/` | Injected `"likely unregistered facility"` into `decision.py` → **failed** with the file, line number and the correct wording to use. Restored → passed |
| `tests/test_docs_consistency.py` | `VALIDATION.md` matrix vs headline, row/column sums, prose counts | Restored the stale matrix → **failed** with *"headline is 72.73%, matrix implies 74.52%"* and *"prose says 488, matrix says 492"*. Corrected → passed |
| `ui.test.jsx` — *"describes a source with no OSM match as unmapped, never unregistered"* | Rendered DOM of an unmapped event | Asserts the bounded wording is present **and** `container.textContent` matches none of the forbidden words |

Two design details worth recording:

- `test_language_discipline.py` includes `test_scan_covers_something`, which
  asserts the scan found more than 20 files. Without it, a path change would
  make the guard pass vacuously forever — a silent-skip failure of exactly the
  kind that let the `geom` bug reach CI earlier in this project.
- The language scan covers **source and UI only**, not prose docs. A human
  writing a paragraph can hold a caveat in the same breath, and
  `GROUND_TRUTH.md` uses the forbidden words deliberately in order to rule them
  out. Extending the scan to prose would have made the honest document fail.

### Finding 0.3 — The language guard caught its own test file

On its first full run the guard failed on `frontend/src/test/ui.test.jsx` —
the test written minutes earlier in this same phase. That file names the
forbidden word in its test title, in an explanatory comment, and in the regex
`not.toMatch(/unregistered|illegal|unlicen[sc]ed/i)` that proves the rendered
DOM never contains it.

By the rule as first written this was a true positive. It was also a scoping
error on my part: the stated scope was *"text a user can actually see"*, and a
test file does not produce user-facing text — it asserts about it. A test that
proves the word is absent is the opposite of an overclaim.

Two fixes were available: scatter `lang-ok` markers across three lines of the
test, or correct the scan's scope. The second is principled; the first would
have normalised the escape hatch on day one, which is how such hatches stop
meaning anything.

`_is_test_file()` now excludes any path under a `test`/`tests` directory, any
`*.test.*` or `*.spec.*` file, and `conftest.py`. Verified afterwards:

```
63 production files scanned
decision.py in scope      : True
ui.test.jsx excluded      : True
fixtures.js excluded      : True
injected violation caught : FAILED ...test_no_legal_status_claims[decision.py]
```

The exclusion did not weaken the guard — it still fails on a real violation in
production code, which is the only place it was ever meant to look.

**Worth noting:** the guard's first act was to catch a mistake in the very
change that introduced it. That is the correct behaviour for a scanner, and it
is also why `test_scan_covers_something` matters — had the exclusion been
written too broadly, that test would have caught the over-correction.

### Finding 0.4 — the committed lockfile was missing Chart.js, and CI hid it

Surfaced incidentally: running the frontend suite in a clean Linux container
required `npm install`, which rewrote `package-lock.json` — 35 insertions, 396
deletions. A lockfile that changes that much on a plain install is not a
lockfile.

What the diff removed was the **Recharts and redux dependency trees**
(`d3-shape`, `d3-scale`, `@reduxjs/toolkit`, `redux`, and the `@types/d3-*`
family). `package.json` has listed neither since the Chart.js migration
(ADR-012). The committed lockfile had never been regenerated.

The serious part is not the dead packages. It is what was *absent*:

```
$ npm ci
npm error `npm ci` can only install packages when your package.json and
npm error package-lock.json are in sync.
npm error Missing: chart.js@4.6.2 from lock file
npm error Missing: react-chartjs-2@5.3.1 from lock file
npm error Missing: @kurkle/color@0.6.6 from lock file
npm error exit=1
```

**Any clean, reproducible install of the frontend failed.** A judge or a new
teammate cloning the repository and running `npm ci` — the standard command for
exactly that situation — got a hard error, and the library the deck declares
was the one missing.

CI stayed green throughout because the workflow used `npm install`, which
reconciles a divergent lockfile silently. The workflow even carried a comment
acknowledging the debt and naming its exit condition: *"Switch to `npm ci` once
the lockfile has been regenerated and committed."*

**The win32 concern that caused the deferral did not materialise.** The reason
`npm ci` had been avoided was fear that regenerating the lockfile on a
non-Windows machine would drop `lightningcss-win32-x64-msvc`, breaking the
Windows development setup. Measured:

| | packages | chart.js | recharts | win32 entries |
|---|---|---|---|---|
| committed | 544 | absent | present | 12 |
| regenerated | 509 | present | absent | **12** |

All twelve Windows-only optional packages survive regeneration, because npm
records optional dependencies for every platform regardless of the host.

**Decision.** Commit the regenerated lockfile and switch CI to `npm ci`. The
second half is the part that matters: `npm install` is why a broken lockfile
could sit in the repository behind a green badge. `npm ci` fails loudly.

Verified before committing: `npm ci` succeeds against the regenerated lockfile
(442 packages, 5 s) and the frontend suite passes 17/17 on that tree.

**Theme.** This is Finding 0.2 again in a different artifact — a committed file
contradicting a documented claim, invisible because nothing cross-checked the
two. Section 2.4 described a model version that no longer existed;
`package-lock.json` described a charting library the project had stopped using.
Both were caught by asking an artifact to reproduce itself from scratch.

### Phase 0 gate

```
backend   collected  73 → 140   (70 → 137 passed, 3 skipped unchanged)
                               +63 per-file language checks (parametrised)
                                +1 language-scan coverage assertion
                                +3 documentation-consistency checks
frontend  collected  16 → 17    (+1: unmapped wording and DOM assertion)
          npm ci   FAILED → passes (442 packages); suite 17/17 on that tree
```

The three skips remain the PostGIS integration tests, which need
`TEST_DATABASE_URL`; they run in CI against a real `timescaledb-ha` container
and now print their skip reason locally (`addopts = -ra`).

All green. Proceeding to Phase 1.

**Carried forward.** Metric drift is now *detected* but still corrected by
hand. Phase 2 touches `validate_against_firms_type.py` to build the PR curve;
emitting a machine-readable metrics file at the same time, and checking the
document against it, is the natural place to close the loop properly.
