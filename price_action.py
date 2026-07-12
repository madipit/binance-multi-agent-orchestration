"""
price_action.py — Agente especialista em padrões de candle.
Reaproveita a lógica de detecção do binance_bot.py original.
"""

from .base import SpecialistAgent, AgentSignal


class PriceActionAgent(SpecialistAgent):
    name = "price_action"

    def analyze(self, df) -> AgentSignal:
        if len(df) < 2:
            return AgentSignal(None, 0.0, "Dados insuficientes")

        c2 = df.iloc[-2]
        c = df.iloc[-1]
        corpo = abs(c["close"] - c["open"])
        sombra_inf = min(c["close"], c["open"]) - c["low"]
        sombra_sup = c["high"] - max(c["close"], c["open"])

        if sombra_inf >= 2 * corpo and sombra_sup <= 0.3 * corpo:
            return AgentSignal("LONG", 0.6, "Martelo (bullish)")
        if (c["close"] > c["open"] and c2["close"] < c2["open"]
                and c["open"] < c2["close"] and c["close"] > c2["open"]):
            return AgentSignal("LONG", 0.7, "Engolfo de alta")
        if sombra_sup >= 2 * corpo and sombra_inf <= 0.3 * corpo:
            return AgentSignal("SHORT", 0.6, "Estrela cadente (bearish)")
        if (c["close"] < c["open"] and c2["close"] > c2["open"]
                and c["open"] > c2["close"] and c["close"] < c2["open"]):
            return AgentSignal("SHORT", 0.7, "Engolfo de baixa")
        return AgentSignal(None, 0.0, "Sem padrão de candle relevante")
