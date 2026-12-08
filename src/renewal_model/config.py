"""Shared constants. Every tunable number in the model lives here and is echoed
into the Excel workbook's Assumptions sheet, so the two cannot drift apart."""

from __future__ import annotations

import pandas as pd

SEED = 42
N_ACCOUNTS = 100  # accounts ever created; roughly 70 are still live on AS_OF after churn
AS_OF = pd.Timestamp("2026-12-08")  # fixed "today" so every run is reproducible
RENEWAL_HORIZON_DAYS = 90

SEGMENTS = ("SMB", "Mid-market", "Enterprise")

# --- Currency and scale -----------------------------------------------------------------------
# Rupees, shown in lakhs (1 lakh = 100,000). Change these to re-denominate the whole project:
# the generator, the HTML summary and the workbook formats all read them. The data itself is
# stored in whole rupees (ARR_SCALE does not change that).
CURRENCY_CODE = "INR"
CURRENCY_SYMBOL = "₹"  # rupee sign
MONEY_UNIT = 100_000  # one lakh
MONEY_UNIT_LABEL = "L"
MONEY_DECIMALS = 1  # 840000 -> "₹8.4L"

# Multiplies every contract-value range below, so the whole book can be scaled up or down in one
# place (0.5 = half-size contracts, 2 = double). 1.0 gives an early-stage Indian B2B SaaS book.
ARR_SCALE = 1.0
# New-contract ARR range per segment, in rupees, before ARR_SCALE.
ARR_RANGE = {
    "SMB": (10_000, 30_000),
    "Mid-market": (30_000, 80_000),
    "Enterprise": (80_000, 150_000),
}
ARR_ROUND_TO = 1_000  # contracts are quoted in whole thousands
SEG_SHARE = {"SMB": 0.50, "Mid-market": 0.30, "Enterprise": 0.20}
# Multiplier on each segment's churn probability at a renewal (see generate.py).
CHURN_MULT = {"SMB": 1.9, "Mid-market": 1.8, "Enterprise": 1.4}


def format_money(x: float, symbol: str | None = None) -> str:
    """Rupees in lakhs, e.g. 840000 -> '₹8.4L'; negatives keep their sign."""
    sym = CURRENCY_SYMBOL if symbol is None else symbol
    body = f"{abs(x) / MONEY_UNIT:,.{MONEY_DECIMALS}f}{MONEY_UNIT_LABEL}"
    return f"-{sym}{body}" if x < 0 else f"{sym}{body}"


# Churn-risk score weights (sum to 1). See README "Churn-risk score".
RISK_WEIGHTS = {"usage": 0.45, "tickets": 0.30, "nps": 0.25}
TICKET_CAP = 15  # tickets above this add no further risk
NPS_NEUTRAL = 5  # used when an account has no NPS response
RISK_HIGH = 50.0  # score >= this -> High
RISK_MEDIUM = 35.0  # score >= this -> Medium, else Low

# Renewal workflow, in order. rank = index.
STAGES = ("Not started", "Outreach", "Proposal sent", "Negotiation", "Committed")

# (days_to_renewal at least, stage rank that must be reached by then).
# E.g. with 31-60 days left the renewal must be at least "Proposal sent" (rank 2).
REQUIRED_STAGE = ((0, 4), (15, 3), (31, 2), (61, 1), (91, 0))
