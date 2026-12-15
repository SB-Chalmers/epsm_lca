# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Shared test set-up: made-up values for the EPDs Data does not ship."""

import pytest

# Data ships EPD-based carbon references without their values, which each user
# fetches or enters on their own machine. Tests use made-up stand-ins, as
# (values per declared unit, material units per declared unit), and never the
# user's own folder or the real figures.
MADE_UP_EPD = {
    "EPD-IES-0005222:003": ({"A1A3": 5.0}, 1000),
    "EPD-IES-0013025:003": ({"A1A3": 3.0, "A4": 0.2, "A5": 0.1}, 2),
    "S-P-07034": ({"A1A3": 4.0}, 1),
    "EPD-IES-0014428": ({"A1A3": 6.0}, 1),
}


@pytest.fixture(autouse=True, scope="session")
def made_up_epd_values(tmp_path_factory):
    """Resolve Data's EPD references with made-up values for the whole run."""
    try:
        from epsm_data.sources.epd import ENV_VAR, save_resolved
    except ImportError:  # This Data release still ships the values.
        yield None
        return
    folder = tmp_path_factory.mktemp("epd")
    patch = pytest.MonkeyPatch()
    patch.setenv(ENV_VAR, str(folder))
    for identifier, (modules, per_declared_unit) in MADE_UP_EPD.items():
        # The environment names the folder, so this works whatever Data calls the argument.
        save_resolved(identifier, modules, per_declared_unit=per_declared_unit)
    yield folder
    patch.undo()
