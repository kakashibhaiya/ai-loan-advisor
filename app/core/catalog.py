"""Catalog loader.

The mock product catalog lives in ``app/data/catalog.json`` (data separated from logic).
This module loads and validates it into typed :class:`Product` models, cached so the file
is read once. The LLM is grounded strictly in this catalog, so it is the boundary of what
the advisor may truthfully discuss.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.config import get_settings
from app.schemas.models import Product


@lru_cache
def load_catalog(path: str | None = None) -> tuple[Product, ...]:
    """Load and validate products from the JSON data file (cached)."""
    catalog_path = Path(path) if path else get_settings().catalog_path
    raw = json.loads(catalog_path.read_text(encoding="utf-8"))
    products = tuple(Product(**item) for item in raw["products"])
    if not products:
        raise ValueError(f"Catalog at {catalog_path} is empty")
    return products


def catalog_for_prompt() -> list[dict]:
    """Compact, LLM-friendly view of the catalog for grounding the model."""
    return [
        {
            "id": p.id,
            "name": p.name,
            "base_rate_pct": p.base_rate,
            "amount_range": [p.min_amount, p.max_amount],
            "tenure_months_range": [p.min_tenure, p.max_tenure],
            "employment": [e.value for e in p.allowed_employment],
            "min_monthly_income": p.min_monthly_income,
            "requires_collateral": p.requires_collateral,
            "requires_existing_loan": p.requires_existing_loan,
            "notes": p.notes,
        }
        for p in load_catalog()
    ]
