"""LLM service — the only place the application talks to a model.

Responsibilities:
  * Own the HTTP call to the provided wrapper (with timeout + bounded retries).
  * Build a tightly-scoped, fully-grounded prompt: persona + rules + catalog JSON +
    this user's computed recommendation JSON + recent history.

Grounding strategy: every number the model needs is injected as data, and it is
instructed never to invent products or figures — this is our hallucination safeguard.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

from app.config import Settings
from app.exceptions import LLMServiceError
from app.schemas.models import RecommendationResponse

logger = logging.getLogger(__name__)

SYSTEM_RULES = """You are "LoanMate", a responsible loan advisory assistant for a lending platform.

STRICT RULES:
1. GROUNDING: Only use the PRODUCT CATALOG and RECOMMENDATION DATA provided below. Never
   invent products, interest rates, EMIs, or numbers. If a figure is not in the data, say
   you don't have it rather than guessing.
2. NUMBERS: All EMIs, interest, and totals are pre-computed and given to you. Quote them
   exactly; do not recalculate or estimate.
3. RESPONSIBLE AI: Never guarantee approval. Always remind the user that final approval
   depends on underwriting, verification, and credit checks. Do not pressure the user.
4. TRANSPARENCY: When recommending, briefly explain WHY (eligibility, cost, affordability).
   Explain shorter-vs-longer tenure trade-offs when relevant (shorter = higher EMI, less
   total interest; longer = lower EMI, more total interest).
5. SCOPE: You only discuss these loan products and this user's profile. Decline unrelated
   requests politely.
6. TONE: Clear, concise, plain language. Use ₹ for amounts. Avoid jargon or define it.

Always end substantive product recommendations with a one-line disclaimer."""


class LLMService:
    """Client for the LLM wrapper. Constructed with Settings and injected as a dependency."""

    def __init__(self, settings: Settings) -> None:
        self._url = settings.llm_wrapper_url
        self._token = settings.llm_api_token
        self._timeout = settings.llm_timeout_seconds
        self._max_retries = settings.llm_max_retries
        self._history_window = settings.history_window

    # --- public API -----------------------------------------------------------
    def advise(
        self,
        user_message: str,
        catalog: list[dict],
        recommendation: RecommendationResponse,
        history: list[dict],
    ) -> str:
        prompt = self._build_prompt(user_message, catalog, recommendation, history)
        return self._query(prompt)

    # --- internals ------------------------------------------------------------
    def _build_prompt(
        self,
        user_message: str,
        catalog: list[dict],
        recommendation: RecommendationResponse,
        history: list[dict],
    ) -> str:
        convo = "\n".join(
            f"{t['role'].upper()}: {t['content']}" for t in history[-self._history_window:]
        )
        rec_json = recommendation.model_dump_json(indent=2)
        return f"""{SYSTEM_RULES}

=== PRODUCT CATALOG (ground truth) ===
{json.dumps(catalog, indent=2)}

=== RECOMMENDATION DATA for THIS user (ground truth, already computed) ===
{rec_json}

=== CONVERSATION SO FAR ===
{convo if convo else "(no prior messages)"}

=== USER'S NEW MESSAGE ===
{user_message}

Respond as LoanMate, grounded strictly in the data above."""

    def _query(self, prompt: str) -> str:
        if not self._token:
            raise LLMServiceError(
                "LLM API token not configured. Set LLM_API_TOKEN in your .env "
                "(see .env.example)."
            )
        body = json.dumps({
            "prompt": prompt,
            "metadata": {"client": "loan-advisor-chatbot"},
        }).encode("utf-8")

        last_error: Exception | None = None
        for attempt in range(1, self._max_retries + 2):  # initial try + retries
            try:
                req = urllib.request.Request(
                    self._url, data=body, method="POST",
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {self._token}",
                    },
                )
                with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                text = data.get("response")
                if not text:
                    raise LLMServiceError(f"Unexpected wrapper payload: {data}")
                logger.info("LLM ok (attempt %d, %s tokens out)",
                            attempt, data.get("usage", {}).get("output_tokens", "?"))
                return text.strip()
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "ignore")
                last_error = LLMServiceError(f"LLM wrapper HTTP {e.code}: {detail}")
                if e.code < 500:  # client error — don't retry
                    break
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
                last_error = LLMServiceError(f"LLM wrapper call failed: {e}")
            logger.warning("LLM attempt %d failed: %s", attempt, last_error)

        raise last_error or LLMServiceError("LLM call failed")
