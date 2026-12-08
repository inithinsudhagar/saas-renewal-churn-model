"""Synthetic B2B SaaS account generator. All data is fabricated; nothing is real.

Churn is only generated on contract renewal dates, and every account's
observable health signals (usage, tickets, NPS) are driven by one hidden
"risk" variable, so the churn-risk score has real signal to find.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import config

INDUSTRIES = (
    "Fintech", "Healthcare", "Retail", "Logistics", "Education",
    "Manufacturing", "Media", "Energy", "Legal", "Real estate",
)
PLANS = {
    "SMB": ("Starter", "Growth"),
    "Mid-market": ("Growth", "Scale"),
    "Enterprise": ("Scale", "Enterprise"),
}
SEG_SHARE = {"SMB": 0.55, "Mid-market": 0.33, "Enterprise": 0.12}
ARR_RANGE = {"SMB": (4_000, 30_000), "Mid-market": (30_000, 150_000), "Enterprise": (150_000, 900_000)}
TERM_PROBS = {"SMB": (0.75, 0.20, 0.05), "Mid-market": (0.45, 0.40, 0.15), "Enterprise": (0.20, 0.40, 0.40)}
RISK_BETA = {"SMB": (2.4, 4.6), "Mid-market": (2.0, 5.0), "Enterprise": (1.8, 6.0)}
CHURN_MULT = {"SMB": 1.25, "Mid-market": 1.0, "Enterprise": 0.7}
TICKET_MULT = {"SMB": 0.8, "Mid-market": 1.0, "Enterprise": 1.4}
CSM_OWNERS = tuple(f"CSM-{i:02d}" for i in range(1, 9))
TERMS = (12, 24, 36)

COLUMNS = [
    "account_id", "segment", "industry", "plan", "start_date", "contract_term_months",
    "renewal_date", "ARR", "expansion_ARR", "contraction_ARR", "churn_date",
    "support_tickets_90d", "product_usage_score", "nps", "csm_owner", "last_QBR_date",
    # Added beyond the brief; needed to date bridge movements and to flag renewal SLAs.
    "expansion_date", "contraction_date", "renewal_stage",
]
DATE_COLUMNS = ["start_date", "renewal_date", "churn_date", "last_QBR_date", "expansion_date", "contraction_date"]


def _required_rank(days: int) -> int:
    for threshold, rank in sorted(config.REQUIRED_STAGE, reverse=True):
        if days >= threshold:
            return rank
    return config.REQUIRED_STAGE[0][1]


def generate_accounts(
    n: int = config.N_ACCOUNTS, seed: int = config.SEED, as_of: pd.Timestamp = config.AS_OF
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    first_start = pd.Timestamp("2022-01-01")
    last_start = as_of - pd.Timedelta(days=45)
    span_days = (last_start - first_start).days
    rows = []

    for i in range(1, n + 1):
        segment = rng.choice(list(SEG_SHARE), p=list(SEG_SHARE.values()))
        lo, hi = ARR_RANGE[segment]
        arr = int(np.clip(rng.lognormal(np.log((lo * hi) ** 0.5), 0.45), lo, hi))
        arr = int(round(arr, -2))
        term = int(rng.choice(TERMS, p=TERM_PROBS[segment]))
        start = first_start + pd.Timedelta(days=int(span_days * rng.random() ** 0.75))
        risk = float(rng.beta(*RISK_BETA[segment]))

        # Health signals, all driven by the hidden risk variable.
        usage = int(np.clip(round(88 - 72 * risk + rng.normal(0, 9)), 3, 100))
        tickets = int(rng.poisson((0.8 + 12 * risk) * TICKET_MULT[segment]))
        nps = int(np.clip(round(9 - 7 * risk + rng.normal(0, 1.5)), 0, 10))
        nps_val = pd.NA if rng.random() < 0.25 else nps

        # Churn can only happen on a renewal date that is already in the past.
        p_churn = float(np.clip((0.03 + 0.55 * risk**1.4) * CHURN_MULT[segment], 0.0, 0.85))
        churn_date = pd.NaT
        k = 1
        renewal = start + pd.DateOffset(months=term)
        while renewal <= as_of:
            if rng.random() < p_churn:
                churn_date = renewal
                break
            k += 1
            renewal = start + pd.DateOffset(months=term * k)
        churned = pd.notna(churn_date)
        end = churn_date if churned else as_of
        window_days = (end - start).days - 61  # events happen >= 60 days after start, before end

        def event(prob: float) -> pd.Timestamp:
            hit = rng.random() < prob
            offset = int(rng.integers(0, max(window_days, 1)))
            return start + pd.Timedelta(days=60 + offset) if hit and window_days > 0 else pd.NaT

        exp_date = event(0.30 * (1 - risk))
        con_date = event(0.05 + 0.30 * risk)
        exp_arr = int(round(arr * rng.uniform(0.10, 0.50), -2)) if pd.notna(exp_date) else 0
        con_arr = int(round(arr * rng.uniform(0.10, 0.35), -2)) if pd.notna(con_date) else 0
        if exp_arr == 0:
            exp_date = pd.NaT
        if con_arr == 0:
            con_date = pd.NaT

        # Last QBR: SMB often has none; riskier accounts get staler QBRs.
        qbr_gap = int(20 + 170 * risk + rng.uniform(0, 60))
        no_qbr = rng.random() < (0.45 if segment == "SMB" else 0.08)
        qbr = pd.NaT if no_qbr else (end - pd.Timedelta(days=qbr_gap))
        if pd.notna(qbr) and qbr < start:
            qbr = pd.NaT

        # Renewal stage (active accounts only): usually on schedule, sometimes behind.
        stage = pd.NA
        if not churned:
            days = (renewal - as_of).days
            if days > 90:
                rank = 1 if rng.random() < 0.2 else 0
            else:
                lag = int(rng.choice([0, 1, 2, 3], p=[0.55, 0.25, 0.15, 0.05]))
                rank = max(0, _required_rank(days) - lag)
            stage = config.STAGES[rank]
            renewal_date = renewal
        else:
            renewal_date = churn_date

        rows.append({
            "account_id": f"ACC-{i:04d}", "segment": segment,
            "industry": str(rng.choice(INDUSTRIES)), "plan": str(rng.choice(PLANS[segment])),
            "start_date": start, "contract_term_months": term, "renewal_date": renewal_date,
            "ARR": arr, "expansion_ARR": exp_arr, "contraction_ARR": con_arr, "churn_date": churn_date,
            "support_tickets_90d": tickets, "product_usage_score": usage, "nps": nps_val,
            "csm_owner": str(rng.choice(CSM_OWNERS)), "last_QBR_date": qbr,
            "expansion_date": exp_date, "contraction_date": con_date, "renewal_stage": stage,
        })

    df = pd.DataFrame(rows, columns=COLUMNS)
    for col in DATE_COLUMNS:
        df[col] = pd.to_datetime(df[col]).dt.normalize()
    df["nps"] = df["nps"].astype("Int64")
    return df


def load_accounts(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=DATE_COLUMNS)
    df["nps"] = df["nps"].astype("Int64")
    return df
