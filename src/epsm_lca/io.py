# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Explicit report files: validated UTF-8 JSON and atomic publication."""

import json
import os
import tempfile
from pathlib import Path

from epsm_lca._logging import context_logger
from epsm_lca._logging import operation as logged_operation

from .renovation_result import RenovationResult

logger = context_logger(__name__)


@logged_operation("lca.report.save")
def save_report(report: RenovationResult, path, *, overwrite=False) -> Path:
    """Publish a report atomically; never create missing parent directories.

    Existing files are refused unless overwrite=True. A rejected write leaves
    the existing file untouched; any temporary file is removed on failure.
    """
    if not isinstance(overwrite, bool):
        raise ValueError("overwrite must be True or False")
    path = Path(path)
    encoded = (
        json.dumps(
            report.to_dict(),
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".epsm-lca-",
            suffix=".json",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            os.replace(temporary, path)
        else:
            os.link(
                temporary, path
            )  # Publication enforces no-overwrite, including races.
        logger.info(
            "Saved renovation report to %s",
            path,
            extra={
                "epsm_event": "lca.report.saved",
                "epsm_context": {},
                "epsm_details": {
                    "path": str(path),
                    "step_count": report.summary()["step_count"],
                },
            },
        )
    except OSError:
        logger.error(
            "Could not publish renovation report",
            extra={
                "epsm_event": "lca.report.save.failed",
                "epsm_context": {},
                "epsm_details": {"code": "lca.report.save.failed", "path": str(path)},
            },
        )
        raise
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate report field: {key}")
        result[key] = value
    return result


def _nonfinite(value):
    raise ValueError(f"Nonfinite report number: {value}")


@logged_operation("lca.report.load")
def load_report(path) -> RenovationResult:
    """Read a supported UTF-8 report, checking inputs and saved accounting."""
    path = Path(path)
    try:
        with path.open(encoding="utf-8") as stream:
            data = json.load(
                stream, object_pairs_hook=_unique_object, parse_constant=_nonfinite
            )
        if not isinstance(data, dict):
            raise ValueError("A report must be a JSON object")
        result = RenovationResult.from_dict(data)
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        logger.error(
            "Rejected an invalid renovation report",
            extra={
                "epsm_event": "lca.report.load.failed",
                "epsm_context": {},
                "epsm_details": {"code": "lca.report.invalid", "path": str(path)},
            },
        )
        raise ValueError(f"Invalid renovation report {path}: {error}") from error
    logger.info(
        "Loaded renovation report from %s",
        path,
        extra={
            "epsm_event": "lca.report.loaded",
            "epsm_context": {},
            "epsm_details": {
                "path": str(path),
                "step_count": result.summary()["step_count"],
            },
        },
    )
    return result


def export_result(result, path, *, overwrite=False) -> Path:
    """Write a result to a CSV, Excel or JSON file, complete or not at all.

    Parameters
    ----------
    result : object
        A result with ``to_dataframe()`` and ``to_dict()``.
    path : str or pathlib.Path
        Destination, relative to the working directory. ``.csv`` and ``.xlsx``
        hold the ``to_dataframe()`` table (Excel needs openpyxl); ``.json``
        holds ``to_dict()``. The folder must exist; none is created.
    overwrite : bool, optional
        Replace an existing file. False by default: an existing file is
        refused and left unchanged.

    Returns
    -------
    pathlib.Path
        The absolute path written. The file is written next to ``path`` and
        published in one step, so a failed write leaves no partial file.
    """
    if not isinstance(overwrite, bool):
        raise ValueError("overwrite must be True or False")
    path = Path(path).resolve()
    kind = path.suffix.lower()
    if kind not in {".csv", ".xlsx", ".json"}:
        raise ValueError("export path must end in .csv, .xlsx or .json")
    if not path.parent.is_dir():
        raise FileNotFoundError(f"Folder does not exist: {path.parent}")
    if path.exists() and not overwrite:
        raise FileExistsError(f"{path} exists; pass overwrite=True to replace it")
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".epsm-lca-", suffix=kind)
    os.close(handle)
    temporary = Path(name)
    try:
        if kind == ".json":
            temporary.write_text(
                json.dumps(
                    result.to_dict(),
                    ensure_ascii=False,
                    sort_keys=True,
                    indent=2,
                    allow_nan=False,
                    default=list,
                )
                + "\n",
                encoding="utf-8",
            )
        elif kind == ".csv":
            result.to_dataframe().to_csv(temporary, index=False)
        else:
            result.to_dataframe().to_excel(temporary, index=False)
        if overwrite:
            os.replace(temporary, path)
        else:
            os.link(temporary, path)  # fails if another writer created the file
            temporary.unlink()
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return path


def dataframe(rows, columns=None):
    """Turn result rows into a pandas DataFrame; lists become ``"; "`` text."""
    try:
        import pandas
    except ImportError as error:
        raise ImportError("Tables need pandas: python -m pip install pandas") from error
    flat = [
        {
            key: "; ".join(map(str, value))
            if isinstance(value, (list, tuple))
            else value
            for key, value in row.items()
        }
        for row in rows
    ]
    return pandas.DataFrame(flat, columns=columns)
