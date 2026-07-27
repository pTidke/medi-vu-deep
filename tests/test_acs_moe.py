"""
ACS margin-of-error arithmetic.

These pin formulas, not outputs, because every failure mode here produces a
number that looks like a margin of error. Adding MOEs instead of combining them
in quadrature gives a bigger number; using 1.96 instead of 1.645 gives a smaller
one; clipping a negative radicand to zero gives a percentage reported as exactly
certain. None of those crash, and none look wrong in a table.
"""
from __future__ import annotations

import numpy as np
import pytest

from lib.acs_moe import (
    Z90,
    moe_of_proportion,
    moe_of_sum,
    proportion_fell_back,
    se_from_moe,
)


# ---- confidence level -------------------------------------------------------

def test_acs_moes_are_ninety_percent_not_ninety_five():
    # The reflex is 1.96. ACS publishes at 90%, so 1.96 would understate every
    # standard error in the pipeline by about 16%.
    assert Z90 == pytest.approx(1.645)
    assert se_from_moe(164.5) == pytest.approx(100.0)


# ---- sums -------------------------------------------------------------------

def test_moe_of_sum_combines_in_quadrature_not_linearly():
    # Three identical components: quadrature gives sqrt(3)x, adding gives 3x.
    got = moe_of_sum(100.0, 100.0, 100.0)
    assert got == pytest.approx(100.0 * np.sqrt(3))
    assert got < 300.0


def test_moe_of_sum_is_the_pythagorean_case_for_two():
    assert moe_of_sum(3.0, 4.0) == pytest.approx(5.0)


def test_moe_of_sum_is_vectorised_over_areas():
    got = moe_of_sum(np.array([3.0, 6.0]), np.array([4.0, 8.0]))
    assert got == pytest.approx([5.0, 10.0])


def test_zero_components_contribute_only_once():
    # A zero estimate's MOE describes the smallest detectable value, not
    # variation around a real count. Twelve of them in a sum would inflate the
    # total for no reason, so only the largest is kept.
    moes = [50.0, 20.0, 20.0, 20.0]
    ests = [100.0, 0.0, 0.0, 0.0]
    kept_one = moe_of_sum(*moes, zeros_estimate=ests)
    all_of_them = moe_of_sum(*moes)
    assert kept_one == pytest.approx(np.sqrt(50.0**2 + 20.0**2))
    assert kept_one < all_of_them


def test_zero_rule_is_a_no_op_when_nothing_is_zero():
    moes, ests = [30.0, 40.0], [10.0, 20.0]
    assert (moe_of_sum(*moes, zeros_estimate=ests)
            == pytest.approx(moe_of_sum(*moes)))


# ---- derived percentages ----------------------------------------------------

def test_proportion_formula_subtracts_when_the_numerator_is_a_subset():
    # 200 of 1000, MOEs 50 and 80.  p = 0.2
    # (1/1000) * sqrt(50^2 - 0.2^2 * 80^2) = sqrt(2500 - 256)/1000
    expected = np.sqrt(2500 - 0.04 * 6400) / 1000 * 100
    assert moe_of_proportion(200, 1000, 50, 80) == pytest.approx(expected)


def test_proportion_is_tighter_than_the_ratio_it_falls_back_to():
    # The subset correction can only reduce the MOE; that is the whole point of
    # using it when it applies.
    sub = moe_of_proportion(200, 1000, 50, 80)
    ratio = np.sqrt(2500 + 0.04 * 6400) / 1000 * 100
    assert sub < ratio


def test_negative_radicand_falls_back_instead_of_clipping_to_zero():
    # A tiny numerator MOE against a large denominator MOE drives the radicand
    # negative. Clipping would publish "0.0 percentage points" — a survey
    # estimate reported as exactly certain.
    num, den, m_num, m_den = 500.0, 1000.0, 1.0, 400.0
    assert proportion_fell_back(num, den, m_num, m_den)
    got = moe_of_proportion(num, den, m_num, m_den)
    assert got > 0
    expected = np.sqrt(1.0**2 + 0.25 * 400.0**2) / 1000 * 100
    assert got == pytest.approx(expected)


def test_fallback_is_flagged_only_where_it_happened():
    num = np.array([200.0, 500.0])
    den = np.array([1000.0, 1000.0])
    m_num = np.array([50.0, 1.0])
    m_den = np.array([80.0, 400.0])
    assert proportion_fell_back(num, den, m_num, m_den).tolist() == [False, True]


def test_zero_denominator_gives_no_margin_rather_than_infinity():
    got = moe_of_proportion(np.array([0.0]), np.array([0.0]),
                            np.array([10.0]), np.array([10.0]))
    assert np.isnan(got[0])


def test_result_is_in_percentage_points():
    # p = 0.5 on a denominator of 100 with a numerator MOE of 10 is a 10
    # percentage-point MOE, not 0.1.
    got = moe_of_proportion(50.0, 100.0, 10.0, 0.0)
    assert got == pytest.approx(10.0)
