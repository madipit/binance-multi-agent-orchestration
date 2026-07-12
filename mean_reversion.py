"""
mean_reversion.py — Agente especialista em reversão à média.
Sinal: RSI extremo + toque nas Bandas de Bollinger.
Forte em lateralização, fraco (perigoso) em tendência forte.
"""

from .base import SpecialistAgent, AgentSignal


class MeanReversionAgent(SpecialistAgent):
    name = "mean_reversion"

    def __init__(self, rsi_period=14, rsi_oversold=30, rsi_overbought=70, bb_period=20, bb_std=2):
        self.rsi_period = rsi_period
        self.rsi_oversold = rsi_oversold
        self.rsi_overbought = rsi_overbought
        self.bb_period = bb_period
        self.bb_std = bb_std

    def _rsi(self, close):
        delta = close.diff()
        gain = delta.clip(lower=0).ewm(com=self.rsi_period - 1, min_periods=self.rsi_period).mean()
        loss = (-delta.clip(upper=0)).ewm(com=self.rsi_period - 1, min_periods=self.rsi_period).mean()
        return 100 - (100 / (1 + gain / loss))

    def analyze(self, df) -> AgentSignal:
        close = df["close"]
        if len(close) < max(self.rsi_period, self.bb_period) + 5:
            return AgentSignal(None, 0.0, "Dados insuficientes")

        rsi = self._rsi(close).iloc[-1]
        mid = close.rolling(self.bb_period).mean().iloc[-1]
        std = close.rolling(self.bb_period).std().iloc[-1]
        upper = mid + self.bb_std * std
        lower = mid - self.bb_std * std
        price = close.iloc[-1]

        if rsi < self.rsi_oversold and price <= lower:
            return AgentSignal("LONG", 0.9, f"RSI {rsi:.1f} oversold + preço na banda inferior")
        if rsi > self.rsi_overbought and price >= upper:
            return AgentSignal("SHORT", 0.9, f"RSI {rsi:.1f} overbought + preço na banda superior")
        if rsi < self.rsi_oversold:
            return AgentSignal("LONG", 0.5, f"RSI {rsi:.1f} oversold")
        if rsi > self.rsi_overbought:
            return AgentSignal("SHORT", 0.5, f"RSI {rsi:.1f} overbought")
        return AgentSignal(None, 0.0, "RSI neutro")
