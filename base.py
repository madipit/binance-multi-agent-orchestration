"""
base.py — Interface comum a todos os agentes especialistas.
Cada agente SÓ analisa e opina. Quem decide é o Maestro (maestro.py).
"""

from dataclasses import dataclass
from typing import Optional
import pandas as pd


@dataclass
class AgentSignal:
    direction: Optional[str]   # "LONG", "SHORT" ou None
    confidence: float          # 0.0 a 1.0 — quão forte é a convicção do agente
    reason: str                # explicação legível do porquê


class SpecialistAgent:
    name = "base"

    def analyze(self, df: pd.DataFrame) -> AgentSignal:
        raise NotImplementedError
