# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Compare fixed stage totals; use the EPSM draft-1 palette without global edits."""


def plot_report(report, *, ax=None, show=False):
    """Return a figure with component bars and explicitly labelled missing values."""
    try:
        import matplotlib.pyplot as plt
    except ImportError as error:
        raise ImportError(
            "Plotting requires: python -m pip install 'epsm_lca[plot]'"
        ) from error
    rows = report.table()
    with plt.rc_context(
        {
            "axes.facecolor": "white",
            "figure.facecolor": "white",
            "text.color": "#1F2937",
            "axes.labelcolor": "#1F2937",
            "grid.color": "#E5E7EB",
            "font.family": "sans-serif",
        }
    ):
        own_axis = ax is None
        if own_axis:
            figure, ax = plt.subplots(figsize=(max(6, len(rows) * 1.25), 4.5))
        else:
            figure = ax.figure
        for field, offset, label, color, hatch in (
            ("material_so_far_kgco2e", -0.19, "Materials so far", "#E69F00", "//"),
            ("energy_kgco2e", 0.19, "Energy for the chosen period", "#0072B2", None),
        ):
            if field == "energy_kgco2e" and not report.summary()["include_energy"]:
                continue
            known = [
                (i, row[field]) for i, row in enumerate(rows) if row[field] is not None
            ]
            ax.bar(
                [i + offset for i, _ in known],
                [v for _, v in known],
                0.36,
                label=label,
                color=color,
                hatch=hatch,
            )
            for i, row in enumerate(rows):
                if row[field] is None:
                    ax.annotate(
                        "Missing",
                        (i + offset, 0),
                        rotation=90,
                        color="#6B7280",
                        va="bottom",
                    )
        for i, row in enumerate(rows):
            if row["total_kgco2e"] is None:
                ax.annotate(
                    "Total incomplete",
                    (i, 0),
                    xytext=(0, -30),
                    textcoords="offset points",
                    ha="center",
                    color="#D55E00",
                    fontsize=8,
                )
        ax.set_xticks(
            range(len(rows)),
            ["Baseline" if r["step"] == 0 else f"Step {r['step']}" for r in rows],
        )
        ax.set_ylabel("Climate impact (kg CO₂e)")
        years = report.summary()["period_years"]
        scope = (
            "materials only"
            if not report.summary()["include_energy"]
            else f"each state over {years:g} years"
        )
        ax.set_title(f"Building renovation — {scope}")
        ax.grid(axis="y", alpha=0.6)
        ax.set_axisbelow(True)
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.18))
        if own_axis:
            figure.tight_layout()
        if show:
            plt.show()
        return figure


COST_PARTS = (
    ("investment_present_value", "Investment", "#E69F00", None),
    ("energy_present_value", "Energy", "#0072B2", None),
    ("replacement_present_value", "Replacements", "#009E73", None),
)


def plot_cost(result, *, ax=None, show=False):
    """Return a figure of global cost per row, stacked by its parts."""
    try:
        import matplotlib.pyplot as plt
    except ImportError as error:
        raise ImportError(
            "Plotting requires: python -m pip install 'epsm_lca[plot]'"
        ) from error
    rows = result.table()
    with plt.rc_context(
        {
            "axes.facecolor": "white",
            "figure.facecolor": "white",
            "text.color": "#1F2937",
            "axes.labelcolor": "#1F2937",
            "grid.color": "#E5E7EB",
            "font.family": "sans-serif",
        }
    ):
        own_axis = ax is None
        if own_axis:
            figure, ax = plt.subplots(figsize=(max(6, len(rows) * 1.4), 4.5))
        else:
            figure = ax.figure
        seen = set()

        def label(name):
            if name in seen:
                return None
            seen.add(name)
            return name

        for i, row in enumerate(rows):
            complete = row["global_cost"] is not None
            top = 0.0
            for field, name, color, _ in COST_PARTS:
                value = row[field]
                if not value:
                    continue
                ax.bar(
                    i,
                    value,
                    0.6,
                    bottom=top,
                    color=color,
                    edgecolor="white",
                    linewidth=1.5,
                    alpha=1.0 if complete else 0.45,
                    label=label(name),
                )
                top += value
            if row["residual_value"]:
                ax.bar(
                    i,
                    -row["residual_value"],
                    0.6,
                    color="#9CA3AF",
                    hatch="//",
                    edgecolor="white",
                    label=label("Residual value (subtracted)"),
                )
            if complete:
                ax.plot(
                    [i],
                    [row["global_cost"]],
                    marker="D",
                    color="#1F2937",
                    linestyle="none",
                    label=label("Global cost"),
                )
                ax.annotate(
                    f"{row['global_cost']:,.0f}",
                    (i, max(top, row["global_cost"])),
                    xytext=(0, 6),
                    textcoords="offset points",
                    ha="center",
                    fontsize=8,
                )
            else:
                ax.annotate(
                    "Incomplete",
                    (i, top),
                    xytext=(0, 6),
                    textcoords="offset points",
                    ha="center",
                    color="#D55E00",
                    fontsize=8,
                )
        from matplotlib.ticker import FuncFormatter

        ax.axhline(0, color="#6B7280", linewidth=0.8)
        ax.margins(y=0.12)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
        ax.set_xticks(
            range(len(rows)),
            [
                "Baseline"
                if r["step"] == 0
                else f"Step {r['step']}" + (f"\n{r['year']}" if r["year"] else "")
                for r in rows
            ],
        )
        ax.set_ylabel(f"Present value ({result.currency})")
        period = (
            ""
            if result.period_years is None
            else f" over {result.period_years:g} years"
        )
        ax.set_title(
            f"Global cost{period}, discount rate {result.discount_rate * 100:g} %"
        )
        ax.grid(axis="y", alpha=0.6)
        ax.set_axisbelow(True)
        ax.legend(
            loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=3, frameon=False
        )
        if own_axis:
            figure.tight_layout()
        if show:
            plt.show()
        return figure


def plot_end_of_life(result, *, ax=None, show=False):
    """Return a figure of the known end-of-life impact per module, C1 to C4."""
    try:
        import matplotlib.pyplot as plt
    except ImportError as error:
        raise ImportError(
            "Plotting requires: python -m pip install 'epsm_lca[plot]'"
        ) from error
    from .end_of_life import MODULES

    values = [result.by_module.get(module) for module in MODULES]
    with plt.rc_context(
        {
            "axes.facecolor": "white",
            "figure.facecolor": "white",
            "text.color": "#1F2937",
            "axes.labelcolor": "#1F2937",
            "grid.color": "#E5E7EB",
            "font.family": "sans-serif",
        }
    ):
        own_axis = ax is None
        if own_axis:
            figure, ax = plt.subplots(figsize=(6, 4.5))
        else:
            figure = ax.figure
        known = [(i, v) for i, v in enumerate(values) if v is not None]
        ax.bar([i for i, _ in known], [v for _, v in known], 0.6, color="#0072B2")
        for i, value in enumerate(values):
            if value is None:
                ax.annotate("Missing", (i, 0), ha="center", va="bottom")
        ax.set_xticks(range(len(MODULES)), MODULES)
        ax.set_ylabel("End-of-life climate impact (kg CO2e)")
        title = "End of life of what is in place"
        if not result.complete:
            title += f" (incomplete, {len(result.requirements)} gaps)"
        ax.set_title(title)
        ax.grid(axis="y")
        ax.set_axisbelow(True)
        if own_axis:
            figure.tight_layout()
    if show:
        plt.show()
    return figure


def plot_biogenic(result, *, ax=None, show=False):
    """Return a figure of biogenic uptake and release per step, in kg CO2."""
    try:
        import matplotlib.pyplot as plt
    except ImportError as error:
        raise ImportError(
            "Plotting requires: python -m pip install 'epsm_lca[plot]'"
        ) from error

    steps = result.steps
    series = (
        ("uptake_kgco2", "Uptake (installed)", "#009E73", -0.2),
        ("release_kgco2", "Release (removed)", "#D55E00", 0.2),
    )
    with plt.rc_context(
        {
            "axes.facecolor": "white",
            "figure.facecolor": "white",
            "text.color": "#1F2937",
            "axes.labelcolor": "#1F2937",
            "grid.color": "#E5E7EB",
            "font.family": "sans-serif",
        }
    ):
        own_axis = ax is None
        if own_axis:
            figure, ax = plt.subplots(figsize=(max(6, 1.2 * len(steps) + 3), 4.5))
        else:
            figure = ax.figure
        for key, label, colour, offset in series:
            known = [(i, s[key]) for i, s in enumerate(steps) if s[key] is not None]
            ax.bar(
                [i + offset for i, _ in known],
                [v for _, v in known],
                0.4,
                color=colour,
                label=label,
            )
            for i, step in enumerate(steps):
                if step[key] is None:
                    ax.annotate(
                        "Missing",
                        (i + offset, 0),
                        ha="center",
                        va="bottom",
                        rotation=90,
                    )
        ax.axhline(0, color="#1F2937", linewidth=0.8)
        ax.set_xticks(range(len(steps)), [str(s["step"]) for s in steps])
        ax.set_xlabel("Step (0 is the original building)")
        ax.set_ylabel("Biogenic carbon (kg CO2), not part of GWP-GHG")
        title = "Biogenic carbon by step"
        if not result.complete:
            title += f" (incomplete, {len(result.requirements)} gaps)"
        ax.set_title(title)
        ax.legend(frameon=False)
        ax.grid(axis="y")
        ax.set_axisbelow(True)
        if own_axis:
            figure.tight_layout()
    if show:
        plt.show()
    return figure
