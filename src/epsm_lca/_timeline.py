# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Years of an assessment period, for amounts that differ or are discounted by year."""

from __future__ import annotations

import math


def years(period):
    """Yield (year, share) for years 1..ceil(period); only the last can be partial.

    Examples
    --------
    >>> list(years(2.5))
    [(1, 1.0), (2, 1.0), (3, 0.5)]
    """
    for year in range(1, math.ceil(period) + 1):
        yield year, min(1.0, period - (year - 1))


def present_value(annual, period, *, rate=0.0, escalation=0.0):
    """Sum an annual amount over the period, escalated and discounted each year.

    Year ``t`` is valued at ``annual * (1 + escalation)**t / (1 + rate)**t``. With
    both rates zero this is ``annual * period``.

    Examples
    --------
    >>> present_value(100.0, 2, rate=0.0)
    200.0
    >>> round(present_value(100.0, 2, rate=0.1), 4)
    173.5537
    """
    if annual is None:
        return None
    growth = (1 + escalation) / (1 + rate)
    return math.fsum(annual * share * growth**year for year, share in years(period))


def repay(investment, yearly_savings):
    """Years until a sequence of yearly savings repays an investment; None if never.

    The year that completes repayment is interpolated linearly within that year.

    Examples
    --------
    >>> repay(150.0, [100.0, 100.0])
    1.5
    >>> repay(500.0, [100.0, 100.0]) is None
    True
    """
    if investment is None:
        return None
    if investment <= 0:
        return 0.0
    repaid = 0.0
    for year, value in enumerate(yearly_savings, 1):
        if value > 0 and repaid + value >= investment:
            return year - 1 + (investment - repaid) / value
        repaid += value
    return None


def repay_with_events(investment, yearly_savings, events):
    """Years until savings repay an investment plus later outlays; None if never.

    ``events`` maps a time in years (for example a replacement in year 20) to
    an amount spent at that moment. Savings accrue evenly within each year of
    ``yearly_savings``. The result is the time from which the cumulative
    savings cover every amount spent so far for the rest of the sequence, so an
    outlay that the savings have not repaid by the end gives None.

    Examples
    --------
    >>> repay_with_events(100.0, [100.0, 100.0, 100.0], {2.0: 150.0})
    2.5
    >>> repay_with_events(100.0, [100.0, 100.0], {2.0: 150.0}) is None
    True
    >>> repay_with_events(0.0, [10.0], {}) == 0.0
    True
    """
    if investment is None:
        return None
    savings = list(yearly_savings)
    end = float(len(savings))
    times = sorted(t for t in events if 0 < t <= end)
    if any(not 0 <= t for t in events):
        raise ValueError("Outlay times must not be negative")
    spent = investment + sum(events[t] for t in events if t == 0)
    cumulative = 0.0
    repaid_at = 0.0 if spent <= 0 else None

    def advance(start, stop, saved, spent):
        """Balance moves linearly from start to stop; note the last crossing."""
        nonlocal repaid_at
        rate = savings[int(start)] if start < end else 0.0
        gained = rate * (stop - start)
        before, after = saved - spent, saved + gained - spent
        if after < 0:
            repaid_at = None
        elif before < 0 <= after and rate > 0:
            repaid_at = start + (-before) / rate
        return saved + gained

    edges = sorted({*range(1, len(savings) + 1), *times})
    position = 0.0
    for edge in edges:
        cumulative = advance(position, float(edge), cumulative, spent)
        position = float(edge)
        outlay = sum(events[t] for t in times if t == edge)
        if outlay:
            spent += outlay
            if cumulative - spent < 0:
                repaid_at = None
            elif repaid_at is None:
                repaid_at = position
    return repaid_at


def discounted_payback(investment, annual_saving, *, rate=0.0, escalation=0.0):
    """Years until discounted savings repay an investment; None if never.

    The year that completes repayment is interpolated linearly. Savings that
    shrink in value faster than they accumulate never repay; the search stops
    after 1,000 years.

    Examples
    --------
    >>> discounted_payback(250.0, 100.0)
    2.5
    >>> discounted_payback(1000.0, 100.0, rate=0.1) is None
    True
    """
    if annual_saving is None or annual_saving <= 0:
        return None
    growth = (1 + escalation) / (1 + rate)
    return repay(investment, (annual_saving * growth**t for t in range(1, 1001)))
