# Raw data sources

Files in this folder are untouched downloads (only renamed). Never edit them by hand.

| File | Series | Source URL | Downloaded | Coverage | Status |
|---|---|---|---|---|---|
| `fred_OVXCLS.csv` | OVXCLS (CBOE Crude Oil ETF Volatility Index, vol points) | https://fred.stlouisfed.org/graph/fredgraph.csv?id=OVXCLS | 2026-11-20 | 2007-05-10 → 2025-11-19 | OK for study period. **Re-download** to get data up to today (trade note). |
| `fred_DTB3.csv` | DTB3 (3-month T-bill, secondary market, % discount basis) | https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3 | 2026-11-20 (re-downloaded) | 2006-11-20 → 2026-11-18 | OK. Identical to the first download on overlapping dates. |
| `eia_WCESTUS1_us_crude_stocks_weekly.csv` | WCESTUS1, Weekly U.S. Ending Stocks excl. SPR of Crude Oil (kbbl) | https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=WCESTUS1&f=W | 2026-11-20 | week ending 1982-08-20 → 2026-11-13 | OK. 4-line header, dates M/D/YYYY, newest first. |
| `eia_W_EPC0_SAX_YCUOK_MBBL_cushing_stocks_weekly.csv` | W_EPC0_SAX_YCUOK_MBBL, Weekly Cushing OK Ending Stocks excl. SPR (kbbl) | https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=W_EPC0_SAX_YCUOK_MBBL&f=W | 2026-11-20 | week ending 2004-04-09 → 2026-11-13 | OK. Earliest data EIA publishes for Cushing: shorter seasonal window before 2009 (see notes). |
| `opec_meetings.csv` | OPEC+ meeting list (hand-built) | opec.org press releases (one URL per row in `source`) | — | — | **To build.** |
| WTI futures `RCLC1`–`RCLC4` | NYMEX settlements via EIA | https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=RCLC1&f=D | — | — | **To download.** |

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
