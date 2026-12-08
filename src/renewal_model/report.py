"""Self-contained HTML summary: KPI cards, ARR waterfall (inline SVG), SLA and risk tables."""

from __future__ import annotations

import html

import pandas as pd

from . import config
from .metrics import arr_at, ttm_bridge, ttm_retention
from .pipeline import renewal_pipeline
from .risk import risk_band, risk_score


def summary_numbers(df: pd.DataFrame, as_of) -> dict:
    """Headline figures used by the HTML page, the JSON dump and the README."""
    as_of = pd.Timestamp(as_of)
    bridge = ttm_bridge(df, as_of)
    tot = ttm_retention(df, as_of).iloc[0]
    pipe = renewal_pipeline(df, as_of)
    score = risk_score(df)
    active = df["churn_date"].isna()
    return {
        "as_of": as_of.strftime("%Y-%m-%d"),
        "accounts": int(len(df)),
        "active_accounts": int(active.sum()),
        "bridge": bridge,
        "ttm_nrr": float(tot["nrr"]), "ttm_grr": float(tot["grr"]), "ttm_logo_churn": float(tot["logo_churn"]),
        "ttm_base_logos": int(tot["base_logos"]), "ttm_churned_logos": int(tot["churned_logos"]),
        "segments": ttm_retention(df, as_of, "segment").set_index("group")[
            ["base_arr", "nrr", "grr", "logo_churn", "base_logos"]].to_dict("index"),
        "pipeline_accounts": int(len(pipe)),
        "pipeline_arr": float(pipe["current_arr"].sum()),
        "sla": {k: {"accounts": int((pipe["sla_flag"] == k).sum()),
                    "arr": float(pipe.loc[pipe["sla_flag"] == k, "current_arr"].sum())}
                for k in ("On track", "At risk", "SLA breach")},
        "risk_bands": {k: int((risk_band(score) == k).sum()) for k in ("High", "Medium", "Low")},
        "high_risk_arr": float(arr_at(df, as_of)[risk_band(score) == "High"].sum()),
    }


def _money(x: float) -> str:
    return f"${x / 1e6:,.2f}M" if abs(x) >= 1e6 else f"${x / 1e3:,.0f}K"


def _waterfall_svg(b: dict) -> str:
    steps = [("Starting", b["starting_arr"], "total"), ("New", b["new_arr"], "up"),
             ("Expansion", b["expansion_arr"], "up"), ("Contraction", -b["contraction_arr"], "down"),
             ("Churned", -b["churned_arr"], "down"), ("Ending", b["ending_arr"], "total")]
    W, H, left, top, bottom = 760, 330, 20, 30, 50
    cw = (W - left * 2) / len(steps)
    peak = max(b["starting_arr"], b["ending_arr"],
               b["starting_arr"] + b["new_arr"] + b["expansion_arr"]) * 1.1
    y = lambda v: top + (H - top - bottom) * (1 - v / peak)  # noqa: E731
    out, run = [], 0.0
    for i, (label, val, kind) in enumerate(steps):
        x = left + i * cw + cw * 0.15
        w = cw * 0.7
        if kind == "total":
            lo, hi, run = 0.0, val, val
        else:
            lo, hi = sorted((run, run + val))
            run += val
        cls = {"total": "bar-total", "up": "bar-up", "down": "bar-down"}[kind]
        out.append(f'<rect class="{cls}" x="{x:.1f}" y="{y(hi):.1f}" width="{w:.1f}" height="{max(y(lo) - y(hi), 1):.1f}" rx="2"/>')
        sign = "" if kind == "total" else ("+" if val > 0 else "-")
        out.append(f'<text class="val" x="{x + w / 2:.1f}" y="{y(hi) - 6:.1f}" text-anchor="middle">{sign}{_money(abs(val))}</text>')
        out.append(f'<text class="lbl" x="{x + w / 2:.1f}" y="{H - bottom + 20}" text-anchor="middle">{label}</text>')
    out.append(f'<line class="axis" x1="{left}" x2="{W - left}" y1="{y(0):.1f}" y2="{y(0):.1f}"/>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Trailing twelve month ARR waterfall">'
            + "".join(out) + "</svg>")


def _table(headers: list[str], rows: list[list[str]], cls: str = "") -> str:
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="scroll"><table class="{cls}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _chip(text: str) -> str:
    key = text.lower().replace(" ", "-")
    return f'<span class="chip chip-{key}">{html.escape(text)}</span>'


CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#18202b;--mute:#5d6b7d;--line:#dfe3e9;--up:#2a7f62;--down:#c0392b;--tot:#2f5d9e;--warn:#b7791f}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#10151c;--card:#18202b;--ink:#e8edf3;--mute:#9aa8b8;--line:#2a3544;--up:#4cc39a;--down:#ef7b6e;--tot:#6aa0e6;--warn:#e0b05a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,Segoe UI,sans-serif}
main{max-width:980px;margin:0 auto;padding:24px 16px 48px}h1{font-size:1.5rem;margin:0 0 4px}h2{font-size:1.1rem;margin:32px 0 12px}
.sub{color:var(--mute);margin:0 0 20px}.banner{background:var(--card);border:1px solid var(--warn);color:var(--warn);padding:8px 12px;border-radius:8px;font-weight:600;margin-bottom:20px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}.card .k{color:var(--mute);font-size:.8rem}.card .v{font-size:1.7rem;font-weight:700}.card .n{color:var(--mute);font-size:.8rem}
.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}svg{width:100%;height:auto}
.bar-total{fill:var(--tot)}.bar-up{fill:var(--up)}.bar-down{fill:var(--down)}.val{fill:var(--ink);font-size:13px;font-weight:600}.lbl{fill:var(--mute);font-size:13px}.axis{stroke:var(--line)}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);border-radius:10px}
th,td{padding:7px 10px;text-align:left;border-bottom:1px solid var(--line);white-space:nowrap}th{color:var(--mute);font-weight:600;font-size:.8rem}
td.r,th.r{text-align:right}.chip{padding:2px 8px;border-radius:99px;font-size:.78rem;font-weight:600;border:1px solid currentColor}
.chip-high,.chip-sla-breach{color:var(--down)}.chip-medium,.chip-at-risk{color:var(--warn)}.chip-low,.chip-on-track{color:var(--up)}
footer{color:var(--mute);font-size:.8rem;margin-top:32px}
"""


def build_html(df: pd.DataFrame, as_of, path: str) -> dict:
    as_of = pd.Timestamp(as_of)
    s = summary_numbers(df, as_of)
    b = s["bridge"]
    score = risk_score(df)
    cur = arr_at(df, as_of)
    pipe = renewal_pipeline(df, as_of)

    cards = [
        ("Ending ARR", _money(b["ending_arr"]), f'{s["active_accounts"]} active of {s["accounts"]} accounts'),
        ("Net revenue retention (TTM)", f'{s["ttm_nrr"]:.1%}', "ARR today / ARR 12 months ago, same accounts"),
        ("Gross revenue retention (TTM)", f'{s["ttm_grr"]:.1%}', "Expansion excluded, capped at starting ARR"),
        ("Logo churn (TTM)", f'{s["ttm_logo_churn"]:.1%}', f'{s["ttm_churned_logos"]} of {s["ttm_base_logos"]} accounts'),
    ]
    cards_html = "".join(f'<div class="card"><div class="k">{k}</div><div class="v">{v}</div><div class="n">{n}</div></div>' for k, v, n in cards)

    seg_rows = [[html.escape(str(g)), _money(v["base_arr"]), f'{v["nrr"]:.1%}', f'{v["grr"]:.1%}', f'{v["logo_churn"]:.1%}']
                for g, v in s["segments"].items()]
    sla_rows = [[_chip(k), str(v["accounts"]), _money(v["arr"])] for k, v in s["sla"].items()]

    top = df.assign(score=score, cur=cur)[df["churn_date"].isna()].sort_values(["score", "account_id"], ascending=[False, True]).head(15)
    risk_rows = [[r.account_id, r.segment, _money(r.cur), f"{r.score:.1f}", _chip(risk_band(pd.Series([r.score])).iloc[0]),
                  str(int(r.product_usage_score)), str(int(r.support_tickets_90d)),
                  "-" if pd.isna(r.nps) else str(int(r.nps)), r.renewal_date.strftime("%Y-%m-%d")]
                 for r in top.itertuples()]
    soon = pipe[pipe["sla_flag"] == "SLA breach"].sort_values("days_to_renewal").head(10)
    breach_rows = [[r.account_id, r.segment, _money(r.current_arr), str(r.days_to_renewal), html.escape(r.renewal_stage),
                    _chip(r.sla_flag), _chip(r.risk_band)] for r in soon.itertuples()]

    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Renewal and Churn Risk Summary</title><style>{CSS}</style></head><body><main>
<h1>Renewal and churn risk summary</h1>
<p class="sub">As of {s["as_of"]} &middot; {s["accounts"]} accounts &middot; trailing 12 months</p>
<div class="banner">Synthetic data: every account here is fabricated by a seeded script.</div>
<div class="cards">{cards_html}</div>
<h2>ARR waterfall, trailing 12 months</h2><div class="panel">{_waterfall_svg(b)}</div>
<h2>Retention by segment (TTM)</h2>{_table(["Segment", "Starting ARR", "NRR", "GRR", "Logo churn"], seg_rows)}
<h2>Renewals in the next {config.RENEWAL_HORIZON_DAYS} days: {s["pipeline_accounts"]} accounts, {_money(s["pipeline_arr"])}</h2>
{_table(["Renewal SLA", "Accounts", "ARR"], sla_rows)}
<h2>SLA breaches, soonest first</h2>
{_table(["Account", "Segment", "ARR", "Days left", "Stage", "SLA", "Risk"], breach_rows)}
<h2>Highest churn-risk active accounts</h2>
{_table(["Account", "Segment", "ARR", "Score", "Band", "Usage", "Tickets 90d", "NPS", "Renews"], risk_rows)}
<footer>Score = 45% low usage + 30% support tickets (capped at {config.TICKET_CAP}) + 25% low NPS; High &ge; {config.RISK_HIGH:g}, Medium &ge; {config.RISK_MEDIUM:g}. Definitions: see README.</footer>
</main></body></html>"""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(doc)
    return s
