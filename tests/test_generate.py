"""The synthetic data must be reproducible and internally consistent."""

from __future__ import annotations

import pandas as pd
import pytest

from renewal_model import config, generate, metrics


@pytest.fixture(scope="module")
def accounts():
    return generate.generate_accounts()


def test_fixed_seed_is_reproducible(accounts):
    pd.testing.assert_frame_equal(accounts, generate.generate_accounts())


def test_different_seed_differs(accounts):
    assert not accounts["ARR"].equals(generate.generate_accounts(seed=7)["ARR"])


def test_shape_columns_and_uniqueness(accounts):
    assert len(accounts) == 500
    assert list(accounts.columns) == generate.COLUMNS
    assert accounts["account_id"].is_unique
    assert set(accounts["segment"]) == set(config.SEGMENTS)


def test_value_ranges(accounts):
    assert accounts["product_usage_score"].between(0, 100).all()
    assert accounts["nps"].dropna().between(0, 10).all()
    assert (accounts["support_tickets_90d"] >= 0).all()
    assert accounts["contract_term_months"].isin([12, 24, 36]).all()
    assert (accounts["ARR"] > 0).all()
    assert accounts["churn_date"].notna().any() and accounts["churn_date"].isna().any()  # nullable churn


def test_events_are_ordered_and_never_after_churn(accounts):
    a = accounts
    for col in ("expansion_date", "contraction_date"):
        d = a[col].dropna()
        assert (d >= a.loc[d.index, "start_date"] + pd.Timedelta(days=60)).all()
        churned = a.loc[d.index, "churn_date"].notna()
        assert (d[churned] < a.loc[d.index, "churn_date"][churned]).all()
        assert (d <= config.AS_OF).all()
    assert (a["contraction_ARR"] < a["ARR"]).all()
    assert ((a["expansion_ARR"] > 0) == a["expansion_date"].notna()).all()
    assert ((a["contraction_ARR"] > 0) == a["contraction_date"].notna()).all()


def test_churn_happens_only_on_a_past_renewal_cycle(accounts):
    for r in accounts[accounts["churn_date"].notna()].itertuples():
        cycles = [r.start_date + pd.DateOffset(months=r.contract_term_months * k) for k in range(1, 10)]
        assert r.churn_date in cycles and r.churn_date <= config.AS_OF
        assert r.renewal_date == r.churn_date


def test_active_accounts_renew_in_the_future_with_a_stage(accounts):
    act = accounts[accounts["churn_date"].isna()]
    assert (act["renewal_date"] > config.AS_OF).all()
    assert act["renewal_stage"].isin(config.STAGES).all()
    assert accounts.loc[accounts["churn_date"].notna(), "renewal_stage"].isna().all()


def test_generated_bridge_reconciles(accounts):
    b = metrics.ttm_bridge(accounts, config.AS_OF)
    assert b["starting_arr"] + b["new_arr"] + b["expansion_arr"] - b["contraction_arr"] - b["churned_arr"] == b["ending_arr"]
    m = metrics.monthly_bridge(accounts, config.AS_OF)
    assert m["ending_arr"].iloc[-1] == b["ending_arr"]
    assert m["ending_logos"].iloc[-1] == accounts["churn_date"].isna().sum()


def test_no_pii_like_columns(accounts):
    banned = ("name", "email", "phone", "address")
    assert not [c for c in accounts.columns if any(b in c.lower() for b in banned)]
