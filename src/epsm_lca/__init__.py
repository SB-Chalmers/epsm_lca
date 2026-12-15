# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Building renovation climate assessment using Core buildings and Data factors."""

import logging

from ._version import __version__
from .assessment import assess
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
    "IndicatorResult",
    "CatalogueCheck",
    "__version__",
]
