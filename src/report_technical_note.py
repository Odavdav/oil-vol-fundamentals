"""Build report/technical_note.pdf (4 pages) from the processed results of notebooks 02-04.
Run after the notebooks:  python -m src.report_technical_note"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.fonts import addMapping
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from src import fundamentals as F
from src.data_loader import ROOT, load_config, load_processed
from src.vol import vrp_summary

PROC, FIG = ROOT / "data/processed", ROOT / "figures"
GRID, INK2 = colors.HexColor("#e1e0d9"), colors.HexColor("#52514e")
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


def styles():
    font = register_fonts()
    bold = font + "-Bold" if font == "Arial" else "Helvetica-Bold"
    body = ParagraphStyle("body", fontName=font, fontSize=8.9, leading=11.6, textColor=colors.HexColor("#1f1f1d"),
                          spaceAfter=3.5)
    return {
        "body": body,
        "h1": ParagraphStyle("h1", parent=body, fontName=bold, fontSize=11, leading=14, spaceBefore=6, spaceAfter=3),
        "title": ParagraphStyle("t", parent=body, fontName=bold, fontSize=15, leading=18, spaceAfter=2),
        "sub": ParagraphStyle("s", parent=body, fontSize=8.2, leading=10.5, textColor=INK2),
        "cap": ParagraphStyle("c", parent=body, fontSize=7.6, leading=9.4, textColor=INK2, spaceAfter=5),
        "cell": ParagraphStyle("cell", parent=body, fontSize=7.8, leading=9.4, spaceAfter=0),
        "cellb": ParagraphStyle("cellb", parent=body, fontName=bold, fontSize=7.8, leading=9.4, spaceAfter=0),
    }


def table(rows, S, widths, header=True):
    data = [[Paragraph(str(c), S["cellb"] if (header and i == 0) else S["cell"]) for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=[w * mm for w in widths], hAlign="LEFT")
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 0.6, INK2), ("LINEBELOW", (0, 1), (-1, -2), 0.25, GRID),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 1.6),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6)]))
    return t


def fig(name, width_mm, S, caption, ratio):
    return KeepTogether([Image(str(FIG / f"{name}.png"), width=width_mm * mm, height=width_mm * ratio * mm),
                         Paragraph(caption, S["cap"])])


def build() -> None:
    cfg = load_config()
    S = styles()
    P = lambda t: Paragraph(t, S["body"])
    H = lambda t: Paragraph(t, S["h1"])
    df = load_processed("features")

    vrp = pd.read_csv(PROC / "02_vrp_summary.csv").set_index(["contract", "period"])
    vrp_ex = vrp_summary(df.loc[F.episode_mask(df.index, cfg)], cfg).loc[(2, "test")]
    rule = json.load(open(PROC / "03_rule.json"))
    rc = pd.read_csv(PROC / "03_rule_check.csv", index_col="period")
    ev = pd.read_csv(PROC / "03_event_variance.csv").set_index(["period", "event"])
    asym = pd.read_csv(PROC / "03_asymmetry_regime_test.csv").set_index(["period", "variable"])
    mt = pd.read_csv(PROC / "04_metrics_base.csv").set_index(["variant", "period"])
    off = pd.read_csv(PROC / "04_sensitivity_offset.csv")
    ch = pd.read_csv(PROC / "04_sensitivity_costs_hedge.csv").set_index(["variant", "hedge_every_days", "cost_mult"])
    diag = pd.read_csv(PROC / "04_residual_diagnostics.csv")
    tc = pd.read_csv(PROC / "04_theory_check.csv")
    oe = pd.read_csv(PROC / "04_opec_event_summary.csv", index_col=[0, 1])

    def breakeven(v):
        g = off[off.variant == v].sort_values("sell_offset_volpts")
        x, y = g.sell_offset_volpts.to_numpy(), g.annual_pnl_usd.to_numpy()
        s = np.where(np.diff(np.sign(y)) != 0)[0][0]
        return x[s] - y[s] * (x[s + 1] - x[s]) / (y[s + 1] - y[s])
    be_u, be_c = breakeven("unconditional"), breakeven("conditional")
    far = tc.days_to_expiry > 5
    corr_far = tc[far].theory.corr(tc[far].realized_spot_time)
    res_all = float(diag.loc[diag.days_to_expiry == "all", "residual_pct_of_gross"].iloc[0])
    res_calm = float(diag.loc[(diag.days_to_expiry == ">15") & (diag.abs_move == "<2%"), "residual_pct_of_gross"].iloc[0])
    k = lambda x: ("−" if x < 0 else "") + f"${abs(x) / 1000:,.0f}k"
    m = lambda x: ("−" if x < 0 else "") + f"${abs(x) / 1e6:,.2f}m"
    u_t, c_t = mt.loc[("unconditional", "test")], mt.loc[("conditional", "test")]
    u_c = mt.loc[("unconditional", "calibration")]

    s = []
    s.append(Paragraph("The WTI volatility risk premium: does it pay, and do fundamentals tell you when?", S["title"]))
    s.append(Paragraph("Technical note · WTI futures and OVX, May 2007 – April 2024 · free public data (EIA, FRED/CBOE) · "
                       "code, tests and notebooks in this repository", S["sub"]))
    s.append(Spacer(1, 4))
    s.append(P(
        f"<b>Summary.</b> Oil options are on average priced above the volatility that follows: OVX exceeded the next month's realized vol of the "
        f"second WTI future by {vrp.loc[(2, 'full'), 'vrp_mean_volpts']:.1f} vol points on average and on {vrp.loc[(2, 'full'), 'share_positive']:.0%} of days, "
        f"with a strongly negatively skewed distribution; in relative terms options price about {vrp.loc[(2, 'full'), 'vrp_rel_mean_pct']:.0f}% more vol than what follows. "
        f"A delta-hedged short-straddle programme (21 staggered books, USD 10k vega in total) captures it out of sample "
        f"(2016–2024: {k(u_t.annual_pnl_usd)} a year, Sharpe {u_t.sharpe:.2f}, max drawdown {m(u_t.max_drawdown_usd)}), but the edge is thin: it disappears if "
        f"OVX overstates the tradable at-the-money vol by more than {be_u:.1f} points. Physical fundamentals did not time it reliably: the only "
        f"fundamental selected in-sample (Cushing stocks) failed out of sample, and neither the VIX nor an OPEC+ event trade added value."))

    s.append(H("1. Data and construction"))
    s.append(P(
        "<b>Data.</b> NYMEX WTI settlements for contracts 1–4 (EIA), OVX and the 3-month T-bill (FRED), EIA weekly commercial crude stocks for the "
        "U.S. and Cushing, and a hand-built list of 70 OPEC/OPEC+ decision days with one source per row, checked against official releases. The sample is split once: "
        "<b>calibration 2007-05-10 → 2015-12-31, test 2016-01-01 → 2024-04-05</b>; every threshold and rule is chosen on calibration data only, "
        "and a unit test checks that changing the test period leaves the selected rule unchanged."))
    s.append(P(
        "<b>Rolls.</b> EIA's continuous contracts switch delivery month at expiry. Roll dates come from the WTI expiry rule (3 business days before the "
        "25th, NYMEX holidays approximated by U.S. federal holidays adjusted for Good Friday, Columbus and Veterans Day) rather than from price jumps. "
        "On a roll day the return of contract <i>k</i> is ln(F<sub>k,t</sub>/F<sub>k+1,t−1</sub>), i.e. the same delivery month on both days. "
        "Validation over 203 rolls: on the computed roll days, adjusted returns look like ordinary days (median |r| 1.19% vs 1.22% overall) while "
        "unadjusted ones are inflated (1.52%); shifting every roll by ±1 day reverses the pattern."))
    s.append(P(
        "<b>Underlying and look-ahead.</b> Realized vol and all option work use <b>contract 2</b>: it is the underlying of a one-month option, the "
        "hedge instrument of the strategy, and it stayed positive on 2020-04-20 when contract 1 settled at −$37.63. Contract 1 is a robustness check. "
        "Weekly stocks become usable only from their release (Wednesday after the week, Thursday in holiday weeks); stock deviations are measured "
        "against the same week of the previous five years (three to five for Cushing before 2009). Because consecutive 21-day windows overlap, "
        "all t-statistics are <b>Newey-West (HAC, 21 lags)</b>, shown next to classic ones."))

    s.append(H("2. The volatility risk premium"))
    s.append(P("VRP<sub>t</sub> = OVX<sub>t</sub>/100 − realized vol over t+1…t+21 (zero-mean, roll-adjusted log returns, annualized with √252); vol points. Rel. VRP = 1 − realized / OVX."))
    rows = [["Contract", "Period", "OVX", "Real.", "VRP", "Median", "% &gt; 0", "t class.", "t HAC", "Rel. VRP", "t HAC rel."]]
    for (kk, p), r in vrp.iterrows():
        rows.append([f"{kk}", p, f"{r.ovx_mean_volpts:.1f}", f"{r.rv_fwd_mean_volpts:.1f}", f"{r.vrp_mean_volpts:+.2f}",
                     f"{r.vrp_median_volpts:+.2f}", f"{r.share_positive:.0%}", f"{r.t_classic:.1f}", f"<b>{r.t_hac:.2f}</b>",
                     f"{r.vrp_rel_mean_pct:.1f}%", f"{r.t_hac_rel:.2f}"])
    s.append(table(rows, S, [15, 19, 11, 12, 13, 14, 12, 15, 13, 16, 17]))
    s.append(Spacer(1, 3))
    s.append(P(
        f"The premium is significant over 2007–2015 (t<sub>HAC</sub> {vrp.loc[(2, 'calibration'), 't_hac']:.1f}) and only borderline over 2016–2024 "
        f"({vrp.loc[(2, 'test'), 't_hac']:.2f}); the difference is almost entirely February–June 2020: without it, the test-period mean is "
        f"{vrp_ex.vrp_mean_volpts:+.1f} pts (t<sub>HAC</sub> {vrp_ex.t_hac:.1f}). Classic t-stats are 3–4× too large because consecutive observations "
        "share 20 of their 21 days. The distribution is what a short-vol seller should expect: positive three days out of four, around +9 pts when "
        "positive and −12 pts when negative, skewness −3.1. In variance terms the test-period mean is even negative — squared spikes dominate. "
        "The VRP is smaller on contract 1 because front-month vol is higher (Samuelson effect: 37.4% vs 35.7% annualized, excluding 2020). "
        f"<b>Relative VRP</b> (1 − realized / OVX, column Rel. VRP): options price on average {vrp.loc[(2, 'full'), 'vrp_rel_mean_pct']:.0f}% more vol than is then realized "
        f"(median {vrp.loc[(2, 'full'), 'vrp_rel_median_pct']:.0f}%), significant in both periods (t<sub>HAC</sub> {vrp.loc[(2, 'calibration'), 't_hac_rel']:.1f} and "
        f"{vrp.loc[(2, 'test'), 't_hac_rel']:.1f}). The vol-points premium rises with the OVX level; the relative premium does not (15%, 13% and 12% of OVX "
        "from the lowest to the highest OVX tercile in 2007–15): the premium is roughly proportional to the level of vol."))
    s.append(fig("02_ovx_vs_realized", 168, S, "Figure 1 — OVX vs the realized vol of contract 2 over the following 21 trading days.", 0.4))

    s.append(H("3. When is the premium large? Fundamentals, events, asymmetry"))
    s.append(P(
        f"<b>Curve and stocks.</b> High stocks go with contango in both periods, Cushing more than U.S. stocks (weekly changes: t<sub>HAC</sub> −2.2 in "
        f"calibration, −2.9 in test). Conditioning the VRP: of four candidates (curve slope, Cushing and U.S. stock deviations, OVX level), only "
        f"<b>Cushing stocks</b> pass |t<sub>HAC</sub>| &gt; 2 in calibration (t = {rule['t_hac_calibration']:.1f}). The pre-set procedure therefore selects: "
        f"<i>sell vol only when Cushing stocks are more than {rule['threshold']:.1f}% above their 5-year average</i> (skip the least favourable third "
        f"of calibration days). In calibration, the VRP is {rc.loc['calibration', 'vrp_mean_signal_on']:.1f} pts on signal days vs "
        f"{rc.loc['calibration', 'vrp_mean_signal_off']:.1f} otherwise (difference t<sub>HAC</sub> {rc.loc['calibration', 't_hac_difference']:.1f}). Out of sample "
        f"the gap shrinks to {rc.loc['test', 'difference']:.1f} pts (t {rc.loc['test', 't_hac_difference']:.1f}) and to "
        f"{rc.loc['test ex Feb-Jun 2020', 'difference']:.1f} pts without early 2020. The in-sample effect rests on a few episodes (2008, 2014), and "
        "Cushing stocks fell structurally after 2015, so the signal is off on 72% of test days. A post-hoc test of the VIX, run with the same "
        "procedure, selects no rule (t 0.6): the median oil VRP rises with the VIX, but so does the crash risk. With the relative VRP as the dependent "
        "variable, the Cushing effect keeps its sign but weakens (t 1.8 in calibration), and nothing is significant in the test period."))
    s.append(P(
        f"<b>Events.</b> Daily variance on OPEC+ meeting days is {ev.loc[('full', 'opec_meeting_day'), 'vol_ratio_event_vs_normal']:.2f}× normal in vol terms "
        f"(t<sub>HAC</sub> {ev.loc[('full', 'opec_meeting_day'), 't_hac']:.1f}); EIA stock releases add nothing measurable "
        f"(t {ev.loc[('full', 'eia_release_day'), 't_hac']:.1f}). Around meetings OVX is flat beforehand and drifts down by about 2.5 pts over the "
        "next 10 trading days (excluding the March–April 2020 price war), consistent with uncertainty being resolved."))
    s.append(P(
        f"<b>Asymmetry (a skew proxy).</b> Implied vol rises on sell-offs in both curve regimes. On rallies it falls in contango but much less in "
        f"backwardation; the regime difference is significant in both periods (t<sub>HAC</sub> {asym.loc[('calibration', 'r_pos_x_backw'), 't_hac']:.1f} "
        f"and {asym.loc[('test', 'r_pos_x_backw'), 't_hac']:.1f}). In a tight market, upside risk is priced relatively more: the signature of call skew, "
        "measured without any strike-level option data."))
    s.append(fig("03_vrp_by_fundamentals", 168, S, "Figure 2 — Mean VRP by Cushing-stock tercile (edges from calibration) and by curve regime.", 0.39))
    s.append(fig("03_spot_vol_asymmetry", 118, S, "Figure 3 — Same-day change in OVX by daily return of contract 2, split by the curve regime at the previous close "
                 "(2007–2024 excluding Feb–Jun 2020; bars = ±2 standard errors).", 0.5))

    s.append(H("4. The strategy: delta-hedged short straddle"))
    s.append(P(
        "<b>Design.</b> The programme runs 21 staggered books, one trading day apart, as a desk runs a rolling option book: each book sells a "
        "30-calendar-day ATM straddle on the future that is contract 2 at entry (followed through any roll), priced with Black-76 at OVX and the "
        "T-bill rate; delta-hedges daily at settlement with futures (fractional contracts); holds it to expiry (≈ 20 trading days) and sells the next "
        "one. A new straddle is thus sold almost every day, and the result does not depend on an arbitrary start date. Total size: USD 10,000 of "
        "vega per vol point, split equally across books (the P&amp;L is the average of 21 full-size books; hedges are not netted across books). "
        "Costs: 0.5 vol pt per option sale and $7 per futures contract (half a tick plus fees). The conditional variant sells only when the Cushing "
        "rule is on at the cycle start; both variants share the same calendar, and a cycle belongs to the period in which it starts."))
    rows = [["", "Unconditional 2007–15", "Unconditional 2016–24", "Conditional 2016–24"]]
    for lab, f in [("Annual P&amp;L", lambda r: k(r.annual_pnl_usd)), ("Annual vol of P&amp;L", lambda r: k(r.annual_vol_usd)),
                   ("Sharpe (P&amp;L / vol)", lambda r: f"{r.sharpe:.2f}"), ("Max drawdown", lambda r: m(r.max_drawdown_usd)),
                   ("Worst month", lambda r: f"{k(r.worst_month_usd)} ({r.worst_month})"), ("Skewness (daily)", lambda r: f"{r.skew_daily:.1f}"),
                   ("Profitable cycles (all books)", lambda r: f"{r.hit_rate_cycles:.0%} of {r.n_cycles:,.0f}"),
                   ("Days invested", lambda r: f"{r.share_days_invested:.0%}"), ("Total costs", lambda r: m(r.total_costs_usd))]:
        rows.append([lab, f(u_c), f(u_t), f(c_t)])
    s.append(KeepTogether([table(rows, S, [36, 42, 42, 42])]))
    s.append(Spacer(1, 3))
    s.append(P(
        f"<b>Out of sample, always selling works but thinly; the Cushing rule does not help.</b> The unconditional programme keeps about 2.5 vol "
        f"pts of vega per cycle after costs. Its test-period profit is uneven: $0.13m a year in 2016–2019 (Sharpe 0.35), $0.39m in 2020 — positive "
        f"overall, because straddles sold at OVX levels of 60–100 after the crash earned more than March lost — and $0.52m a year in 2021–2024 "
        f"(Sharpe 1.39). The conditional variant sells only 635 of 2,238 test cycles; its smaller drawdown comes from being out of the market, "
        f"not from better timing."))
    s.append(fig("04_cumulative_pnl", 168, S, "Figure 4 — Cumulative P&amp;L, 21 staggered books, USD 10k vega in total, after costs.", 0.4))
    s.append(P(
        f"<b>Sensitivities (test period).</b> The decisive assumption is the selling price. OVX uses the VIX method on USO options, so it includes the "
        f"smile and sits above at-the-money vol. Applying an offset to both the sale and the daily marks, the strategy breaks even when OVX overstates "
        f"the tradable vol by <b>{be_u:.1f} pts</b> ({be_c:.1f} for the conditional variant). A snapshot of USO options at the 20 Nov 2026 close "
        f"shows gaps between the OVX-method vol and the at-the-money vol of +1.6, +1.8, 0.0, +0.7 and −0.6 pts on expiries of 6 to 22 days: below "
        f"the break-even on a calm day, but one day is not a history. Doubling all costs lowers the Sharpe from "
        f"{ch.loc[('unconditional', 1, 1), 'sharpe']:.2f} to {ch.loc[('unconditional', 1, 2), 'sharpe']:.2f}; weekly instead of daily hedging gives "
        f"the same Sharpe ({ch.loc[('unconditional', 5, 1), 'sharpe']:.2f}) with more P&amp;L and more volatility."))
    sz = pd.read_csv(PROC / "04_sizing.csv").set_index(["sizing", "variant", "period"])
    cv, iv = sz.loc[("constant vega", "unconditional", "test")], sz.loc[("1/vol, ceiling 1.5x", "unconditional", "test")]
    ivn_c = sz.loc[("1/vol, no ceiling", "unconditional", "calibration")]
    iv_c = sz.loc[("1/vol, ceiling 1.5x", "unconditional", "calibration")]
    s.append(P(
        f"<b>Sizing.</b> With constant vega, both the risk (≈ vega × σ for an ATM straddle) and the premium (≈ proportional to σ, since the relative "
        f"VRP is flat) grow with the vol level, so the programme is dominated by high-vol periods. Constant-risk sizing scales each position's vega "
        f"by the 2007–15 median OVX ({df.loc[:'2015-12-31', 'ovx_volpts'].median():.1f}) divided by OVX at entry, with a ceiling of 1.5× fixed in "
        f"advance to limit exposure in calm markets. On 2016–24 it raises the Sharpe from {cv.sharpe:.2f} to <b>{iv.sharpe:.2f}</b> and cuts the max drawdown "
        f"from {m(cv.max_drawdown_usd)} to {m(iv.max_drawdown_usd)}, for a lower annual P&amp;L ({k(iv.annual_pnl_usd)} vs {k(cv.annual_pnl_usd)}). The ceiling "
        f"rarely binds after 2016 but matters in 2013–14, when OVX stayed low before the late-2014 collapse: without it the 2007–15 drawdown is "
        f"{m(ivn_c.max_drawdown_usd)}, with it {m(iv_c.max_drawdown_usd)}."))
    s.append(fig("04_breakeven_offset", 120, S, "Figure 5 — Test-period annual P&amp;L when selling at OVX minus 0–5 vol points.", 0.5))
    s.append(P(
        f"<b>Checks.</b> (i) The engine's option P&amp;L equals full Black-76 repricing every day (unit test). (ii) Daily P&amp;L from futures moves and time "
        f"follows ½ΓF²(σ²Δt − R²) with a correlation of {corr_far:.2f} when more than 5 days remain. (iii) Attribution: with greeks at the previous close "
        f"(delta, gamma, vanna, volga, theta, vega), the unexplained residual is {res_calm:.1f}% of the gross components on ordinary days and "
        f"{res_all:.1f}% overall; it concentrates in the last five days before expiry (gamma explodes) and on extreme days (March 2020: daily moves up to 28% and "
        f"OVX tripling; September 2019: +13% after the Abqaiq attack), where no second-order expansion can work. An exact sequential repricing (futures, then time, then vol) explains every month "
        f"fully. The worst months (March 2009, August 2015, March 2020, September 2019, November 2021) are futures-move (gamma) losses partly offset by theta; "
        f"the vol leg adds at most $0.1m."))
    s.append(P(
        f"<b>Exploratory OPEC+ event trade.</b> Designed after the event study: sell the same straddle at the close before a <i>scheduled</i> meeting and "
        f"buy it back 5 trading days after. Versus the identical trade in weeks without meetings, it earns "
        f"{k(oe.loc[('OPEC event trade', 'test'), 'mean_usd'])} per trade in 2016–24 vs {k(oe.loc[('control (no meeting)', 'test'), 'mean_usd'])} "
        f"(t {oe.loc[('OPEC event trade', 'test'), 't_mean']:.1f}) and {k(oe.loc[('OPEC event trade', 'calibration'), 'mean_usd'])} vs "
        f"{k(oe.loc[('control (no meeting)', 'calibration'), 'mean_usd'])} in 2007–15. It wins more often, but a few meetings (March 2020: −$0.64m) "
        "decide the mean: the post-meeting fall in implied vol roughly pays for the meeting-day risk. Not added to the strategy."))

    s.append(H("5. Limits and what I would do next"))
    s.append(P(
        "<b>Limits.</b> OVX is computed on USO options with the VIX method: it approximates, and on average overstates, WTI at-the-money implied vol, "
        "and USO's roll policy changed in 2020. There are no bid-ask or skew data, so option costs and the OVX–ATM gap are assumptions covered by "
        "sensitivities; strikes are exactly at the money. Closing times differ: NYMEX settles WTI at 2:30 pm ET while OVX closes around 4:15 pm ET, so "
        "entries and daily marks combine a vol and a price taken almost two hours apart, which adds noise to the vega P&amp;L. EIA futures data end on 2024-04-05. Stock release dates follow a Wednesday rule. The OPEC "
        "list is hand-built (checked by hand; 3 of 70 rows rely on trade press because no OPEC release exists). Capital, margin and crisis liquidity are not modelled, so the Sharpe ratio is on "
        "P&amp;L, and its symmetric treatment of risk understates a short-gamma book whose drawdown equals about four and a half years of average P&amp;L."))
    s.append(P(
        "<b>Next steps with better data.</b> (1) Price the trade on WTI option settlements by strike and expiry (CME data) to measure the true OVX–ATM gap "
        "and remove the main uncertainty. (2) Isolate the event premium of OPEC+ meetings with options expiring just before and just after each "
        "meeting (calendar spreads), instead of a 30-day vol that dilutes it. (3) Cap the tail with protective wings (an iron fly), "
        "whose cost can only be measured with smile data."))

    out = ROOT / "report"
    out.mkdir(exist_ok=True)
    doc = SimpleDocTemplate(str(out / "technical_note.pdf"), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=14 * mm, bottomMargin=13 * mm, title="WTI volatility risk premium — technical note")

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont(S["body"].fontName, 7)
        canvas.setFillColor(INK2)
        canvas.drawRightString(A4[0] - 18 * mm, 7 * mm, f"{doc_.page}")
        canvas.restoreState()
    doc.build(s, onFirstPage=footer, onLaterPages=footer)
    print("written", out / "technical_note.pdf")


if __name__ == "__main__":
    build()
