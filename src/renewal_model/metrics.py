"""Revenue metrics. Every function is pure pandas over the account table.

Conventions (the Excel workbook uses the same ones, so numbers tie out):
- An account's ARR on date t is 0 before start_date and on/after churn_date.
  Otherwise it is ARR + expansion_ARR (if expansion_date <= t) - contraction_ARR
  (if contraction_date <= t).
- Each account has at most one expansion and one contraction event.
- Churn removes the account's whole ARR at that moment ("churned ARR").
- A month bucket is [month start, next month start).
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _ts(value) -> pd.Timestamp:
    return pd.Timestamp(value).normalize()


def arr_at(df: pd.DataFrame, t) -> pd.Series:
    """ARR of every account on date t (float, 0 if not live)."""
    t = _ts(t)
    live = (df["start_date"] <= t) & (df["churn_date"].isna() | (df["churn_date"] > t))
    exp = np.where(df["expansion_date"].notna() & (df["expansion_date"] <= t), df["expansion_ARR"], 0)
    con = np.where(df["contraction_date"].notna() & (df["contraction_date"] <= t), df["contraction_ARR"], 0)
    return pd.Series(np.where(live, df["ARR"] + exp - con, 0), index=df.index, dtype="float64")


def arr_at_churn(df: pd.DataFrame) -> pd.Series:
    """ARR lost when an account churns (all its events precede the churn)."""
    return pd.Series(
        np.where(df["churn_date"].notna(), df["ARR"] + df["expansion_ARR"] - df["contraction_ARR"], 0),
        index=df.index, dtype="float64",
    )


def monthly_bridge(df: pd.DataFrame, as_of, segment: str | None = None) -> pd.DataFrame:
    """Month-by-month ARR bridge and retention. segment=None means all accounts."""
    as_of = _ts(as_of)
    months = pd.period_range(df["start_date"].min().to_period("M"), as_of.to_period("M"), freq="M")
    d = df if segment is None else df[df["segment"] == segment]
    lost = arr_at_churn(d)

    def per_month(dates: pd.Series, values: pd.Series | None = None) -> pd.Series:
        mask = dates.notna()
        v = pd.Series(1.0, index=d.index) if values is None else values
        return v[mask].groupby(dates[mask].dt.to_period("M")).sum().reindex(months, fill_value=0.0)

    out = pd.DataFrame(index=months)
    out["new_arr"] = per_month(d["start_date"], d["ARR"].astype(float))
    out["expansion_arr"] = per_month(d["expansion_date"], d["expansion_ARR"].astype(float))
    out["contraction_arr"] = per_month(d["contraction_date"], d["contraction_ARR"].astype(float))
    out["churned_arr"] = per_month(d["churn_date"], lost)
    out["new_logos"] = per_month(d["start_date"])
    out["churned_logos"] = per_month(d["churn_date"])

    net = out["new_arr"] + out["expansion_arr"] - out["contraction_arr"] - out["churned_arr"]
    out["ending_arr"] = net.cumsum()
    out["starting_arr"] = out["ending_arr"].shift(1, fill_value=0.0)
    out["ending_logos"] = (out["new_logos"] - out["churned_logos"]).cumsum()
    out["starting_logos"] = out["ending_logos"].shift(1, fill_value=0.0)

    base = out["starting_arr"].where(out["starting_arr"] > 0)
    out["nrr"] = (base + out["expansion_arr"] - out["contraction_arr"] - out["churned_arr"]) / base
    out["grr"] = (base - out["contraction_arr"] - out["churned_arr"]) / base
    logos = out["starting_logos"].where(out["starting_logos"] > 0)
    out["logo_churn"] = out["churned_logos"] / logos

    out.index = out.index.to_timestamp()
    out.index.name = "month"
    cols = ["starting_arr", "new_arr", "expansion_arr", "contraction_arr", "churned_arr", "ending_arr",
            "nrr", "grr", "starting_logos", "new_logos", "churned_logos", "ending_logos", "logo_churn"]
    return out[cols].reset_index()


def ttm_bridge(df: pd.DataFrame, as_of) -> dict[str, float]:
    """Trailing-12-month ARR waterfall: start + new + expansion - contraction - churn = end."""
    as_of = _ts(as_of)
    base = as_of - pd.DateOffset(months=12)

    def window(dates: pd.Series) -> pd.Series:
        return dates.notna() & (dates > base) & (dates <= as_of)

    lost = arr_at_churn(df)
    return {
        "starting_arr": float(arr_at(df, base).sum()),
        "new_arr": float(df.loc[window(df["start_date"]), "ARR"].sum()),
        "expansion_arr": float(df.loc[window(df["expansion_date"]), "expansion_ARR"].sum()),
        "contraction_arr": float(df.loc[window(df["contraction_date"]), "contraction_ARR"].sum()),
        "churned_arr": float(lost[window(df["churn_date"])].sum()),
        "ending_arr": float(arr_at(df, as_of).sum()),
    }


def ttm_retention(df: pd.DataFrame, as_of, by: str | None = None) -> pd.DataFrame:
    """Trailing-12-month NRR, GRR and logo churn for the cohort of accounts live 12 months ago.

    NRR = their ARR today / their ARR then.
    GRR = sum(min(ARR today, ARR then)) / their ARR then (expansion never counts).
    Logo churn = cohort accounts that churned in the window / cohort accounts.
    `by` is a column name ("segment", "cohort_year") or None for the whole book.
    """
    as_of = _ts(as_of)
    base = as_of - pd.DateOffset(months=12)
    a0, a1 = arr_at(df, base), arr_at(df, as_of)
    in_cohort = a0 > 0
    churned = in_cohort & df["churn_date"].notna() & (df["churn_date"] > base) & (df["churn_date"] <= as_of)
    key = pd.Series("Total", index=df.index) if by is None else (
        df["start_date"].dt.year if by == "cohort_year" else df[by])
    t = pd.DataFrame({
        "group": key, "base_arr": a0.where(in_cohort, 0.0), "end_arr": a1.where(in_cohort, 0.0),
        "kept_arr": np.minimum(a0, a1).where(in_cohort, 0.0),
        "base_logos": in_cohort.astype(int), "churned_logos": churned.astype(int),
    })
    g = t.groupby("group").sum()
    g["nrr"] = g["end_arr"] / g["base_arr"].where(g["base_arr"] > 0)
    g["grr"] = g["kept_arr"] / g["base_arr"].where(g["base_arr"] > 0)
    g["logo_churn"] = g["churned_logos"] / g["base_logos"].where(g["base_logos"] > 0)
    return g.drop(columns="kept_arr").reset_index()


def cohort_summary(df: pd.DataFrame, as_of) -> pd.DataFrame:
    """Per start-year cohort: logos, logo retention, booked vs current ARR."""
    as_of = _ts(as_of)
    d = df.assign(cohort_year=df["start_date"].dt.year, current_arr=arr_at(df, as_of),
                  active=df["churn_date"].isna().astype(int))
    g = d.groupby("cohort_year").agg(
        logos_started=("account_id", "count"), logos_active=("active", "sum"),
        booked_arr=("ARR", "sum"), current_arr=("current_arr", "sum"))
    g["logo_retention"] = g["logos_active"] / g["logos_started"]
    g["lifetime_nrr"] = g["current_arr"] / g["booked_arr"]
    return g.reset_index()
