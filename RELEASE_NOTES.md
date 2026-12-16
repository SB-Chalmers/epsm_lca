# 0.6.0 (unreleased)

**Changed result.** Carbon payback counts replacements whenever the total does:
`payback_with_replacements` now follows `include_replacements` when it is left
out. Each replacement is carbon spent in its year, net of what the baseline
would have replaced anyway, and payback is the time from which the energy
savings have covered the renovation and every replacement so far. Payback gets
longer for work that is replaced within the period, and can become `None`.
Totals do not change. Pass `payback_with_replacements=False` for the old rule.
Saved settings keep the choice they were saved with. (#133)

`epsm_lca.use_stage.assess_use_stage` counts B1 in-use emissions, B2 maintenance,
B3 repair and B5 refurbishment from sourced declarations per renovation measure
(carbon and cost per quantity driver, yearly or every N years, while the measure is in
place), and B7 water use per building state. It starts from epsm_data's sourced
use-stage values (data#189), which callers can replace; undeclared measures are
reported as missing. (#50, #51)

The climate and cost arithmetic was checked against a recomputation that does
not use this package: on the sample buildings every carbon and cost column
agrees to rounding error. No code changed. The check runs in the `epsm`
repository's tests, and the [verification page](docs/verification.md) links to
its description. (#131)

`assess_biogenic(building, catalogue=)` reports biogenic carbon on its own line,
never added to the GWP-GHG totals: per step, the uptake of what is installed
(negative) and the release of what is removed (positive), in kg CO2, from
Boverket's biogenic carbon content times 44/12. `BiogenicResult` has the same
`table()`, `summary()`, `export()` and `to_dataframe()` as the other results.
(#47)

Module D, reuse and recycling credits, can be reported beside the A to C totals
(#48). Add `"D"` to `AssessmentSettings.material_modules` and give removed materials
a `D` factor. Renovation steps and `RenovationResult.table()` then have
`module_d_kgco2e`, `LCAResult` has `module_d_gwp_kgco2e` and `EndOfLifeResult` has
`module_d_kgco2e`. None of these is added to any total, and a missing D factor
leaves only module D unknown. Saved results without module D are unchanged. See
[How the calculation works](docs/calculation.md).

`epsm_lca.impacts.assess_indicators` assesses EN 15804+A2 indicators beyond
climate (ODP, AP, EP, POCP, ADP, WDP, primary energy use and others) on the same
steps as the climate result. Factors come from the EPD values Data saves on this
machine, or are passed in. Materials and carriers whose source gives climate values
only, such as Boverket's, are reported as missing, never as zero. (#49)

`CostSettings` prints as one short line: how many estimates and carrier prices it
holds, the currency, the period and the discount rate, and the next step. It used
to print every estimate. (#113)

`EndOfLifeResult.plot()` draws the known end-of-life impact per module, C1 to C4, and
labels a module with no known value, so the result has the same `table()`, `plot()`,
`export()` and `to_dataframe()` as the other results. (#111)

Data no longer ships EPD values; they are fetched once with
`epsm-catalogue --epd-fetch all`. Until then loose glass wool and the low-flow
fittings use Data's public fallback values, named in each factor's source. The
guide and the catalogue how-to say so. (#102, #105)

`CostSettings(removal_prices=...)` prices the work of taking out existing
equipment that a stage removes, by product ID. The amount is part of the stage's
investment (labour) and is given on its own as `StageCost.removal`. (#96)

`CostSettings.from_catalogue(renovations, cost_model=)` and
`check_catalogue(..., cost_model=)` price every measure that has no whole
catalogue price from Data's public cost-centre model. A new how-to page,
`docs/catalogue-prices-and-end-of-life.md`, and notebook 08 work through the
catalogue check, the price model, one price year and end of life on one
building. (#94, #95)

The package is ready for PyPI: the version is written in `pyproject.toml`, the
metadata names authors, keywords and classifiers, and a `v*` tag builds the
distributions and publishes them through trusted publishing. The citation file
names Somanath and Hollberg. (#56, #53)

`assess_end_of_life(building, settings)` gives the end of life (C1 to C4) of
everything still in place, after all steps or after one of them, reported on
its own: total, impact per module, one row per material and the share of the
mass that has factors. (#46)

`check_catalogue(building, renovations)` tries every measure and ready-made
package of a renovation catalogue on one building and lists what each lacks
for a climate and a cost total: climate factors, service lives, prices and
unpriced scope, with `table()`, `gaps(kind)`, `summary()` and `export()`. (#89)

`CostSettings.from_catalogue(renovations, price_year=)` moves every catalogue
estimate to one price year, each cost item with the price index of its own cost
centre from `epsm_data.lifecycle`; `price_growth=` states the trend after the
last published year. Cost results accept Data's cost categories `plant` and
`transport`. (#86)

## Renamed or removed

The top level of `epsm_lca` is now a short list: `assess`, `assess_renovation`,
`assess_renovation_cost`, `assess_pathway`, `assess_end_of_life`, `check_catalogue`,
`AssessmentSettings`, `CostSettings`, `AnnualEnergy`, `ExistingComponents`, `LCAResult`,
`RenovationResult`, `RenovationCostResult`, `PathwayResult`, `EndOfLifeResult` and
`CatalogueCheck`. The other names are imported from
their modules. The objects are the same; only the import line changes. There
are no deprecated aliases. (#79)

| Old name | Replacement |
| --- | --- |
| `epsm_lca.ComponentPrice`, `epsm_lca.OperatingCost`, `epsm_lca.StageCost`, `epsm_lca.ReplacementCost` | `epsm_lca.cost.<name>` |
| `epsm_lca.FactorProfile`, `epsm_lca.FactorTrajectory` | `epsm_lca.profiles.<name>` |
| `epsm_lca.StageResult` | `epsm_lca.renovation_result.StageResult` |
| `epsm_lca.PathwayRow` | `epsm_lca.pathway.PathwayRow` |
| `epsm_lca.ServiceLife` | `epsm_lca.replacement.ServiceLife` |
| `epsm_lca.export_credit` | `epsm_lca.assessment.export_credit` |

## Other changes

Renovation steps that remove or replace a part now get a climate total: the
end-of-life modules C1 to C4, which Boverket's database lacks, are read from
Data's public end-of-life factors (`epsm_data.lifecycle`) when the installed
Data has them. `AssessmentSettings.from_building(..., end_of_life=)` takes your
own table, or `False` for none. A product declaration that gives A5 as one
number is counted where A5.1 is asked. (#83)

Carbon, cost and pathway results share one shape: `table()`, `to_dataframe()`,
`plot()` and `export(path)` to `.csv`, `.xlsx` or `.json`. Their printed form
suggests the next step. A new `tables` extra installs pandas and openpyxl. (#52)

Data's carrier scenarios (constant and the four Energimyndigheten long-term
scenarios) are checked end to end through B6 and operating cost, and the guide
names them. (#44)

Cost results have `table()`, one record per row with the parts of global cost,
and `plot()`, a stacked bar of investment, energy and replacement present values
with the residual value and the global cost marked. `PathwayResult.plot("carbon"
or "cost")` draws either side. (#71)

`assess_pathway(building, settings, cost_settings, energy=)` gives carbon and
cost in one call: one row per step with its year, carbon by module group,
investment, global cost and paybacks. Every part of a row is marked covered,
excluded or incomplete with its reasons, and unknown values stay `None`. Carbon
and cost settings on a different basis are refused. Step results gain
`requirements_by_part`. Existing components take their age from Core's
`Building.construction_year` when the settings give none. (#64, #65)

Existing components can be replaced within the period (B4 of the baseline).
`ExistingComponents` holds service lives by component kind, the construction
year, any declared renewals and the assumption for components older than their
life. Pass it as `existing=` to `AssessmentSettings` and `CostSettings`; costs
also take `existing_prices` with a `ComponentPrice` per kind. A component is
replaced until a renovation step removes it, so a package that replaces old
windows is credited with the replacement it avoids. Unknown kinds, lives, ages
or prices are reported as incomplete. `ExistingComponents.from_data` reads
Data's service-life dataset and `FactorTrajectory.from_scenario` its carrier
scenarios. (#43, #44)

Staged packages: renovation steps can have calendar years. Set `start_year` in
`AssessmentSettings` and `CostSettings`, and give each step its year with Core's
`renovate(..., year=)` or with `stage_years` in the settings. A row is then the
pathway through that step. Energy (B6) and operating cost switch state in each
step year, step cost is discounted from its year, and replacements and residual
values are counted from each installation year, only while the work is in the
building. Carbon and cost paybacks count later steps in their year. Step
results gain `year` and `offset_years`, and stage costs gain `year`,
`offset_years` and `present_value`. Steps without years behave as before.
`cost_basis()` and `check_basis()` now cover the start year and step years. (#42)

Installations counted per kW of rated capacity, such as heat pumps, keep that basis:
quantity records and stage groups carry `capacity_kw`, and a material factor stated per
`kW` is applied to it. A missing capacity is reported as incomplete, never zero. Needs
Core's `capacity_kw` inventory field (SB-Chalmers/epsm_core#153); stating a kW factor
needs the epsm_data release that allows the unit. (#62)

# LCA 0.5.0 — factor coverage, sensitivity and residual value (13 November 2026)

`report.coverage()` says, per step and material module, how many occurrences
and how much known mass have a factor, and splits each step's known material,
replacement and energy impacts by source kind: EPD, declared reference, proxy,
Boverket generic or other. `report.sensitivity(fraction=0.25)` ranks materials
and energy carriers by how far a ±25 % change in their factors moves each step's
savings or total; impacts are linear in factors, so nothing is recomputed.

With replacements counted, each measure's last purchase keeps a straight-line
residual value at the end of the period (EN 15459), discounted from that year.
`ReplacementCost` lists it per measure, `global_cost` subtracts it, and the
summary adds `residual_value_by_step`. Saved cost results gain the two fields.

The actual-renovation example builds `RCSettings` with explicit airflow and ground
choices for RC 0.12.0, whose default model is ISO 52016-1, instead of the
deprecated `from_policy` profile.

# LCA 0.4.0 — payback, discounting and replacements (30 October 2026)

Renovation reports give each step its renovation carbon, carbon payback in years
and, with a declared reference area, totals per m² and per m² and year.
`AssessmentSettings.from_building` uses Core's conditioned floor area unless one
is supplied. Cost results report undiscounted payback per step. Renovation reports
move to format 2 and older reports are not read; format 1 settings still load.

`CostSettings` takes a real `discount_rate` and `price_escalation`. Operating
costs report a present value, and cost results give global cost per state and
discounted payback per step. Both rates default to 0, which keeps today's totals.

`FactorTrajectory` gives carrier carbon factors and energy prices one profile per
year of the period, for decarbonising grids and price scenarios. B6, module D,
operating cost, present values and paybacks follow it year by year.

With `include_replacements=True`, renovation work whose `ServiceLife` ends within
the period is replaced `ceil(period / life) − 1` times: module B4 repeats its
installation and removal modules, and the cost result buys the measure again,
discounted. Service lives come from the renovation catalogue or are supplied per
measure. Replacement carbon requires Core 0.9.1, which records the installing
measure per occurrence; with Core 0.9.0 the report states that requirement
instead of a B4 total. Replacement cost works with either.

# LCA 0.3.0 — renovation cost and time-varying energy (29 October 2026)

`assess_renovation_cost` prices renovation stages from the catalogue's cost
estimates and supplied energy. Carrier carbon factors and prices accept constant,
weekday/weekend, monthly or 8760-hour `FactorProfile`s. `AnnualEnergy.from_delivered`
takes Core's delivered energy with exports; `export_credit` reports module D
outside the totals. External `CarbonReference` declarations are read beside
Boverket factors for materials, windows and installed products. Requires Data 0.7.0
(the renovation catalogue and `epsm_data.contract`) and Core 0.9.0.

# Release 0.2.0 — 15 October 2026

Assessment and renovation operation context, completion status/counts, durations and report persistence.

Libraries emit through Python's standard logging without configuring output.
Instrumented operations accept optional keyword-only `log_context`; identifiers
stay separate from scientific inputs, saved models and cache keys. INFO shows
major stages; DEBUG adds decisions and timing. Standalone commands support
`--log-level`, including `OFF`, where the package provides a command.

The EPSM application configures the combined stderr and optional DEBUG JSONL
output with `configure_logging`; `enabled=False` disables both destinations.
Existing callers and supported older collaborator signatures remain supported.
No new mandatory dependency is introduced by the logging implementation.

The coordinated release was requested for manual review and local validation
because GitHub refused to start several hosted jobs due to account billing.
Hosted checks that did not run are not counted as passes. See the
[coordinated verification record](https://github.com/SB-Chalmers/epsm_development/blob/main/docs/logging-verification.md)
for exact tested revisions, executed checks and remaining limitations.
