# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Climate impact and cost of a building and its renovation steps, by life-cycle module.

First steps::

    from epsm_core import Building
    from epsm_lca import AssessmentSettings, assess_renovation

    building = Building(preset="illustrative-reference")
    result = assess_renovation(building, AssessmentSettings(30, include_energy=False))
    result.table()                  # also .plot(), .export("renovation.csv")

One call to ``building.renovate(...)`` is one step, and the result has one row per
step. ``assess_renovation_cost`` gives the cost over the same period,
``assess_pathway`` gives both for a dated pathway, ``assess_end_of_life`` gives
modules C1 to C4, and ``check_catalogue`` lists what a renovation catalogue still
lacks. A missing input is reported as missing and never counted as zero. Printing
a result names the next step.

Most researchers reach these through ``epsm``: ``Portfolio.evaluate`` runs the
energy model and this assessment together. The guide is at
https://github.com/SB-Chalmers/epsm_lca/blob/main/docs/guide.md.
"""

import logging

from ._version import __version__
from .assessment import assess
from .biogenic import BiogenicResult, assess_biogenic
from .catalogue_check import CatalogueCheck, check_catalogue
from .cost import CostSettings, RenovationCostResult, assess_renovation_cost
from .end_of_life import EndOfLifeResult, assess_end_of_life
from .energy import AnnualEnergy
from .existing import ExistingComponents
from .impacts import IndicatorResult, assess_indicators
from .pathway import PathwayResult, assess_pathway
from .renovation import assess_renovation
from .renovation_result import RenovationResult
from .result import LCAResult
from .settings import AssessmentSettings
from .use_stage import UseStageResult, assess_use_stage

_logger = logging.getLogger(__name__)
if not any(isinstance(handler, logging.NullHandler) for handler in _logger.handlers):
    _logger.addHandler(logging.NullHandler())

#: The short top level: the assess functions, their settings and results,
#: and the catalogue check.
#: Everything else is imported from its module, for example
#: ``epsm_lca.profiles.FactorProfile`` or ``epsm_lca.replacement.ServiceLife``.
__all__ = [
    "assess",
    "assess_renovation",
    "assess_renovation_cost",
    "assess_pathway",
    "assess_end_of_life",
    "assess_use_stage",
    "assess_biogenic",
    "assess_indicators",
    "check_catalogue",
    "AssessmentSettings",
    "CostSettings",
    "AnnualEnergy",
    "ExistingComponents",
    "LCAResult",
    "RenovationResult",
    "RenovationCostResult",
    "PathwayResult",
    "EndOfLifeResult",
    "UseStageResult",
    "BiogenicResult",
    "IndicatorResult",
    "CatalogueCheck",
    "__version__",
]
