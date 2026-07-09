"""Recommendation engine — deterministic eligibility, costing and ranking.

The LLM never decides eligibility or computes numbers. This module filters the catalog
against the borrower profile, computes real EMIs, applies the affordability (FOIR) check,
and ranks the survivors. Its output is the *only* ground truth the LLM speaks from.
"""

from __future__ import annotations

import logging

from app.core.catalog import load_catalog
from app.core.emi import compute_emi, foir
from app.schemas.models import BorrowerProfile, Product, Recommendation, RecommendationResponse

logger = logging.getLogger(__name__)


def _clamp_tenure(product: Product, preferred: int) -> int:
    return max(product.min_tenure, min(product.max_tenure, preferred))


def evaluate_product(product: Product, profile: BorrowerProfile) -> Recommendation:
    """Assess a single product for a borrower: gates → cost → affordability → score.

    Note: we append to ``rec.reasons`` (not a local list) throughout — Pydantic copies
    a list passed to the constructor, so post-construction mutations must target the model.
    """
    rate = product.rate_for(profile.risk_profile)
    tenure = _clamp_tenure(product, profile.preferred_tenure)
    rec = Recommendation(
        product_id=product.id, product_name=product.name,
        eligible=True, tenure_used=tenure, rate_used=rate,
    )

    # --- Hard eligibility gates ------------------------------------------------
    if profile.employment_type not in product.allowed_employment:
        rec.eligible = False
        allowed = [e.value for e in product.allowed_employment]
        rec.reasons.append(
            f"Requires employment type in {allowed}; you are '{profile.employment_type.value}'."
        )
    if profile.monthly_income < product.min_monthly_income:
        rec.eligible = False
        rec.reasons.append(
            f"Minimum monthly income ₹{product.min_monthly_income:,.0f} required; "
            f"profile has ₹{profile.monthly_income:,.0f}."
        )
    if not (product.min_amount <= profile.loan_amount <= product.max_amount):
        rec.eligible = False
        rec.reasons.append(
            f"Amount must be between ₹{product.min_amount:,.0f} and ₹{product.max_amount:,.0f}."
        )
    if product.requires_collateral and not profile.has_collateral:
        rec.eligible = False
        rec.reasons.append("Requires pledged collateral.")
    if product.requires_existing_loan and not profile.has_existing_loan:
        rec.eligible = False
        rec.reasons.append("Requires an existing loan to top up.")

    if tenure != profile.preferred_tenure:
        rec.reasons.append(
            f"Tenure adjusted to {tenure} mo to fit product range "
            f"{product.min_tenure}-{product.max_tenure}."
        )

    if not rec.eligible:
        return rec

    # --- Affordability (FOIR) --------------------------------------------------
    breakdown = compute_emi(profile.loan_amount, rate, tenure)
    ratio = foir(profile.monthly_income, profile.existing_emi, breakdown.emi)
    rec.emi = breakdown
    rec.foir_after = round(ratio, 4)

    if ratio > product.max_foir:
        rec.eligible = False
        rec.reasons.append(
            f"Affordability: total EMIs would be {ratio * 100:.0f}% of income "
            f"(cap {product.max_foir * 100:.0f}%). Try a longer tenure or lower amount."
        )
        return rec

    rec.reasons.append(
        f"Eligible: EMI ₹{breakdown.emi:,.0f}/mo at {rate:.1f}% for {tenure} mo; "
        f"total repayment ₹{breakdown.total_payment:,.0f} "
        f"(interest ₹{breakdown.total_interest:,.0f}). Obligations {ratio * 100:.0f}% of income."
    )

    # --- Suitability score (higher = better) -----------------------------------
    score = 100.0
    score -= (breakdown.total_interest / profile.loan_amount) * 40   # cheaper credit ranks higher
    if profile.purpose in product.good_for:
        score += 15                                                  # purpose match
    score += (product.max_foir - ratio) * 20                         # affordability headroom
    rec.suitability_score = round(score, 2)
    return rec


def recommend(profile: BorrowerProfile) -> RecommendationResponse:
    """Evaluate every catalog product and return ranked eligible + ineligible sets."""
    recs = [evaluate_product(p, profile) for p in load_catalog()]
    eligible = sorted((r for r in recs if r.eligible), key=lambda r: r.suitability_score, reverse=True)
    ineligible = [r for r in recs if not r.eligible]
    best = eligible[0].product_id if eligible else None
    logger.info(
        "recommend: amount=%s employment=%s -> %d eligible, best=%s",
        profile.loan_amount, profile.employment_type.value, len(eligible), best,
    )
    return RecommendationResponse(
        profile=profile, eligible=eligible, ineligible=ineligible, best_product_id=best,
    )
