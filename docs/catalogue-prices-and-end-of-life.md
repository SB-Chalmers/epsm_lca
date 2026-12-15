# How to check a catalogue, price it in one year and count end of life

Use this page before a study, to find out what the renovation catalogue lacks
for your buildings and to get a cost in one price year for every measure. The
same case runs as a notebook:
[08 Catalogue gaps, prices and end of life](../examples/08_catalogue_gaps_prices_and_end_of_life.ipynb).
The [guide](guide.md) explains each function in more depth.

The example building is a three-storey multi-family block with Data's 1961–1975
constructions:

```python
from epsm_core import Building, Footprint
from epsm_core.specs import GeometrySpec
from epsm_data import Catalogue, RenovationCatalogue

catalogue = Catalogue.load()
renovations = RenovationCatalogue.load(catalogue)
building = Building(
    preset="illustrative-reference",
    construction_set=catalogue.get("mf_se02", state="existing").construction_set,
    geometry=GeometrySpec.from_footprint(
        Footprint.rectangle(20, 12), storeys=3, storey_height_m=2.8
    ),
)
```

## 1. See what the catalogue lacks

```python
from epsm_lca import check_catalogue

check = check_catalogue(
    building, renovations, catalogue=catalogue,
    design_outdoor_temperature_c=-16.0,      # sizes heat pumps
)
check.summary()
```

```
{'checked': 30, 'not_applicable': 9, 'carbon_complete': 21, 'cost_complete': 11,
 'gaps_by_kind': {'price': 7, 'unpriced scope': 4}}
```

Each measure and each ready-made package is applied as one step and assessed
with replacements over 50 years. Read the result like this:

| You see | It means |
| --- | --- |
| a measure counted in `carbon_complete` | Every part it installs, removes and replaces has climate factors and a service life |
| gap kind `price` | The measure has no price. `check.gaps("price")` lists them |
| gap kind `unpriced scope` | The price leaves part of the work out, which the gap names |
| gap kind `price year` | A package mixes prices of different years. Step 3 removes it |
| gap kind `climate factor` or `service life` | A part has no factor or no service life. The gap names the part |
| `not_applicable` | The measure does not fit this building. The row gives the reason, such as a missing basement. Try a second building to cover it |

Loose glass wool and the low-flow fittings take their production values from
product declarations (EPDs), which Data may not redistribute. Until you fetch
them once with `epsm-catalogue --epd-fetch all`, public fallback values stand
in, and each factor's source says so.

`check.table()` has one row per measure and package, and
`check.export("gaps.csv")` writes it to a file.

## 2. Price the gaps from cost centres

Data's cost model prices a measure from public quantities and price factors.
Every row has a unit:

```
cost = k_work × (1 + overhead) × (material × (1 + transport) + labour + plant)
```

```python
from epsm_data.renovation import load_cost_model

model = load_cost_model()
brick = renovations.get("insulate_wall.stone_wool_50_brick_facing")
model.quantities(brick)     # what is priced
model.estimate(brick)       # one cost item per cost centre
```

For brick-faced wall insulation, which has no catalogue price, the model counts
0.126 m³ of facing brick and 0.053 m³ of stone wool board per m² of wall, three
hours of labour and one m² of scaffold:

| Cost centre | SEK per m² of wall, 2024 |
| --- | --- |
| material | 862 |
| labour | 1,215 |
| plant | 150 |
| transport | 43 |
| overhead | 341 |

The labour rate comes from Statistics Sweden's pay statistics. The material
prices, hours and plant are rounded EPSM assumptions, marked row by row in
Data's `cost_model.json`. Each kind of work has one calibration factor,
`k_work`, and the first note of every estimate says whether it has been fitted.
Until it has, read a modelled cost as an order of magnitude. Data's
[renovation catalogue page](https://github.com/SB-Chalmers/epsm_data/blob/dev/docs/renovation-catalogue.md)
describes the model and how to use your own figures.

## 3. Choose one price year

Catalogue prices come from sources of different years, and the model has its
own. Give a price year and every estimate is moved to it, each cost item with
Statistics Sweden's construction cost index for its own cost centre:

```python
from epsm_lca import CostSettings

cost_settings = CostSettings.from_catalogue(
    renovations, price_year=2026, cost_model=model
)
```

With `cost_model=`, the model prices every measure whose catalogue estimate is
missing or covers only part of the work. A whole catalogue estimate is kept.
From 2024 to 2026 the labour item above rises from 1,215 to 1,292 SEK per m²
while plant stays at about 150, which is why each cost centre has its own
index. Each moved estimate carries a note that names the index tables. A price
year after the last published index year needs `price_growth=`, one number or
one per cost centre.

The same check then finds a whole price for every measure that applies:

```python
check_catalogue(
    building, renovations, catalogue=catalogue,
    design_outdoor_temperature_c=-16.0, price_year=2026, cost_model=model,
).summary()
```

```
{'checked': 30, 'not_applicable': 9, 'carbon_complete': 21, 'cost_complete': 21,
 'gaps_by_kind': {}}
```

Use `cost_settings` as usual:

```python
from epsm_core.measures import apply_candidates
from epsm_lca import assess_renovation_cost

renovated = apply_candidates(building, brick)
assess_renovation_cost(renovated, cost_settings).stages[0].total   # 1.19 million SEK
```

## 4. Count the end of life of what is in place

A renovation result counts the end of life (C1 to C4) of the parts a step
removes. What is still in the building afterwards is reported on its own, and
never added to a renovation total:

```python
from epsm_lca import AssessmentSettings, assess_end_of_life

settings = AssessmentSettings.from_building(
    renovated, period_years=50, catalogue=catalogue,
    renovations=renovations, include_energy=False,
)
end = assess_end_of_life(renovated, settings)
end.summary()    # total, impact per module, share of the mass with factors
end.table()      # one row per material, with what is missing
```

For the example, the building in place before the step has 7,900 kg CO₂e of
known end of life and 9,200 kg CO₂e after it, with 99.9 % of the mass covered.
`total_kgco2e` is `None` while any part has no factors, here the existing
ventilation unit, the district heating substation and one material; `known_kgco2e` is the sum of
what has them. Pass `after_stage=1` for the building right after the first step
of several.

Transport to waste handling (C2) uses Boverket's lorry values. Waste processing
and disposal (C3, C4) come from Finland's CO2data, because Boverket's database
has no end-of-life values; they describe today's waste handling, not that of
the year the building comes down. Taking parts out (C1) is counted as zero, an
EPSM assumption.
