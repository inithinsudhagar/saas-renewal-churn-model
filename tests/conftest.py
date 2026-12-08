"""Hand-built fixtures: small enough to verify every expected number by hand."""

from __future__ import annotations

import pandas as pd
import pytest

AS_OF = pd.Timestamp("2026-03-31")
DATE_COLS = ["start_date", "renewal_date", "churn_date", "last_QBR_date", "expansion_date", "contraction_date"]


def row(account_id, segment, start, arr, **kw):
    base = {
        "account_id": account_id, "segment": segment, "industry": "Retail", "plan": "Growth",
        "start_date": start, "contract_term_months": 12, "renewal_date": None, "ARR": arr,
        "expansion_ARR": 0, "contraction_ARR": 0, "churn_date": None,
        "support_tickets_90d": 0, "product_usage_score": 80, "nps": 8, "csm_owner": "CSM-01",
        "last_QBR_date": None, "expansion_date": None, "contraction_date": None, "renewal_stage": None,
    }
    base.update(kw)
    return base


def frame(rows) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    for c in DATE_COLS:
        df[c] = pd.to_datetime(df[c])
    df["nps"] = df["nps"].astype("Int64")
    return df


@pytest.fixture
def as_of():
    return AS_OF


@pytest.fixture
def book() -> pd.DataFrame:
    """Six accounts. Window for trailing-12-month tests is (2025-03-31, 2026-03-31].

    A SMB  100, +20 expansion 2025-06-10, active                      -> 120 today
    B SMB  200, -50 contraction 2025-09-01, churned 2026-01-15        -> loses 150
    C Ent  400, no events, active
    D Ent  300, started 2025-10-01 (new in window), active
    E Mid  150, +30 expansion 2024-02-01, churned 2025-02-01          -> gone before window
    F Mid   50, started 2025-02-01, active
    """
    return frame([
        row("A", "SMB", "2024-01-15", 100, expansion_ARR=20, expansion_date="2025-06-10"),
        row("B", "SMB", "2024-06-01", 200, contraction_ARR=50, contraction_date="2025-09-01", churn_date="2026-01-15"),
        row("C", "Enterprise", "2025-01-10", 400),
        row("D", "Enterprise", "2025-10-01", 300),
        row("E", "Mid-market", "2023-05-01", 150, expansion_ARR=30, expansion_date="2024-02-01", churn_date="2025-02-01"),
        row("F", "Mid-market", "2025-02-01", 50),
    ])
