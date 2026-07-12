"""
download_data.py — Baixa candles históricos da Binance (API pública, sem chave necessária).
Versão limpa e parametrizável do script original.

Uso:
    python3 download_data.py --symbol BTCUSDT --interval 15m --start 2026-01-01 --end 2026-03-31
"""

import argparse
import requests
import pandas as pd
from datetime import datetime, timezone


def to_ms(date_str: str) -> int:
    dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def download(symbol: str, interval: str, start_ms: int, end_ms: int) -> pd.DataFrame:
    url = "https://api.binance.com/api/v3/klines"
    all_candles = []
    current = start_ms

    while current < end_ms:
        params = {
            "symbol": symbol,
            "interval": interval,
            "startTime": current,
            "endTime": end_ms,
            "limit": 1000,
        }
        r = requests.get(url, params=params, timeout=15).json()
        if not r:
            break
        all_candles.extend(r)
        current = r[-1][0] + 1

    cols = ["open_time", "open", "high", "low", "close", "volume",
            "close_time", "quote_vol", "trades", "taker_buy_base",
            "taker_buy_quote", "ignore"]
    df = pd.DataFrame(all_candles, columns=cols)
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms")
    df[["open", "high", "low", "close", "volume"]] = df[["open", "high", "low", "close", "volume"]].astype(float)
    return df.set_index("open_time")


def main():
    parser = argparse.ArgumentParser(description="Baixa histórico de candles da Binance")
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--interval", default="15m")
    parser.add_argument("--start", required=True, help="YYYY-MM-DD")
    parser.add_argument("--end", required=True, help="YYYY-MM-DD")
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    df = download(args.symbol, args.interval, to_ms(args.start), to_ms(args.end))
    output = args.output or f"{args.symbol}_{args.interval}_{args.start}_{args.end}.csv"
    df.to_csv(output)
    print(f"{len(df)} candles salvos em {output}")


if __name__ == "__main__":
    main()
