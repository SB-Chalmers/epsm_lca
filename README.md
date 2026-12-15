# EPSM LCA

<!-- EPSM introduction: Pocket CAD -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/welcome/epsm_lca-dark.png">
  <img src="docs/assets/welcome/epsm_lca.png" width="160" height="160" alt="EPSM LCA — One assessed material block inside a lifecycle loop; the active face identifies the assessed element.">
</picture>

Follow the climate impact of a building and its renovation steps. EPSM LCA
combines material quantities, supplied annual energy and sourced climate factors
to report impacts in kg CO₂e. Inspect each contribution, compare alternatives
and see where information is still missing.

**[Explore the EPSM platform →](https://github.com/SB-Chalmers/epsm/blob/main/docs/platform.md)**
<!-- /EPSM introduction -->

[![CI](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?logo=githubactions&logoColor=white)](https://github.com/SB-Chalmers/epsm_lca/actions/workflows/ci.yml) [![Releases](https://img.shields.io/badge/releases-GitHub-181717?logo=github&logoColor=white)](https://github.com/SB-Chalmers/epsm_lca/releases) [![Issues](https://img.shields.io/badge/issues-GitHub-181717?logo=github&logoColor=white)](https://github.com/SB-Chalmers/epsm_lca/issues)

**Status:** in development on `dev` for the December 2026 EPSM release. Install from
source until the package is on PyPI.

## What this package owns

EPSM LCA assesses the climate impact (kg CO₂e) and the cost of a building and of
its renovation steps, and says which parts of each result are covered, excluded
or incomplete. It never loads catalogues, changes buildings or runs an energy
model.

| Package | Owns |
| --- | --- |
| [epsm_core](https://github.com/SB-Chalmers/epsm_core) | The `Building`, its renovation steps and the quantities installed and removed |
| [epsm_data](https://github.com/SB-Chalmers/epsm_data) | Climate factors, renovation measures and prices, carrier scenarios, service lives |
| [epsm](https://github.com/SB-Chalmers/epsm) | `Building.evaluate()` and `Portfolio.evaluate()`, which call this package for you |

## Project information

| Item | Value |
| --- | --- |
| Distribution / installation name | `epsm_lca` |
| Python import | `epsm_lca` |
| Version source | `pyproject.toml`, kept equal to `src/epsm_lca/_version.py` by a test |
| Maintainer / team | EPSM team, Chalmers University of Technology |
| Contact / issue tracker | <https://github.com/SB-Chalmers/epsm_lca/issues> |
| License / copyright | MIT; see [LICENSE](LICENSE). Copyright 2026 EPSM Development contributors. |
| Research attribution | Swedish Energy Agency project P2024-04053 |
| Citation | [CITATION.cff](CITATION.cff) |
| Python requirement | 3.11 or newer |

## License

[MIT](LICENSE). Boverket and other source-data terms remain attached to their
records in `epsm_data`; the software license does not replace them. This
package bundles no source data.

## Install

Until the package is on PyPI, install from source. Access to the EPSM dependency
repositories is required.

```sh
git clone https://github.com/SB-Chalmers/epsm_lca.git
cd epsm_lca
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install "epsm_data @ git+https://github.com/SB-Chalmers/epsm_data.git@main"
python -m pip install "epsm_core @ git+https://github.com/SB-Chalmers/epsm_core.git@main"
python -m pip install -e .
```

| Feature | Extra | External prerequisite |
| --- | --- | --- |
| Assessment, tables, CSV and JSON export | none | none |
| Figures | `plot` | none |
| pandas data frames and Excel export | `tables` | none |
| Worked notebooks | `examples` | none |
| Notebooks 6 and 7 with calculated energy | `integration` | EnergyPlus 24.2 for notebook 7 |

## First useful example

```python
from epsm_core import Building
from epsm_lca import AssessmentSettings, assess_renovation

building = Building(preset="illustrative-reference")
report = assess_renovation(building, AssessmentSettings(30, include_energy=False))
print(report.table())
```

This assesses the materials of a preset building over 30 years without an
energy model. For a renovation study, supply the renovation steps, climate
factors and annual energy; the [worked examples](examples/README.md) show the
complete inputs in seven notebooks.

## Public API

| Call | Gives |
| --- | --- |
| `assess_renovation(building, settings, energy=)` | `RenovationResult`: carbon per step by life-cycle module |
| `assess_renovation_cost(building, cost_settings, energy=)` | `RenovationCostResult`: investment, energy, replacements, global cost |
| `assess_pathway(building, settings, cost_settings, energy=)` | `PathwayResult`: carbon and cost per step on one basis, with coverage |
| `assess(building, settings)` | `LCAResult`: one building without renovation steps |

Results share `table()`, `to_dataframe()`, `plot()` and `export(path)`. Unknown
values are `None` with a stated reason, never zero. Only `export()` and
`RenovationResult.save()` write files.

- [Guide](docs/guide.md)
- [How to check a catalogue, price it in one year and count end of life](docs/catalogue-prices-and-end-of-life.md)
- [Calculation rules](docs/calculation.md)
- [Energy factors and prices](docs/energy-factors.md)
- [Migration notes](docs/migration.md)

## Inputs and retained outputs

Inputs are a Core `Building` with its recorded renovation steps, settings with
sourced factors per kg, m², item or kWh, and annual delivered energy in kWh per
carrier. Impacts are in kg CO₂e and costs in the currency of the prices,
normally SEK. Nothing is written unless you call `export()` or `save()`; saved
reports record the settings, sources and package version that produced them.

## Development and checks

```sh
python -m pip install '.[dev,plot,examples,docs]'
python -m pytest tests --doctest-modules src/epsm_lca
ruff check src tests
python scripts/run_examples.py
python -m sphinx -b html -W docs build/docs
```

Pull requests run the tests against the released Core and Data wheels, build
the wheel and run the example above from a clean install of it.

## Validation and limitations

[Verification](docs/verification.md) lists what the checks cover and what they
do not establish. End-of-life modules C1 to C4 for the whole building are not
assessed yet. Bundled prices are public example costs, not quotes.

## Contributing and API changes

### Branches

`main` holds stable releases. `dev` is where new development comes together.
Start feature branches from `dev` and open a pull request back to `dev` with
tests, documentation and a release note. See [CONTRIBUTING.md](CONTRIBUTING.md).

Researchers outside the core team: see
[Contributing as an outside researcher](https://github.com/SB-Chalmers/epsm_development/blob/main/docs/contributing-for-researchers.md).

## How to cite

If you use EPSM LCA in research, please cite the version you used. GitHub's
"Cite this repository" button gives the reference from [CITATION.cff](CITATION.cff).

## People and support

Developed at Chalmers University of Technology as part of the EPSM research platform.

**Funding**: Swedish Energy Agency (Project ID: P2024-04053)

**Partners**:

- Lindholmen Science Park AB
- Sinom AB
- Stiftelsen Chalmers Industriteknik

**Team**:

- **Lead Developer**: Sanjay Somanath
- **Principal Investigator**: Alexander Hollberg
- **Contributors**: Yinan Yu, Dag Wästberg

<p align="center">
  <img src="docs/assets/welcome/logos.png" width="100%" alt="Chalmers University of Technology, Chalmers Industriteknik, Sinom, Lindholmen Science Park and Swedish Energy Agency logos">
</p>
