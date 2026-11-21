"""Load raw files and build the daily panel on a single US-trading-day index.

Run from the project root:  python -m src.data_loader
Output: data/processed/daily_panel.csv, data/processed/weekly_stocks.csv
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import yaml

from src.trading_calendar import eia_release_date, next_trading_day, us_federal_holidays

ROOT = Path(__file__).resolve().parents[1]


def load_config(path: Path = ROOT / "config.yaml") -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


# ---------- raw loaders ----------

def load_futures(raw_dir: Path, pattern: str, contracts=(1, 2, 3, 4)) -> pd.DataFrame:
    """EIA NYMEX WTI settlements, contracts 1-4, USD/bbl. Columns: f1_usd_bbl ... f4_usd_bbl."""
    cols = {}
    for n in contracts:
        df = pd.read_excel(raw_dir / pattern.format(n=n), sheet_name="Data 1", skiprows=2)
        df.columns = ["date", "price"]
        df["date"] = pd.to_datetime(df["date"])
        cols[f"f{n}_usd_bbl"] = df.set_index("date")["price"].astype(float)
    return pd.DataFrame(cols).sort_index()


def load_fred(raw_dir: Path, filename: str) -> pd.Series:
    df = pd.read_csv(raw_dir / filename, parse_dates=["observation_date"])
    return df.set_index("observation_date").iloc[:, 0].astype(float).rename_axis("date")


def load_weekly_stocks(raw_dir: Path, filename: str) -> pd.Series:
    """EIA weekly stocks (thousand barrels), indexed by week-ending Friday, oldest first."""
    df = pd.read_csv(raw_dir / filename, skiprows=4)
    df.columns = ["week_ending", "kbbl"]
    df["week_ending"] = pd.to_datetime(df["week_ending"], format="%m/%d/%Y")
    return df.set_index("week_ending")["kbbl"].astype(float).sort_index()


def load_opec(raw_dir: Path, filename: str) -> pd.DataFrame:
    return pd.read_csv(raw_dir / filename, parse_dates=["date"])


# ---------- panel ----------

def align_weekly_to_days(weekly: pd.DataFrame, days: pd.DatetimeIndex) -> pd.DataFrame:
    """Latest weekly observation RELEASED on or before each trading day (no look-ahead).

    weekly: indexed by week-ending date, with a `release_date` column. A release on a non-trading
    day becomes usable on the next trading day. Adds `eia_release_day` (True on usable-release days).
    """
    rel = weekly.copy()
    rel["week_ending"] = rel.index
    rel = rel.reset_index(drop=True)
    rel["avail_date"] = next_trading_day(rel["release_date"], days).to_numpy()
    rel = rel.dropna(subset=["avail_date"]).sort_values(["avail_date", "week_ending"], kind="stable")
    rel = rel.drop_duplicates("avail_date", keep="last").set_index("avail_date")
    release_days = rel.index[rel["release_date"].to_numpy() >= days[0]]
    rel = rel.drop(columns="release_date")
    out = rel.reindex(rel.index.union(days)).ffill().reindex(days)
    out["eia_release_day"] = days.isin(release_days)
    return out


def build_weekly_stocks(cfg: dict) -> pd.DataFrame:
    raw = ROOT / cfg["paths"]["raw"]
    d = cfg["data"]
    weekly = pd.DataFrame({
        "stocks_us_kbbl": load_weekly_stocks(raw, d["stocks_us_file"]),
        "stocks_cushing_kbbl": load_weekly_stocks(raw, d["stocks_cushing_file"]),
    })
    hol = us_federal_holidays()
    weekly["release_date"] = [eia_release_date(w, hol) for w in weekly.index]
    return weekly


def build_daily_panel(cfg: dict) -> pd.DataFrame:
    raw = ROOT / cfg["paths"]["raw"]
    d = cfg["data"]
    start, end = pd.Timestamp(cfg["period"]["start"]), pd.Timestamp(cfg["period"]["end"])

    futures = load_futures(raw, d["futures_files"])
    # Trading-day index = NYMEX settlement dates published by EIA (excludes Good Friday etc.).
    panel = futures.loc[start:end].dropna(how="all").copy()
    # EIA repeats the previous settlement on some 2018-2019 exchange holidays: drop those fake days.
    stale = (panel.diff().abs().sum(axis=1, min_count=4) == 0)
    panel = panel.loc[~stale]
    days = panel.index

    ovx = load_fred(raw, d["ovx_file"])
    panel["ovx_volpts"] = ovx.reindex(days)
    panel["vix_volpts"] = load_fred(raw, d["vix_file"]).reindex(days)  # post-hoc analysis only

    tbill = load_fred(raw, d["tbill_file"])
    # Bond-market holidays when NYMEX trades (Columbus/Veterans Day): forward-fill, see config.
    panel["tbill_pct"] = tbill.reindex(tbill.index.union(days)).ffill().reindex(days)
    panel["tbill_ffilled"] = tbill.reindex(days).isna() & panel["tbill_pct"].notna()

    # Weekly stocks: value known from its release date onward (no look-ahead).
    weekly = build_weekly_stocks(cfg)
    known = align_weekly_to_days(weekly, days)
    panel = panel.join(known)

    # OPEC / OPEC+ meetings mapped to the next trading day when on a weekend/holiday.
    opec = load_opec(raw, d["opec_file"])
    opec["event_day"] = next_trading_day(opec["date"], days)
    ev = opec.dropna(subset=["event_day"]).groupby("event_day").agg(
        opec_decision=("decision", lambda s: "/".join(sorted(set(s)))),
        opec_meeting=("meeting", " | ".join),
    )
    panel["opec_meeting_day"] = days.isin(ev.index)
    panel = panel.join(ev)

    panel["is_calibration"] = panel.index <= pd.Timestamp(cfg["split"]["calibration"]["end"])
    panel.index.name = "date"
    return panel


def main() -> None:
    cfg = load_config()
    out = ROOT / cfg["paths"]["processed"]
    out.mkdir(parents=True, exist_ok=True)
    build_weekly_stocks(cfg).to_csv(out / "weekly_stocks.csv", index_label="week_ending")
    panel = build_daily_panel(cfg)
    panel.to_csv(out / "daily_panel.csv")
    print(f"daily_panel: {len(panel)} days, {panel.index.min().date()} -> {panel.index.max().date()}")
    from src.features import build_features
    feats = build_features(cfg, panel)
    feats.to_csv(out / "features.csv")
    print(f"features: {feats.shape[1]} columns")


def load_processed(name: str = "features") -> pd.DataFrame:
    cfg = load_config()
    return pd.read_csv(ROOT / cfg["paths"]["processed"] / f"{name}.csv", index_col="date",
                       parse_dates=["date", "week_ending"])


if __name__ == "__main__":
    main()
