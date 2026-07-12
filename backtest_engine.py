"""
backtest_engine.py — Simula a estratégia multi-agente sobre dados históricos.

Separação sinal/execução (evita otimismo de backtest):
  - O maestro decide usando dados até o candle i (fechado).
  - A ordem é testada e preenchida no candle i+1 — como ordem LIMITE a um offset
    dinâmico (baseado em ATR/volatilidade), só preenche se o preço realmente tocar
    o nível, com probabilidade de fill (nem toda ordem limite executa) e slippage.

Esta camada de realismo de execução foi refinada comparando com uma versão paralela
consolidada via ChatGPT, que já implementava separação sinal/execução + fill
probabilístico corretamente — mérito absorvido aqui.
"""

import random
import pandas as pd
from dataclasses import dataclass, field
from typing import List, Optional
from maestro import Maestro


@dataclass
class BacktestConfig:
    capital_total: float = 1000.0
    total_parcelas: int = 5
    step_pct: float = 0.2
    stop_loss_pct: float = 1.5
    take_profit_pct: float = 3.0
    leverage: float = 1.0
    taxa_pct: float = 0.04        # taxa por operação (aprox. taker fee futures)
    warmup: int = 60              # candles iniciais só para os indicadores aquecerem

    # Realismo de execução
    fill_prob: float = 0.7        # chance de uma ordem limite tocada realmente preencher
    slippage_pct: float = 0.05    # slippage máximo (%) aplicado sobre o preço de fill
    offset_min_pct: float = 0.05  # offset mínimo da ordem limite vs. open do próximo candle (%)
    offset_max_pct: float = 0.2   # offset máximo (%) — escala com volatilidade (ATR)


@dataclass
class Trade:
    lado: str
    entradas: List[dict] = field(default_factory=list)
    preco_medio: float = 0.0
    saida_preco: Optional[float] = None
    saida_motivo: Optional[str] = None
    saida_tempo: Optional[pd.Timestamp] = None
    pnl_usdt: float = 0.0


def _atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - df["close"].shift()).abs(),
        (df["low"] - df["close"].shift()).abs(),
    ], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def _dynamic_offset(atr_value, price, config: BacktestConfig) -> float:
    """Offset da ordem limite como % do preço, escalado pela volatilidade (ATR/preço)."""
    if not price or pd.isna(atr_value):
        return config.offset_min_pct / 100
    vol = atr_value / price
    return max(config.offset_min_pct / 100, min(vol * 0.5, config.offset_max_pct / 100))


def _realistic_fill(fill_prob: float) -> bool:
    return random.random() < fill_prob


def _apply_slippage(price: float, slippage_pct: float) -> float:
    return price * (1 + random.uniform(-slippage_pct, slippage_pct) / 100)


def run_backtest(df: pd.DataFrame, maestro: Maestro, config: BacktestConfig):
    df = df.copy()
    df["atr"] = _atr(df)

    equity = config.capital_total
    equity_curve = []
    trades: List[Trade] = []
    estado: Optional[Trade] = None

    # range até len(df)-1 porque cada decisão em i precisa do candle i+1 para executar
    for i in range(config.warmup, len(df) - 1):
        window = df.iloc[: i + 1]           # dado disponível na hora da decisão (candle i fechado)
        next_candle = df.iloc[i + 1]        # candle onde a ordem é testada/preenchida
        tempo = next_candle.name
        preco_ref = window["close"].iloc[-1]
        offset = _dynamic_offset(window["atr"].iloc[-1], preco_ref, config)

        if estado is None:
            decisao = maestro.decide(window)
            if decisao.direction:
                lado = decisao.direction
                limit_price = next_candle["open"] * (1 - offset if lado == "LONG" else 1 + offset)
                tocou = (next_candle["low"] <= limit_price) if lado == "LONG" else (next_candle["high"] >= limit_price)

                if tocou and _realistic_fill(config.fill_prob):
                    fill_price = _apply_slippage(limit_price, config.slippage_pct)
                    usdt_parcela = config.capital_total / config.total_parcelas
                    estado = Trade(lado=lado)
                    estado.entradas.append({"preco": fill_price, "usdt": usdt_parcela})
                    estado.preco_medio = fill_price

        else:
            pm = estado.preco_medio
            if estado.lado == "LONG":
                sl, tp = pm * (1 - config.stop_loss_pct / 100), pm * (1 + config.take_profit_pct / 100)
                hit_sl, hit_tp = next_candle["low"] <= sl, next_candle["high"] >= tp
            else:
                sl, tp = pm * (1 + config.stop_loss_pct / 100), pm * (1 - config.take_profit_pct / 100)
                hit_sl, hit_tp = next_candle["high"] >= sl, next_candle["low"] <= tp

            if hit_sl or hit_tp:
                # Stop/Take são ordens de mercado disparadas por gatilho — sempre executam,
                # sem fill_prob. Se as duas dispararem no mesmo candle, assume-se o pior
                # caso (stop) — premissa conservadora padrão em backtesting.
                if hit_sl:
                    exit_price, motivo = _apply_slippage(sl, config.slippage_pct), "stop_loss"
                else:
                    exit_price, motivo = _apply_slippage(tp, config.slippage_pct), "take_profit"

                usdt_total = sum(e["usdt"] for e in estado.entradas)
                ret_pct = (exit_price - pm) / pm if estado.lado == "LONG" else (pm - exit_price) / pm
                pnl = usdt_total * ret_pct * config.leverage
                pnl -= usdt_total * (config.taxa_pct / 100) * 2  # entrada + saída
                estado.saida_preco, estado.saida_motivo, estado.saida_tempo = exit_price, motivo, tempo
                estado.pnl_usdt = pnl
                equity += pnl
                trades.append(estado)
                estado = None

            elif len(estado.entradas) < config.total_parcelas:
                ultimo = estado.entradas[-1]["preco"]
                var = (preco_ref - ultimo) / ultimo * 100
                step_ok = (
                    (estado.lado == "LONG" and var >= config.step_pct)
                    or (estado.lado == "SHORT" and var <= -config.step_pct)
                )
                if step_ok:
                    limit_price = next_candle["open"] * (1 - offset if estado.lado == "LONG" else 1 + offset)
                    tocou = (next_candle["low"] <= limit_price) if estado.lado == "LONG" else (next_candle["high"] >= limit_price)
                    if tocou and _realistic_fill(config.fill_prob):
                        fill_price = _apply_slippage(limit_price, config.slippage_pct)
                        usdt_parcela = config.capital_total / config.total_parcelas
                        estado.entradas.append({"preco": fill_price, "usdt": usdt_parcela})
                        total_usdt = sum(e["usdt"] for e in estado.entradas)
                        estado.preco_medio = sum(e["preco"] * e["usdt"] for e in estado.entradas) / total_usdt

        equity_curve.append({"tempo": tempo, "equity": equity})

    return trades, pd.DataFrame(equity_curve)


def metrics(trades: List[Trade], equity_curve: pd.DataFrame, capital_inicial: float) -> dict:
    if not trades:
        return {"trades": 0, "aviso": "Nenhum trade executado no período — ajuste parâmetros ou período."}

    wins = [t for t in trades if t.pnl_usdt > 0]
    losses = [t for t in trades if t.pnl_usdt <= 0]
    total_pnl = sum(t.pnl_usdt for t in trades)

    eq = equity_curve["equity"]
    running_max = eq.cummax()
    drawdown = (eq - running_max) / running_max
    max_dd = drawdown.min() if len(drawdown) else 0.0

    return {
        "trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(100 * len(wins) / len(trades), 1),
        "pnl_total_usdt": round(total_pnl, 2),
        "retorno_pct": round(100 * total_pnl / capital_inicial, 2),
        "max_drawdown_pct": round(100 * max_dd, 2),
    }
