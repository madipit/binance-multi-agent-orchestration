"""
news_sentiment.py — Agente especialista em sentimento de notícias (CryptoPanic).
Degrada de forma segura: sem API key, o agente fica neutro (peso zero), não quebra o pipeline.
"""

import requests
from .base import SpecialistAgent, AgentSignal


class NewsSentimentAgent(SpecialistAgent):
    name = "news_sentiment"

    def __init__(self, api_key="", symbol="BTC"):
        self.api_key = api_key
        self.symbol = symbol

    def analyze(self, df) -> AgentSignal:
        if not self.api_key:
            return AgentSignal(None, 0.0, "Sem API key — agente desativado")
        try:
            url = f"https://cryptopanic.com/api/v1/posts/?auth_token={self.api_key}&currencies={self.symbol}&filter=hot"
            data = requests.get(url, timeout=5).json()
            posts = data.get("results", [])[:10]
            pos = sum(1 for p in posts if p.get("votes", {}).get("positive", 0) > p.get("votes", {}).get("negative", 0))
            if pos >= 7:
                return AgentSignal("LONG", 0.3, "Sentimento de notícias positivo")
            if pos <= 3:
                return AgentSignal("SHORT", 0.3, "Sentimento de notícias negativo")
            return AgentSignal(None, 0.0, "Sentimento neutro")
        except Exception:
            return AgentSignal(None, 0.0, "Erro ao consultar notícias")
