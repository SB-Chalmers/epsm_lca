# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Building renovation climate assessment using Core buildings and Data factors."""

import logging

from ._version import __version__
from .assessment import assess, export_credit
from .cost import (
    ComponentPrice,
    CostSettings,
    OperatingCost,
    RenovationCostResult,
    ReplacementCost,
    StageCost,
    assess_renovation_cost,
)
from .energy import AnnualEnergy
from .existing import ExistingComponents
from .pathway import PathwayResult, PathwayRow, assess_pathway
from .profiles import FactorProfile, FactorTrajectory
from .renovation import assess_renovation
from .renovation_result import RenovationResult, StageResult
from .replacement import ServiceLife
from .result import LCAResult
from .settings import AssessmentSettings

_logger = logging.getLogger(__name__)
if not any(isinstance(handler, logging.NullHandler) for handler in _logger.handlers):
    _logger.addHandler(logging.NullHandler())

__all__ = [
    "ComponentPrice",
    "CostSettings",
    "ExistingComponents",
    "FactorProfile",
    "FactorTrajectory",
    "OperatingCost",
    "RenovationCostResult",
    "StageCost",
    "ReplacementCost",
    "assess_renovation_cost",
    "AnnualEnergy",
    "AssessmentSettings",
    "LCAResult",
    "RenovationResult",
    "StageResult",
    "ServiceLife",
    "assess",
    "export_credit",
    "assess_renovation",
    "assess_pathway",
    "PathwayResult",
    "PathwayRow",
    "__version__",
]
