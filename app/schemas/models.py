"""Pydantic models: domain entities + API request/response contracts.

Using Pydantic everywhere gives us validation at the boundary (bad input → 422 with a
clear message) and self-documenting OpenAPI docs at /docs.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


# --- Enums (constrain free-text inputs) --------------------------------------
class EmploymentType(StrEnum):
    salaried = "salaried"
    self_employed = "self_employed"


class RiskProfile(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"


# --- Domain: catalog ----------------------------------------------------------
class Product(BaseModel):
    """A loan product loaded from the catalog data file."""

    id: str
    name: str
    base_rate: float = Field(ge=0)
    min_amount: float = Field(gt=0)
    max_amount: float = Field(gt=0)
    min_tenure: int = Field(gt=0)
    max_tenure: int = Field(gt=0)
    allowed_employment: list[EmploymentType]
    min_monthly_income: float = Field(ge=0)
    max_foir: float = Field(gt=0, le=1)
    good_for: list[str]
    requires_collateral: bool = False
    requires_existing_loan: bool = False
    notes: str = ""
    risk_premium: dict[str, float]

    def rate_for(self, risk: RiskProfile) -> float:
        """Annual rate after applying the risk-based premium."""
        return self.base_rate + self.risk_premium.get(risk.value, self.risk_premium.get("medium", 0.0))


# --- Domain: EMI --------------------------------------------------------------
class EmiBreakdown(BaseModel):
    principal: float
    annual_rate_pct: float
    tenure_months: int
    emi: float
    total_payment: float
    total_interest: float


# --- API: requests ------------------------------------------------------------
class SessionRequest(BaseModel):
    user_id: str = Field(default="demo_user", min_length=1, max_length=64)


class BorrowerProfile(BaseModel):
    """Borrower inputs. All validated at the API boundary."""

    loan_amount: float = Field(gt=0, description="Requested principal, ₹")
    purpose: str = "general"
    monthly_income: float = Field(ge=0, description="Net monthly income, ₹")
    existing_emi: float = Field(default=0, ge=0, description="Sum of current EMIs, ₹")
    preferred_tenure: int = Field(default=36, gt=0, le=360, description="Months")
    employment_type: EmploymentType = EmploymentType.salaried
    risk_profile: RiskProfile = RiskProfile.medium
    has_existing_loan: bool = False
    has_collateral: bool = False

    @field_validator("purpose")
    @classmethod
    def _normalise_purpose(cls, v: str) -> str:
        return v.strip().lower().replace(" ", "_") or "general"


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


# --- API: responses -----------------------------------------------------------
class Recommendation(BaseModel):
    product_id: str
    product_name: str
    eligible: bool
    emi: EmiBreakdown | None = None
    tenure_used: int = 0
    rate_used: float = 0.0
    foir_after: float = 0.0
    reasons: list[str] = Field(default_factory=list)
    suitability_score: float = 0.0


class RecommendationResponse(BaseModel):
    profile: BorrowerProfile
    eligible: list[Recommendation]
    ineligible: list[Recommendation]
    best_product_id: str | None


class SessionResponse(BaseModel):
    token: str
    user_id: str


class ChatResponse(BaseModel):
    reply: str
