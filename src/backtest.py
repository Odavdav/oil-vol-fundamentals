"""Delta-hedged short ATM straddle on WTI futures, priced with Black-76 at OVX.

Mechanics (all parameters in config `backtest`):
- Books: the strategy runs `n_books` (21) staggered books. Book b starts b trading days after the first
  date, so a new straddle is sold almost every day and the result does not depend on an arbitrary start
  date (the usual way a desk runs a rolling option programme). Each book carries 1/n_books of the total
  vega; the strategy P&L is the sum over books, i.e. the average of n_books full-size books. Hedges are
  computed per book and not netted across books (conservative for costs).
- Cycles (within a book): a straddle is sold at the close of a cycle start date, with expiry on the last
  trading day on or before start + 30 calendar days. It is held to expiry (settled at intrinsic value) and
  the book sells the next straddle at the same close: one position per book, ~20 trading days per cycle.
- Underlying: the futures contract that is "contract 2" at entry, i.e. a fixed delivery month followed
  through any roll during the cycle (it may become contract 1). If that contract expires on or before
  the option expiry, contract 3 is used instead.
- Strike = futures settlement at entry (exact ATM; listed strikes are discrete, ignored).
- Vol = OVX/100 minus a sell offset, used both at entry and for the daily marks (so the offset
  lowers the premium without creating a fake day-1 loss). Rate = 3-month T-bill /100.
- Size: total initial vega = `vega_usd_per_volpt` (USD per vol point), split equally across books. Optional
  inverse-vol sizing (`size_mult`): each position's vega is scaled by reference OVX / OVX at entry, capped.
- Hedge: futures position = straddle delta x notional, rebalanced at settlement every `hedge_every`
  trading days (1 = daily, 5 = weekly) and unwound at expiry. Fractional contracts allowed.
- Cash: the premium received earns the T-bill rate (consistent with Black-76 discounting); interest
  on accumulated P&L and futures margin is ignored.
- Costs: `entry_cost_volpt` x vega on each sale; `futures_cost_usd_per_contract` per contract traded.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src import black76 as b76
from src.trading_calendar import front_delivery_month, wti_expiry

N_CONTRACTS = 4


# ---------- pricing helpers (handle expiry, T = 0) ----------

def straddle_price(F, K, T, r, sigma):
    """Call + put, per bbl. At T <= 0 returns the intrinsic value |F - K|."""
    F, K, T, r, sigma = np.broadcast_arrays(*map(np.asarray, (F, K, T, r, sigma)))
    Ts = np.maximum(T, 1e-10)
    live = b76.price(F, K, Ts, r, sigma, 1) + b76.price(F, K, Ts, r, sigma, -1)
    return np.where(T > 0, live, np.abs(F - K))


def straddle_greeks(F, K, T, r, sigma) -> dict[str, np.ndarray]:
    """Delta, gamma, vega (per 1.00 vol) of call + put, per bbl. Zero at expiry."""
    F, K, T, r, sigma = np.broadcast_arrays(*map(np.asarray, (F, K, T, r, sigma)))
    Ts = np.maximum(T, 1e-10)
    live = T > 0
    return {
        "delta": np.where(live, b76.delta(F, K, Ts, r, sigma, 1) + b76.delta(F, K, Ts, r, sigma, -1), 0.0),
        "gamma": np.where(live, 2 * b76.gamma(F, K, Ts, r, sigma), 0.0),
        "vega": np.where(live, 2 * b76.vega(F, K, Ts, r, sigma), 0.0),
    }


# ---------- cycles ----------

def make_cycle(days: pd.DatetimeIndex, fm_ord: np.ndarray, i: int, j: int, bc: dict, i_exit: int | None = None) -> dict:
    """One position: sold at the close of days[i], option expiry days[j], closed at days[i_exit] (default: expiry).
    Underlying = contract `underlying_contract` at entry, or the next one if it expires on/before the option."""
    expiry = days[j]
    k = bc["underlying_contract"]
    month = pd.Period(ordinal=int(fm_ord[i]) + k - 1, freq="M")
    if wti_expiry(month) <= expiry:          # option must expire before its underlying
        k, month = k + 1, month + 1
    i_exit = j if i_exit is None else i_exit
    return {"start": days[i], "expiry": expiry, "i_start": i, "i_expiry": j, "i_exit": i_exit, "exit": days[i_exit],
            "contract_at_entry": k, "delivery_month": month, "underlying_expiry": wti_expiry(month), "n_days": i_exit - i}


def build_cycles(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """All cycles of the `n_books` staggered books (shared by all variants). Within a book, cycles are
    chained back to back; book b starts b trading days after the first date with an OVX value.
    Column `vega_share` = 1/n_books (each position carries that share of the total vega)."""
    bc = cfg["backtest"]
    n_books = int(bc.get("n_books", 1))
    days = df.index
    fm_ord = front_month_ordinals(days)
    first = int(np.argmax(df["ovx_volpts"].notna().to_numpy()))
    rows = []
    for book in range(n_books):
        i = first + book
        while True:
            start = days[i]
            target = start + pd.Timedelta(days=bc["option_days_to_expiry_cal"])
            j = days.searchsorted(target, side="right") - 1
            if target > days[-1] or j <= i:
                break
            rows.append({**make_cycle(days, fm_ord, i, j, bc), "book": book, "vega_share": 1 / n_books})
            i = j
    cyc = pd.DataFrame(rows).sort_values(["start", "book"]).reset_index(drop=True)
    cyc.index.name = "cycle"
    return cyc


def front_month_ordinals(index: pd.DatetimeIndex) -> np.ndarray:
    return np.array([p.ordinal for p in front_delivery_month(index)])


def contract_price(df: pd.DataFrame, month: pd.Period, i0: int, i1: int, fm_ord: np.ndarray | None = None) -> np.ndarray:
    """Settlement of a fixed delivery month on days i0..i1 (it changes contract label at rolls).
    A missing settlement (6 isolated cases in the EIA data) is replaced by the previous one."""
    days = df.index[i0:i1 + 1]
    fm_ord = (front_month_ordinals(df.index) if fm_ord is None else fm_ord)[i0:i1 + 1]
    k = month.ordinal - fm_ord + 1
    if (k < 1).any() or (k > N_CONTRACTS).any():
        raise ValueError(f"{month} not within contracts 1-{N_CONTRACTS} during {days[0].date()}..{days[-1].date()}")
    prices = df[[f"f{n}_usd_bbl" for n in range(1, N_CONTRACTS + 1)]].to_numpy()[i0:i1 + 1]
    out = pd.Series(prices[np.arange(len(days)), k - 1]).ffill().to_numpy()
    return out


# ---------- engine ----------

def inverse_vol_multiplier(df: pd.DataFrame, cfg: dict, cap: float | None = None) -> pd.Series:
    """Vega multiplier for constant-risk sizing: reference OVX / OVX on the day, capped at `cap`.

    For an ATM straddle the daily P&L risk is roughly proportional to vega x vol, and the premium is roughly
    proportional to vol (the relative VRP is flat across vol levels), so vega proportional to 1/vol keeps
    both about constant over time. Reference = median OVX of the calibration period (no test data used).
    The cap limits the position in calm markets, when the multiplier is largest."""
    sc = cfg["backtest"]["sizing"]
    cap = sc["inverse_vol_cap"] if cap is None else cap
    cal_end = pd.Timestamp(cfg["split"]["calibration"]["end"])
    ref = df.loc[:cal_end, "ovx_volpts"].median()
    mult = ref / df["ovx_volpts"].ffill()
    return mult.clip(upper=cap) if cap else mult


def run_backtest(df: pd.DataFrame, cfg: dict, cycles: pd.DataFrame, active=None, cost_mult: float = 1.0,
                 sell_offset_volpts: float = 0.0, hedge_every: int = 1, size_mult: pd.Series | None = None) -> pd.DataFrame:
    """Simulate the strategy. Returns a long table: one row per (cycle, day), with marks, greeks,
    hedge and P&L components (USD). `active` = boolean per cycle (None = all cycles traded).
    `size_mult`: optional vega multiplier by date (taken at each cycle start), e.g. inverse_vol_multiplier."""
    bc = cfg["backtest"]
    sigma_all = (df["ovx_volpts"].ffill() - sell_offset_volpts).to_numpy() / 100   # OVX gaps: last value
    r_all = (df["tbill_pct"].ffill() / 100).to_numpy()
    if (sigma_all[~np.isnan(sigma_all)] <= 0.01).any():
        raise ValueError("sell offset too large: implied vol <= 1%")
    active = np.ones(len(cycles), bool) if active is None else np.asarray(active, bool)
    fm_ord = front_month_ordinals(df.index)
    has_share = "vega_share" in cycles.columns
    cols = {k: [] for k in ["cycle", "date", "F", "K", "T", "sigma", "r", "dt", "notional_bbl", "V", "delta", "gamma",
                            "vega", "hedge_bbl", "option_pnl", "hedge_pnl", "carry", "cost"]}
    for cid, c in cycles.loc[active].iterrows():
        vega_target = bc["vega_usd_per_volpt"] * (c.vega_share if has_share else 1.0)
        if size_mult is not None:
            vega_target *= float(size_mult.loc[c.start])
        i0 = c.i_start
        i1 = int(c.i_exit) if "i_exit" in c and not pd.isna(c.i_exit) else c.i_expiry
        early = i1 < c.i_expiry
        dates = df.index[i0:i1 + 1]
        F = contract_price(df, c.delivery_month, i0, i1, fm_ord)
        if (F <= 0).any() or np.isnan(F).any():
            raise ValueError(f"cycle {cid}: non-positive or missing underlying price")
        T = (c.expiry - dates).days.to_numpy() / 365.0
        sig, r = sigma_all[i0:i1 + 1], r_all[i0:i1 + 1]
        K = F[0]
        V = straddle_price(F, K, T, r, sig)
        g = straddle_greeks(F, K, T, r, sig)
        notional_bbl = vega_target / (g["vega"][0] / 100)          # vega per vol pt per bbl
        # hedge in barrels of futures, rebalanced every `hedge_every` days, flat at expiry
        rebal = (np.arange(len(dates)) % hedge_every == 0)
        last_rebal = np.maximum.accumulate(np.where(rebal, np.arange(len(dates)), 0))
        h = (notional_bbl * g["delta"])[last_rebal]
        h[-1] = 0.0
        dt = np.r_[0.0, np.diff(dates).astype("timedelta64[D]").astype(float) / 365.0]
        option_pnl = -notional_bbl * np.r_[0.0, np.diff(V)]
        hedge_pnl = np.r_[0.0, h[:-1] * np.diff(F)]
        carry = np.r_[0.0, r[:-1] * notional_bbl * V[:-1] * dt[1:]]
        traded_contracts = np.abs(np.diff(np.r_[0.0, h])) / bc["contract_size_bbl"]
        fut_cost = cost_mult * bc["futures_cost_usd_per_contract"] * traded_contracts
        entry_cost = np.zeros(len(dates))
        entry_cost[0] = cost_mult * bc["entry_cost_volpt"] * vega_target
        if early:   # buy back before expiry: pay the half spread again, on the vega left
            entry_cost[-1] += cost_mult * bc["entry_cost_volpt"] * notional_bbl * g["vega"][-1] / 100
        cost = fut_cost + entry_cost
        n = len(dates)
        for k, v in [("cycle", np.full(n, cid)), ("date", dates.to_numpy()), ("F", F), ("K", np.full(n, K)), ("T", T),
                     ("sigma", sig), ("r", r), ("dt", dt), ("notional_bbl", np.full(n, notional_bbl)), ("V", V),
                     ("delta", g["delta"]), ("gamma", g["gamma"]), ("vega", g["vega"]), ("hedge_bbl", h),
                     ("option_pnl", option_pnl), ("hedge_pnl", hedge_pnl), ("carry", carry), ("cost", cost)]:
            cols[k].append(v)
    if not cols["cycle"]:
        return pd.DataFrame(columns=["cycle", "date", "pnl"])
    out = pd.DataFrame({k: np.concatenate(v) for k, v in cols.items()})
    out["pnl"] = out["option_pnl"] + out["hedge_pnl"] + out["carry"] - out["cost"]
    return out


def daily_pnl(long: pd.DataFrame, index: pd.DatetimeIndex) -> pd.Series:
    """Aggregate to one P&L per trading day (expiry of one cycle and entry of the next share a date)."""
    return long.groupby("date")["pnl"].sum().reindex(index, fill_value=0.0).rename("pnl")


# ---------- metrics ----------

def select_cycles(long: pd.DataFrame, cycles: pd.DataFrame, start=None, end=None) -> pd.DataFrame:
    """Rows of cycles that START within [start, end] (a period owns the cycles it opens)."""
    s = cycles["start"]
    keep = cycles.index[((s >= pd.Timestamp(start)) if start else True) & ((s <= pd.Timestamp(end)) if end else True)]
    return long[long["cycle"].isin(keep)]


def metrics(long: pd.DataFrame, index: pd.DatetimeIndex, ann: int = 252) -> pd.Series:
    """Performance of one variant over the days in `index` (long already restricted to its cycles)."""
    pnl = daily_pnl(long, index)
    cum = pnl.cumsum()
    by_cycle = long.groupby("cycle")["pnl"].sum()
    monthly = pnl.resample("ME").sum()
    invested = long.groupby("date").size().reindex(index).notna()
    vol = pnl.std() * np.sqrt(ann)
    return pd.Series({
        "annual_pnl_usd": pnl.mean() * ann,
        "annual_vol_usd": vol,
        "sharpe": pnl.mean() * ann / vol if vol > 0 else np.nan,
        "max_drawdown_usd": (cum - cum.cummax()).min(),
        "worst_month_usd": monthly.min(),
        "worst_month": monthly.idxmin().strftime("%Y-%m") if len(monthly) else None,
        "skew_daily": pnl.skew(),
        "skew_per_cycle": by_cycle.skew(),
        "n_cycles": len(by_cycle),
        "hit_rate_cycles": (by_cycle > 0).mean(),
        "share_days_invested": invested.mean(),
        "total_pnl_usd": pnl.sum(),
        "total_costs_usd": long["cost"].sum(),
        "avg_vega_held_usd": (long["notional_bbl"] * long["vega"] / 100).groupby(long["date"]).sum()
                             .reindex(index, fill_value=0.0).mean(),
    })


def run_variants(df, cfg, cycles, signal: pd.Series, **kw) -> dict[str, pd.DataFrame]:
    """Unconditional and conditional (sell only when `signal` is True at the cycle start)."""
    cond = signal.reindex(cycles["start"]).fillna(False).to_numpy()
    return {"unconditional": run_backtest(df, cfg, cycles, None, **kw),
            "conditional": run_backtest(df, cfg, cycles, cond, **kw)}


def period_bounds(cfg: dict) -> dict[str, tuple[str, str]]:
    sp = cfg["split"]
    return {"calibration": (sp["calibration"]["start"], sp["calibration"]["end"]),
            "test": (sp["test"]["start"], sp["test"]["end"])}


def metrics_table(results: dict[str, pd.DataFrame], df: pd.DataFrame, cfg: dict, cycles: pd.DataFrame,
                  periods=("calibration", "test")) -> pd.DataFrame:
    rows = {}
    for name, long in results.items():
        for p in periods:
            a, b = period_bounds(cfg)[p]
            sub = select_cycles(long, cycles, a, b)
            last = sub["date"].max() if len(sub) else pd.Timestamp(b)
            idx = df.index[(df.index >= pd.Timestamp(a)) & (df.index <= max(last, pd.Timestamp(b)))]
            rows[(name, p)] = metrics(sub, idx)
    return pd.DataFrame(rows).T.rename_axis(["variant", "period"])


def sensitivity_grid(df, cfg, cycles, signal, period="test", offsets=None, cost_mults=None,
                     hedge_every=None) -> pd.DataFrame:
    """Test-period metrics over sell-vol offsets x cost multipliers x hedge frequencies."""
    sc = cfg["backtest"]["sensitivities"]
    offsets = offsets if offsets is not None else sc["sell_vol_offset_volpt"]
    cost_mults = cost_mults if cost_mults is not None else sc["cost_multipliers"]
    hedge_every = hedge_every if hedge_every is not None else sc["hedge_every_days"]
    rows = []
    for off in offsets:
        for cm in cost_mults:
            for he in hedge_every:
                res = run_variants(df, cfg, cycles, signal, cost_mult=cm, sell_offset_volpts=off, hedge_every=he)
                m = metrics_table(res, df, cfg, cycles, periods=(period,))
                for (variant, _), row in m.iterrows():
                    rows.append({"variant": variant, "sell_offset_volpts": off, "cost_mult": cm,
                                 "hedge_every_days": he, **row.to_dict()})
    return pd.DataFrame(rows)
