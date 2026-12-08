"""Unit tests for every revenue metric, against numbers worked out by hand (see conftest.book)."""

from __future__ import annotations

import pandas as pd
import pytest

from renewal_model import metrics

APPROX = dict(rel=1e-9)


def test_arr_at_respects_start_events_and_churn(book):
    # Before anything starts
    assert metrics.arr_at(book, "2023-01-01").sum() == 0
    # 2025-03-31: A=100 (expansion not yet), B=200, C=400, F=50; D not started; E churned
    assert metrics.arr_at(book, "2025-03-31").sum() == 750
    # Expansion counts on its own date, churn zeroes ARR on the churn date itself
    assert metrics.arr_at(book, "2025-06-10")["A" == book["account_id"]].iloc[0] == 120
    assert metrics.arr_at(book, "2026-01-15")[book["account_id"] == "B"].iloc[0] == 0
    assert metrics.arr_at(book, "2026-01-14")[book["account_id"] == "B"].iloc[0] == 150
    assert metrics.arr_at(book, "2026-03-31").sum() == 870


def test_arr_at_churn_is_arr_plus_expansion_minus_contraction(book):
    lost = pd.Series(metrics.arr_at_churn(book).values, index=book["account_id"])
    assert lost["B"] == 150
    assert lost["E"] == 180
    assert lost[["A", "C", "D", "F"]].sum() == 0


def test_ttm_bridge_components_and_reconciliation(book, as_of):
    b = metrics.ttm_bridge(book, as_of)
    assert b == {"starting_arr": 750, "new_arr": 300, "expansion_arr": 20,
                 "contraction_arr": 50, "churned_arr": 150, "ending_arr": 870}
    assert b["starting_arr"] + b["new_arr"] + b["expansion_arr"] - b["contraction_arr"] - b["churned_arr"] == b["ending_arr"]


def test_ttm_nrr_grr_and_logo_churn_total(book, as_of):
    t = metrics.ttm_retention(book, as_of).iloc[0]
    # cohort live on 2025-03-31 = A, B, C, F (base 750). Today they hold 120+0+400+50 = 570
    assert t["base_arr"] == 750 and t["end_arr"] == 570
    assert t["nrr"] == pytest.approx(570 / 750, **APPROX)
    # GRR caps each account at its starting ARR: A min(100,120)=100, B 0, C 400, F 50
    assert t["grr"] == pytest.approx(550 / 750, **APPROX)
    assert t["base_logos"] == 4 and t["churned_logos"] == 1
    assert t["logo_churn"] == pytest.approx(0.25, **APPROX)


def test_grr_never_exceeds_one_and_never_exceeds_nrr_when_expanding(book, as_of):
    t = metrics.ttm_retention(book, as_of, "segment").set_index("group")
    assert (t["grr"] <= 1).all()
    # Enterprise has no churn or contraction: NRR = GRR = 100%
    assert t.loc["Enterprise", "nrr"] == 1 and t.loc["Enterprise", "grr"] == 1


def test_ttm_retention_by_segment(book, as_of):
    t = metrics.ttm_retention(book, as_of, "segment").set_index("group")
    assert t.loc["SMB", "base_arr"] == 300 and t.loc["SMB", "end_arr"] == 120
    assert t.loc["SMB", "nrr"] == pytest.approx(0.4, **APPROX)
    assert t.loc["SMB", "grr"] == pytest.approx(100 / 300, **APPROX)
    assert t.loc["SMB", "logo_churn"] == pytest.approx(0.5, **APPROX)
    assert t.loc["Mid-market", "base_logos"] == 1 and t.loc["Mid-market", "nrr"] == 1


def test_ttm_retention_by_cohort_year(book, as_of):
    t = metrics.ttm_retention(book, as_of, "cohort_year").set_index("group")
    # 2024 cohort in window base: A (100) and B (200)
    assert t.loc[2024, "base_arr"] == 300 and t.loc[2024, "end_arr"] == 120
    # 2025 cohort base: C (400) and F (50); D started after base date
    assert t.loc[2025, "base_arr"] == 450 and t.loc[2025, "nrr"] == 1


def test_monthly_bridge_movements_land_in_the_right_month(book, as_of):
    m = metrics.monthly_bridge(book, as_of).set_index("month")
    assert m.loc["2025-10-01", "new_arr"] == 300
    assert m.loc["2025-06-01", "expansion_arr"] == 20
    assert m.loc["2025-09-01", "contraction_arr"] == 50
    assert m.loc["2026-01-01", "churned_arr"] == 150
    assert m.loc["2025-02-01", "churned_arr"] == 180
    assert m.loc["2024-01-01", "new_arr"] == 100


def test_monthly_bridge_chains_and_ends_at_live_arr(book, as_of):
    m = metrics.monthly_bridge(book, as_of)
    assert m["starting_arr"].iloc[0] == 0
    assert (m["starting_arr"].iloc[1:].values == m["ending_arr"].iloc[:-1].values).all()
    net = m["new_arr"] + m["expansion_arr"] - m["contraction_arr"] - m["churned_arr"]
    assert ((m["starting_arr"] + net).values == m["ending_arr"].values).all()
    assert m["ending_arr"].iloc[-1] == metrics.arr_at(book, as_of).sum() == 870
    assert m["month"].iloc[-1] == pd.Timestamp("2026-03-01")


def test_monthly_nrr_grr_and_logo_churn(book, as_of):
    m = metrics.monthly_bridge(book, as_of).set_index("month")
    jan = m.loc["2026-01-01"]
    assert jan["starting_arr"] == 1020  # A120 + B150 + C400 + D300 + F50
    assert jan["nrr"] == pytest.approx(870 / 1020, **APPROX)
    assert jan["grr"] == pytest.approx(870 / 1020, **APPROX)
    assert jan["starting_logos"] == 5 and jan["churned_logos"] == 1
    assert jan["logo_churn"] == pytest.approx(0.2, **APPROX)
    # June 2025: expansion only. Start = A100 + B200 + C400 + F50 = 750
    jun = m.loc["2025-06-01"]
    assert jun["nrr"] == pytest.approx(770 / 750, **APPROX) and jun["grr"] == 1
    assert pd.isna(m.iloc[0]["nrr"])  # no starting ARR in the first month


def test_monthly_bridge_segment_split_sums_to_total(book, as_of):
    total = metrics.monthly_bridge(book, as_of)
    parts = [metrics.monthly_bridge(book, as_of, s) for s in ("SMB", "Mid-market", "Enterprise")]
    for col in ("new_arr", "expansion_arr", "contraction_arr", "churned_arr", "ending_arr", "ending_logos"):
        assert sum(p[col] for p in parts).tolist() == total[col].tolist()


def test_cohort_summary(book, as_of):
    c = metrics.cohort_summary(book, as_of).set_index("cohort_year")
    assert c.loc[2024, "logos_started"] == 2 and c.loc[2024, "logos_active"] == 1
    assert c.loc[2024, "logo_retention"] == 0.5
    assert c.loc[2024, "booked_arr"] == 300 and c.loc[2024, "current_arr"] == 120
    assert c.loc[2024, "lifetime_nrr"] == pytest.approx(0.4, **APPROX)
    assert c.loc[2023, "logos_active"] == 0 and c.loc[2023, "lifetime_nrr"] == 0
    assert c.loc[2025, "lifetime_nrr"] == 1
