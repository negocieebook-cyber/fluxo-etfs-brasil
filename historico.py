"""Historico auditavel dos ETFs + controle de entrega.

O CSV versionado e regerado INTEIRO a cada rodada a partir da serie ponto no
tempo calculada com os precos de 2 anos e a mesma regra de score. Assim as
semanas antigas e novas ficam sempre na mesma definicao (antes o CSV misturava
semanas do motor antigo com semanas do motor novo).
"""

import csv
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from banco import conectar
from config import TEMAS_ETFS
from score import classificar_fluxo, mapa_regime


BASE_DIR = Path(__file__).resolve().parent
HISTORICO_DIR = BASE_DIR / "historico"
ARQUIVO = HISTORICO_DIR / "semanal.csv"
ARQ_ENTREGA = HISTORICO_DIR / "ultima_entrega.json"
FUSO_SP = ZoneInfo("America/Sao_Paulo")

COLUNAS = [
    "data_semana",
    "ticker",
    "tema",
    "score",
    "cf",
    "trend",
    "mom",
    "fluxo",
    "volume_relative",
    "rs_ratio",
    "rs_momentum",
    "acima_200",
    "UDVR",
    "DDVR",
]


def _tema_do_ticker():
    mapa = {}
    for tema, tickers in TEMAS_ETFS.items():
        for ticker in tickers:
            mapa[ticker] = tema
    return mapa


def exportar_historico():
    HISTORICO_DIR.mkdir(parents=True, exist_ok=True)
    mapa_tema = _tema_do_ticker()
    with conectar() as conn:
        linhas = conn.execute(
            """
            SELECT data_semana, ticker, score, cf, trend, mom, volume_relative,
                   rs_ratio, rs_momentum, acima_200, UDVR, DDVR
            FROM scores
            ORDER BY data_semana, ticker
            """
        ).fetchall()
    registros = []
    regime = mapa_regime()
    for linha in linhas:
        data_semana, ticker, score, cf, trend, mom, vol_rel, rs_ratio, rs_momentum, acima_200, udvr, ddvr = linha
        if ticker not in mapa_tema:
            continue  # benchmark e ETFs fora dos temas nao entram no historico operavel
        regime_ok = bool(regime.get(data_semana, False))
        registros.append(
            {
                "data_semana": data_semana,
                "ticker": ticker,
                "tema": mapa_tema[ticker],
                "score": float(score),
                "cf": float(cf),
                "trend": float(trend),
                "mom": float(mom),
                "fluxo": classificar_fluxo(float(cf), float(score), int(acima_200 or 0), regime_ok),
                "volume_relative": round(float(vol_rel), 4),
                "rs_ratio": float(rs_ratio),
                "rs_momentum": float(rs_momentum),
                "acima_200": int(acima_200 or 0),
                "UDVR": round(float(udvr), 2) if udvr is not None else None,
                "DDVR": round(float(ddvr), 2) if ddvr is not None else None,
            }
        )
    with open(ARQUIVO, "w", encoding="utf-8", newline="") as f:
        escritor = csv.DictWriter(f, fieldnames=COLUNAS, delimiter=";")
        escritor.writeheader()
        escritor.writerows(registros)
    print(f"historico: {len(registros)} registros regerados em {ARQUIVO}")
    return len(registros)


def gravar_retrato(data_semana=None):
    """Compatibilidade: regera o CSV inteiro (nao depende mais de data_semana)."""
    return exportar_historico()


def carregar():
    if not ARQUIVO.exists():
        return None
    return pd.read_csv(ARQUIVO, sep=";")


def ler_ultima_entrega():
    if not ARQ_ENTREGA.exists():
        return {}
    try:
        return json.loads(ARQ_ENTREGA.read_text(encoding="utf-8"))
    except Exception:
        return {}


def marcar_entrega(data_semana, envios, dry_run=False):
    if dry_run:
        return
    HISTORICO_DIR.mkdir(parents=True, exist_ok=True)
    ARQ_ENTREGA.write_text(
        json.dumps(
            {
                "data_semana": data_semana,
                "entregue_em": datetime.now(FUSO_SP).isoformat(timespec="seconds"),
                "envios": envios,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
