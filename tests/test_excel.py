"""The workbook must be formula-driven, and (optionally) recalculate to the pandas numbers."""

from __future__ import annotations

import os

import openpyxl
import pandas as pd
import pytest

from renewal_model import config, generate, metrics
from renewal_model.excel_export import build_workbook
from renewal_model.pipeline import renewal_pipeline


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    df = generate.generate_accounts()
    path = tmp_path_factory.mktemp("xl") / "model.xlsx"
    build_workbook(df, config.AS_OF, str(path))
    return df, path


def test_sheets_present(built):
    _, path = built
    wb = openpyxl.load_workbook(path)
    assert wb.sheetnames == ["README", "Assumptions", "Accounts", "Monthly_Bridge", "TTM_Bridge",
                             "By_Segment", "By_Cohort", "Renewal_Pipeline", "Risk_List"]


def test_required_functions_are_used(built):
    _, path = built
    wb = openpyxl.load_workbook(path)
    texts = []
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if hasattr(v, "text"):  # XLOOKUP is stored as a single-cell dynamic-array formula
                    v = v.text
                if isinstance(v, str) and v.startswith("="):
                    texts.append(v)
    text = " ".join(texts)
    for fn in ("SUMIFS(", "COUNTIFS(", "XLOOKUP("):
        assert fn in text
    assert text.count("XLOOKUP(") > 500


def test_analysis_numbers_are_formulas_not_pasted_values(built):
    _, path = built
    wb = openpyxl.load_workbook(path)
    mb = wb["Monthly_Bridge"]
    for r in range(4, mb.max_row):
        if mb.cell(r, 1).value is None:
            break
        for col in range(3, 15):  # everything except the month and the first month's seed zeros
            if r == 4 and col == 10:
                continue
            assert str(mb.cell(r, col).value).startswith("="), (r, col)
    for name, cols in (("TTM_Bridge", [2]), ("By_Segment", range(2, 12)), ("By_Cohort", range(2, 11))):
        ws = wb[name]
        for r in range(4, 4 + (8 if name == "TTM_Bridge" else 4 if name == "By_Segment" else 5)):
            for col in cols:
                assert str(ws.cell(r, col).value).startswith("="), (name, r, col)


def test_accounts_helper_columns_are_formulas_and_raw_has_no_pii(built):
    df, path = built
    ws = openpyxl.load_workbook(path)["Accounts"]
    headers = [c.value for c in ws[1]]
    assert headers[: len(generate.COLUMNS)] == generate.COLUMNS
    helper_idx = [i for i, h in enumerate(headers) if h.endswith("(formula)")]
    assert len(helper_idx) == 11
    assert all(str(ws.cell(2, i + 1).value).startswith("=") for i in helper_idx)
    assert ws.max_row == len(df) + 1


def test_cached_values_match_pandas(built):
    df, path = built
    wb = openpyxl.load_workbook(path, data_only=True)
    b = metrics.ttm_bridge(df, config.AS_OF)
    ttm = wb["TTM_Bridge"]
    assert [ttm.cell(r, 2).value for r in range(4, 9)] == [b["starting_arr"], b["new_arr"], b["expansion_arr"],
                                                           b["contraction_arr"], b["churned_arr"]]
    assert ttm["B9"].value == b["ending_arr"] and ttm["B11"].value == 0
    tot = metrics.ttm_retention(df, config.AS_OF).iloc[0]
    assert wb["By_Segment"]["E7"].value == pytest.approx(tot["nrr"]) and wb["By_Segment"]["F7"].value == pytest.approx(tot["grr"])
    assert wb["Renewal_Pipeline"]["R7"].value == len(renewal_pipeline(df, config.AS_OF))


@pytest.mark.skipif(not os.environ.get("RECALC_XLSX"), reason="slow: set RECALC_XLSX=1 to recalculate with the `formulas` engine")
def test_independent_recalculation_matches_pandas(built):
    """Recalculate every formula with a separate engine and compare to pandas. Takes about a minute."""
    formulas = pytest.importorskip("formulas")
    df, path = built
    sol = formulas.ExcelModel().loads(str(path)).finish().calculate()

    def val(sheet, cell):
        return sol[f"'[{path.name}]{sheet.upper()}'!{cell}"].value[0, 0]

    b = metrics.ttm_bridge(df, config.AS_OF)
    for cell, key in zip(("B4", "B5", "B6", "B7", "B8", "B9"),
                         ("starting_arr", "new_arr", "expansion_arr", "contraction_arr", "churned_arr", "ending_arr")):
        assert val("TTM_Bridge", cell) == pytest.approx(b[key])
    assert val("TTM_Bridge", "B11") == 0
    tot = metrics.ttm_retention(df, config.AS_OF).iloc[0]
    assert val("By_Segment", "E7") == pytest.approx(tot["nrr"])
    assert val("By_Segment", "F7") == pytest.approx(tot["grr"])
    assert val("By_Segment", "I7") == pytest.approx(tot["logo_churn"])
    m = metrics.monthly_bridge(df, config.AS_OF)
    last = 3 + len(m)
    assert val("Monthly_Bridge", f"G{last}") == pytest.approx(m["ending_arr"].iloc[-1])
    assert val("Monthly_Bridge", f"H{last - 3}") == pytest.approx(m["nrr"].iloc[-4])
    pipe = renewal_pipeline(df, config.AS_OF)
    assert val("Renewal_Pipeline", "R7") == len(pipe)
    assert val("Renewal_Pipeline", "C4") == pipe["account_id"].iloc[0]
    assert val("Renewal_Pipeline", "L4") == pipe["sla_flag"].iloc[0]
