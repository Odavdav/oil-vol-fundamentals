"""Build report/trade_note.pdf (one page) from current data.  Run: python -m src.report_trade_note"""

from __future__ import annotations

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib.fonts import addMapping

from src.trading_calendar import expiry_table

from src import fundamentals as F
from src import plotting as P
from src import trade_note as T
from src.data_loader import ROOT, load_config, load_fred, load_processed

VEGA = 5_000          # USD per vol point: half the backtest base size
ENTRY = "2026-11-30"  # first close after the 29 Nov OPEC+ meeting
FONT_DIR = "/System/Library/Fonts/Supplemental/"


def register_fonts() -> str:
    """Arial (TrueType) has the glyphs the built-in Helvetica lacks (≈, −, ≥). Falls back to Helvetica."""
    try:
        for name, f in [("Arial", "Arial.ttf"), ("Arial-Bold", "Arial Bold.ttf"), ("Arial-Italic", "Arial Italic.ttf"),
                        ("Arial-BoldItalic", "Arial Bold Italic.ttf")]:
            pdfmetrics.registerFont(TTFont(name, FONT_DIR + f))
        addMapping("Arial", 0, 0, "Arial"); addMapping("Arial", 1, 0, "Arial-Bold")
        addMapping("Arial", 0, 1, "Arial-Italic"); addMapping("Arial", 1, 1, "Arial-BoldItalic")
        return "Arial"
    except Exception:
        return "Helvetica"


def front_month_rv(raw, window: int = 21) -> pd.Series:
    """Trailing realized vol of Yahoo's continuous front month (CL=F), dropping the return on the first
    day after each WTI expiry (CL=F switches contract there without adjustment)."""
    px = pd.read_csv(raw / "yahoo_CL_front.csv", parse_dates=["date"], index_col="date")["Close"]
    r = np.log(px).diff()
    exp = expiry_table().to_numpy()
    roll_days = px.index[px.index.searchsorted(exp, side="right")[px.index.searchsorted(exp, side="right") < len(px)]]
    r[r.index.isin(roll_days)] = np.nan
    return np.sqrt(252 * (r ** 2).rolling(window, min_periods=window - 2).mean()) * 100


def make_figure(cfg, st) -> str:
    raw = ROOT / cfg["paths"]["raw"]
    fut = T.load_contracts(raw)
    ovx = load_fred(raw, cfg["data"]["ovx_file"]).loc["2026-01-01":].dropna()
    rv = front_month_rv(raw).loc["2026-01-01":]
    P.use_style()
    fig, (a, b) = plt.subplots(1, 2, figsize=(9, 2.6), gridspec_kw={"width_ratios": [2.2, 1]})
    a.plot(ovx.index, ovx, color=P.BLUE, lw=1.4, label="OVX (implied, 30 days)")
    a.plot(rv.index, rv, color=P.ORANGE, lw=1.2, label="realized vol, past 21 days (front month, roll-adjusted)")
    a.set_title("2026: implied vs realized vol", fontsize=10); a.set_ylabel("vol, %"); a.legend(loc="upper right", fontsize=7.5)
    a.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%b"))
    raw_curve = {m: pd.read_csv(raw / f"yahoo_{t}.csv", index_col="date")["Close"].iloc[-1]
                 for m, t in [("Jan-27", "CLF27"), ("Feb-27", "CLG27"), ("Mar-27", "CLH27"), ("Apr-27", "CLJ27"), ("May-27", "CLK27")]}
    b.plot(list(raw_curve), list(raw_curve.values()), color=P.BLUE, lw=1.6, marker="o", ms=4)
    b.set_title(f"WTI curve, 20 Nov: backwardation ({st['slope_pct']:+.1f}% F1–F4)", fontsize=9)
    b.set_ylabel("USD/bbl"); b.tick_params(axis="x", labelsize=7.5)
    fig.tight_layout()
    path = P.save(fig, "05_trade_note_market")
    plt.close(fig)
    return str(path)


def build() -> None:
    cfg = load_config()
    df = load_processed("features")
    st = T.current_state(cfg)
    rule, _ = F.select_rule(df, cfg)
    an = T.analogues(df, st["ovx_volpts"], backwardation=st["slope_pct"] > 0)
    oc = T.cycles_with_opec(df, cfg)
    tk = T.trade_ticket(st["f_usd_bbl"]["f2"], st["ovx_volpts"] / 100, st["tbill_pct"] / 100, ENTRY,
                        vega_usd_per_volpt=VEGA)
    exp_pnl = VEGA * an["vrp_mean"]
    fm_rv = float(front_month_rv(ROOT / cfg['paths']['raw']).dropna().iloc[-1])
    fig_path = make_figure(cfg, st)

    font = register_fonts()
    bold = font + "-Bold" if font == "Arial" else "Helvetica-Bold"
    base = ParagraphStyle("b", fontName=font, fontSize=8.4, leading=10.6, textColor=colors.HexColor("#1f1f1d"))
    h = ParagraphStyle("h", parent=base, fontName=bold, fontSize=9.6, leading=12, spaceBefore=4, spaceAfter=1,
                       textColor=colors.HexColor("#0b0b0b"))
    title = ParagraphStyle("t", parent=base, fontName=bold, fontSize=14, leading=17)
    small = ParagraphStyle("s", parent=base, fontSize=7, leading=8.6, textColor=colors.HexColor("#6b6a65"))
    k = lambda x: ("−" if x < 0 else "") + f"${abs(x) / 1000:,.0f}k"
    s = []
    s.append(Paragraph("WTI volatility trade note — sell 1-month vol after OPEC+, half size", title))
    s.append(Paragraph(f"Data as of the 20 Nov 2026 close (OVX: 19 Nov; Cushing stocks: week to {st['stocks_week']:%d %b}, "
                       f"released {st['stocks_release']:%d %b}). Option values are Black-76 model prices at OVX, not quotes.", small))
    s.append(Spacer(1, 3))
    s.append(Image(fig_path, width=180 * mm, height=52 * mm))

    s.append(Paragraph("View", h))
    s.append(Paragraph(
        f"<b>Implied vol is high but barely above recent realized vol.</b> OVX is {st['ovx_volpts']:.1f} vs {st['rv21_c2_volpts']:.1f} "
        f"realized on the Feb-27 future over the last 21 days ({st['rv63_c2_volpts']:.1f} over 63 days), and the front month realized "
        f"{fm_rv:.1f}, slightly <i>above</i> OVX: today there is almost no visible premium. "
        f"<b>History favours sellers at this level:</b> on the {an['n_days']:.0f} past days with OVX within ±7.5 pts and a backwardated curve "
        f"({an['n_years']:.0f} different years, 2007–2024), the VRP over the next month had a median of +{an['vrp_median']:.1f} pts and was positive "
        f"{an['share_positive']:.0%} of the time — but its 10th percentile is −{abs(an['p10']):.0f} pts. "
        f"<b>Against selling now:</b> the curve is in backwardation ({st['slope_pct']:+.1f}%) and Cushing stocks are only "
        f"{st['cushing_dev_pct']:+.1f}% vs their 5-year average (U.S.: {st['us_dev_pct']:+.1f}%): a tight market, where rallies do not calm "
        f"implied vol (spot-vol asymmetry, notebook 03), so the risk is an upside squeeze. Our pre-set Cushing rule says <i>do not sell</i> "
        f"(threshold +{rule['threshold']:.1f}%), although it failed out of sample. "
        f"<b>The OPEC+ ministerial meeting on Sunday 29 Nov</b> sets 2027 production policy. In the backtest, monthly cycles containing a meeting "
        f"earned {k(oc.loc[True, 'mean'])} on average vs {k(oc.loc[False, 'mean'])} without (similar medians: the difference is tail losses, "
        f"worst {k(oc.loc[True, 'min'])}). Waiting gives up the typical post-meeting OVX drift (≈ −2.5 pts) but avoids the binary event.", base))

    s.append(Paragraph("Trade", h))
    rows = [
        ["Instrument", f"Short ATM straddle on the Feb-27 WTI future (CLG27, contract 2; future expires 20 Jan 2027), ~30 days: "
                       f"sell at the {pd.Timestamp(ENTRY):%d %b} close, expiry ~30 Dec (nearest listed expiry)"],
        ["Hedge", "Delta-hedged daily at settlement with CLG27 futures"],
        ["Size", f"Vega {k(VEGA)} per vol point (half the backtest base). At today's levels: ≈ {tk['n_straddles']:.0f} straddles "
                 f"({tk['notional_bbl'] / 1000:.1f}k bbl), premium ≈ {k(tk['premium_received_usd'])}, theta ≈ {k(tk['theta_usd_per_day'])}/day"],
        ["Expected P&amp;L", f"≈ {k(exp_pnl)} over the month (vega × mean VRP of the historical analogues, {an['vrp_mean']:.1f} pts), before costs"],
        ["Entry conditions", "Sell only if, on 30 Nov, (i) ATM implied vol on CLG27 options is ≥ 5 pts above 21-day realized vol, and "
                             "(ii) the meeting did not trigger a > 8% move (regime break: wait for the next cycle)"],
    ]
    st1 = [Paragraph(f"<b>{a}</b>", base) for a, _ in rows]
    t = Table([[a, Paragraph(b, base)] for a, (_, b) in zip(st1, rows)], colWidths=[28 * mm, 152 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -2), 0.3, colors.HexColor("#e1e0d9")),
                           ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
    s.append(t)

    s.append(Paragraph("Risk", h))
    stress = tk["stress_1day_usd"]
    s.append(Paragraph(
        f"<b>Gamma:</b> the book loses money on any day the future moves more than ±{tk['breakeven_daily_move_pct']:.2f}%. One-day P&amp;L "
        f"(gamma + theta): 5% move {k(stress['5% move'])}, 8% move {k(stress['8% move'])}, 12% move {k(stress['12% move'])}. "
        f"<b>Vega:</b> OVX +10 pts = {k(tk['vol_up_10pts_usd'])}. <b>Tail:</b> the worst monthly cycle in the backtest lost $0.71m at twice "
        f"this size (≈ $0.36m here). <b>Model:</b> OVX overstates the tradable ATM vol (smile, USO options); the backtest's edge vanishes "
        f"if the gap exceeds 2.6 pts, so the trade must be priced on real CLG27 option quotes, not on OVX.", base))

    s.append(Paragraph("Exit", h))
    s.append(Paragraph(
        "<b>Base case:</b> hold to expiry, hedging daily. <b>Take profit:</b> buy back early if implied vol falls ≥ 10 pts below the entry level "
        f"(≈ +{k(10 * VEGA)} of vega gains). <b>Stop-loss:</b> close at a cumulative loss of $75k (≈ 2.5× the expected P&amp;L) — "
        "reached e.g. by two 8% days, or by implied vol +15 pts. <b>Event rule:</b> if an unscheduled OPEC+ meeting or a supply shock "
        "is announced, cut the position to zero vega.", base))
    s.append(Spacer(1, 3))
    s.append(Paragraph("Sources: EIA, FRED/CBOE, Yahoo Finance (CLF27–CLK27), OPEC communiqué of the 41st ONOMM. Backtest and statistics: "
                       "this repository (notebooks 02–04). Illustrative analysis, not investment advice.", small))

    out = ROOT / "report"
    out.mkdir(exist_ok=True)
    doc = SimpleDocTemplate(str(out / "trade_note.pdf"), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=12 * mm, bottomMargin=10 * mm, title="WTI volatility trade note")
    doc.build(s)
    print("written", out / "trade_note.pdf")


if __name__ == "__main__":
    build()
