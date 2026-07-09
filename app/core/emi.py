"""EMI and loan-cost math — the numeric source of truth.

Pure functions with no I/O and no LLM. Every figure the chatbot ever quotes originates
here, which is what makes the advice numerically correct and auditable.
"""

from __future__ import annotations

from app.schemas.models import EmiBreakdown


def compute_emi(principal: float, annual_rate_pct: float, tenure_months: int) -> EmiBreakdown:
    """Standard reducing-balance EMI.

        EMI = P · r · (1+r)^n / ((1+r)^n − 1)

    where ``r`` is the monthly rate (annual% / 12 / 100) and ``n`` the tenure in months.
    The zero-interest case degrades to straight-line repayment.

    Raises:
        ValueError: on non-positive principal/tenure or negative rate.
    """
    if principal <= 0:
        raise ValueError("principal must be positive")
    if tenure_months <= 0:
        raise ValueError("tenure_months must be positive")
    if annual_rate_pct < 0:
        raise ValueError("annual_rate_pct cannot be negative")

    r = annual_rate_pct / 12 / 100
    n = tenure_months

    if r == 0:
        emi = principal / n
    else:
        factor = (1 + r) ** n
        emi = principal * r * factor / (factor - 1)

    # Round the EMI first, then derive totals from the rounded figure so the numbers the
    # user sees are internally consistent (displayed EMI × tenure == displayed total).
    emi = round(emi, 2)
    total_payment = round(emi * n, 2)
    return EmiBreakdown(
        principal=round(principal, 2),
        annual_rate_pct=round(annual_rate_pct, 4),
        tenure_months=n,
        emi=emi,
        total_payment=total_payment,
        total_interest=round(total_payment - principal, 2),
    )


def foir(monthly_income: float, existing_emi: float, new_emi: float) -> float:
    """Fixed Obligation to Income Ratio = (all EMIs) / monthly income.

    Lenders cap this (commonly ~0.5) so repayment stays affordable. Returns +inf when
    income is zero so the caller treats it as unaffordable.
    """
    if monthly_income <= 0:
        return float("inf")
    return (existing_emi + new_emi) / monthly_income
