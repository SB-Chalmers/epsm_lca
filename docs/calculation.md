# How the calculation works

A renovation step is one `building.renovate(...)` call. Multiple measures in that
call form one step. Successive calls produce successive steps. Core applies the
physical changes and records what was added, removed and retained; LCA uses those
records and does not create another physical building model.

For each added occurrence, multiply the selected known quantity by each selected
installation factor. For each removed occurrence, do the same for each selected
removal factor. Factors may use mass, area, volume or count; the required basis
must actually be known. Retained occurrences are not purchased again.

Material impact this step is the sum of those contributions. Material impact so
far is the baseline contribution, if explicitly included, plus all material
steps through the current row. An unresolved earlier material total keeps later
cumulative totals unknown, while each later step's known quantities remain useful.

Operational impact uses only the reached state's annual delivered energy:
annual kWh per carrier × common period in years × sourced kg CO₂e/kWh factor.
With a yearly factor trajectory it is the sum over the period's years of annual
kWh × that year's factor, with a partial last year counted for its share.
The package does not infer which energy uses were omitted or convert thermal
demand into purchased energy. A source can be a measurement, a simulation or an
explicit assumption; storing it does not verify its accuracy.

Each row compares an entire state over the same chosen period. No operating years
are assigned to ancestors. Thus one row's total is cumulative materials plus
that row's energy. Subtracting it from the baseline total gives climate savings.
The report intentionally has no sum of all row totals: such a sum would count
several alternative operating periods together.

When the steps have calendar years, a row is a pathway instead of one state.
A step in year Y is done at the start of Y, which is `Y − start year` years
after the start of the period. Row n counts the baseline's energy until the
first step, then each state's energy from its step year until the next step or
the end of the period. Each period year is counted for the share of it a state
is in use, and a yearly factor trajectory is read for that year. Step carbon is
spent in its year and is not discounted, so material impact so far is the same
sum as without years. Steps in the start year reproduce the undated result.

Boverket factors already attached to Data materials can be selected with
`AssessmentSettings.from_building`. Pass an explicitly loaded catalogue for
whole-window resources and full source versions. The helper selects conservative
production by default, or typical when requested. It never multiplies the
conservative column by the conservative multiplier again. Window factors per
kg use an explicit source conversion in kg/m² to assess known window area;
unknown physical window mass stays unknown.

The bundled source provides GWP-GHG AR4 and A5.1 installation-waste data. A5.1 is
kept separate from complete A5; selecting both is rejected to avoid overlapping
coverage. Biogenic carbon is reported on its own (below); the timing of its
uptake and storage, and other environmental measures, need separate methods.

End-of-life factors (C1–C4) are read from Data per kg of removed material and
keyed by the material's carbon record. A window's factors are converted to
kg CO2e/m² with the same kg/m² conversion as its production factors. A factor
that the material's own reference declares takes precedence.

`assess_end_of_life` multiplies every occurrence that Core lists as in place
(`Building.end_of_life_quantities`) by its C1–C4 factors. Removed parts are not
in that list, so a renovation result and this result together count each part
once. The result is reported on its own and is not discounted or dated.

`assess_biogenic` reports biogenic carbon apart from GWP-GHG. Its content per
material is Boverket's `CalculatedBiogenicCarbon`, in kg of carbon per kg of
product (the sawn timber record gives 0.43 kg C/kg and a storage of
715 kg CO2/m³ at 455 kg/m³), converted to CO2 with the molar mass ratio 44/12
as in EN 16449. Whole windows use the same kg/m² conversion as their
production factors. Following EN 15804+A2, carbon in installed products is an
uptake (negative) and carbon in removed products a release (positive), counted
in the step that removes them; stored carbon is not credited over time. A zero
in the record is a known zero. A product with only an external declaration, or
no climate record, is a gap, never a zero.

Module D (reuse and recycling credits) is opt-in: add `"D"` to
`material_modules` and give the removed materials a `D` factor, usually
negative, per the same unit as their C factors. It counts the benefits and loads
beyond the system boundary of what a step removes (EN 15978, EN 15804), and it
is reported on its own: `module_d_kgco2e` on each renovation step and in
`RenovationResult.table()`, `module_d_gwp_kgco2e` on `LCAResult`, and
`module_d_kgco2e` on `EndOfLifeResult` for what is still in place. It is never
added to the material, combined or end-of-life totals, and a missing D factor
leaves only the D value unknown (listed in `module_d_requirements`), not the
A–C result. Replacements (B4) count no module D. Boverket's database has no
module D values and Data ships none yet, so the factors are the user's own,
from EPDs that declare module D.

With `include_replacements=True`, renovation work still present in a state is
replaced `ceil(period / service life) − 1` times, at years L, 2L and so on (EN
15978). Each replacement counts the selected installation (A) and removal (C)
modules of the same occurrences again, reported as module B4 and added to the
state's total. Service lives are sourced per catalogue candidate or measure; a
missing life leaves the total incomplete. Work installed by a dated step is
replaced at its installation year plus L, 2L and so on, while that is before
the end of the period. Work removed by a later step is replaced only until
that step, so with undated steps it is not replaced at all. Carbon payback counts B4 whenever
`include_replacements` is on, unless `payback_with_replacements=False` asks for
the initial renovation carbon only. Each replacement is carbon spent at its year,
and payback is the time from which cumulative savings stay at or above the
renovation carbon plus every replacement so far; it is None when the savings
have not caught up by the end of the period. Missing removal or energy factors
are not invented.

The components a building already has are replaced only when you supply
`ExistingComponents`. Each existing occurrence has a component kind: windows are
`window`, layered materials are `structure` unless you name them otherwise, and
anything else must be named. Structure lasts as long as the building and is
never replaced. A kind's age at the start of the period is the start year minus
its installation year, which is the construction year unless a later renewal is
declared. A component younger than its life L is first replaced when it
reaches L. An older one is assumed to have been replaced every L years
(`overdue="on_schedule"`), so its next replacement comes `L − (age mod L)` years
into the period; with `overdue="at_start"` it is replaced as the period starts.
After that it is replaced every L years until the period ends or a renovation
step removes it. Each replacement counts the occurrence's selected A and C
modules as B4. An unknown kind, life, construction year or start year leaves
B4 incomplete. With `payback_with_replacements`, only the difference from the
baseline's replacements is carbon spent, so a replacement the renovation makes
unnecessary counts as a saving.

On the cost side, each surviving measure's last purchase keeps a residual value
at the end of the period: price × remaining life ÷ service life, discounted from
the period's end (EN 15459 straight-line residual value). Global cost adds
replacement purchases and subtracts this residual value. Carbon has no residual
value: EN 15978 counts whole replacements. A dated stage is paid at the start of
its year and discounted from then, its replacements and residual value are
counted from that year, and work removed by a later stage leaves no residual
value. Carbon and cost use the same replacement years.

An edit that changes material identities or quantities outside a recorded
renovation leaves the affected history incomplete. Nonmaterial authoring changes
use the recorded reached state. Annual energy must match that state's identity.
The report preserves those authoring links, rather than inferring physical work.

Payback and per-area values are derived from the saved rows and are not stored
separately. Renovation carbon is material impact so far minus the baseline's.
Carbon payback divides it by the constant annual energy saving against the
baseline; a row without a positive saving has no payback. Per-area totals divide
by the single declared reference area. On a dated pathway, payback is counted
from the start of the period: later steps are carbon spent in their year, and
the result is the time from which cumulative savings stay at or above the
carbon spent so far.

All known contributions must be finite. Overflows make the appropriate totals
incomplete while preserving finite contributions. Saved-result checks allow only
floating-point rounding (relative tolerance 1e-12, absolute 1e-9 kg CO₂e), not
scientific uncertainty. Negative sourced factors are permitted.
