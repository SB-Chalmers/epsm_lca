# Verification

This page lists what the package checks cover, how to run them, and what they
do not establish.

## What the checks cover

- **Package tests** in `tests/`: whole-building and renovation assessment,
  Boverket factor lookup, energy profiles, external and retained-stock carbon,
  renovation cost, input validation and operation logging.
- **Docstring examples** in `src/epsm_lca`, run as doctests.
- **Worked notebooks** in `examples/`, run from fresh kernels by
  `scripts/run_examples.py`. Notebooks 6 and 7 run actual annual RC and
  EnergyPlus calculations rather than mocked energy outputs.
- **API documentation**, built with Sphinx with warnings treated as errors.
- **An independent recomputation**, kept in the `epsm` repository. It rebuilds
  each renovation pathway's climate impact and life-cycle cost from Data's raw
  source files without importing this package, and compares every carbon and
  cost column of `epsm.evaluate()` with it on the sample buildings. The page
  [How the climate and cost numbers were checked](https://github.com/SB-Chalmers/epsm/blob/dev/docs/lca-verification.md)
  describes the check, a cross-check of the product stage against LCAx, and
  what neither can show.

## Running the checks

From a checkout with Core and Data available:

```bash
python -m pip install '.[dev,examples,docs]'
python -m pytest tests --doctest-modules src/epsm_lca
ruff check src tests examples scripts
ruff format --check src tests examples scripts
python scripts/run_examples.py
python -m sphinx -b html -W --keep-going docs build/docs
```

## Where the checks run

- Pull requests into `dev` or `main` run the `ci` job described in
  [continuous integration](ci.md): the package tests on Python 3.13 against the
  sibling wheels of the current EPSM release.
- **Release verification** runs on request before a release. It builds and
  installs the actual wheels on Python 3.11 and 3.13, then runs lint, the tests
  and doctests, the notebooks and the documentation build. It needs read-only
  `EPSM_DATA_DEPLOY_KEY` and `EPSM_CORE_DEPLOY_KEY` secrets and fails clearly
  without them.
- The tested combination of EPSM package versions is recorded in EPSM's
  [`compatibility.json`](https://github.com/SB-Chalmers/epsm/blob/main/compatibility.json).
  Record those versions with any study.

## What the checks do not establish

- Passing checks show that the software runs and keeps its evidence for the
  named combination. They do not establish accuracy against measured buildings.
- The climate scope is the declared renovation work and the supplied energy.
  Replacements are counted only for work with a sourced service life, and
  final demolition is not assessed.
- The worked examples use Boverket material values. Their carrier climate
  factors and window removal factors are labelled assumptions.
- The [engine comparison](engine-comparison.md) is a dated record for older
  package versions. Core height rules and RC behaviour have changed since, so its
  numbers are not results for the current combination.
