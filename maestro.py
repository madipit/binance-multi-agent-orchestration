"""
maestro.py — Detector de regime de mercado + arbitragem entre agentes especialistas.

Este é o "maestro" da arquitetura: não gera sinal técnico próprio, só decide QUANTO
ouvir cada agente especialista, dado o regime de mercado atual (tendência vs.
lateralização, medido via ADX). É isso que resolve o problema original de "bots
especialistas + bot que alterna entre eles" de forma mensurável, não decorativa.
"""

import pandas as pd
from dataclasses import dataclass, field
from typing import List, Optional
from agents.base import SpecialistAgent


@dataclass
class MaestroDecision:
    direction: Optional[str]
    confidence: float
    regime: str
    votes: dict = field(default_factory=dict)


def _adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    plus_dm = high.diff().clip(lower=0)
    minus_dm = (-low.diff()).clip(lower=0)
    tr = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low - close.shift()).abs(),
    ], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / period).mean()
    plus_di = 100 * (plus_dm.ewm(alpha=1 / period).mean() / atr)
    minus_di = 100 * (minus_dm.ewm(alpha=1 / period).mean() / atr)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di)
    return dx.ewm(alpha=1 / period).mean()


def detect_regime(df: pd.DataFrame, adx_trend_threshold: float = 25) -> str:
    if len(df) < 30:
        return "unknown"
    adx = _adx(df).iloc[-1]
    if pd.isna(adx):
        return "unknown"
    return "trending" if adx >= adx_trend_threshold else "ranging"


# Peso de cada agente por regime de mercado — o "switching" do maestro
REGIME_WEIGHTS = {
    "trending": {"trend_following": 1.0, "mean_reversion": 0.2, "price_action": 0.6, "news_sentiment": 0.5},
    "ranging":  {"trend_following": 0.2, "mean_reversion": 1.0, "price_action": 0.6, "news_sentiment": 0.3},
    "unknown":  {"trend_following": 0.5, "mean_reversion": 0.5, "price_action": 0.5, "news_sentiment": 0.3},
}


class Maestro:
    def __init__(self, agents: List[SpecialistAgent], min_confidence: float = 0.5):
        self.agents = agents
        self.min_confidence = min_confidence

    def decide(self, df: pd.DataFrame) -> MaestroDecision:
        regime = detect_regime(df)
        weights = REGIME_WEIGHTS[regime]

        votes = {}
        long_score = short_score = 0.0

        for agent in self.agents:
            sig = agent.analyze(df)
            w = weights.get(agent.name, 0.3)
            weighted = sig.confidence * w
            votes[agent.name] = {
                "direction": sig.direction,
                "confidence": round(sig.confidence, 2),
                "weight": w,
                "reason": sig.reason,
            }
            if sig.direction == "LONG":
                long_score += weighted
            elif sig.direction == "SHORT":
                short_score += weighted

        if long_score >= self.min_confidence and long_score > short_score:
            return MaestroDecision("LONG", round(long_score, 2), regime, votes)
        if short_score >= self.min_confidence and short_score > long_score:
            return MaestroDecision("SHORT", round(short_score, 2), regime, votes)
        return MaestroDecision(None, 0.0, regime, votes)
