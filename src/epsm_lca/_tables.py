# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Shared results shape: flat rows, a DataFrame and a written table."""

from __future__ import annotations


def flat(rows):
    """Copy table rows with lists joined by ``"; "``, as they are written to files."""
    return [
        {
            key: "; ".join(map(str, value))
            if isinstance(value, (list, tuple))
            else value
            for key, value in row.items()
        }
        for row in rows
    ]


def dataframe(rows):
    """Return the flat rows as a pandas DataFrame; missing values stay missing."""
    try:
        import pandas
    except ImportError as error:
        raise ImportError(
            "to_dataframe() needs pandas: pip install pandas. "
            "table() and export() to .csv or .json work without it."
        ) from error
    rows = flat(rows)
    return pandas.DataFrame(rows, columns=list(rows[0]) if rows else None)


class TableMethods:
    """``to_dataframe()`` and ``export()`` for a result that has ``table()``."""

    __slots__ = ()

    def to_dataframe(self):
        """Return every row of ``table()`` as a pandas DataFrame.

        Lists, such as requirements, are joined with ``"; "``. Missing values
        are None or NaN, never zero. Needs pandas.
        """
        return dataframe(self.table())

    def export(self, path, *, overwrite=False):
        """Write every row of ``table()`` to a CSV, Excel or JSON file.

        Parameters
        ----------
        path : str or pathlib.Path
            Destination ending in ``.csv``, ``.xlsx`` or ``.json``, relative to
            the working directory. Its folder must exist.
        overwrite : bool, optional
            Replace an existing file. False by default: an existing file is
            refused and left unchanged.

        Returns
        -------
        pathlib.Path
            The absolute path written.

        Notes
        -----
        The file is complete before it appears at ``path``. CSV is UTF-8 with
        one header row. Excel needs pandas and openpyxl. JSON keeps lists as
        lists. Missing values are empty cells or null, never zero. To keep a
        result that can be loaded again, use ``to_dict()`` or
        ``RenovationResult.save()``.
        """
        from .io import export_table

        return export_table(self.table(), path, overwrite=overwrite)
