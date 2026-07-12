"""
run_backtest.py — Ponto de entrada. Carrega dados históricos, roda os 4 agentes
+ maestro sobre cada candle, simula a execução, e imprime as métricas reais.

Uso:
    python3 run_backtest.py dados.csv
    python3 run_backtest.py dados.csv --capital 1000 --parcelas 5
"""

import argparse
import pandas as pd

from agents.trend_following import TrendFollowingAgent
from agents.mean_reversion import MeanReversionAgent
from agents.price_action import PriceActionAgent
from agents.news_sentiment import NewsSentimentAgent
from maestro import Maestro
from backtest_engine import BacktestConfig, run_backtest, metrics


def carregar_csv(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    time_col = "open_time" if "open_time" in df.columns else df.columns[0]
    df[time_col] = pd.to_datetime(df[time_col])
    df = df.set_index(time_col)
    return df[["open", "high", "low", "close", "volume"]].astype(float)


def main():
    parser = argparse.ArgumentParser(description="Backtest multi-agente")
    parser.add_argument("csv", help="CSV histórico (gerado por download_data.py)")
    parser.add_argument("--capital", type=float, default=1000.0)
    parser.add_argument("--parcelas", type=int, default=5)
    parser.add_argument("--step-pct", type=float, default=0.2)
    parser.add_argument("--stop-pct", type=float, default=1.5)
    parser.add_argument("--take-pct", type=float, default=3.0)
    parser.add_argument("--leverage", type=float, default=1.0)
    parser.add_argument("--news-api-key", default="")
    args = parser.parse_args()

    df = carregar_csv(args.csv)
    print(f"📂 {len(df)} candles carregados de {args.csv}")

    agentes = [
        TrendFollowingAgent(),
        MeanReversionAgent(),
        PriceActionAgent(),
        NewsSentimentAgent(api_key=args.news_api_key),
    ]
    maestro = Maestro(agentes)

    config = BacktestConfig(
        capital_total=args.capital,
        total_parcelas=args.parcelas,
        step_pct=args.step_pct,
        stop_loss_pct=args.stop_pct,
        take_profit_pct=args.take_pct,
        leverage=args.leverage,
    )

    print("🚀 Rodando backtest...")
    trades, equity_curve = run_backtest(df, maestro, config)
    result = metrics(trades, equity_curve, config.capital_total)

    print("\n" + "─" * 45)
    print("RESULTADO DO BACKTEST")
    print("─" * 45)
    for k, v in result.items():
        print(f"{k:<18}: {v}")
    print("─" * 45)

    if trades:
        out_path = args.csv.replace(".csv", "_trades.csv")
        pd.DataFrame([{
            "lado": t.lado,
            "parcelas": len(t.entradas),
            "preco_medio": round(t.preco_medio, 2),
            "saida_preco": t.saida_preco,
            "saida_motivo": t.saida_motivo,
            "saida_tempo": t.saida_tempo,
            "pnl_usdt": round(t.pnl_usdt, 2),
        } for t in trades]).to_csv(out_path, index=False)
        print(f"\n💾 Trades detalhados: {out_path}")


if __name__ == "__main__":
    main()
