"""
live_executor.py — Execução ao vivo (testnet ou real) usando a decisão do Maestro.

Reaproveita a lógica de entrada escalonada e stop/take no preço médio do
binance_bot.py original — só troca a fonte do sinal (analisar() → maestro.decide()).

AVISO DE RISCO:
  Futuros com alavancagem = risco de perda total.
  Sempre comece com USE_TESTNET = True.
  Testnet: https://testnet.binancefuture.com
  Este código é fornecido como referência de arquitetura — não é recomendação
  de investimento e não garante nenhum resultado.

INSTALAÇÃO:
  pip install -r requirements.txt

CONFIGURAÇÃO (.env na mesma pasta):
  BINANCE_API_KEY=sua_chave_aqui
  BINANCE_API_SECRET=seu_secret_aqui
  CRYPTOPANIC_API_KEY=sua_chave_cryptopanic   (opcional — sem ela o agente de notícias fica neutro)
"""

import os
import time
import json
import logging
from datetime import datetime
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from binance.client import Client
from binance.exceptions import BinanceAPIException

from agents.trend_following import TrendFollowingAgent
from agents.mean_reversion import MeanReversionAgent
from agents.price_action import PriceActionAgent
from agents.news_sentiment import NewsSentimentAgent
from maestro import Maestro

# ── Configuração ──────────────────────────────────────────────────────────────
load_dotenv()
API_KEY    = os.getenv("BINANCE_API_KEY")
API_SECRET = os.getenv("BINANCE_API_SECRET")
NEWS_KEY   = os.getenv("CRYPTOPANIC_API_KEY", "")

SYMBOL      = "BTCUSDT"
INTERVAL    = "15m"
LEVERAGE    = 3
USE_TESTNET = True          # ⚠️ Mude para False só quando confiar no bot

CAPITAL_TOTAL_USDT = 100
TOTAL_PARCELAS     = 5
STEP_PCT           = 0.2
STOP_LOSS_PCT      = 1.5
TAKE_PROFIT_PCT    = 3.0
LOOP_SECONDS        = 30
MIN_CONFIDENCE      = 0.5   # confiança mínima do maestro para abrir posição

ESTADO_FILE = Path("estado_bot.json")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.FileHandler("bot_log.txt"), logging.StreamHandler()],
)
log = logging.getLogger("multi_agent_bot")


# ── Estado persistente ──────────────────────────────────────────────────────────

def estado_inicial():
    return {
        "lado": None, "parcelas": [], "parcelas_abertas": 0,
        "preco_ultimo_entry": None, "preco_medio": None,
        "sl_order_id": None, "tp_order_id": None, "capital_usado": 0.0,
    }

def carregar_estado():
    if ESTADO_FILE.exists():
        try:
            return json.loads(ESTADO_FILE.read_text())
        except Exception:
            pass
    return estado_inicial()

def salvar_estado(estado):
    ESTADO_FILE.write_text(json.dumps(estado, indent=2))

def calcular_preco_medio(parcelas):
    total_usdt = sum(p["usdt"] for p in parcelas)
    return sum(p["preco"] * p["usdt"] for p in parcelas) / total_usdt if total_usdt else None


# ── Conexão ──────────────────────────────────────────────────────────────────

def conectar():
    client = Client(API_KEY, API_SECRET, testnet=USE_TESTNET)
    log.info(f"{'🔧 Conectado ao TESTNET' if USE_TESTNET else '🚀 Conectado à Binance REAL'}")
    try:
        client.futures_change_leverage(symbol=SYMBOL, leverage=LEVERAGE)
        client.futures_change_position_mode(dualSidePosition=True)
        log.info(f"⚡ Alavancagem: {LEVERAGE}x | Modo: Hedge (Long+Short)")
    except BinanceAPIException as e:
        if "already" not in str(e).lower():
            log.warning(f"Config: {e}")
    return client


def buscar_candles(client, limit=150):
    raw = client.futures_klines(symbol=SYMBOL, interval=INTERVAL, limit=limit)
    df = pd.DataFrame(raw, columns=[
        "time", "open", "high", "low", "close", "volume",
        "close_time", "quote_vol", "trades", "taker_buy_base", "taker_buy_quote", "ignore",
    ])
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = df[col].astype(float)
    df["time"] = pd.to_datetime(df["time"], unit="ms")
    return df.set_index("time")

def preco_atual(client):
    return float(client.futures_symbol_ticker(symbol=SYMBOL)["price"])


# ── Ordens (idêntico à lógica original — price ladder + SL/TP no médio) ────────

def calcular_qty(usdt_parcela, preco):
    return round((usdt_parcela * LEVERAGE) / preco, 3)

def cancelar_sl_tp(client, estado):
    for key in ["sl_order_id", "tp_order_id"]:
        oid = estado.get(key)
        if oid:
            try:
                client.futures_cancel_order(symbol=SYMBOL, orderId=oid)
            except BinanceAPIException as e:
                if "Unknown order" not in str(e):
                    log.warning(f"Cancelar {key}: {e}")
            estado[key] = None

def configurar_sl_tp_medio(client, estado):
    cancelar_sl_tp(client, estado)
    pm = estado["preco_medio"]
    lado = estado["lado"]
    qty_total = round(sum(p["qty"] for p in estado["parcelas"]), 3)

    if lado == "LONG":
        sl_p, tp_p = round(pm * (1 - STOP_LOSS_PCT / 100), 2), round(pm * (1 + TAKE_PROFIT_PCT / 100), 2)
        sl_side = tp_side = "SELL"
    else:
        sl_p, tp_p = round(pm * (1 + STOP_LOSS_PCT / 100), 2), round(pm * (1 - TAKE_PROFIT_PCT / 100), 2)
        sl_side = tp_side = "BUY"

    try:
        sl = client.futures_create_order(symbol=SYMBOL, side=sl_side, positionSide=lado,
                                          type="STOP_MARKET", stopPrice=sl_p, quantity=qty_total, reduceOnly=True)
        tp = client.futures_create_order(symbol=SYMBOL, side=tp_side, positionSide=lado,
                                          type="TAKE_PROFIT_MARKET", stopPrice=tp_p, quantity=qty_total, reduceOnly=True)
        estado["sl_order_id"] = sl["orderId"]
        estado["tp_order_id"] = tp["orderId"]
        log.info(f"🛡️  SL médio: {sl_p} | 🎯 TP médio: {tp_p} | Qty: {qty_total} BTC")
    except BinanceAPIException as e:
        log.error(f"Erro SL/TP: {e}")

def abrir_parcela(client, estado, preco, lado):
    usdt_parcela = CAPITAL_TOTAL_USDT / TOTAL_PARCELAS
    qty = calcular_qty(usdt_parcela, preco)
    try:
        client.futures_create_order(symbol=SYMBOL, side="BUY" if lado == "LONG" else "SELL",
                                     positionSide=lado, type="MARKET", quantity=qty)
        estado["parcelas"].append({"preco": preco, "qty": qty, "usdt": usdt_parcela})
        estado["parcelas_abertas"] += 1
        estado["preco_ultimo_entry"] = preco
        estado["capital_usado"] += usdt_parcela
        estado["lado"] = lado
        estado["preco_medio"] = calcular_preco_medio(estado["parcelas"])
        log.info(f"✅ Parcela {estado['parcelas_abertas']}/{TOTAL_PARCELAS} {lado} @ {preco:.2f}")
        configurar_sl_tp_medio(client, estado)
        salvar_estado(estado)
        return True
    except BinanceAPIException as e:
        log.error(f"Erro ao abrir parcela: {e}")
        return False

def posicao_ainda_aberta(client, estado):
    if not estado["lado"]:
        return False
    for p in client.futures_position_information(symbol=SYMBOL):
        amt = float(p["positionAmt"])
        if estado["lado"] == "LONG" and amt > 0: return True
        if estado["lado"] == "SHORT" and amt < 0: return True
    return False

def step_atingido(estado, preco):
    ultimo, lado = estado.get("preco_ultimo_entry"), estado.get("lado")
    if not ultimo or not lado:
        return False
    var = (preco - ultimo) / ultimo * 100
    if lado == "LONG" and var >= STEP_PCT: return True
    if lado == "SHORT" and var <= -STEP_PCT: return True
    return False

def resetar_estado():
    novo = estado_inicial()
    salvar_estado(novo)
    return novo


# ── Loop principal ────────────────────────────────────────────────────────────

def main():
    log.info("=" * 65)
    log.info("  🤖 MULTI-AGENT BOT — 4 especialistas + Maestro (regime ADX)")
    log.info(f"  Par: {SYMBOL} | TF: {INTERVAL} | Alavancagem: {LEVERAGE}x | Testnet: {USE_TESTNET}")
    log.info("=" * 65)

    client = conectar()
    estado = carregar_estado()

    agentes = [TrendFollowingAgent(), MeanReversionAgent(), PriceActionAgent(), NewsSentimentAgent(api_key=NEWS_KEY)]
    maestro = Maestro(agentes, min_confidence=MIN_CONFIDENCE)

    while True:
        try:
            df = buscar_candles(client)
            preco = preco_atual(client)

            if estado["lado"] and not posicao_ainda_aberta(client, estado):
                log.info("🔔 Posição encerrada via SL ou TP. Resetando.")
                estado = resetar_estado()
                time.sleep(LOOP_SECONDS)
                continue

            decisao = maestro.decide(df)
            log.info(f"🎼 Maestro: regime={decisao.regime} | decisão={decisao.direction} (conf={decisao.confidence})")

            if not estado["lado"]:
                if decisao.direction:
                    log.info(f"🚀 Sinal {decisao.direction} do maestro. Abrindo parcela 1/{TOTAL_PARCELAS}...")
                    abrir_parcela(client, estado, preco, decisao.direction)
                else:
                    log.info("⏳ Sem sinal com confiança suficiente. Aguardando...")

            elif estado["parcelas_abertas"] < TOTAL_PARCELAS:
                if decisao.direction and decisao.direction != estado["lado"]:
                    log.info(f"🔄 Maestro inverteu para {decisao.direction}. Fechando posição atual e reabrindo...")
                    cancelar_sl_tp(client, estado)
                    estado = resetar_estado()
                    time.sleep(1)
                    abrir_parcela(client, estado, preco, decisao.direction)
                elif step_atingido(estado, preco):
                    abrir_parcela(client, estado, preco, estado["lado"])
                else:
                    log.info(f"⏳ Aguardando step de {STEP_PCT}% para próxima parcela...")
            else:
                log.info(f"✅ {TOTAL_PARCELAS}/{TOTAL_PARCELAS} parcelas abertas. SL/TP no médio gerenciando.")

        except KeyboardInterrupt:
            log.info("🛑 Bot encerrado pelo usuário.")
            break
        except Exception as e:
            log.error(f"Erro no loop: {e}", exc_info=True)

        time.sleep(LOOP_SECONDS)


if __name__ == "__main__":
    main()
