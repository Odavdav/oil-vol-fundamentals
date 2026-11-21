# Oil Volatility Risk Premium & Fundamentals

Study of the volatility risk premium (VRP) on WTI crude oil, conditioned on physical fundamentals
(curve shape, crude stocks, EIA releases, OPEC+ meetings), and a delta-hedged short-straddle strategy
tested out of sample. Free public data only (EIA, FRED).

**Status: work in progress** (milestones 1–4 done: data, core library, curve and VRP analysis, VRP vs fundamentals, straddle backtest).

## Setup

```bash
python -m venv ~/.venvs/oil-vol && source ~/.venvs/oil-vol/bin/activate
pip install -r requirements.txt
pytest
```

## Acknowledgements

Code and analysis were developed with the help of Claude (Anthropic), used as an AI coding assistant.
Research design, data choices and interpretation of the results are my own.
