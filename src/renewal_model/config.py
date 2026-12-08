"""Shared constants. Every tunable number in the model lives here and is echoed
into the Excel workbook's Assumptions sheet, so the two cannot drift apart."""

from __future__ import annotations

import pandas as pd

SEED = 42
N_ACCOUNTS = 500
AS_OF = pd.Timestamp("2026-12-08")  # fixed "today" so every run is reproducible
RENEWAL_HORIZON_DAYS = 90

SEGMENTS = ("SMB", "Mid-market", "Enterprise")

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
