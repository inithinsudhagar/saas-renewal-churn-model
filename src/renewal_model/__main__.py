"""python -m renewal_model  ->  data/, outputs/ (CSV, workbook, HTML, headline JSON)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from . import config
from .excel_export import build_workbook
from .generate import generate_accounts
from .report import build_html


def main() -> None:
    p = argparse.ArgumentParser(description="Generate synthetic accounts and build all outputs.")
    p.add_argument("--seed", type=int, default=config.SEED)
    p.add_argument("--accounts", type=int, default=config.N_ACCOUNTS)
    p.add_argument("--as-of", default=str(config.AS_OF.date()))
    p.add_argument("--out", default=".", help="project root (data/ and outputs/ are created inside)")
    a = p.parse_args()

    root = Path(a.out)
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "outputs").mkdir(parents=True, exist_ok=True)
    as_of = pd.Timestamp(a.as_of)

    df = generate_accounts(a.accounts, a.seed, as_of)
    df.to_csv(root / "data" / "synthetic_accounts.csv", index=False, date_format="%Y-%m-%d")
    build_workbook(df, as_of, str(root / "outputs" / "renewal_model.xlsx"))
    summary = build_html(df, as_of, str(root / "outputs" / "summary.html"))
    (root / "outputs" / "headline_metrics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
