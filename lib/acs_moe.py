"""
Margin-of-error arithmetic for American Community Survey estimates.

ACS publishes a margin of error beside every estimate, at 90% confidence. Those
MOEs do not add. Summing them, or ignoring them and treating a survey estimate
as a count, both understate uncertainty — and they do it worst in small areas,
which is exactly where this index most needs to be honest, because small areas
are where its headline finding lives.

Three operations, in the order the pipeline needs them:

  1. A COUNT built from several published lines (uninsured is the sum of
     eighteen B27001 cells).
  2. A COUNT rolled up across tracts into a ZCTA.
  3. A PERCENTAGE derived from two counts that were themselves aggregated.

(1) and (2) are the same operation: the MOE of a sum of independent estimates
is the root of the sum of squares. (3) is not, and it is where implementations
usually go wrong — see moe_of_proportion.

Everything here follows the Census Bureau's published formulas in
"Understanding and Using American Community Survey Data", Appendix 3.
"""
from __future__ import annotations

import numpy as np

#: ACS margins of error are published at 90% confidence, not 95%. Dividing by
#: 1.96 — the reflex — would understate every standard error by 16%.
Z90 = 1.645


def se_from_moe(moe):
    """Standard error from a 90% margin of error."""
    return np.asarray(moe, dtype=float) / Z90


def moe_of_sum(*moes, zeros_estimate=None):
    """
    MOE of a sum of independent estimates: sqrt(sum of squares).

    Also correct for a difference, since the variance of a difference of
    independent estimates is the same as that of their sum.

    THE ZERO-ESTIMATE RULE. When several of the components being added are
    themselves zero, the Census guidance is to use the MOE of only ONE of them
    rather than all, because a zero-estimate MOE reflects the smallest
    detectable value rather than sampling variation around a real count, and
    including a dozen of them inflates the total for no reason. Pass the
    component estimates as `zeros_estimate` to apply it; omit them and the
    plain root-sum-square is used.
    """
    arr = np.stack([np.asarray(m, dtype=float) for m in moes], axis=0)

    if zeros_estimate is not None:
        est = np.stack([np.asarray(e, dtype=float) for e in zeros_estimate], axis=0)
        if est.shape != arr.shape:
            raise ValueError("zeros_estimate must align with the MOEs given")
        is_zero = est == 0
        # Keep the largest MOE among the zero components, drop the rest.
        keep = ~is_zero
        largest_zero = np.where(is_zero, arr, -np.inf).max(axis=0)
        contribution = np.where(keep, arr, 0.0)
        total = np.nansum(np.square(contribution), axis=0)
        any_zero = is_zero.any(axis=0)
        total = total + np.where(any_zero & np.isfinite(largest_zero),
                                 np.square(np.where(np.isfinite(largest_zero),
                                                    largest_zero, 0.0)), 0.0)
        return np.sqrt(total)

    return np.sqrt(np.nansum(np.square(arr), axis=0))


def moe_of_proportion(num, den, moe_num, moe_den):
    """
    MOE of a proportion whose numerator is a SUBSET of its denominator.

    Uninsured people are a subset of people whose coverage status was
    determined; no-vehicle households are a subset of all households. That
    subset relationship is what makes this a proportion rather than a ratio,
    and it earns a MINUS sign:

        MOE(p) = (1 / den) * sqrt( MOE(num)^2 - p^2 * MOE(den)^2 )

    THE PART EVERYONE GETS WRONG. That radicand can go negative — the
    numerator and denominator are not independent, and the formula's
    correction can overshoot. It is not an error and it must not be clipped to
    zero, which would report a percentage as exactly certain. The Census
    instruction is to fall back to the RATIO formula, which drops the subset
    assumption and adds instead of subtracting:

        MOE(r) = (1 / den) * sqrt( MOE(num)^2 + r^2 * MOE(den)^2 )

    That is conservative, which is the right direction to be wrong in. This
    returns a percentage-point MOE, matching the percent scale the pipeline
    carries these on.
    """
    num = np.asarray(num, dtype=float)
    den = np.asarray(den, dtype=float)
    moe_num = np.asarray(moe_num, dtype=float)
    moe_den = np.asarray(moe_den, dtype=float)

    with np.errstate(divide="ignore", invalid="ignore"):
        p = np.where(den > 0, num / den, np.nan)
        radicand = np.square(moe_num) - np.square(p) * np.square(moe_den)
        # Negative radicand -> not a subset after all, as far as the variances
        # are concerned. Add rather than subtract.
        fallback = np.square(moe_num) + np.square(p) * np.square(moe_den)
        safe = np.where(radicand < 0, fallback, radicand)
        moe = np.where(den > 0, np.sqrt(safe) / den, np.nan)

    return moe * 100.0   # proportion -> percentage points


def proportion_fell_back(num, den, moe_num, moe_den):
    """
    Which rows needed the ratio fallback.

    Reported rather than hidden: a high fallback rate means the subset
    assumption is doing badly across the board, which is worth knowing about
    the data rather than silently absorbing.
    """
    num = np.asarray(num, dtype=float)
    den = np.asarray(den, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        p = np.where(den > 0, num / den, np.nan)
        radicand = (np.square(np.asarray(moe_num, dtype=float))
                    - np.square(p) * np.square(np.asarray(moe_den, dtype=float)))
    return radicand < 0
