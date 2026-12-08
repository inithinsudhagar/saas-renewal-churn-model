"""Excel workbook with live formulas (SUMIFS, COUNTIFS, XLOOKUP).

Every number on the analysis sheets is a formula over the Accounts sheet and the
Assumptions sheet, using named ranges (acc_ARR, asof_date, ...). pandas results
are written alongside as the formulas' cached values, so the file shows numbers
even in viewers that do not recalculate; Excel recalculates on open.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import xlsxwriter
from xlsxwriter.utility import xl_col_to_name

from . import config, generate
from .metrics import arr_at, arr_at_churn, cohort_summary, monthly_bridge, ttm_bridge, ttm_retention
from .pipeline import renewal_pipeline
from .risk import risk_band, risk_score

EPOCH = pd.Timestamp("1899-12-30")
HELPERS = ["cohort_year", "status", "arr_at_churn", "arr_base", "arr_asof", "arr_asof_capped",
           "days_to_renewal", "risk_score", "risk_band", "risk_key", "pipeline_key"]
PIPE_ROWS = 120  # formula rows on Renewal_Pipeline (spare rows stay blank)
RISK_ROWS = 25


def _serial(ts: pd.Timestamp) -> int:
    return int((ts - EPOCH).days)


def build_workbook(df: pd.DataFrame, as_of, path: str) -> None:
    as_of = pd.Timestamp(as_of).normalize()
    base_date = as_of - pd.DateOffset(months=12)
    acc = df.sort_values("account_id").reset_index(drop=True)
    n = len(acc)
    raw_cols = generate.COLUMNS
    all_cols = raw_cols + HELPERS
    ci = {c: i for i, c in enumerate(all_cols)}
    letter = {c: xl_col_to_name(i) for c, i in ci.items()}

    # ---- pandas values used as cached results of the helper formulas ----
    a0, a1 = arr_at(acc, base_date), arr_at(acc, as_of)
    score = risk_score(acc)
    active = acc["churn_date"].isna()
    rows_xl = pd.Series(np.arange(2, n + 2), index=acc.index)
    days = (acc["renewal_date"] - as_of).dt.days.where(active)
    in_window = active & (acc["renewal_date"] > as_of) & (
        acc["renewal_date"] <= as_of + pd.Timedelta(days=config.RENEWAL_HORIZON_DAYS))
    helper_vals = {
        "cohort_year": acc["start_date"].dt.year,
        "status": np.where(active, "Active", "Churned"),
        "arr_at_churn": arr_at_churn(acc),
        "arr_base": a0, "arr_asof": a1,
        "arr_asof_capped": np.where(a0 > 0, np.minimum(a0, a1), 0.0),
        "days_to_renewal": days,
        "risk_score": score,
        "risk_band": risk_band(score),
        "risk_key": np.where(active, score - rows_xl / 1e7, -1.0),
        "pipeline_key": np.where(in_window, acc["renewal_date"].map(_serial) + rows_xl / 1e7, np.nan),
    }

    wb = xlsxwriter.Workbook(path, {"nan_inf_to_errors": False})
    f = {
        "h": wb.add_format({"bold": True, "bg_color": "#1F3A5F", "font_color": "#FFFFFF", "border": 1, "text_wrap": True, "valign": "top"}),
        "hh": wb.add_format({"bold": True, "bg_color": "#6B7A8F", "font_color": "#FFFFFF", "border": 1, "text_wrap": True, "valign": "top"}),
        "date": wb.add_format({"num_format": "yyyy-mm-dd"}),
        # Rupees with Indian digit grouping (12,34,567). Excel cannot divide by a lakh in a number
        # format, so cells hold whole rupees; the HTML summary and README show lakhs.
        "usd": wb.add_format({"num_format": (
            f"[>=10000000][${config.CURRENCY_SYMBOL}-4009]##\\,##\\,##\\,##0;"
            f"[>=100000][${config.CURRENCY_SYMBOL}-4009]##\\,##\\,##0;"
            f"[${config.CURRENCY_SYMBOL}-4009]#,##0")}),
        "pct": wb.add_format({"num_format": "0.0%"}),
        "num1": wb.add_format({"num_format": "0.0"}),
        "bold": wb.add_format({"bold": True}),
        "title": wb.add_format({"bold": True, "font_size": 14}),
        "note": wb.add_format({"italic": True, "font_color": "#555555", "text_wrap": True, "valign": "top"}),
        "input": wb.add_format({"bg_color": "#FFF2CC", "border": 1}),
        "input_date": wb.add_format({"bg_color": "#FFF2CC", "border": 1, "num_format": "yyyy-mm-dd"}),
        "check": wb.add_format({"bold": True, "font_color": "#1B7F3B"}),
    }

    # Sheet order: README, Assumptions, Accounts, analysis sheets.
    ws_readme = wb.add_worksheet("README")
    ws_as = wb.add_worksheet("Assumptions")
    ws_acc = wb.add_worksheet("Accounts")
    ws_m = wb.add_worksheet("Monthly_Bridge")
    ws_ttm = wb.add_worksheet("TTM_Bridge")
    ws_seg = wb.add_worksheet("By_Segment")
    ws_coh = wb.add_worksheet("By_Cohort")
    ws_pipe = wb.add_worksheet("Renewal_Pipeline")
    ws_risk = wb.add_worksheet("Risk_List")

    # ---------------- Assumptions ----------------
    ws_as.set_column("A:A", 34); ws_as.set_column("B:B", 16); ws_as.set_column("D:H", 16)
    ws_as.write("A1", "Assumptions (yellow cells are inputs; change them and everything recalculates)", f["title"])
    names = {}

    def put(row, label, value, name, fmt, formula=None):
        ws_as.write(row, 0, label)
        if formula:
            ws_as.write_formula(row, 1, formula, fmt, value)
        elif isinstance(value, pd.Timestamp):
            ws_as.write_datetime(row, 1, value.to_pydatetime(), f["input_date"])
        else:
            ws_as.write(row, 1, value, f["input"])
        names[name] = f"=Assumptions!$B${row + 1}"
        wb.define_name(name, names[name])

    put(2, "As-of date", as_of, "asof_date", None)
    put(3, "Trailing window start (as-of - 12 months)", _serial(base_date), "base_date", f["date"], "=EDATE(asof_date,-12)")
    put(4, "Renewal pipeline horizon (days)", config.RENEWAL_HORIZON_DAYS, "horizon_days", None)
    put(5, "Risk weight: usage", config.RISK_WEIGHTS["usage"], "w_usage", None)
    put(6, "Risk weight: tickets", config.RISK_WEIGHTS["tickets"], "w_tickets", None)
    put(7, "Risk weight: NPS", config.RISK_WEIGHTS["nps"], "w_nps", None)
    put(8, "Ticket cap (tickets above add no risk)", config.TICKET_CAP, "ticket_cap", None)
    put(9, "NPS used when missing", config.NPS_NEUTRAL, "nps_neutral", None)
    put(10, "High-risk score threshold (>=)", config.RISK_HIGH, "risk_high", None)
    put(11, "Medium-risk score threshold (>=)", config.RISK_MEDIUM, "risk_med", None)
    put(12, "Segment filter for Monthly_Bridge", "All", "seg_sel", None)
    put(13, "  (resolved criterion)", "*", "seg_crit", None, '=IF(seg_sel="All","*",seg_sel)')
    ws_as.data_validation("B13", {"validate": "list", "source": ["All", *config.SEGMENTS]})
    ws_as.write("D2", "Stage", f["h"]); ws_as.write("E2", "Rank", f["h"])
    for i, s in enumerate(config.STAGES):
        ws_as.write(2 + i, 3, s, f["input"]); ws_as.write(2 + i, 4, i, f["input"])
    wb.define_name("stage_names", "=Assumptions!$D$3:$D$7"); wb.define_name("stage_ranks", "=Assumptions!$E$3:$E$7")
    ws_as.write("G2", "Days to renewal >=", f["h"]); ws_as.write("H2", "Required stage rank", f["h"])
    for i, (thr, rk) in enumerate(config.REQUIRED_STAGE):
        ws_as.write(2 + i, 6, thr, f["input"]); ws_as.write(2 + i, 7, rk, f["input"])
    wb.define_name("req_days", "=Assumptions!$G$3:$G$7"); wb.define_name("req_rank", "=Assumptions!$H$3:$H$7")

    # ---------------- Accounts ----------------
    last = n + 1
    for c in all_cols:
        wb.define_name(f"acc_{c}", f"=Accounts!${letter[c]}$2:${letter[c]}${last}")
    for c in raw_cols:
        ws_acc.write(0, ci[c], c, f["h"])
    for c in HELPERS:
        ws_acc.write(0, ci[c], c + " (formula)", f["hh"])
    ws_acc.freeze_panes(1, 1)
    ws_acc.set_column(0, len(all_cols) - 1, 14)

    for i in range(n):
        r = i + 2  # excel row
        rec = acc.iloc[i]
        for c in raw_cols:
            v = rec[c]
            if pd.isna(v):
                continue  # truly blank cell
            if c in generate.DATE_COLUMNS:
                ws_acc.write_datetime(i + 1, ci[c], v.to_pydatetime(), f["date"])
            elif isinstance(v, (np.integer, int)):
                ws_acc.write_number(i + 1, ci[c], int(v), f["usd"] if c.endswith("ARR") else None)
            else:
                ws_acc.write(i + 1, ci[c], str(v))
        L = {c: f"{letter[c]}{r}" for c in all_cols}

        def at(date_name: str) -> str:
            return (f"IF(AND({L['start_date']}<={date_name},OR({L['churn_date']}=\"\",{L['churn_date']}>{date_name})),"
                    f"{L['ARR']}+IF(AND({L['expansion_date']}<>\"\",{L['expansion_date']}<={date_name}),{L['expansion_ARR']},0)"
                    f"-IF(AND({L['contraction_date']}<>\"\",{L['contraction_date']}<={date_name}),{L['contraction_ARR']},0),0)")

        formulas = {
            "cohort_year": f"=YEAR({L['start_date']})",
            "status": f'=IF({L["churn_date"]}="","Active","Churned")',
            "arr_at_churn": f'=IF({L["churn_date"]}<>"",{L["ARR"]}+{L["expansion_ARR"]}-{L["contraction_ARR"]},0)',
            "arr_base": "=" + at("base_date"),
            "arr_asof": "=" + at("asof_date"),
            "arr_asof_capped": f"=IF({L['arr_base']}>0,MIN({L['arr_base']},{L['arr_asof']}),0)",
            "days_to_renewal": f'=IF({L["churn_date"]}<>"","",{L["renewal_date"]}-asof_date)',
            "risk_score": (f'=IF({L["churn_date"]}<>"","",ROUND(100*(w_usage*(100-{L["product_usage_score"]})/100'
                           f'+w_tickets*MIN({L["support_tickets_90d"]},ticket_cap)/ticket_cap'
                           f'+w_nps*(10-IF({L["nps"]}="",nps_neutral,{L["nps"]}))/10),1))'),
            "risk_band": f'=IF({L["risk_score"]}="","",IF({L["risk_score"]}>=risk_high,"High",IF({L["risk_score"]}>=risk_med,"Medium","Low")))',
            "risk_key": f'=IF({L["churn_date"]}<>"",-1,{L["risk_score"]}-ROW()/10000000)',
            "pipeline_key": (f'=IF(AND({L["churn_date"]}="",{L["renewal_date"]}>asof_date,'
                             f'{L["renewal_date"]}<=asof_date+horizon_days),{L["renewal_date"]}+ROW()/10000000,"")'),
        }
        for c in HELPERS:
            val = helper_vals[c].iloc[i] if hasattr(helper_vals[c], "iloc") else helper_vals[c][i]
            if isinstance(val, float) and np.isnan(val):
                val = ""
            if isinstance(val, (np.integer, np.floating)):
                val = val.item()
            ws_acc.write_formula(i + 1, ci[c], formulas[c], None, val)

    # ---------------- Monthly_Bridge ----------------
    mb = monthly_bridge(acc, as_of)
    hdr = ["Month", "Starting ARR", "New ARR", "Expansion ARR", "Contraction ARR", "Churned ARR", "Ending ARR",
           "NRR (monthly)", "GRR (monthly)", "Starting logos", "New logos", "Churned logos", "Ending logos",
           "Logo churn (monthly)"]
    ws_m.write("A1", "Monthly ARR bridge. Segment filter lives on Assumptions!B13 (cached values show 'All').", f["bold"])
    for j, h in enumerate(hdr):
        ws_m.write(2, j, h, f["h"])
    ws_m.set_column(0, 13, 15)
    ws_m.freeze_panes(3, 1)

    def blank_nan(x):
        return "" if (isinstance(x, float) and np.isnan(x)) else x

    for i, rec in mb.iterrows():
        r = i + 4  # excel row of this month
        x = lambda col: f"{col}{r}"  # noqa: E731
        win = lambda rng: f'{rng},">="&A{r},{rng},"<"&EDATE(A{r},1)'  # noqa: E731
        if i == 0:
            ws_m.write_datetime(r - 1, 0, rec["month"].to_pydatetime(), f["date"])
            ws_m.write_number(r - 1, 1, 0, f["usd"]); ws_m.write_number(r - 1, 9, 0)
        else:
            ws_m.write_formula(r - 1, 0, f"=EDATE(A{r - 1},1)", f["date"], _serial(rec["month"]))
            ws_m.write_formula(r - 1, 1, f"=G{r - 1}", f["usd"], rec["starting_arr"])
            ws_m.write_formula(r - 1, 9, f"=M{r - 1}", None, rec["starting_logos"])
        ws_m.write_formula(r - 1, 2, f"=SUMIFS(acc_ARR,{win('acc_start_date')},acc_segment,seg_crit)", f["usd"], rec["new_arr"])
        ws_m.write_formula(r - 1, 3, f"=SUMIFS(acc_expansion_ARR,{win('acc_expansion_date')},acc_segment,seg_crit)", f["usd"], rec["expansion_arr"])
        ws_m.write_formula(r - 1, 4, f"=SUMIFS(acc_contraction_ARR,{win('acc_contraction_date')},acc_segment,seg_crit)", f["usd"], rec["contraction_arr"])
        ws_m.write_formula(r - 1, 5, f"=SUMIFS(acc_arr_at_churn,{win('acc_churn_date')},acc_segment,seg_crit)", f["usd"], rec["churned_arr"])
        ws_m.write_formula(r - 1, 6, f"=B{r}+C{r}+D{r}-E{r}-F{r}", f["usd"], rec["ending_arr"])
        ws_m.write_formula(r - 1, 7, f'=IF(B{r}>0,(B{r}+D{r}-E{r}-F{r})/B{r},"")', f["pct"], blank_nan(rec["nrr"]))
        ws_m.write_formula(r - 1, 8, f'=IF(B{r}>0,(B{r}-E{r}-F{r})/B{r},"")', f["pct"], blank_nan(rec["grr"]))
        ws_m.write_formula(r - 1, 10, f"=COUNTIFS({win('acc_start_date')},acc_segment,seg_crit)", None, rec["new_logos"])
        ws_m.write_formula(r - 1, 11, f"=COUNTIFS({win('acc_churn_date')},acc_segment,seg_crit)", None, rec["churned_logos"])
        ws_m.write_formula(r - 1, 12, f"=J{r}+K{r}-L{r}", None, rec["ending_logos"])
        ws_m.write_formula(r - 1, 13, f'=IF(J{r}>0,L{r}/J{r},"")', f["pct"], blank_nan(rec["logo_churn"]))
    lastm = len(mb) + 3
    chk = lastm + 2
    ws_m.write(chk - 1, 0, "Check: ending ARR - sum of live ARR for the selected segment (must be 0)", f["bold"])
    ws_m.write_formula(chk - 1, 6, f"=G{lastm}-SUMIFS(acc_arr_asof,acc_segment,seg_crit)", f["check"], 0)
    ws_m.write(chk, 0, "Check: ending logos - active accounts (must be 0)", f["bold"])
    ws_m.write_formula(chk, 12, f'=M{lastm}-COUNTIFS(acc_status,"Active",acc_segment,seg_crit)', f["check"], 0)

    # ---------------- TTM_Bridge ----------------
    tb = ttm_bridge(acc, as_of)
    ws_ttm.set_column("A:A", 38); ws_ttm.set_column("B:B", 18)
    ws_ttm.write("A1", "Trailing-12-month ARR waterfall", f["title"])
    ws_ttm.write("A2", "Window: (base_date, asof_date]", f["note"])
    items = [
        ("Starting ARR (at base_date)", "=SUM(acc_arr_base)", tb["starting_arr"]),
        ("+ New ARR", '=SUMIFS(acc_ARR,acc_start_date,">"&base_date,acc_start_date,"<="&asof_date)', tb["new_arr"]),
        ("+ Expansion ARR", '=SUMIFS(acc_expansion_ARR,acc_expansion_date,">"&base_date,acc_expansion_date,"<="&asof_date)', tb["expansion_arr"]),
        ("- Contraction ARR", '=SUMIFS(acc_contraction_ARR,acc_contraction_date,">"&base_date,acc_contraction_date,"<="&asof_date)', tb["contraction_arr"]),
        ("- Churned ARR", '=SUMIFS(acc_arr_at_churn,acc_churn_date,">"&base_date,acc_churn_date,"<="&asof_date)', tb["churned_arr"]),
        ("Ending ARR (bridge)", "=B4+B5+B6-B7-B8", tb["ending_arr"]),
        ("Ending ARR (sum of live ARR)", "=SUM(acc_arr_asof)", tb["ending_arr"]),
        ("Check (must be 0)", "=B9-B10", 0),
    ]
    for j, (label, fm, val) in enumerate(items):
        ws_ttm.write(3 + j, 0, label, f["bold"] if j in (0, 5) else None)
        ws_ttm.write_formula(3 + j, 1, fm, f["check"] if j == 7 else f["usd"], val)

    # ---------------- By_Segment ----------------
    seg = ttm_retention(acc, as_of, "segment").set_index("group")
    tot = ttm_retention(acc, as_of).iloc[0]
    ws_seg.write("A1", "Trailing-12-month retention by segment (cohort = accounts live at base_date)", f["title"])
    sh = ["Segment", "Base ARR", "ARR today (cohort)", "Kept ARR (capped)", "NRR", "GRR", "Base logos",
          "Churned logos", "Logo churn", "Live ARR today (all accounts)", "Active logos"]
    for j, h in enumerate(sh):
        ws_seg.write(2, j, h, f["h"])
    ws_seg.set_column(0, 10, 18)
    live = acc.assign(a1=a1, active=active.astype(int)).groupby("segment").agg(a1=("a1", "sum"), act=("active", "sum"))
    for i, s in enumerate([*config.SEGMENTS, "Total"]):
        r = 4 + i
        crit = f"acc_segment,$A{r}," if s != "Total" else ""
        sg = seg.loc[s] if s != "Total" else tot
        lv = (live.loc[s] if s != "Total" else live.sum())
        ws_seg.write(r - 1, 0, s, f["bold"])
        ws_seg.write_formula(r - 1, 1, f'=SUMIFS(acc_arr_base,{crit}acc_arr_base,">0")', f["usd"], sg["base_arr"])
        ws_seg.write_formula(r - 1, 2, f'=SUMIFS(acc_arr_asof,{crit}acc_arr_base,">0")', f["usd"], sg["end_arr"])
        kept = float(np.minimum(a0, a1)[(a0 > 0) & ((acc["segment"] == s) if s != "Total" else True)].sum())
        ws_seg.write_formula(r - 1, 3, f'=SUMIFS(acc_arr_asof_capped,{crit}acc_arr_base,">0")', f["usd"], kept)
        ws_seg.write_formula(r - 1, 4, f"=IF(B{r}>0,C{r}/B{r},\"\")", f["pct"], sg["nrr"])
        ws_seg.write_formula(r - 1, 5, f"=IF(B{r}>0,D{r}/B{r},\"\")", f["pct"], sg["grr"])
        ws_seg.write_formula(r - 1, 6, f'=COUNTIFS({crit}acc_arr_base,">0")', None, int(sg["base_logos"]))
        ws_seg.write_formula(r - 1, 7, f'=COUNTIFS({crit}acc_arr_base,">0",acc_churn_date,">"&base_date,acc_churn_date,"<="&asof_date)', None, int(sg["churned_logos"]))
        ws_seg.write_formula(r - 1, 8, f"=IF(G{r}>0,H{r}/G{r},\"\")", f["pct"], sg["logo_churn"])
        ws_seg.write_formula(r - 1, 9, f"=SUMIFS(acc_arr_asof,{crit}acc_status,\"Active\")" if s != "Total" else "=SUM(acc_arr_asof)", f["usd"], float(lv["a1"]))
        ws_seg.write_formula(r - 1, 10, f'=COUNTIFS({crit}acc_status,"Active")', None, int(lv["act"]))

    # ---------------- By_Cohort ----------------
    cs = cohort_summary(acc, as_of)
    cr = ttm_retention(acc, as_of, "cohort_year").set_index("group")
    ws_coh.write("A1", "Start-year cohorts: lifetime and trailing-12-month retention", f["title"])
    ch = ["Cohort (start year)", "Logos started", "Logos active", "Logo retention", "Booked ARR (at signing)",
          "Live ARR today", "Lifetime net ARR retention", "TTM base ARR", "TTM NRR", "TTM GRR"]
    for j, h in enumerate(ch):
        ws_coh.write(2, j, h, f["h"])
    ws_coh.set_column(0, 9, 18)
    for i, rec in cs.iterrows():
        r = 4 + i
        y = int(rec["cohort_year"])
        t = cr.loc[y] if y in cr.index else None
        kept = float(np.minimum(a0, a1)[(a0 > 0) & (acc["start_date"].dt.year == y)].sum())
        ws_coh.write_number(r - 1, 0, y, f["bold"])
        ws_coh.write_formula(r - 1, 1, f"=COUNTIFS(acc_cohort_year,A{r})", None, int(rec["logos_started"]))
        ws_coh.write_formula(r - 1, 2, f'=COUNTIFS(acc_cohort_year,A{r},acc_status,"Active")', None, int(rec["logos_active"]))
        ws_coh.write_formula(r - 1, 3, f"=C{r}/B{r}", f["pct"], rec["logo_retention"])
        ws_coh.write_formula(r - 1, 4, f"=SUMIFS(acc_ARR,acc_cohort_year,A{r})", f["usd"], float(rec["booked_arr"]))
        ws_coh.write_formula(r - 1, 5, f"=SUMIFS(acc_arr_asof,acc_cohort_year,A{r})", f["usd"], float(rec["current_arr"]))
        ws_coh.write_formula(r - 1, 6, f"=F{r}/E{r}", f["pct"], rec["lifetime_nrr"])
        base_v = float(t["base_arr"]) if t is not None else 0.0
        ws_coh.write_formula(r - 1, 7, f'=SUMIFS(acc_arr_base,acc_cohort_year,A{r})', f["usd"], base_v)
        ws_coh.write_formula(r - 1, 8, f'=IF(H{r}>0,SUMIFS(acc_arr_asof,acc_cohort_year,A{r},acc_arr_base,">0")/H{r},"")', f["pct"],
                             float(t["nrr"]) if t is not None and base_v > 0 else "")
        ws_coh.write_formula(r - 1, 9, f'=IF(H{r}>0,SUMIFS(acc_arr_asof_capped,acc_cohort_year,A{r})/H{r},"")', f["pct"],
                             float(t["grr"]) if t is not None and base_v > 0 else "")

    # ---------------- Renewal_Pipeline ----------------
    pipe = renewal_pipeline(acc, as_of)
    pk = pd.Series(helper_vals["pipeline_key"], index=acc.index).dropna().sort_values()
    order = list(pk.index)  # accounts in the order SMALL() returns them
    ws_pipe.write("A1", "Renewals due in the next horizon_days, soonest first (rows are formulas: SMALL + XLOOKUP)", f["title"])
    ph = ["#", "Sort key", "Account", "Segment", "Current ARR", "Renewal date", "Days left", "Stage", "Stage rank",
          "Required rank", "Gap", "SLA flag", "Risk score", "Risk band", "CSM"]
    for j, h in enumerate(ph):
        ws_pipe.write(2, j, h, f["h"])
    ws_pipe.set_column(0, 14, 14)
    ws_pipe.freeze_panes(3, 0)
    pipe_by_id = pipe.set_index("account_id")
    for k in range(1, PIPE_ROWS + 1):
        r = 3 + k
        have = k <= len(order)
        rec = acc.loc[order[k - 1]] if have else None
        pr = pipe_by_id.loc[rec["account_id"]] if have else None
        def lk(col):  # XLOOKUP into Accounts by sort key
            return f'_xlfn.XLOOKUP($B{r},acc_pipeline_key,acc_{col})'
        ws_pipe.write_number(r - 1, 0, k)
        ws_pipe.write_formula(r - 1, 1, f'=IFERROR(SMALL(acc_pipeline_key,A{r}),"")', None, float(pk.iloc[k - 1]) if have else "")
        ws_pipe.write_formula(r - 1, 2, f'=IF($B{r}="","",{lk("account_id")})', None, rec["account_id"] if have else "")
        ws_pipe.write_formula(r - 1, 3, f'=IF($B{r}="","",{lk("segment")})', None, rec["segment"] if have else "")
        ws_pipe.write_formula(r - 1, 4, f'=IF($B{r}="","",{lk("arr_asof")})', f["usd"], float(pr["current_arr"]) if have else "")
        ws_pipe.write_formula(r - 1, 5, f'=IF($B{r}="","",{lk("renewal_date")})', f["date"], _serial(rec["renewal_date"]) if have else "")
        ws_pipe.write_formula(r - 1, 6, f'=IF($B{r}="","",{lk("days_to_renewal")})', None, int(pr["days_to_renewal"]) if have else "")
        ws_pipe.write_formula(r - 1, 7, f'=IF($B{r}="","",{lk("renewal_stage")})', None, rec["renewal_stage"] if have else "")
        ws_pipe.write_formula(r - 1, 8, f'=IF($B{r}="","",_xlfn.XLOOKUP(H{r},stage_names,stage_ranks))', None, int(pr["stage_rank"]) if have else "")
        ws_pipe.write_formula(r - 1, 9, f'=IF($B{r}="","",_xlfn.XLOOKUP(G{r},req_days,req_rank,,-1))', None, int(pr["required_rank"]) if have else "")
        ws_pipe.write_formula(r - 1, 10, f'=IF($B{r}="","",J{r}-I{r})', None, int(pr["gap"]) if have else "")
        ws_pipe.write_formula(r - 1, 11, f'=IF($B{r}="","",IF(K{r}<=0,"On track",IF(K{r}=1,"At risk","SLA breach")))', None, pr["sla_flag"] if have else "")
        ws_pipe.write_formula(r - 1, 12, f'=IF($B{r}="","",{lk("risk_score")})', f["num1"], float(pr["risk_score"]) if have else "")
        ws_pipe.write_formula(r - 1, 13, f'=IF($B{r}="","",{lk("risk_band")})', None, pr["risk_band"] if have else "")
        ws_pipe.write_formula(r - 1, 14, f'=IF($B{r}="","",{lk("csm_owner")})', None, rec["csm_owner"] if have else "")
    rng = f"$L$4:$L${3 + PIPE_ROWS}"
    ws_pipe.write("Q3", "SLA summary", f["h"]); ws_pipe.write("R3", "Accounts", f["h"]); ws_pipe.write("S3", "ARR", f["h"])
    ws_pipe.set_column("Q:S", 16)
    for i, flag in enumerate(["On track", "At risk", "SLA breach"]):
        r = 4 + i
        sub = pipe[pipe["sla_flag"] == flag]
        ws_pipe.write(r - 1, 16, flag)
        ws_pipe.write_formula(r - 1, 17, f"=COUNTIF({rng},Q{r})", None, int(len(sub)))
        ws_pipe.write_formula(r - 1, 18, f"=SUMIFS($E$4:$E${3 + PIPE_ROWS},{rng},Q{r})", f["usd"], float(sub["current_arr"].sum()))
    ws_pipe.write("Q7", "Total"); ws_pipe.write_formula("R7", "=SUM(R4:R6)", None, int(len(pipe)))
    ws_pipe.write_formula("S7", "=SUM(S4:S6)", f["usd"], float(pipe["current_arr"].sum()))
    ws_pipe.write("Q8", "Check vs Accounts"); ws_pipe.write_formula("R8", "=R7-COUNT(acc_pipeline_key)", f["check"], 0)

    # ---------------- Risk_List ----------------
    rk_series = pd.Series(helper_vals["risk_key"], index=acc.index).sort_values(ascending=False)
    top = list(rk_series.index[:RISK_ROWS])
    ws_risk.write("A1", f"Top {RISK_ROWS} active accounts by churn-risk score (LARGE + XLOOKUP)", f["title"])
    rh = ["#", "Sort key", "Account", "Segment", "Live ARR", "Risk score", "Band", "Usage", "Tickets 90d", "NPS",
          "Renewal date", "Days to renewal", "CSM"]
    for j, h in enumerate(rh):
        ws_risk.write(2, j, h, f["h"])
    ws_risk.set_column(0, 12, 14)
    for k in range(1, RISK_ROWS + 1):
        r = 3 + k
        rec = acc.loc[top[k - 1]]
        def lk(col):
            return f'_xlfn.XLOOKUP($B{r},acc_risk_key,acc_{col})'
        nps_v = "" if pd.isna(rec["nps"]) else int(rec["nps"])
        ws_risk.write_number(r - 1, 0, k)
        ws_risk.write_formula(r - 1, 1, f"=LARGE(acc_risk_key,A{r})", None, float(rk_series.iloc[k - 1]))
        ws_risk.write_formula(r - 1, 2, "=" + lk("account_id"), None, rec["account_id"])
        ws_risk.write_formula(r - 1, 3, "=" + lk("segment"), None, rec["segment"])
        ws_risk.write_formula(r - 1, 4, "=" + lk("arr_asof"), f["usd"], float(a1[top[k - 1]]))
        ws_risk.write_formula(r - 1, 5, "=" + lk("risk_score"), f["num1"], float(score[top[k - 1]]))
        ws_risk.write_formula(r - 1, 6, "=" + lk("risk_band"), None, helper_vals["risk_band"].loc[top[k - 1]])
        ws_risk.write_formula(r - 1, 7, "=" + lk("product_usage_score"), None, int(rec["product_usage_score"]))
        ws_risk.write_formula(r - 1, 8, "=" + lk("support_tickets_90d"), None, int(rec["support_tickets_90d"]))
        ws_risk.write_formula(r - 1, 9, f'=IF({lk("nps")}="","",{lk("nps")})', None, nps_v)
        ws_risk.write_formula(r - 1, 10, "=" + lk("renewal_date"), f["date"], _serial(rec["renewal_date"]))
        ws_risk.write_formula(r - 1, 11, "=" + lk("days_to_renewal"), None, int(days[top[k - 1]]))
        ws_risk.write_formula(r - 1, 12, "=" + lk("csm_owner"), None, rec["csm_owner"])

    # ---------------- README ----------------
    ws_readme.set_column("A:A", 110)
    lines = [
        ("SYNTHETIC DATA. Every account in this workbook is fabricated by a seeded script; none is real.", f["title"]),
        ("", None),
        ("How to trace a number", f["bold"]),
        ("1. Accounts holds the raw columns (dark headers) and per-account helper formulas (grey headers).", None),
        ("2. Assumptions holds the as-of date, windows, risk weights and renewal-SLA rules (yellow = editable).", None),
        ("3. Analysis sheets use SUMIFS / COUNTIFS over named ranges (acc_ARR, acc_churn_date, ...) and XLOOKUP for lists.", None),
        ("4. Check cells (green) must read 0: they reconcile each bridge to the sum of live ARR.", None),
        ("5. Cached values were computed independently in pandas; Excel recalculates every formula on open.", None),
        (f"6. Money is in {config.CURRENCY_CODE} ({config.CURRENCY_SYMBOL}), stored as whole rupees and shown with Indian digit grouping; 1 lakh = {config.MONEY_UNIT:,}.", None),
        ("", None),
        ("Sheets: Monthly_Bridge, TTM_Bridge, By_Segment, By_Cohort, Renewal_Pipeline, Risk_List.", None),
        ("Definitions and limitations are in the repository README.", None),
    ]
    for i, (text, fmt) in enumerate(lines):
        ws_readme.write(i, 0, text, fmt)
    wb.close()
