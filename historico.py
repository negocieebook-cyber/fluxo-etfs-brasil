"""Historico semanal dos scores de ETF.

Persiste o "retrato" de cada semana em um CSV versionado (historico/semanal.csv)
para que, entre execucoes do GitHub Actions, os dados nao se percam e o
relatorio construa uma linha do tempo dos ETFs que mais se destacam.
"""

from pathlib import Path

import pandas as pd

from banco import conectar
from config import TEMAS_ETFS
from score import classificar_fluxo

BASE_DIR = Path(__file__).resolve().parent
HISTORICO_DIR = BASE_DIR / "historico"
ARQUIVO = HISTORICO_DIR / "semanal.csv"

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
]


def _tema_do_ticker():
    mapeamento = {}
    for tema, tickers in TEMAS_ETFS.items():
        for ticker in tickers:
            mapeamento[ticker] = tema
    return mapeamento


def _scores_da_semana(data_semana):
    with conectar() as conn:
        return conn.execute(
            """
            SELECT ticker, data_semana, score, cf, trend, mom, volume_relative, rs_ratio
            FROM scores
            WHERE data_semana = ?
            """,
            (data_semana,),
        ).fetchall()


def gravar_retrato(data_semana):
    """Registra os scores da semana no acumulado, sem duplicar data+ticker."""
    linhas = _scores_da_semana(data_semana)
    if not linhas:
        print(f"historico: nenhum score para {data_semana}; nada gravado")
        return None

    mapa_tema = _tema_do_ticker()
    novos = pd.DataFrame(
        [
            {
                "data_semana": linha[1],
                "ticker": linha[0],
                "tema": mapa_tema.get(linha[0], "Outro"),
                "score": float(linha[2]),
                "cf": float(linha[3]),
                "trend": float(linha[4]),
                "mom": float(linha[5]),
                "fluxo": classificar_fluxo(float(linha[3])),
                "volume_relative": float(linha[6]),
                "rs_ratio": float(linha[7]),
            }
            for linha in linhas
        ],
        columns=COLUNAS,
    )

    anterior = carregar()
    if anterior is not None and not anterior.empty:
        sem_duplicado = anterior[
            ~(
                (anterior["data_semana"] == data_semana)
                & (anterior["ticker"].isin(novos["ticker"]))
            )
        ]
        consolidado = pd.concat([sem_duplicado, novos])
    else:
        consolidado = novos

    HISTORICO_DIR.mkdir(parents=True, exist_ok=True)
    consolidado.to_csv(ARQUIVO, index=False, sep=";")
    print(f"historico: {len(consolidado)} registros acumulados em {ARQUIVO}")
    return len(consolidado)


def carregar():
    """Carrega o historico acumulado como DataFrame (None se ainda nao existe)."""
    if not ARQUIVO.exists():
        return None
    return pd.read_csv(ARQUIVO, sep=";")