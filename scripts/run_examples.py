# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Execute each notebook in a fresh kernel using this Python environment."""

import argparse
import json
import sys
from pathlib import Path


def _has_catalogue_checks():
    """Whether Core and Data have what notebook 08 reads."""
    from epsm_core import Building

    try:
        from epsm_data.lifecycle import load_cost_indices  # noqa: F401
        from epsm_data.renovation import load_cost_model  # noqa: F401
    except ImportError:
        return False
    return hasattr(Building, "end_of_life_quantities")


def main():
    from jupyter_client import KernelManager
    from jupyter_client.kernelspec import KernelSpecManager
    from nbclient import NotebookClient
    from nbformat import read, write

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--integration",
        action="store_true",
        help="Also run actual RC energy and LCA notebook",
    )
    parser.add_argument("--output", type=Path, default=Path("build/executed-examples"))
    parser.add_argument(
        "--energyplus",
        action="store_true",
        help="Also run both engines; requires EnergyPlus 24.2",
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    args.output.mkdir(parents=True, exist_ok=True)
    kernel = args.output.resolve() / "kernels" / "epsm-lca-examples"
    kernel.mkdir(parents=True, exist_ok=True)
    (kernel / "kernel.json").write_text(
        json.dumps(
            {
                "argv": [
                    sys.executable,
                    "-m",
                    "ipykernel_launcher",
                    "-f",
                    "{connection_file}",
                ],
                "display_name": "EPSM LCA examples",
                "language": "python",
            }
        )
    )
    manager = KernelSpecManager(kernel_dirs=[str(kernel.parent)])
    notebooks = sorted((root / "examples").glob("0[1-5]_*.ipynb"))
    if _has_catalogue_checks():
        notebooks.extend(sorted((root / "examples").glob("08_*.ipynb")))
    else:
        print("Skipped notebook 08: the installed Core and Data lack its inputs")
    if args.integration or args.energyplus:
        notebooks.extend(sorted((root / "examples").glob("06_*.ipynb")))
    if args.energyplus:
        notebooks.extend(sorted((root / "examples").glob("07_*.ipynb")))
    for path in notebooks:
        notebook = read(path, as_version=4)
        NotebookClient(
            notebook,
            km=KernelManager(
                kernel_name="epsm-lca-examples", kernel_spec_manager=manager
            ),
            timeout=600,
            resources={"metadata": {"path": str(path.parent)}},
        ).execute(cleanup_kc=True)
        write(notebook, args.output / path.name)
        print(f"Passed fresh-kernel example: {path.name}")


if __name__ == "__main__":
    main()
