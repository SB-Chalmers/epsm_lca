Building renovation LCA
=======================

Create the baseline with Core and assign Data constructions. One call to
``building.renovate(windows, insulation)`` is one step; successive calls create
successive steps. Supply annual delivered energy for each reached state.

``assess_renovation`` returns materials this step, materials so far, energy,
total climate impact and savings against the baseline. Each state uses the same
period. Energy impacts from different states are never added together.

The repository README and five notebooks explain the complete worked examples,
Boverket factors, removed quantities and saved-report behavior.

Assessment
----------

.. autofunction:: epsm_lca.assess_renovation

.. autoclass:: epsm_lca.AssessmentSettings
   :members: from_building, summary, to_dict, from_dict

.. autoclass:: epsm_lca.AnnualEnergy
   :members: for_building, summary, to_dict, from_dict

Results
-------

.. autoclass:: epsm_lca.RenovationResult
   :members: baseline, stages, settings, complete, table, summary, quantities, save, load, plot, to_dict, from_dict

.. autoclass:: epsm_lca.renovation_result.StageResult
   :members: complete, summary, quantities, to_dict, from_dict

Staged packages, existing components and cost
---------------------------------------------

.. autofunction:: epsm_lca.assess_pathway

.. autoclass:: epsm_lca.PathwayResult
   :members: baseline, stages, complete, table, to_dict

.. autoclass:: epsm_lca.pathway.PathwayRow
   :members: to_dict

.. autoclass:: epsm_lca.ExistingComponents
   :members: from_data, kind_of, first_replacement, to_dict, from_dict

.. autofunction:: epsm_lca.assess_renovation_cost

.. autoclass:: epsm_lca.CostSettings
   :members: from_catalogue, check_basis

.. autoclass:: epsm_lca.cost.ComponentPrice

Use stage: B1, B2, B3, B5 and B7
--------------------------------

.. autofunction:: epsm_lca.use_stage.assess_use_stage

.. autofunction:: epsm_lca.use_stage.data_defaults

.. autoclass:: epsm_lca.use_stage.UseStageActivity
   :members: times, occurrences, to_dict, from_dict

.. autoclass:: epsm_lca.use_stage.WaterFactor

.. autoclass:: epsm_lca.use_stage.UseStageResult
   :members: complete, currency, table, contributions, to_dict, from_dict

End of life of the building in place
------------------------------------

.. autofunction:: epsm_lca.assess_end_of_life

.. autoclass:: epsm_lca.EndOfLifeResult
   :members: complete, table, summary, to_dataframe, export

Biogenic carbon, on its own line
--------------------------------

.. autofunction:: epsm_lca.assess_biogenic

.. autoclass:: epsm_lca.BiogenicResult
   :members: complete, table, summary, to_dataframe, export

.. autofunction:: epsm_lca.biogenic.biogenic_contents

.. autoclass:: epsm_lca.biogenic.BiogenicContent

Indicators beyond climate
-------------------------

.. autofunction:: epsm_lca.impacts.assess_indicators

.. autofunction:: epsm_lca.impacts.material_indicator_factors

.. autofunction:: epsm_lca.impacts.indicator_unit

.. autoclass:: epsm_lca.impacts.IndicatorResult
   :members: indicators, complete, result, table, coverage, to_dict, from_dict

Checking a catalogue
--------------------

.. autofunction:: epsm_lca.check_catalogue

.. autoclass:: epsm_lca.CatalogueCheck
   :members: complete, table, gaps, summary, to_dataframe, export

Existing EPSM integration
-------------------------

.. autofunction:: epsm_lca.assess

.. autoclass:: epsm_lca.LCAResult
   :members: complete, assessment, context_status, contributions, summary, to_dict, from_dict
