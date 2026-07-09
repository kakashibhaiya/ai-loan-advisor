# AI Loan Advisor Chatbot

A conversational loan advisory assistant for a fintech lending platform. It takes a
borrower's financial profile, **deterministically** computes eligibility and EMIs across a
mock product catalog, and uses an LLM **only to explain the pre-computed results** in plain
language — with grounding, transparency, and responsible-AI safeguards.

> Prototype for the "SE Case 10 — AI Loan Advisor Chatbot" assessment. Mock data only.
> Not a real loan offer or financial advice.

---

## Quick start

```bash
# option A — one command (creates venv, installs, runs)
./run.sh

# option B — manual
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8077
```

Open **http://localhost:8077** for the chat UI, or **/docs** for interactive API docs.

Configuration is via environment / `.env` (see `.env.example`). **The LLM API token is
not committed to the repo** (security best practice) — set it before running:

```bash
cp .env.example .env
# then edit .env and paste the token from the assessment email into LLM_API_TOKEN
```

Run the test suite (offline — the LLM is stubbed):

```bash
pip install -r requirements-dev.txt
pytest                       # 22 tests
ruff check .                 # lint
```

---

## Project structure

```
.
├── app/
│   ├── main.py                 # app factory: logging, routes, static, exception handlers
│   ├── config.py               # typed settings (pydantic-settings), env-driven
│   ├── exceptions.py           # domain exceptions (decoupled from HTTP)
│   ├── api/
│   │   ├── deps.py             # DI: auth (bearer → user_id), service injection
│   │   └── routes.py           # thin HTTP handlers
│   ├── core/                   # === domain logic, no I/O, no framework ===
│   │   ├── emi.py              # EMI / interest / FOIR math
│   │   ├── catalog.py          # loads + validates the product catalog
│   │   └── recommend.py        # eligibility gates → costing → affordability → ranking
│   ├── schemas/
│   │   └── models.py           # Pydantic domain + request/response models
│   ├── services/               # === infrastructure adapters ===
│   │   ├── llm.py              # LLM wrapper client + grounded prompt builder
│   │   └── store.py            # SessionRepository (abstract) + InMemoryRepository
│   └── data/
│       └── catalog.json        # mock product catalog (data separated from logic)
├── static/index.html           # single-page chat UI
├── tests/                       # unit (emi, recommend) + API/integration tests
├── pyproject.toml               # deps, pytest & ruff config
├── requirements*.txt · .env.example · run.sh · .gitignore
```

### Architecture at a glance

```
 Browser UI ─► FastAPI (app/main.py, app/api)
                    │  auth dependency resolves bearer token → user_id
                    ▼
        ┌───────────────────────────┐        ┌──────────────────────────┐
        │ core/ (pure domain)       │        │ services/ (infrastructure)│
        │  recommend ─► emi         │        │  llm  ─► LLM wrapper       │
        │  catalog  ◄─ data/*.json  │        │  store (repository)        │
        └───────────────────────────┘        └──────────────────────────┘
```

**Layering rule:** `core/` is pure and framework-free (fully unit-testable); `services/`
wraps external systems behind interfaces; `api/` is a thin translation layer. Dependencies
point inward — the domain never imports FastAPI.

---

## The key design decision

**The LLM never does math or decides eligibility.** `core/recommend.py` + `core/emi.py`
compute every number and every eligible/ineligible verdict in plain Python. That result is
injected into the prompt as the *only* ground truth; the model's job is purely to phrase it.

This is what earns the grading criteria:
- **Calculation correctness** → the EMI formula is isolated and unit-tested.
- **Grounding / no hallucination** → the model is given exact figures + the closed product
  set and told never to invent numbers or products. (Verified live: it quotes the exact
  computed EMI, e.g. ₹21,861.18.)
- **Responsible AI** → system rules forbid guaranteeing approval and require a disclaimer.

---

## Prompt strategy (`app/services/llm.py`)

The prompt has four grounded sections:

1. **System rules** — persona "LoanMate" + hard constraints: ground strictly in the given
   data, never invent numbers/products, never guarantee approval, always disclaim, explain
   tenure trade-offs, stay in scope, plain language.
2. **Product catalog JSON** — the closed set of products it may discuss.
3. **This user's recommendation JSON** — pre-computed eligible/ineligible products with
   exact EMIs, rates, tenures, FOIR, and human-readable reasons.
4. **Recent conversation + the new message** (last N turns, N configurable).

**Hallucination safeguards:** numbers computed in code; model constrained to the injected
catalog; eligibility verdicts pre-decided; explicit "if a figure isn't in the data, say you
don't have it." **Resilience:** the client retries transient/5xx errors with a bounded
count and surfaces a clean `502` on failure.

---

## Domain logic

**EMI** (reducing balance): `EMI = P·r·(1+r)ⁿ / ((1+r)ⁿ − 1)`, `r = annual%/12/100`,
`n = months`; 0% degrades to straight-line. Totals are derived from the rounded EMI so the
displayed EMI × tenure equals the displayed total.

**Eligibility gates** (per product): employment type, min income, amount range, collateral /
existing-loan requirements. **Affordability (FOIR):** `(existing+new EMI)/income` must be ≤
the product's cap; failing it marks the product ineligible with a hint (longer tenure / lower
amount). **Ranking:** a suitability score rewards cheaper credit, purpose match, and
affordability headroom. **Rates** carry a risk premium by borrower risk profile.

Catalog: Personal Loan, Salary Advance, BNPL, SME/Business Loan, Top-up Loan, Secured Loan
— defined in `app/data/catalog.json`.

---

## Security & privacy

**Implemented in the prototype**
- Every data endpoint depends on `get_current_user`, which resolves the caller's `user_id`
  from the bearer token. Handlers **never** trust a user id from the request body.
- All state is keyed by `user_id` in a repository; one user can't read another's profile or
  chat history (covered by `test_data_isolation_between_users`).
- Invalid/missing tokens → 401/403; invalid input → 422 (Pydantic validation).

**Production mapping** (auth is mocked here on purpose)
- **AuthN:** replace the mock token with OIDC/JWT (short-lived access + refresh), validated
  per request; `user_id` from verified claims only.
- **AuthZ / isolation:** per-tenant rows with row-level security; every query filtered by
  the authenticated user. Swapping `InMemoryRepository` for a `PostgresRepository` touches
  one class — the API layer is unchanged (that's why the repository is an interface).
- **Sensitive data:** encrypt PII/financial fields at rest + TLS in transit; tokenize IDs;
  keep PII out of logs; short retention with deletion on request.
- **LLM data minimization:** send only fields needed for grounding; attach a non-identifying
  `traceId` for audit; log the computed recommendation next to the reply for traceability.

---

## Testing

`pytest` — 22 tests, all passing, fully offline (the LLM is dependency-injected and stubbed
in API tests):

| Suite | Covers |
|-------|--------|
| `tests/test_emi.py` | EMI correctness vs formula, zero-interest, tenure trade-off, input validation, FOIR guard. |
| `tests/test_recommend.py` | Ranking order, income-floor gate, affordability block, collateral gate, risk→rate. |
| `tests/test_api.py` | Auth boundary (401/403), full recommend→chat flow, chat-before-profile (400), **data isolation between users**, input validation (422), summary download. |

**Manual demo scenarios**
1. Salaried, ₹5L, ₹80k income → Personal Loan; ask "which is cheapest and why?".
2. Self-employed, ₹8L, business, ₹1.5L income → SME vs Personal comparison.
3. Big amount + short tenure + low income → affordability block; ask "what if 60 months?".
4. Tick "can pledge collateral" → Secured Loan unlocks at a lower rate.

---

## Assumptions & limitations

- All product data, rates, and eligibility rules are **mock** and illustrative.
- Auth is simulated (token ↔ user_id); no real credential store.
- State is in-memory (resets on restart) behind a repository interface ready for a real DB.
- Conversational memory keeps the last N turns (configurable; full memory optional per brief).
- Fixed nominal annual rate; no fees, insurance, or floating rates. Not compliance-certified.

## Bonus deliverables included
- **Multi-turn product comparison** (`/api/chat` with history).
- **Downloadable recommendation summary** (`/api/summary`; "Download summary" in the UI).
