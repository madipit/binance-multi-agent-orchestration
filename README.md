# Multi-Agent Trading Orchestration

**Context:** A multi-agent architecture for algorithmic trading signal generation — 4 independent specialist agents, each analyzing the market from a different angle, arbitrated by a regime-detecting "maestro" that decides how much to trust each one at any given moment.

**Built with Claude as a development copilot.** I'm not a programmer — I'm a B2B commercial professional exploring AI-assisted system design outside my core commercial work. I described the architecture I wanted (specialist agents + a coordinator that switches between them), Claude designed and implemented it, I tested the pipeline mechanics.

**This is a backtesting and architecture reference, not a live trading recommendation.** No capital has been risked on this version. See "Honest status" below.

## The problem

A single trading strategy tends to work well in one market condition and badly in another — trend-following strategies get chopped up in sideways markets, mean-reversion strategies get run over in strong trends. Picking one strategy and running it everywhere is a structural weakness. The fix isn't a smarter single indicator — it's recognizing *which kind of market you're in* and listening more to the strategy suited to it.

## The solution

**Four specialist agents**, each with a single responsibility and a common interface (`analyze(df) -> AgentSignal(direction, confidence, reason)`):

| Agent | Signal source | Strong in |
|---|---|---|
| `TrendFollowingAgent` | MACD histogram crossover + EMA slope | Trending markets |
| `MeanReversionAgent` | RSI extremes + Bollinger Band touches | Ranging/sideways markets |
| `PriceActionAgent` | Candlestick pattern detection (hammer, engulfing) | Either, as confirmation |
| `NewsSentimentAgent` | CryptoPanic sentiment (optional — degrades to neutral without an API key) | Either, as a modifier |

**One maestro**, which does not generate its own trading signal — it detects the current market regime (trending vs. ranging, via ADX) and re-weights each agent's vote accordingly before combining them into a final decision. In a trending regime, `TrendFollowingAgent` gets full weight and `MeanReversionAgent` gets suppressed; in a ranging regime, it's the reverse. This is the actual "switching between specialists" mechanism — regime-driven, not decorative.

**Execution layer** (reused from an earlier single-strategy version, refined for backtest realism — see "Honest status"): scaled entry ("price ladder" — capital split into tranches, entering incrementally as price moves favorably), with stop-loss and take-profit recalculated on the *average* entry price after every new tranche, and persistent state that survives restarts.

The backtest engine deliberately separates **signal** from **execution**: the maestro decides using data up to candle *i* (closed), but the order is only tested and filled on candle *i+1* — as a limit order at a volatility-scaled offset from the open, which only fills if price actually touches it, with a configurable fill probability and slippage. Deciding and filling on the same candle at an exact price is a common backtest-realism mistake that inflates results; this avoids it.

## Architecture

```
┌───────────────────┐  ┌────────────────────┐  ┌──────────────────┐  ┌────────────────────┐
│ TrendFollowing     │  │ MeanReversion       │  │ PriceAction        │  │ NewsSentiment        │
│ Agent               │  │ Agent                │  │ Agent               │  │ Agent (optional)      │
│ MACD + EMA slope   │  │ RSI + Bollinger      │  │ Candle patterns     │  │ CryptoPanic          │
└─────────┬──────────┘  └──────────┬───────────┘  └─────────┬─────────┘  └──────────┬───────────┘
          │  each returns (direction, confidence, reason) — never decides alone       │
          └───────────────────────┬────────────────────────────────────────────────┘
                                   ▼
                        maestro.py — regime detection (ADX)
                        trending → weight trend agent up, mean-reversion down
                        ranging  → weight mean-reversion up, trend agent down
                                   │
                                   ▼
                        weighted combined decision (LONG / SHORT / none)
                                   │
                ┌──────────────────┴───────────────────┐
                ▼                                        ▼
        backtest_engine.py                        live_executor.py
        signal @ i, fill sim @ i+1                testnet/live via Binance API
        limit offset + fill prob + slippage          same execution logic, real orders
        no network calls, no real orders             ⚠️ opt-in, testnet by default
```

## Stack

Python · pandas · [python-binance](https://github.com/sammchardy/python-binance) · python-dotenv · CryptoPanic API (optional)

## Honest status

The signal pipeline (4 agents + maestro) runs end-to-end and was verified on synthetic price data to confirm the mechanics work correctly: the regime detector genuinely switches between "trending" and "ranging" as market conditions change, agent weights shift accordingly rather than staying static, and the realistic-fill logic genuinely rejects a meaningful share of signals (in one synthetic test run, tightening execution realism cut the trade count roughly in half, as expected when not every touched limit order fills). That's a smoke test of the plumbing, **not a performance claim** — synthetic random-walk data isn't real market behavior, and no results from it are reported here.

The execution model (signal on candle *i*, fill simulation on candle *i+1*, volatility-scaled limit offset, fill probability, slippage) was refined by comparing this implementation against a separate single-strategy backtest consolidated via ChatGPT, which already handled signal/execution separation and realistic fills correctly — that discipline was adopted here rather than reinvented.

Real performance numbers only exist once this runs against real historical data:

```bash
python3 download_data.py --symbol BTCUSDT --interval 15m --start 2026-01-01 --end 2026-06-30
python3 run_backtest.py BTCUSDT_15m_2026-01-01_2026-06-30.csv
```

This prints trade count, win rate, total return, and max drawdown — real, reproducible numbers, not projections.

`live_executor.py` reuses the same execution logic in a live/testnet loop against the real Binance API. It defaults to `USE_TESTNET = True` and has never been run with real capital. Treat it as an architecture reference for how the maestro's decisions would drive real order execution, not as a validated live strategy.

## How to use

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in your own keys — needed only for live_executor.py
```

**Backtest (no API key needed):**
```bash
python3 download_data.py --symbol BTCUSDT --interval 15m --start 2026-01-01 --end 2026-06-30
python3 run_backtest.py BTCUSDT_15m_2026-01-01_2026-06-30.csv --capital 1000 --parcelas 5
```

**Live/testnet execution** (requires Binance API credentials in `.env`):
```bash
python3 live_executor.py
```

## Roadmap

- Backtest across multiple symbols and timeframes to check if the regime-weighting actually beats a single-strategy baseline — the real test this architecture needs
- Add a 5th agent (volatility-breakout, for regimes neither trend-following nor mean-reversion handle well)
- Log the maestro's regime + vote breakdown per trade in the backtest output, not just the final decision

---
Built with Claude as a development copilot.
