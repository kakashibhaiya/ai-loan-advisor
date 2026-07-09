"""HTTP routes. Handlers stay thin: validate (via schemas) → call core/services → return.

Flow:
  POST /api/session    mock login → bearer token bound to a user_id
  POST /api/recommend  borrower profile → deterministic recommendation (stored per-user)
  POST /api/chat       question → LLM answer grounded in that user's recommendation
  GET  /api/summary    downloadable text summary of the recommendation (bonus)
  GET  /api/catalog    public product catalog
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from app.api.deps import CurrentUser, LLMServiceDep, RepositoryDep
from app.core.catalog import catalog_for_prompt
from app.core.recommend import recommend
from app.exceptions import ProfileRequiredError
from app.schemas.models import (
    BorrowerProfile,
    ChatRequest,
    ChatResponse,
    RecommendationResponse,
    SessionRequest,
    SessionResponse,
)

router = APIRouter(prefix="/api", tags=["loan-advisor"])


@router.get("/catalog")
def get_catalog() -> dict:
    return {"catalog": catalog_for_prompt()}


@router.post("/session", response_model=SessionResponse)
def create_session(req: SessionRequest, repo: RepositoryDep) -> SessionResponse:
    token = repo.create_session(req.user_id)
    return SessionResponse(token=token, user_id=req.user_id)


@router.post("/recommend", response_model=RecommendationResponse)
def api_recommend(
    profile: BorrowerProfile, user_id: CurrentUser, repo: RepositoryDep
) -> RecommendationResponse:
    result = recommend(profile)
    repo.set_recommendation(user_id, profile.model_dump(mode="json"), result)
    return result


@router.post("/chat", response_model=ChatResponse)
def api_chat(req: ChatRequest, user_id: CurrentUser, repo: RepositoryDep, llm: LLMServiceDep) -> ChatResponse:
    state = repo.get_state(user_id)
    if not state.recommendation:
        raise ProfileRequiredError("Submit your profile first (get a recommendation) before chatting.")

    repo.append_history(user_id, "user", req.message)
    reply = llm.advise(
        user_message=req.message,
        catalog=catalog_for_prompt(),
        recommendation=state.recommendation,
        history=state.history,
    )
    repo.append_history(user_id, "assistant", reply)
    return ChatResponse(reply=reply)


@router.get("/summary", response_class=PlainTextResponse)
def api_summary(user_id: CurrentUser, repo: RepositoryDep) -> str:
    state = repo.get_state(user_id)
    if not state.recommendation:
        raise ProfileRequiredError("No recommendation yet.")
    return _render_summary(state.recommendation)


def _render_summary(rec: RecommendationResponse) -> str:
    p = rec.profile
    lines = [
        "AI LOAN ADVISOR — RECOMMENDATION SUMMARY",
        "=" * 44,
        f"Requested amount : ₹{p.loan_amount:,.0f}",
        f"Purpose          : {p.purpose}",
        f"Monthly income   : ₹{p.monthly_income:,.0f}",
        f"Existing EMI     : ₹{p.existing_emi:,.0f}",
        f"Preferred tenure : {p.preferred_tenure} months",
        f"Employment       : {p.employment_type.value}   Risk: {p.risk_profile.value}",
        "",
        "ELIGIBLE PRODUCTS (ranked):",
    ]
    if not rec.eligible:
        lines.append("  (none — try a longer tenure, lower amount, or check eligibility notes)")
    for i, r in enumerate(rec.eligible, 1):
        e = r.emi
        lines += [
            f"  {i}. {r.product_name}",
            f"     Rate {r.rate_used:.1f}% | Tenure {r.tenure_used} mo | EMI ₹{e.emi:,.0f}",
            f"     Total repayment ₹{e.total_payment:,.0f} (interest ₹{e.total_interest:,.0f})",
        ]
    lines += ["", "NOT ELIGIBLE:"]
    for r in rec.ineligible:
        lines.append(f"  - {r.product_name}: {r.reasons[0] if r.reasons else 'n/a'}")
    lines += [
        "",
        "DISCLAIMER: Estimates only. Final approval, rate, and terms depend on underwriting,",
        "verification, and credit assessment. This is not a loan offer or financial advice.",
    ]
    return "\n".join(lines)
