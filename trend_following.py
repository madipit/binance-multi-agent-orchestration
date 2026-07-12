"""
trend_following.py — Agente especialista em tendência.
Sinal: cruzamento do histograma MACD + inclinação da EMA de longo prazo.
Forte em mercados com tendência definida, fraco em lateralização (whipsaw).
"""

from .base import SpecialistAgent, AgentSignal


class TrendFollowingAgent(SpecialistAgent):
    name = "trend_following"

    def __init__(self, ema_period=50, macd_fast=12, macd_slow=26, macd_signal=9):
        self.ema_period = ema_period
        self.macd_fast = macd_fast
        self.macd_slow = macd_slow
        self.macd_signal = macd_signal

    def analyze(self, df) -> AgentSignal:
        close = df["close"]
        if len(close) < max(self.ema_period, self.macd_slow) + 5:
            return AgentSignal(None, 0.0, "Dados insuficientes")

        ema = close.ewm(span=self.ema_period).mean()
        ema_slope = ema.iloc[-1] - ema.iloc[-5]

        macd = close.ewm(span=self.macd_fast).mean() - close.ewm(span=self.macd_slow).mean()
        signal = macd.ewm(span=self.macd_signal).mean()
        hist = macd - signal
        hist_now, hist_prev = hist.iloc[-1], hist.iloc[-2]

        crossed_up = hist_prev < 0 and hist_now > 0
        crossed_down = hist_prev > 0 and hist_now < 0

        if crossed_up and ema_slope > 0:
            return AgentSignal("LONG", 0.8, "MACD cruzou para cima + EMA em alta")
        if crossed_down and ema_slope < 0:
            return AgentSignal("SHORT", 0.8, "MACD cruzou para baixo + EMA em queda")
        if ema_slope > 0 and hist_now > 0:
            return AgentSignal("LONG", 0.4, "Tendência de alta sustentada")
        if ema_slope < 0 and hist_now < 0:
            return AgentSignal("SHORT", 0.4, "Tendência de baixa sustentada")
        return AgentSignal(None, 0.0, "Sem tendência clara")
