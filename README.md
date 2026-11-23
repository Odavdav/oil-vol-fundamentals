# Oil Volatility Risk Premium & Fundamentals

Do WTI crude oil options pay a volatility risk premium, can physical fundamentals tell you when it is large, and can a hedged option seller capture it out of sample? Built with free public data only (EIA, FRED/CBOE).

![Cumulative P&L of the delta-hedged short straddle](figures/04_cumulative_pnl.png)

## Key results

Calibration period 2007-05 → 2015-12, out-of-sample test period 2016-01 → 2024-04. Every rule and threshold was chosen on the calibration period only. t-stats are Newey-West (HAC, 21 lags) because the 21-day windows overlap.

1. **The premium exists.** OVX (oil implied vol) was above the volatility realized over the next month on the second WTI future on **75% of days**, by **3.9 vol points** on average. The premium is significant in 2007–2015 (t = 6.5) and borderline in 2016–2024 (t = 1.95; 5.8 without February–June 2020). Its distribution has a strong negative skew: small gains most of the time, large losses in crashes.
   - **In relative terms**, options price about **11% more vol than what follows** (median 17%). The relative premium is significant in both periods (t = 7.0 and 2.4) and doesn't depend on the vol level: the premium is roughly proportional to vol.
2. **Fundamentals don't time it reliably.** Of four candidate variables, only Cushing stocks predicted the premium in-sample (t = 2.7), and that rule failed out of sample. A VIX filter and an OPEC+ event trade, both tested afterwards, added nothing. What does hold in both periods:
   - **OPEC+ meeting days** move the market (daily vol about 1.4× normal); EIA stock releases don't.
   - **In a backwardated market**, rallies lower implied vol much less than in contango. This is the signature of call skew, measured without any strike-level option data.
3. **A delta-hedged short straddle captures the premium out of sample, but thinly.** Run as 21 staggered books with USD 10k of vega in total, it earns **USD 319k a year in 2016–2024, with a Sharpe of 0.60** and a maximum drawdown of USD 1.4m. Most of that profit comes from 2021–2024. The edge disappears if OVX overstates the at-the-money vol you can actually sell by more than **about 2.5 vol points**.
   - **Sizing by risk helps.** Scaling each position's vega by 1/OVX, with a 1.5× ceiling to avoid overexposure in calm markets, raises the 2016–2024 Sharpe to **0.73** and cuts the maximum drawdown to **USD 0.86m**.
4. **The P&L is explained.** Daily P&L follows the gamma–theta formula ½ΓF²(σ²Δt − R²) with a correlation of 0.99. The greek attribution leaves 2.4% unexplained on ordinary days; the gap grows only near expiry and in crashes, where any second-order expansion breaks down. An exact repricing decomposition explains every month.

**Write-ups**
- [Technical note](report/technical_note.pdf) (4 pages): method, results and limits.

## Method in brief

- **Rolls:** roll dates come from the WTI expiry rule, not from price jumps. On a roll day, the return compares the same delivery month on both days. This is validated on 203 rolls.
- **Underlying:** all realized vol and option work uses **contract 2**. It is the natural underlying of a one-month option, and it stayed positive on 2020-04-20 when contract 1 settled at −$37.63.
- **No look-ahead:**
  - Weekly stocks are used only from their EIA release day.
  - Stock deviations are measured against the same week of past years only.
  - Tests check that removing or changing future data leaves past values unchanged.
- **Backtest:**
  - The strategy runs **21 staggered books**, one trading day apart, with the total vega split equally. Each book sells a 30-day ATM straddle, priced with Black-76 at OVX, holds it to expiry and sells the next one. A new straddle is sold almost every day, as a desk would run a rolling option programme, so the result doesn't depend on an arbitrary start date.
  - Positions are delta-hedged daily with futures.
  - Costs: 0.5 vol pt per option sale and $7 per futures contract.
  - Sensitivities: selling at OVX − 0 to 5 pts, costs ×0/×1/×2, daily vs weekly hedging, and constant-risk sizing (vega ∝ 1/OVX, reference = 2007–2015 median OVX, ceiling 1.5×).

## Repository

```
src/                    library (notebooks only call these functions)
  data_loader.py        raw files -> daily panel and features (no look-ahead)
  trading_calendar.py   NYMEX holidays, WTI expiry/roll calendar, EIA release dates
  rolls.py              roll-adjusted returns, roll-date check
  black76.py            Black-76 prices and greeks
  vol.py, curve.py      realized vol and VRP, curve slope, seasonal stock deviations
  fundamentals.py       HAC regressions, buckets, event variance, asymmetry, rule selection
  backtest.py           straddle engine, metrics, sensitivities
  attribution.py        greek and exact P&L attribution, gamma-theta check
  event_strategy.py     exploratory OPEC+ event trade
  ovx_atm_gap.py        OVX-method vol vs at-the-money vol on a USO option snapshot
  report_technical_note.py     PDF builder
notebooks/              01 curve, 02 VRP, 03 fundamentals, 04 strategy (run, with outputs)
tests/                  Black-76 identities, rolls, no look-ahead, backtest consistency (28 tests)
data/raw/               untouched downloads + SOURCES.md (URLs, dates, checks) + OPEC meeting list
figures/, report/       generated figures and PDFs
config.yaml             all parameters: periods, split, sizing, costs, rule procedure
```

## How to run

```bash
python -m venv ~/.venvs/oil-vol && source ~/.venvs/oil-vol/bin/activate
pip install -r requirements.txt
python -m src.data_loader                      # builds data/processed/ from data/raw/
pytest                                         # 28 tests
jupyter nbconvert --to notebook --execute --inplace notebooks/0*.ipynb
python -m src.report_technical_note            # report/technical_note.pdf
```

Python ≥ 3.11. Raw data is committed; everything in `data/processed/`, `figures/` and `report/` is regenerated by the commands above.

## Limits

- **OVX is not WTI at-the-money vol.** It is computed on USO options with the VIX method, so it includes the smile, and USO changed its roll policy in 2020. The gap is covered by the sell-offset sensitivity, but not measured historically. Examples from a snapshot of USO options at the 20 Nov 2026 close (OVX on 19 Nov: 50.7), per expiry, OVX-method vol vs at-the-money vol ([data](data/raw/ovx_atm_gap_examples.csv), method in `src/ovx_atm_gap.py`):

  | Expiry (days) | OVX-method vol | ATM vol | Gap |
  |---|---|---|---|
  | 6 | 51.7 | 50.1 | +1.6 |
  | 8 | 50.0 | 48.2 | +1.8 |
  | 13 | 48.4 | 48.4 | 0.0 |
  | 15 | 51.3 | 50.6 | +0.7 |
  | 22 | 49.9 | 50.5 | −0.6 |

  On that day the gap stayed below the 2.5-pt break-even, but it is one calm-market day; it is likely larger when the smile steepens in a crisis.
- **Closing times differ.** NYMEX settles WTI futures at 2:30 pm ET, while OVX closes around 4:15 pm ET. Entry prices and daily marks combine a vol and a futures price taken almost two hours apart, which adds noise to the vega P&L (and slightly to the hedge).
- **No bid-ask or skew data.** Option costs are assumptions, and strikes are exactly at the money.
- **EIA futures data end on 2024-04-05.**
- **Stock release dates are approximated** by a Wednesday rule (Thursday in holiday weeks).
- **The OPEC+ meeting list is hand-built** and checked by hand against official OPEC releases (3 of 70 study-period rows rely on trade press because no release exists).
- **Capital, margin and crisis liquidity are not modelled.** The Sharpe ratio is computed on P&L, and it understates the risk of a short-gamma book whose drawdown equals about four and a half years of average P&L.

## Acknowledgements

Code and analysis were developed with the help of Claude (Anthropic), used as an AI coding assistant.
Research design, data choices and interpretation of the results are my own.
