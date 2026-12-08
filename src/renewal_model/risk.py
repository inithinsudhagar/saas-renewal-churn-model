"""Churn-risk score: a transparent weighted blend, not a fitted model.

score = 100 * ( w_usage   * (100 - usage) / 100
              + w_tickets * min(tickets_90d, TICKET_CAP) / TICKET_CAP
              + w_nps     * (10 - nps) / 10 )

- usage is product_usage_score (0-100): lower usage -> higher risk.
- tickets are support_tickets_90d, capped so one noisy account cannot dominate.
- nps is a 0-10 survey score; a missing response is treated as NPS_NEUTRAL.
Result is 0-100 rounded to 1 decimal. Bands: High >= RISK_HIGH, Medium >= RISK_MEDIUM.
Only active accounts are scored; churned accounts get NaN.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import config


def risk_score(df: pd.DataFrame) -> pd.Series:
    w = config.RISK_WEIGHTS
    nps = df["nps"].astype("float64").fillna(config.NPS_NEUTRAL)
    score = 100 * (
        w["usage"] * (100 - df["product_usage_score"]) / 100
        + w["tickets"] * np.minimum(df["support_tickets_90d"], config.TICKET_CAP) / config.TICKET_CAP
        + w["nps"] * (10 - nps) / 10
    )
    score = score.round(1)
    return score.where(df["churn_date"].isna())


def risk_band(score: pd.Series) -> pd.Series:
    band = pd.Series(np.select(
        [score >= config.RISK_HIGH, score >= config.RISK_MEDIUM], ["High", "Medium"], default="Low"),
        index=score.index, dtype="object")
    return band.where(score.notna(), "")
