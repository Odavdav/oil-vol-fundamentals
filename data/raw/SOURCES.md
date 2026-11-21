# Raw data sources

Files in this folder are untouched downloads (only renamed). Never edit them by hand.

| File | Series | Source URL | Downloaded | Coverage | Status |
|---|---|---|---|---|---|
| `fred_OVXCLS.csv` | OVXCLS (CBOE Crude Oil ETF Volatility Index, vol points) | https://fred.stlouisfed.org/graph/fredgraph.csv?id=OVXCLS | 2026-11-20 (re-downloaded) | 2007-05-10 → 2026-11-19 | OK. |
| `fred_VIXCLS.csv` | VIXCLS (CBOE Volatility Index, S&P 500 30-day implied vol, vol points) | https://fred.stlouisfed.org/graph/fredgraph.csv?id=VIXCLS | 2026-11-21 | 1990-01-02 → 2026-11-19 | OK. Added after the milestone-3 test results were seen: used only in a secondary, post-hoc analysis. Missing on 3 panel days (2012-10-29/30 Hurricane Sandy, 2018-12-05), the same days as OVX. |
| `fred_DTB3.csv` | DTB3 (3-month T-bill, secondary market, % discount basis) | https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3 | 2026-11-21 (re-downloaded) | 2006-11-20 → 2026-11-19 | OK. Identical to the first download on overlapping dates. |
| `eia_WCESTUS1_us_crude_stocks_weekly.csv` | WCESTUS1, Weekly U.S. Ending Stocks excl. SPR of Crude Oil (kbbl) | https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=WCESTUS1&f=W | 2026-11-20 | week ending 1982-08-20 → 2026-11-13 | OK. 4-line header, dates M/D/YYYY, newest first. |
| `eia_W_EPC0_SAX_YCUOK_MBBL_cushing_stocks_weekly.csv` | W_EPC0_SAX_YCUOK_MBBL, Weekly Cushing OK Ending Stocks excl. SPR (kbbl) | https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=W_EPC0_SAX_YCUOK_MBBL&f=W | 2026-11-20 | week ending 2004-04-09 → 2026-11-13 | OK. Earliest data EIA publishes for Cushing: shorter seasonal window before 2009 (see notes). |
| `opec_meetings.csv` | OPEC / OPEC+ meeting list (hand-built) | opec.org press releases and OPEC publications (one URL per row in `source`) | 2026-11-20 | 2007-09-11 → 2023-11-30, 68 meetings | Built; 26 rows still need a manual check (see below). |
| `eia_RCLC{1..4}_futures_daily.xls` | RCLC1–RCLC4, NYMEX WTI futures settlements, contracts 1–4 (USD/bbl) | https://www.eia.gov/dnav/pet/hist_xls/RCLC1d.xls (change 1 → 2, 3, 4) | 2026-11-20 | 1983-04-04 → 2024-04-05 | OK, with known defects (see below). |

## Quality check (2026-11-20)

- No duplicate dates, all series sorted, weekly stocks all dated on Fridays.
- OVX / DTB3 missing values are all market holidays: US federal holidays, Good Friday, 2012-10-29/30 (Hurricane Sandy), 2018-12-05 (G.H.W. Bush funeral).
  → Good Friday is a NYMEX holiday but **not** a US federal holiday: add it to the trading calendar.
- OVX range 14.5 (2014-06-06) → 325.15 (2020-04-21, negative WTI episode).
- DTB3 has slightly negative values in 2020 (min −0.05 %).
- U.S. stocks: 4 gaps > 7 days, all in 1982–1983 (before the study period).
- Cushing starts 2004-04-09 (earliest available on EIA). **Decision:** the same-week average uses all past years available, between 3 and 5 years
  (3 years at the start of the study, 5 years from 2009-04 onward). U.S. stocks always use 5 years.
- DTB3 has 33 extra missing days inside the study period where OVX trades: Columbus Day, Veterans Day and 2021-12-24
  (bond market closed, equity/options open). **Decision:** forward-fill the T-bill rate on those days (rate barely moves overnight).

## OPEC meeting list (`opec_meetings.csv`)

Columns: `date, type, decision, meeting, verified, source, notes`
(`meeting`, `verified`, `notes` added to the planned schema for traceability). Rebuilt and checked by hand in a browser
(2026-11-21): 100 rows, 2007-09-11 → 2026-11-01; **70 rows fall in the study period** (≤ 2024-04-05), the rest is context
for the trade note only.

- **Scope:** every OPEC Conference meeting (to 2020-03), every OPEC and non-OPEC Ministerial Meeting (ONOMM, from 2016-12),
  and every announcement of the group of OPEC+ countries making voluntary cuts (from 2023-04). When a Conference and an ONOMM
  fall on the same day there is one row (`type = ONOMM`); an ONOMM and a voluntary-group decision on the same day are two rows
  (4 dates, all after the study period).
- **`type`:** `ordinary`, `extraordinary` (OPEC Conference), `ONOMM`, or `voluntary` (decision of the voluntary-cut group,
  e.g. the 2023-04-02 surprise cut).
- **`date`:** day the decision was announced (last day of the meeting). Weekend and US-holiday dates are mapped by the code to the
  **next trading day**.
- **`decision`** rule: direction of the change in production levels set for the following period, including voluntary cuts.
  Extension of an existing cut = `hold`. No agreement = `hold`. Judgment calls are explained in `notes`.
- **`verified`:** `yes` = official OPEC press release opened in a browser, date and decision confirmed (97 rows); `press` = no OPEC
  release exists (no agreement in 2011-06 and 2020-03, or a surprise announcement by individual countries in 2023-04), so date and
  decision come from trade press (Oil & Gas Journal, Axios, Argus) (3 rows).
- **How the code uses it:** all types mark an OPEC+ decision day in the panel (`opec_meeting_day`: event variance, OVX event study).
  The exploratory event trade only uses meetings known in advance: `ordinary` and `ONOMM`, excluding any labelled *Extraordinary*
  (config `opec_event`); `voluntary` announcements are excluded there.
- **Excluded:** standalone JMMC meetings (monitoring committee, no decision power); 2008-11-29 Cairo consultative meeting (no
  decision); 2016-04-17 Doha producers' meeting (not an OPEC meeting, failed); OPEC Conferences after 2020-03 that took no production
  decision (180th–186th).
- opec.org blocks scripted downloads (HTTP 402) on many pages: the list was checked manually, it cannot be rebuilt automatically.

## WTI futures: known defects (checked 2026-11-20, study period only)

- **Fake holiday rows:** 11 days in 2018–2019 are exchange holidays where EIA repeats the previous settlement for all four contracts
  (2018-01-01, 01-15, 02-19, 03-30, 05-28, 07-04, 09-03, 11-22, 12-25, 2019-04-19, 11-28).
  `src/data_loader.py` drops any row where all four prices equal the previous day's.
- **Missing trading days:** 14 days where OVX has a value but EIA has no settlement, mostly Columbus/Veterans Day 2015–2019,
  the day after Thanksgiving (2016, 2017, 2020, 2021), 2016-06-02, 2021-04-02 and 2021-12-24. On these dates the next
  return covers two days. The effect on realized vol is small (14 of ~4,250 days); not filled.
- **Single missing prices:** 6 days with one contract missing (2009-02-27 F4; 2011-04-28 F4; 2011-05-03 F4; 2011-05-23 F3; 2011-05-31 F1; 2011-07-15 F1). Left as NaN.
- **Negative price:** F1 = −37.63 on 2020-04-20 (real). Option work uses F2.
- OVX has no value on 3 futures trading days (2012-10-29/30 Hurricane Sandy, 2018-12-05 Bush funeral). Left as NaN.

## Processed data (`python -m src.data_loader`)

- `data/processed/daily_panel.csv`: one row per NYMEX trading day 2007-05-10 → 2024-04-05 (4,247 days; index = EIA
  settlement dates after removing fake rows). Columns: F1–F4, OVX, T-bill (+ flag when forward-filled), latest **released**
  U.S. and Cushing stocks with their `week_ending`, `eia_release_day`, `opec_meeting_day` (weekend/holiday meetings moved
  to the next trading day) with decision and meeting name, `is_calibration`.
- `data/processed/weekly_stocks.csv`: weekly stocks with their computed release date.

## Current-market data (trade note only, never used in the backtests)

Downloaded 2026-11-21 with `yfinance` (Yahoo Finance), daily, 2026-01-02 → 2026-11-20, columns date, Open, High, Low, Close, Volume (USD/bbl). Individual NYMEX WTI contracts, so no roll adjustment is needed:

| File | Yahoo ticker | Contract |
|---|---|---|
| `yahoo_CL_front.csv` | `CL=F` | Yahoo continuous front month (rolls without adjustment: not used for returns) |
| `yahoo_CLZ26.csv` | `CLZ26.NYM` | Dec 2026 (expired 2026-11-20) |
| `yahoo_CLF27.csv` | `CLF27.NYM` | Jan 2027 = contract 1 from 2026-11-23 |
| `yahoo_CLG27.csv` | `CLG27.NYM` | Feb 2027 = contract 2 from 2026-11-23 (trade-note underlying) |
| `yahoo_CLH27.csv` | `CLH27.NYM` | Mar 2027 = contract 3 |
| `yahoo_CLJ27.csv` | `CLJ27.NYM` | Apr 2027 = contract 4 |
| `yahoo_CLK27.csv` | `CLK27.NYM` | May 2027 |

Checks: no missing closes; CL=F equals CLZ26 on the last days; no gaps. OVX/VIX re-downloaded the same day were identical to the files above. Next OPEC+ ministerial meeting (42nd ONOMM): 2026-11-29 (Sunday), from the 41st ONOMM communiqué (https://spa.gov.sa/en/N2608060).
