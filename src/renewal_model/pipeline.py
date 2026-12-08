"""Renewal pipeline for the next N days with a renewal-SLA flag.

SLA rule: the closer the renewal date, the further along the renewal workflow
must be (config.REQUIRED_STAGE). gap = required rank - actual rank:
  gap <= 0 -> "On track", gap == 1 -> "At risk", gap >= 2 -> "SLA breach".
"""

from __future__ import annotations

import pandas as pd

from . import config
from .metrics import arr_at
from .risk import risk_band, risk_score


def required_rank(days_to_renewal: int) -> int:
    """Stage rank that must be reached with this many days left."""
    for threshold, rank in sorted(config.REQUIRED_STAGE, reverse=True):
        if days_to_renewal >= threshold:
            return rank
    return config.REQUIRED_STAGE[0][1]


def sla_flag(gap: int) -> str:
    return "On track" if gap <= 0 else ("At risk" if gap == 1 else "SLA breach")


def renewal_pipeline(df: pd.DataFrame, as_of=config.AS_OF, horizon: int = config.RENEWAL_HORIZON_DAYS) -> pd.DataFrame:
    as_of = pd.Timestamp(as_of).normalize()
    score = risk_score(df)
    d = df.assign(current_arr=arr_at(df, as_of), risk_score=score, risk_band=risk_band(score))
    days = (d["renewal_date"] - as_of).dt.days
    d = d[d["churn_date"].isna() & (days > 0) & (days <= horizon)].copy()
    d["days_to_renewal"] = days[d.index]
    d["stage_rank"] = d["renewal_stage"].map({s: i for i, s in enumerate(config.STAGES)})
    d["required_rank"] = d["days_to_renewal"].map(required_rank)
    d["gap"] = d["required_rank"] - d["stage_rank"]
    d["sla_flag"] = d["gap"].map(sla_flag)
    cols = ["account_id", "segment", "current_arr", "renewal_date", "days_to_renewal", "renewal_stage",
            "stage_rank", "required_rank", "gap", "sla_flag", "risk_score", "risk_band", "csm_owner"]
    return d.sort_values(["renewal_date", "account_id"])[cols].reset_index(drop=True)
