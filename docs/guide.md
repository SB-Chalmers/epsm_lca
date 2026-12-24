# epsm_lca guide

Run commands from the repository root unless stated otherwise.

Calculate the climate impact of a building renovation, one step at a time.
Start with an `epsm_core.Building`, assign constructions from `epsm_data`, and
apply your renovation choices. LCA uses the recorded changes and your supplied
annual energy. It does not run an energy simulation.

The report shows the baseline and every renovation step: materials added and
removed, their impacts, material impact so far, energy impact, total impact and
savings compared with the baseline. Results are in **kg CO₂e**: climate impact
expressed as an equivalent mass of carbon dioxide.

**Version:** 0.6.0. Python 3.11 or newer. This is a climate assessment
of declared work and supplied energy, not a claim of complete building
certification. Replacements within the period are counted when you ask for them,
and renovation steps can be given calendar years. Final demolition is not
assessed.

## Install and start

Install alongside Core 0.9.0+ and Data 0.7.0+. These dependencies currently live in
private EPSM repositories; install their tested wheels first if they are not
available from your package index.

```sh
python -m pip install '.[examples]'
```

Start with the [five worked notebooks](../examples/README.md). They need no engine,
database or network once the packages are installed. They include embodied
(material) and operational (energy) impacts, with answers you can check by hand.

This short example explicitly selects Core’s illustrative building preset. Its
geometry, services and use assumptions are teaching inputs; replace them with
your own building information for a study.

```python
from epsm_core import Building
from epsm_data.catalogue import reference_construction_set
from epsm_lca import AssessmentSettings, assess_renovation

baseline = Building(
    preset="illustrative-reference",
    construction_set=reference_construction_set(),
)
settings = AssessmentSettings(30, include_energy=False)
report = assess_renovation(baseline, settings)
print(report.table())
```

For your actual renovations:

```python
# windows and insulation are resolved renovation definitions from Data.
step_1 = baseline.renovate(windows)
step_2 = step_1.renovate(insulation)
report = assess_renovation(step_2, settings, energy=energy_by_step)
```

The second snippet shows the call shape; the notebooks provide the complete
window, insulation, factor and energy definitions. Set `include_energy=True`
when passing energy. To apply both changes together, use
`baseline.renovate(windows, insulation)` instead.

## Material impacts and removed quantities

By default, original materials are retained without charging again for their
original production. New work counts production, transport and installation;
removed materials count removal, transport, treatment and disposal. Select
`baseline="include"` if you also want original construction counted once.

`AssessmentSettings` selects the stages covered by the calculation. The default
selection is A1A3, A4, A5 and C1–C4. Each selected stage needs a factor for the
materials that actually pass through it. Factors come from Data's
`EnvironmentalFactor` records, in kg CO₂e per kg, m², m³ or item.

Inspect quantities separately from their impacts:

```python
report.stages[0].removed_quantities
report.quantities(action="removed", step=1, by_material=True)
report.quantities(action="added", by_material=True)
```

All available mass, volume, area and counts remain available even if an impact
factor is missing. Unknown quantities remain `None`, including when grouped.
Replacing the same windows twice counts two installations and two removals.

## Use Boverket values already held by Data

You do not need to re-enter Boverket Klimatdatabas values. Load your Data
catalogue explicitly, then use:

```python
settings = AssessmentSettings.from_building(
    step_2,
    period_years=30,
    catalogue=catalogue,
    production="conservative",  # Or "typical"; the choice is recorded.
    carrier_factors=carrier_factors,
)
```

This collects known factors throughout the renovation history, including removed
products. Material values already attached to Data materials also work without a
catalogue argument. Whole windows use their Boverket resource and its explicit
kg/m² conversion. Their unknown physical mass remains unknown.

Boverket's **A5.1 covers installation waste**, not the entire A5 stage. This helper
therefore selects A1A3, A4, A5.1 and C1–C4; it does not silently claim complete A5
coverage. The source, chosen production column and conversion remain recorded.
The bundled GWP-GHG AR4 values are used as supplied, without biogenic carbon;
`assess_biogenic` reports that on its own line (see below).
A product declaration that gives construction (A5) as one number is counted in
full where A5.1 is asked, and its source says so.

Boverket's database has no end-of-life values (C1–C4). They come from
`epsm_data.lifecycle.load_end_of_life_factors()`: waste processing and disposal
from the Finnish emissions database CO2data, with removal and transport as stated
assumptions. Each factor's source names the record and whether it is sourced or
assumed. A value that the material's own reference declares is kept. To use
your own values, or none, pass them:

```python
from epsm_data.lifecycle import load_end_of_life_factors

settings = AssessmentSettings.from_building(
    renovated, period_years=50, catalogue=catalogue,
    end_of_life=load_end_of_life_factors("my_end_of_life.json"),  # or False for none
)
```

Without these factors, a step that removes a part reports the missing C modules
and stays incomplete. Operating-energy factors still need your declared sources.
Add them through `carrier_factors`; `material_factors` overrides any material.

[Notebook 5](../examples/05_use_catalogue_and_boverket.ipynb) demonstrates the actual
catalogue values and deliberately shows where broader coverage remains incomplete.

A few catalogue values come from product declarations (EPDs), which Data may
not redistribute: it ships the EPD's identifier and link, not the number. Fetch
them once on your machine with `epsm-catalogue --epd-fetch all`. Until then
loose glass wool and the low-flow fittings use a public fallback value, named
as such in the factor's source, so results stay complete. Data's
`docs/sources.md` lists the fallbacks and describes the command;
`Catalogue.unresolved_epds` lists what is still open.

## Operational impacts

Supply annual delivered energy, not thermal demand. Keep heating carriers and
fan electricity separate when your source provides separate totals. State which
uses are included and where the numbers came from:

```python
from epsm_lca import AnnualEnergy

energy_by_step = {
    0: AnnualEnergy.for_building(
        baseline, delivered_by_carrier={"electricity": 10000},
        source="Teaching assumption; replace with measured or simulated totals",
    ),
    1: AnnualEnergy.for_building(
        step_1, delivered_by_carrier={"electricity": 9000},
        source="Teaching assumption; replace with measured or simulated totals",
    ),
    2: AnnualEnergy.for_building(
        step_2, delivered_by_carrier={"electricity": 8000},
        source="Teaching assumption; replace with measured or simulated totals",
    ),
}
```

Step 0 is the baseline. Each energy record is tied to the building state it
belongs to. The default covered uses are space heating and ventilation fans;
supply a different matching `boundary` and `energy_boundary` for other declared
uses. A carrier factor is in kg CO₂e/kWh and has the B6 stage label.

For every row, energy impact is annual kWh × years × the carrier's climate factor.
Total impact is **materials so far + this row's energy impact**. Savings is
**baseline total − this row's total**; positive means a reduction. Energy impacts
from different rows are comparisons and are never added together.

The teaching examples use a 0.1 kg CO₂e/kWh factor and 30 years. Baseline energy
is 30,000 kg CO₂e. After windows, total impact is 27,220 and savings are 2,780.
After insulation, total impact is 24,500 and savings are 5,500. Those energy
values are assumptions, not predicted energy savings. Substitute annual totals
from your measurement or simulation, and a sourced factor, for research use.

## Payback and per-area results

Each `report.table()` row also reports:

- `renovation_kgco2e`: material impact so far minus the baseline's.
- `annual_energy_saving_kgco2e`: the baseline's energy impact minus this row's,
  divided by the period.
- `carbon_payback_years`: renovation carbon ÷ annual energy saving. It is `None`
  when energy is excluded or unknown, or when the row does not save energy.
- `total_kgco2e_per_m2` and `total_kgco2e_per_m2_year`, when the settings have a
  reference area.

In the teaching example, windows add 220 kg CO₂e and save 100 kg a year, so they
pay back in 2.2 years; both steps add 500 kg and save 200 kg a year: 2.5 years.

Set `reference_area_m2` with a `reference_area_basis` that says what the area is,
for example `"Atemp"`. `AssessmentSettings.from_building` uses Core's conditioned
floor area, labelled as such, unless you pass your own. One area is used for every
row. `assess_renovation_cost(...).simple_payback_years(step)` gives the matching
undiscounted cost payback: stage costs through that step ÷ the annual operating
cost saving against the baseline.

## Discounted cost

`CostSettings(discount_rate=..., price_escalation=...)` takes real annual rates
(0.03 is 3 %). Investments are made at the start of year 1. Operating cost in year
*t* is multiplied by (1 + escalation)ᵗ ÷ (1 + rate)ᵗ, and a partial last year
counts for its share. Both rates are 0 by default, so present values equal the
undiscounted period totals.

- `operating[i].present_value`: the state's operating cost over the period.
- `global_cost(step)`: stage costs through the step plus that state's operating
  present value; step 0 is the baseline. With replacements counted, it adds
  their present value and subtracts the residual value of work still in use at
  the end of the period. The lowest global cost is the cost-optimal state over
  the period (EN 15459).
- `discounted_payback_years(step)`: when discounted savings repay the stage
  costs, interpolated within the year. `None` if they never do.

`cost.table()` gives one record per row with what global cost is made of:
the investment and its present value, the energy cost per year and its present
value, the replacement present value, the residual value, the global cost and
both paybacks, plus what is missing. `cost.plot()` draws the same as stacked
bars, with the residual value below zero and a marker at the global cost.
`assess_pathway(...).plot("cost")` does the same from the combined result.

## Replacements within the period (B4)

Set `include_replacements=True` and give each renovation measure a sourced
`ServiceLife`, keyed by catalogue candidate ID or measure ID.
`AssessmentSettings.from_building(..., renovations=catalogue)` supplies the
catalogue's `service_life_years` for the measures on the building, and
`CostSettings.from_catalogue` does the same for costs.

```python
from epsm_lca.replacement import ServiceLife

settings = AssessmentSettings(
    30,
    include_replacements=True,
    service_lives={"windows": ServiceLife(20, "Your source")},
)
```

Work whose life ends within the period is replaced `ceil(period / life) − 1`
times. Each step reports `replacement_kgco2e`, included in its total; B4
contributions carry the replacement `year` and the `replaced_module`. On the cost
side, `replacements` lists each measure bought again at its stage price,
discounted to its year, and `global_cost` includes it. Each measure also has a
residual line: the share of its last purchase whose life runs past the period,
valued straight-line and discounted from the period's end (EN 15459). A measure
with a 50-year life over a 40-year period keeps 20 % of its price; over 60 years
it is bought again at year 50 and keeps 80 % of that purchase. `global_cost`
subtracts `residual_value`, so long-lived measures are no longer charged for
life they have not used. Existing baseline components are replaced only when
you describe them; see the next section. Replacements need an `epsm_core` that records which measure installed each
material.

When replacements are counted, carbon payback counts them too. Each replacement
is carbon spent in its year, and `carbon_payback_years` is the time from which
the energy savings have covered the renovation and every replacement so far. It
is `None` when they have not by the end of the period. This is the same basis
as `global_cost`. Set `payback_with_replacements=False` for a payback on the
initial renovation carbon only.

To keep LCA and LCC on the same period and replacements, build the cost
settings from the assessment settings and check them:

```python
cost = CostSettings.from_catalogue(catalogue, **settings.cost_basis())
assert cost.check_basis(settings) == []
```

## Replacing what the building already has

Windows from 1975 will be replaced during a 50-year period whether or not you
renovate. To count that in the baseline and in every package, describe the
existing components:

```python
from epsm_lca import ExistingComponents
from epsm_lca.cost import ComponentPrice
from epsm_lca.replacement import ServiceLife

existing = ExistingComponents(
    {"window": ServiceLife(40, "Your source")},
    construction_year=1975,
    installed={"window": 1998},          # optional: a known later renewal
)
settings = AssessmentSettings.from_building(
    building, period_years=50, start_year=2027,
    include_replacements=True, existing=existing, catalogue=catalogue,
)
```

When Core records the building's `construction_year`, you can leave it out
here; a year given in `ExistingComponents` takes precedence.

Service lives are by component kind. Windows are recognised as `window`.
Layered materials count as `structure`, which lasts as long as the building,
unless you name them with `components=`, for example
`{"ROOF:<material id>": "roof_covering"}`. Keys can be an occurrence ID,
`"<role>:<material id>"`, a material ID or a role. Equipment and other
installations have no default and must be named.

A component is replaced when its life ends, counted from the construction year
or its declared renewal, until the period ends or a renovation step removes it.
For a component already older than its life you choose the assumption:
`overdue="on_schedule"` (the default) assumes it was replaced on time in the
past, and `overdue="at_start"` assumes it never was and is replaced as the
period starts. Each B4 contribution records the component, its installation
year and that assumption.

Nothing is filled in. A missing kind, service life, construction year or start
year leaves the row's B4 incomplete and says which one is missing.

Data's lifecycle dataset can supply the lives, and its carrier scenarios the
yearly factors and prices:

```python
from epsm_data.lifecycle import load_carrier_scenarios, load_service_lives
from epsm_lca.profiles import FactorTrajectory

existing = ExistingComponents.from_data(load_service_lives(), construction_year=1975)
grid = load_carrier_scenarios().get("electricity", "climate_factor", "constant")
factor = FactorTrajectory.from_scenario(grid, start_year=2027, period_years=50)
```

`"constant"` holds today's factor for the whole period. Data also carries the four
Energimyndigheten long-term scenarios for electricity and district heating, for example
`"lokal_miljohansyn"`, in which the factor falls year by year;
`load_carrier_scenarios().names("electricity", "climate_factor")` lists them. Prices
have a `"constant"` scenario only, in `SEK/kWh`, read the same way with `"price"` in
place of `"climate_factor"` and passed as `CostSettings(carrier_prices=...)`. A scenario
that does not cover the period raises an error and is never extended here.

Component kinds without a value in the dataset yet are listed in
`existing.unsourced` and reported as missing if the building has them.

For costs, pass the same `existing` (it is part of `cost_basis()`) and a price
per kind:

```python
cost = CostSettings.from_catalogue(
    catalogue, **settings.cost_basis(),
    existing_prices={"window": ComponentPrice(6500.0, "m2", "Your source")},
)
```

A kind without a price leaves the replacement cost and the global cost
incomplete. `check_basis` reports when carbon and cost describe the existing
components differently.

### Pricing the removal of existing equipment

A stage that takes out equipment, such as the boiler a heat pump replaces or the
exhaust fan an air handling unit replaces, can pay for that work. Give a price per
product ID of the removed installation, per unit of its quantity:

```python
cost = CostSettings.from_catalogue(
    catalogue, **settings.cost_basis(),
    removal_prices={"fan.exhaust_300": ComponentPrice(900.0, "item", "Your source")},
)
```

The amount joins the stage's investment as labour, is discounted with the stage and
is reported as `StageCost.removal`; its lines read "Remove ..." and are marked
`removal`. State the prices in the settings' currency and at the price year of the
estimates: `price_year=` does not move them. Removed equipment without an entry adds
nothing and leaves no gap, because removing a window or a layer is already part of
the work that replaces it. `epsm_data`'s cost model has removal prices for heat
generators and ventilation units (`load_cost_model().removal_cost(...)`).

## Maintenance, repair, refurbishment, in-use emissions and water (B1, B2, B3, B5, B7)

`epsm_lca.use_stage.assess_use_stage` counts the rest of the use stage beside
replacement (B4) and energy (B6). B1 in-use emissions, B2 maintenance, B3 repair and
B5 refurbishment are declared per catalogue candidate (or measure) as carbon and cost
per unit of one of the measure's quantity drivers, each year or every so many years:

```python
from epsm_lca.use_stage import UseStageActivity, WaterFactor, assess_use_stage

activities = {
    "replace_window.u_0_90": (
        UseStageActivity("B2", "window_area_m2", 0.5, 20.0, source="...",
                    description="Repaint frames"),
    ),
    "insulate_wall.stone_wool_200": (
        UseStageActivity("B5", "element_area_m2", 2.0, 100.0, interval_years=15,
                    source="..."),
    ),
    "seal_envelope.renovated_joints": (),   # declared: nothing to count
}
use = assess_use_stage(renovated, settings, activities,
                       water={0: 1200.0, 1: 900.0},          # m3 a year per state
                       water_factor=WaterFactor(0.2, 45.0, "..."),
                       discount_rate=0.03, currency="SEK")
use.table()          # B1..B7 kg CO2e, cost and present value per step
use.contributions(1) # every counted year or event, with its source
```

An activity counts while its measure is in the building: from the year of the step
that installs it until a later step removes everything it installed, or the end of the
period. A yearly activity counts each year in place, prorated for part years; one with
`interval_years` counts each time it falls due, but not when the period ends or the
measure is removed (as for B4). B7 is each state's annual water use while that state is
in use, times the water factor. Carbon is not discounted; `present_value` escalates and
discounts cost each year as `assess_renovation_cost` does.

Nothing is assumed. A measure missing from `activities` is listed in the requirements
(declare `()` for a measure with none), and an activity without a carbon or cost value
leaves that total unknown while the other is still given.

By default the declarations start from epsm_data's sourced use-stage values
(`epsm_data.lifecycle.load_use_stage()`): the air-to-water heat pump's yearly service
cost from the Danish Energy Agency's technology data, insulation, sealing and low-flow
fittings declared as needing no care (an EPSM assumption), and a water price of
46.41 SEK/m³ from Svenskt Vatten's tariff statistics. Windows, ventilation, PV and the
carbon of water have no public source yet, so they show as missing until you declare
them. What you pass replaces Data's entry for the same candidate, and
`defaults=False` uses only what you pass.

## End of life of what is still in place

A renovation result counts the end of life (C1–C4) of the parts a step removes.
What is still in the building afterwards is counted separately, and never added
to a renovation total:

```python
from epsm_lca import assess_end_of_life

end = assess_end_of_life(renovated, settings)        # after all steps
end.summary()      # total, impact per module, share of the mass that is covered
end.table()        # one row per material, with what is missing
assess_end_of_life(renovated, settings, after_stage=1)   # right after step 1
```

The factors are the same end-of-life factors as above, so C3 and C4 describe
today's waste handling, not that of the year the building comes down. A part
without factors, such as the building's existing heating equipment, leaves
`total_kgco2e` as None; `known_kgco2e` and the covered share of the mass show
how much was counted.

## Biogenic carbon, on its own line

The GWP-GHG values above leave out the carbon that wood and other bio-based
products hold, as Boverket's do. `assess_biogenic` reports it separately and
never adds it to a climate total:

```python
from epsm_lca import assess_biogenic

bio = assess_biogenic(renovated, catalogue=catalogue)
bio.table()      # per step: uptake_kgco2 (negative), release_kgco2, net_kgco2
bio.summary()    # path totals, and in_place_kgco2: what the building still holds
```

Step 0 counts the original building as installed, so its uptake is the carbon
stored in it. Each renovation step takes up the carbon of what it installs and
releases that of what it removes. The values are kg of CO2, from Boverket's
biogenic carbon content (kg of carbon per kg of product) times 44/12. A part
without a value, such as equipment with no climate record or a product with an
external declaration, leaves that step's value as None and is named in
`missing`.

## What the catalogue lacks

Every result names what its own rows are missing. To see every gap in a
renovation catalogue at once, before a study runs into it, try all its measures
and ready-made packages on one building:

```python
from epsm_lca import check_catalogue

check = check_catalogue(
    building, renovations, catalogue=catalogue,
    design_outdoor_temperature_c=-16.0,          # sizes heat pumps
    select={"roof_topology": "cold_attic", "ventilation": "S"},  # for the packages
)
check.summary()             # items checked, complete, and gaps by kind
check.gaps("price")         # measures with no price
check.gaps("climate factor")
check.table()               # one row per measure and package; also .export("gaps.csv")
```

Each measure is applied as one step and assessed with replacements over the
period, so a missing climate factor, service life or price shows up with the
measure it belongs to. A measure that does not fit the building, such as
basement insulation without a basement, is listed as not applicable with the
reason; try a second building to cover it.

## One price year

Catalogue prices come from sources of different years. A step that mixes them is
reported as incomplete, because adding 2013 and 2023 money is not a total. Choose
one price year and every estimate is moved to it, each cost item with the price
index of its own cost centre (materials, labour, plant, transport, overheads):

```python
cost_settings = CostSettings.from_catalogue(renovations, price_year=2026)
```

The indices are Statistics Sweden's construction cost index, read from
`epsm_data.lifecycle.load_cost_indices()`; pass `price_indices=` for your own.
A price year after the last published index year needs a stated trend, one
number or one per cost centre:

```python
CostSettings.from_catalogue(
    renovations, price_year=2030, price_growth={"material": 0.03, "labour": 0.02, ...}
)
```

Each moved estimate carries a note that names the indices. Labour hours are
quantities and do not change.

Measures without a whole catalogue price can be priced from Data's public
cost-centre model, which builds a cost from quantities and price factors with
stated units:

```python
from epsm_data.renovation import load_cost_model

cost_settings = CostSettings.from_catalogue(
    renovations, price_year=2026, cost_model=load_cost_model()
)
```

A whole catalogue estimate is kept; the model fills in the rest. `check_catalogue`
takes the same `cost_model=` and reports the gaps that remain. The how-to page
[Check a catalogue, price it in one year and count end of life](catalogue-prices-and-end-of-life.md)
works through one building.

## Staged packages: steps in calendar years

A staged package does its steps in different years, for example the envelope
in 2027 and a heat pump in 2035. Give each step its year in Core, and tell the
assessment when the period starts:

```python
staged = building.renovate(envelope, year=2027).renovate(heat_pump, year=2035)
settings = AssessmentSettings.from_building(
    staged, period_years=50, start_year=2027, catalogue=catalogue
)
report = assess_renovation(staged, settings, energy={0: before, 1: first, 2: second})
```

`start_year=2027` with `period_years=50` is the period 2027–2076. Without a
`start_year` the period starts in the first step's year. To try another timing
without building or simulating again, set `stage_years=(2027, 2040)` in the
settings; it overrides the years recorded by Core. An `epsm_core` without step
years needs `stage_years`.

A step in year Y is done at the start of Y. Row n of the report is then the
pathway in which steps 1 to n are done in their years and nothing after:

- **Materials**: each step's carbon is spent in its year. Carbon is not
  discounted. Contributions carry the `calendar_year`.
- **Energy (B6)**: the baseline's energy counts until the first step, and each
  state's energy from its step year until the next step. Every state in use
  needs its own energy; a missing one leaves the row incomplete. A
  `FactorTrajectory` is read by calendar year, so a state reached in 2035
  meets the 2035 factor.
- **Replacements (B4)**: counted from each installation year, and only while
  the work is in the building. Windows fitted in 2035 with a 20-year life are
  replaced in 2055 and 2075; if a later step removes them in 2050 they are not
  replaced.
- **Payback**: counted from the start of the period. Later steps are carbon
  spent in their year, and the savings follow the states in use.

Costs follow the same schedule. `StageCost.present_value` discounts each stage
from its year, `global_cost` adds those present values, operating cost follows
the states in use year by year, and replacement purchases and residual values
are counted from each installation year. Pass the same years to both sides
with `cost_basis()` as shown above; `check_basis` reports a different start
year or different step years.

Steps without years all happen at the start of the period. Each row is then
one state held for the whole period, as before.

## Carbon and cost in one call

`assess_pathway` runs the carbon and the cost assessment on the same basis and
gives one row per step:

```python
from epsm_lca import assess_pathway

cost = CostSettings.from_catalogue(catalogue, **settings.cost_basis(),
                                   carrier_prices=prices, discount_rate=0.03)
result = assess_pathway(building, settings, cost, energy=energy)
for row in result.table():
    print(row["step"], row["year"], row["total_kgco2e"], row["global_cost"])
```

Each row has the step's `year`, carbon by module group (`A1-A5`, `C`, `B4`,
`B6`, `total`, `savings` and the carbon payback), and for cost the investment,
its present value, the operating and replacement present values, the residual
value, `global_cost` and both paybacks. `row.coverage` marks every part of the
row as `covered`, `excluded` or `incomplete`, with the reasons:

| Part | Excluded when |
|---|---|
| `materials` | never |
| `replacements` | `include_replacements=False` |
| `existing_components` | no `existing` is given |
| `energy` | `include_energy=False` |
| `end_of_life` | always: final demolition is not assessed |
| `investment`, `operating_cost`, `replacement_cost` | no cost settings, or replacements are not counted |

A value that cannot be completed is `None`, never zero, and its part says what
is missing. Cost settings that count another period, other step years or other
replacements than the carbon settings are refused; build them with
`**settings.cost_basis()`. `result.carbon` and `result.cost` are the full
results for contributions, cost lines and saving. `row.to_dict()` keeps the same
keys between releases.


### Tables, data frames and files

The carbon, cost and pathway results share one shape:

| Method | Gives |
|---|---|
| `table()` | One record per row, as a list of dictionaries |
| `to_dataframe()` | The same rows as a pandas `DataFrame` (needs pandas) |
| `plot()` | A Matplotlib figure (needs the `plot` extra); a pathway takes `"carbon"` or `"cost"` |
| `export(path)` | The rows in a `.csv`, `.xlsx` or `.json` file |

```python
frame = result.to_dataframe()
result.export("pathway.csv")
```

`export` refuses to replace a file unless `overwrite=True`, and it is the only
one of the four that writes. Unknown values are empty, never zero. Lists such
as requirements are joined with `"; "` in data frames, CSV and Excel. Install
pandas and Excel support with `pip install "epsm_lca[tables]"`. To keep a
carbon result that can be loaded again, use `report.save(path)`.

## Coverage and sensitivity

A complete report says every selected factor was found; it does not say what
those factors rest on. `report.coverage()` gives one record per step with:

- `modules`: for each selected material module, the occurrences and the known
  mass that have a factor, against all added (A modules) or removed (C modules)
  occurrences. Occurrences without a known mass are counted in
  `mass_unknown_occurrences` rather than hidden in a share.
- `sources`: each step's known material, replacement and energy impact split by
  source kind. `epd` is a declared reference whose identifier starts with `EPD`,
  `reference` any other `CarbonReference`, `proxy` a reference standing in for
  another product, `boverket` the climate database's generic values and `other`
  a factor given by hand.

`report.sensitivity(fraction=0.25, target="savings")` ranks what to improve
first. Every impact is factor × quantity, so a ±25 % change in one material's
factors moves a step's total by ±25 % of that material's impact so far, and
moves its savings by ±25 % of the baseline's impact minus the step's. A carrier
counts the same way for B6. Each row carries the driver's impact in the target,
its share, the swing and the low and high values. In the teaching example, both
steps save 5,500 kg CO₂e; electricity carries 6,000 kg of that, so a 25 % change
in its factor swings the saving by 1,500 kg, while the materials together carry
−500 kg and swing it by 125 kg. Use `target="total"` for each state's total.
Incomplete steps are left out, because a ranking over partial contributions
would be wrong.

## Indicators beyond climate (EN 15804+A2)

`epsm_lca.impacts.assess_indicators` assesses other EN 15804+A2 indicators, such as
ODP, AP, EP, POCP, ADP, WDP and primary energy use (PENRT, PERT), on the same steps,
period, modules and replacements as the climate result. Only the factors change.

```python
from epsm_lca.impacts import assess_indicators

others = assess_indicators(renovated, settings, ["AP", "PENRT"])
others.table()          # one row per indicator and step, with its unit
others.result("AP")     # the full RenovationResult for AP
```

The factors come from the EPD values saved on this machine with
`epsm-catalogue --epd-fetch`, which keeps every indicator the EPD's dataset names
(see Data's *sources* page). Boverket's database and the energy carrier factors give
climate values only. So a material or carrier without a value for an indicator is
listed in the step's requirements and the indicator stays incomplete; it is never
counted as zero. Pass `factors={"AP": {material_id: {module: EnvironmentalFactor}}}`
to supply values yourself, `carrier_factors={"AP": {carrier: EnvironmentalFactor}}`
for energy use, or settings with `include_energy=False` to assess materials only.
Each indicator's `RenovationResult` keeps the climate field names
(`material_kgco2e`, ...), but its values are in the indicator's unit;
`table()` gives them under neutral names (`material`, `energy`, `total`) with the
unit beside them.

## Missing inputs, saving and plotting

Missing factors, unknown quantities and unresolved physical edits leave totals
incomplete. Known quantities and contributions remain available. A missing
energy entry does not erase another step's result. Excluded energy is labelled
as excluded rather than reported as zero. Invalid inputs raise `ValueError`.

```python
print(report.summary())
print(report.stages[0].requirements)
report.save("renovation.json")
restored = type(report).load("renovation.json")
figure = report.plot()  # Requires the plot or examples extra.
figure.savefig("renovation.svg")
```

Saving writes UTF-8 JSON and refuses an existing file unless `overwrite=True`.
The parent directory must exist. Publication is atomic. Loading checks the
saved format, building history and accounting against the saved inputs. Choices,
factors, sources, quantities, building states and original producer versions are
retained. Returned dictionaries and lists are independent copies.

## Logging

The application chooses log output; the library never calls `basicConfig`, sets
levels or installs console/file handlers. For a notebook or small script:

```python
import logging

logging.basicConfig(level=logging.INFO)
```

The module loggers use the EPSM handbook fields `epsm_event`, `epsm_context` and
`epsm_details`. Assessment starts/finishes and saved reports use INFO, individual
step counts use DEBUG, missing inputs use WARNING, and rejected inputs use ERROR.
Duration uses a monotonic clock. Building records, full quantity lists and secrets
are not logged. Returned requirements remain the record of missing inputs.

## Checks and compatibility

```sh
python -m pip install '.[dev,examples,docs]'
python -m pytest tests --doctest-modules src/epsm_lca
ruff check src tests examples scripts
ruff format --check src tests examples scripts
python scripts/run_examples.py
python -m sphinx -b html -W --keep-going docs build/docs
```

The existing `assess(quantities, flows, energy, settings)` and `LCAResult` continue
to support EPSM automatic assessments. Valid unversioned 0.1 results remain
readable; missing old assessment details are labelled `unrecorded`.
See [migration notes](../docs/migration.md) and [calculation rules](../docs/calculation.md).

Development work starts from `dev` on a descriptive `feature/...` branch and returns through
review to `dev`. Stable releases go to `main` after release checks.
Maintainer contact: [repository issues](https://github.com/SB-Chalmers/epsm_lca/issues).
For a study, record this package version, the Data/Core versions, selected climate
sources and your actual annual energy sources. Software checks do not establish
accuracy against measured buildings.

EPSM-owned code and examples use the [MIT license](../LICENSE). Boverket and other
source-data terms remain attached to Data's records; the software license does
not change them.

## Actual end-to-end example

[Notebook 6](../examples/06_actual_energy_and_renovation.ipynb) and
[actual_renovation.py](../examples/actual_renovation.py) run real annual energy for the
baseline and both renovation steps. Install `.[integration,examples]`, then run
`python examples/actual_renovation.py --plot`. Each run retains its own engine
outputs, energy totals, comparison table and report. Material factors use Data's
Boverket values; removal and carrier climate factors are explicitly labelled
assumptions. The optional integration remains separate from the LCA calculation.

The hosted workflow builds and tests wheels with fixed Core/Data commits on
Python 3.11 and 3.13. Its private dependency check requires read-only
`EPSM_DATA_DEPLOY_KEY` and `EPSM_CORE_DEPLOY_KEY` repository secrets. Missing access
fails the check clearly. Actual RC runs are verified through the integration
example; the ordinary hosted job does not claim to have run that engine.

[Notebook 7](../examples/07_compare_energyplus_and_rc.ipynb) reruns both engines.
The [dated comparison](../docs/engine-comparison.md) records the actual results.
In this case RC gives about 14–19% higher delivered energy, while both engines
show substantial savings after window replacement and insulation.

The [verification page](../docs/verification.md) lists what the checks cover
and how to run them.

## Operation logging

Library calls use Python's standard `logging` module and install no console or
file output. Instrumented operations accept optional keyword-only `log_context`
with small identifier mappings; nested events carry operation and parent IDs.
INFO describes major stages; DEBUG exposes selections, conversions and caches.
Logging context does not change physical models or scientific cache inputs.

For an application using EPSM's coordinated logging setup:

```python
from epsm import configure_logging, reset_logging

configure_logging(directory="outputs/example")  # INFO stderr, DEBUG JSONL
# Run operations here.
configure_logging(enabled=False)  # Stop console and file logging.
reset_logging()  # Restore the host application's settings.
```

EPSM is needed only for this combined configuration, not for ordinary library
logging. Existing scripts can keep using `logging.basicConfig(level=logging.INFO)`.
