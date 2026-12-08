"""Churn-risk score and renewal pipeline / SLA tests."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from renewal_model import pipeline, risk

from .conftest import AS_OF, frame, row


def score_of(**kw) -> float:
    return float(risk.risk_score(frame([row("X", "SMB", "2025-01-01", 100, **kw)])).iloc[0])


def test_risk_score_matches_documented_formula():
    # 100 * (0.45*0.60 + 0.30*(6/15) + 0.25*0.60) = 54.0
    assert score_of(product_usage_score=40, support_tickets_90d=6, nps=4) == pytest.approx(54.0)


def test_risk_score_extremes():
    assert score_of(product_usage_score=100, support_tickets_90d=0, nps=10) == 0
    assert score_of(product_usage_score=0, support_tickets_90d=15, nps=0) == 100


def test_risk_score_caps_tickets():
    assert score_of(support_tickets_90d=15) == score_of(support_tickets_90d=400)


def test_risk_score_missing_nps_is_neutral():
    # usage 40 -> .27, tickets 6 -> .12, nps missing -> 5 -> .125 : 51.5
    assert score_of(product_usage_score=40, support_tickets_90d=6, nps=pd.NA) == pytest.approx(51.5)


def test_risk_score_monotonic():
    base = dict(product_usage_score=60, support_tickets_90d=3, nps=7)
    assert score_of(**{**base, "product_usage_score": 30}) > score_of(**base)
    assert score_of(**{**base, "support_tickets_90d": 9}) > score_of(**base)
    assert score_of(**{**base, "nps": 2}) > score_of(**base)


def test_risk_score_is_nan_for_churned_and_bands():
    df = frame([row("A", "SMB", "2025-01-01", 100, churn_date="2026-01-01")])
    s = risk.risk_score(df)
    assert np.isnan(s.iloc[0]) and risk.risk_band(s).iloc[0] == ""
    bands = risk.risk_band(pd.Series([49.9, 50.0, 35.0, 34.9, 0.0]))
    assert bands.tolist() == ["Medium", "High", "Medium", "Low", "Low"]


@pytest.mark.parametrize("days,rank", [(0, 4), (14, 4), (15, 3), (30, 3), (31, 2), (60, 2), (61, 1), (90, 1), (91, 0)])
def test_required_rank_boundaries(days, rank):
    assert pipeline.required_rank(days) == rank


@pytest.mark.parametrize("gap,flag", [(-1, "On track"), (0, "On track"), (1, "At risk"), (2, "SLA breach"), (4, "SLA breach")])
def test_sla_flag(gap, flag):
    assert pipeline.sla_flag(gap) == flag


def _pipe_book():
    d = lambda n: (AS_OF + pd.Timedelta(days=n)).strftime("%Y-%m-%d")  # noqa: E731
    return frame([
        row("P1", "SMB", "2025-01-01", 100, renewal_date=d(45), renewal_stage="Outreach"),         # need Proposal -> gap 1
        row("P2", "Enterprise", "2025-01-01", 400, renewal_date=d(20), renewal_stage="Negotiation"),  # need Negotiation -> ok
        row("P3", "Mid-market", "2025-01-01", 50, renewal_date=d(5), renewal_stage="Proposal sent"),  # need Committed -> gap 2
        row("P4", "SMB", "2025-01-01", 70, renewal_date=d(90), renewal_stage="Outreach"),          # boundary, included
        row("P5", "SMB", "2025-01-01", 70, renewal_date=d(91), renewal_stage="Not started"),       # excluded
        row("P6", "SMB", "2025-01-01", 70, renewal_date=d(0), renewal_stage="Committed"),          # due today, excluded
        row("P7", "SMB", "2025-01-01", 70, renewal_date=d(-10), churn_date=d(-10)),                # churned, excluded
    ])


def test_pipeline_window_and_flags():
    p = pipeline.renewal_pipeline(_pipe_book(), AS_OF).set_index("account_id")
    assert sorted(p.index) == ["P1", "P2", "P3", "P4"]
    assert p.loc["P1", "days_to_renewal"] == 45 and p.loc["P1", "sla_flag"] == "At risk"
    assert p.loc["P2", "sla_flag"] == "On track" and p.loc["P2", "gap"] == 0
    assert p.loc["P3", "sla_flag"] == "SLA breach" and p.loc["P3", "gap"] == 2
    assert p.loc["P4", "sla_flag"] == "On track"  # 90 days needs Outreach (rank 1), has it


def test_pipeline_sorted_soonest_first_and_carries_arr():
    p = pipeline.renewal_pipeline(_pipe_book(), AS_OF)
    assert p["days_to_renewal"].is_monotonic_increasing
    assert p.set_index("account_id").loc["P2", "current_arr"] == 400


def test_pipeline_horizon_parameter():
    p = pipeline.renewal_pipeline(_pipe_book(), AS_OF, horizon=30)
    assert sorted(p["account_id"]) == ["P2", "P3"]
