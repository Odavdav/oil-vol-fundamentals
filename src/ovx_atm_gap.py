"""How far does OVX sit above at-the-money vol? A check on USO option snapshots.

OVX applies the VIX method to USO options: it integrates over all strikes, so it includes the smile and
sits above the at-the-money (ATM) vol a seller can actually trade. No free history of option prices exists,
so this module takes snapshots of the USO option chain (Yahoo Finance) and, for each expiry, compares:
- a VIX-style vol rebuilt from all out-of-the-money options (the OVX method), and
- the ATM implied vol (strike nearest the forward, mean of call and put).
The difference is the smile part of the OVX-ATM gap (the USO-vs-WTI-options part is not measured).

Run during US market hours:  python -m src.ovx_atm_gap   (saves the raw chain to data/raw/)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data_loader import ROOT

RAW = ROOT / "data/raw"


def download_chain(ticker: str = "USO", n_expiries: int = 8) -> pd.DataFrame:
    import yfinance as yf
    t = yf.Ticker(ticker)
    spot = float(t.history(period="1d")["Close"].iloc[-1])
    rows = []
    for e in t.options[:n_expiries]:
        ch = t.option_chain(e)
        for side, d in [("call", ch.calls), ("put", ch.puts)]:
            rows.append(d[["strike", "bid", "ask", "lastPrice", "impliedVolatility"]].assign(expiry=e, type=side))
    out = pd.concat(rows, ignore_index=True)
    out["spot"] = spot
    return out


def vix_style_vs_atm(chain: pd.DataFrame, asof: str, r: float = 0.04) -> pd.DataFrame:
    """Per expiry: VIX-style vol from OTM mid prices vs ATM implied vol (both in vol points)."""
    asof = pd.Timestamp(asof)
    rows = []
    for e, g in chain.groupby("expiry"):
        T = ((pd.Timestamp(e) + pd.Timedelta(hours=16)) - asof).total_seconds() / (365 * 86400)
        c = g[g.type == "call"].set_index("strike")
        p = g[g.type == "put"].set_index("strike")
        m = c.join(p, lsuffix="_c", rsuffix="_p", how="inner")
        m["mid_c"], m["mid_p"] = (m.bid_c + m.ask_c) / 2, (m.bid_p + m.ask_p) / 2
        m = m[(m.bid_c > 0) & (m.bid_p > 0)]
        if len(m) < 5 or T <= 0:
            continue
        k0 = (m.mid_c - m.mid_p).abs().idxmin()                       # forward from put-call parity
        F = k0 + np.exp(r * T) * (m.loc[k0, "mid_c"] - m.loc[k0, "mid_p"])
        K0 = m.index[m.index <= F].max()
        q = pd.concat([m.loc[m.index < K0, "mid_p"], pd.Series({K0: (m.loc[K0, "mid_c"] + m.loc[K0, "mid_p"]) / 2}),
                       m.loc[m.index > K0, "mid_c"]]).sort_index()
        K = q.index.to_numpy(float)
        var = 2 / T * np.exp(r * T) * np.sum(np.gradient(K) / K ** 2 * q.to_numpy()) - (F / K0 - 1) ** 2 / T
        atm = m.loc[(m.index.to_series() - F).abs().idxmin()]
        atm_iv = (atm.impliedVolatility_c + atm.impliedVolatility_p) / 2 * 100
        if var <= 0 or not 0.5 * atm_iv < np.sqrt(var) * 100 < 2 * atm_iv:   # stale or broken quotes
            continue
        rows.append({"asof": asof.date(), "expiry": e, "days": round(T * 365, 1), "n_strikes": len(q),
                     "vix_style_vol": np.sqrt(var) * 100, "atm_iv": atm_iv, "gap_volpts": np.sqrt(var) * 100 - atm_iv})
    return pd.DataFrame(rows)


def main() -> None:
    asof = pd.Timestamp.now(tz="America/New_York").tz_localize(None).floor("min")
    chain = download_chain()
    if (chain["bid"] > 0).mean() < 0.3:
        raise SystemExit("Most bids are zero: run this during US market hours (quotes are blanked overnight).")
    path = RAW / f"uso_options_{asof:%Y-%m-%d}.csv"
    chain.to_csv(path, index=False)
    print("saved", path)
    print(vix_style_vs_atm(chain, str(asof)).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
