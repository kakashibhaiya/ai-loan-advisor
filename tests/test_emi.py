"""Unit tests for the EMI math — proving the chatbot quotes correct numbers."""

import math

import pytest

from app.core.emi import compute_emi, foir


def test_emi_standard_case():
    # ₹1,000,000 @ 10% for 120 months -> EMI ≈ 13,215
    b = compute_emi(1_000_000, 10.0, 120)
    assert b.emi == pytest.approx(13215, abs=2)
    # totals are derived from the rounded EMI, so displayed EMI × tenure == displayed total
    assert b.total_payment == pytest.approx(b.emi * 120, abs=0.01)
    assert b.total_interest == pytest.approx(b.total_payment - 1_000_000, abs=0.01)


def test_emi_500k_12pct_36m():
    # ₹500,000 @ 12% for 36 months -> EMI ≈ 16,607
    assert compute_emi(500_000, 12.0, 36).emi == pytest.approx(16607, abs=2)


def test_emi_zero_interest_is_straight_line():
    b = compute_emi(120_000, 0.0, 12)
    assert b.emi == pytest.approx(10_000)
    assert b.total_interest == pytest.approx(0)


def test_longer_tenure_lowers_emi_but_costs_more_interest():
    short = compute_emi(500_000, 14.0, 24)
    long = compute_emi(500_000, 14.0, 60)
    assert long.emi < short.emi
    assert long.total_interest > short.total_interest


@pytest.mark.parametrize("principal,tenure", [(0, 12), (-1, 12), (100000, 0)])
def test_invalid_inputs_raise(principal, tenure):
    with pytest.raises(ValueError):
        compute_emi(principal, 10.0, tenure)


def test_foir_ratio_and_zero_income_guard():
    assert foir(100_000, 10_000, 20_000) == pytest.approx(0.30)
    assert math.isinf(foir(0, 0, 1_000))
