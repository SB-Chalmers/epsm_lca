"""Shared test set-up: EPD values come from synthetic stand-ins, never a real cache."""

import pytest

# Synthetic stand-ins for EPD values, the same as epsm_data's tests use. EPD
# International's terms do not allow EPD data to be redistributed, so epsm_data
# ships only the references and tests never use the real figures. Each entry is
# (modules per declared unit, material units per declared unit).
SYNTHETIC_EPD = {
    "EPD-IES-0005222:003": ({"A1A3": 5.0}, 1000),
    "EPD-IES-0013025:003": ({"A1A3": 3.0, "A4": 0.2, "A5": 0.1}, 2),
    "S-P-07034": ({"A1A3": 4.0}, 1),
    "EPD-IES-0014428": ({"A1A3": 6.0}, 1),
}


@pytest.fixture(autouse=True)
def _isolated_epd_folder(tmp_path_factory, monkeypatch):
    """Point resolved EPD values at an empty folder, never the user's own cache."""
    try:
        from epsm_data.sources.epd import ENV_VAR
    except ImportError:  # Data before 0.10 ships the EPD values themselves.
        return
    monkeypatch.setenv(ENV_VAR, str(tmp_path_factory.mktemp("epd")))


@pytest.fixture
def resolved_epds(tmp_path, monkeypatch):
    """Resolve epsm_data's EPD references with the synthetic values above.

    Data before 0.10 ships the EPD values, so there is nothing to resolve.
    """
    try:
        from epsm_data.sources.epd import ENV_VAR, save_resolved
    except ImportError:
        return None

    folder = tmp_path / "epd-resolved"
    for identifier, (modules, per_declared_unit) in SYNTHETIC_EPD.items():
        save_resolved(identifier, modules, per_declared_unit=per_declared_unit, folder=folder)
    monkeypatch.setenv(ENV_VAR, str(folder))
    return folder
