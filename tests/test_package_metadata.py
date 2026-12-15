"""Package metadata a release relies on."""

import tomllib
from pathlib import Path

from epsm_lca import __version__

ROOT = Path(__file__).resolve().parents[1]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
    "project"
]


def test_version_is_static_and_matches_the_package():
    assert "version" not in PROJECT.get("dynamic", [])
    assert PROJECT["version"] == __version__


def test_metadata_has_what_an_index_page_needs():
    assert PROJECT["readme"] == "README.md"
    assert PROJECT["license"] == "MIT"
    assert PROJECT["authors"]
    assert PROJECT["classifiers"]
    assert {"Repository", "Issues"} <= set(PROJECT["urls"])


def test_citation_names_the_authors_of_the_package():
    citation = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    for author in PROJECT["authors"]:
        assert author["name"].split()[-1] in citation
