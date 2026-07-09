"""Unit tests for the eligibility + recommendation engine."""

from app.core.recommend import recommend
from app.schemas.models import BorrowerProfile, EmploymentType, RiskProfile


def _profile(**kw) -> BorrowerProfile:
    base = dict(loan_amount=500_000, purpose="debt_consolidation", monthly_income=80_000,
                existing_emi=5_000, preferred_tenure=36,
                employment_type=EmploymentType.salaried, risk_profile=RiskProfile.medium)
    base.update(kw)
    return BorrowerProfile(**base)


def test_salaried_gets_ranked_recommendation():
    out = recommend(_profile())
    assert out.best_product_id is not None
    ids = [r.product_id for r in out.eligible]
    assert "personal_loan" in ids
    # eligible list is sorted by suitability descending
    scores = [r.suitability_score for r in out.eligible]
    assert scores == sorted(scores, reverse=True)
    for r in out.eligible:
        assert r.emi and r.emi.emi > 0


def test_income_floor_blocks_sme():
    out = recommend(_profile(loan_amount=300_000, purpose="business", monthly_income=40_000,
                             employment_type=EmploymentType.self_employed))
    sme = next(r for r in out.ineligible if r.product_id == "sme_loan")
    assert not sme.eligible
    assert any("income" in reason.lower() for reason in sme.reasons)


def test_affordability_blocks_unaffordable_emi():
    out = recommend(_profile(loan_amount=2_000_000, monthly_income=30_000,
                             preferred_tenure=12, risk_profile=RiskProfile.high))
    pl = next(r for r in out.ineligible if r.product_id == "personal_loan")
    assert not pl.eligible
    assert any("affordab" in reason.lower() for reason in pl.reasons)


def test_collateral_gate_unlocks_secured_loan():
    without = recommend(_profile(has_collateral=False))
    with_coll = recommend(_profile(has_collateral=True))
    assert "secured_loan" not in [r.product_id for r in without.eligible]
    assert "secured_loan" in [r.product_id for r in with_coll.eligible]


def test_risk_profile_raises_rate():
    low = recommend(_profile(risk_profile=RiskProfile.low)).eligible
    high = recommend(_profile(risk_profile=RiskProfile.high)).eligible
    low_pl = next(r for r in low if r.product_id == "personal_loan")
    high_pl = next(r for r in high if r.product_id == "personal_loan")
    assert high_pl.rate_used > low_pl.rate_used
