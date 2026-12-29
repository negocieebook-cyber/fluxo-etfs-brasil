"""Tape da semana em % do volume (definicao do TTI) — igual ao motor de acoes.

UDVR = % do volume financeiro da semana que aconteceu em dias de alta.
DDVR = % do volume financeiro da semana que aconteceu em dias de baixa.
Regua TTI: 83-89% em dias de alta = acumulacao confirmada; ~80-83% = padrao;
61-68% = leve; <=41% = tape contra; >=67% em dias de queda = distribuicao
confirmada.
"""

import pandas as pd

from banco import conectar
from config import SCORE_MODERADO


UDVR_ACCUM_CONFIRMED = 83.0
UDVR_ACCUM_PATTERN = 80.0
UDVR_MILD_ACCUM = 61.0
UDVR_TAPE_DISAGREES = 41.0
DDVR_DISTRIBUTION = 67.0


def _carregar_precos_diarios(ticker):
    with conectar() as conn:
        df = pd.read_sql_query(
            """
            SELECT data, fechamento, volume
            FROM precos
            WHERE ticker = ?
            ORDER BY data
            """,
            conn,
            params=(ticker,),
            parse_dates=["data"],
        )
    if df.empty:
        raise ValueError(f"sem precos no banco para {ticker}")
    return df.set_index("data")


def _semana_alvo(df, data_semana=None):
    semanal = df["fechamento"].resample("W-FRI").last().dropna()
    if data_semana is None:
        return semanal.index[-1]
    return pd.Timestamp(data_semana)


def _flag_top(ticker, data_semana, score):
    if score is None or score < SCORE_MODERADO:
        return []
    with conectar() as conn:
        semanas = conn.execute(
            """
            SELECT data_semana, score
            FROM scores
            WHERE ticker = ? AND data_semana < ?
            ORDER BY data_semana DESC
            LIMIT 1
            """,
            (ticker, data_semana),
        ).fetchall()
    if not semanas or semanas[0][1] < SCORE_MODERADO:
        return ["NEW THIS WEEK"]
    return ["SUSTAINED LEADER"]


def calcular_tape(ticker, data_semana=None, score=None):
    df = _carregar_precos_diarios(ticker).copy()
    df["fechamento_anterior"] = df["fechamento"].shift(1)
    fim_semana = _semana_alvo(df, data_semana)
    inicio_semana = fim_semana - pd.Timedelta(days=4)
    ate_fim = df.loc[:fim_semana]
    dias_semana = df.loc[inicio_semana:fim_semana]
    if dias_semana.empty:
        raise ValueError(f"sem dados diarios na semana {fim_semana.date()} para {ticker}")
    if len(ate_fim) < 30:
        raise ValueError(f"menos de 30 pregoes para calcular tape de {ticker}")

    dias_alta = dias_semana["fechamento"] > dias_semana["fechamento_anterior"]
    dias_queda = dias_semana["fechamento"] < dias_semana["fechamento_anterior"]
    dias_alta_qtd = int(dias_alta.sum())
    dias_queda_qtd = int(dias_queda.sum())
    vol_dias_alta = float(dias_semana.loc[dias_alta, "volume"].sum()) if dias_alta_qtd > 0 else 0.0
    vol_dias_queda = float(dias_semana.loc[dias_queda, "volume"].sum()) if dias_queda_qtd > 0 else 0.0
    vol_total_semana = float(dias_semana["volume"].sum())
    UDVR = (vol_dias_alta / vol_total_semana) * 100.0 if vol_total_semana > 0 else 0.0
    DDVR = (vol_dias_queda / vol_total_semana) * 100.0 if vol_total_semana > 0 else 0.0

    fechamento_semana = float(dias_semana["fechamento"].iloc[-1])
    fechamento_anterior = float(ate_fim.loc[: inicio_semana - pd.Timedelta(days=1)]["fechamento"].iloc[-1])
    semana_alta = fechamento_semana > fechamento_anterior
    semana_queda = fechamento_semana < fechamento_anterior

    flags = []
    if semana_alta and UDVR >= UDVR_ACCUM_CONFIRMED:
        flags.append("ACCUMULATION CONFIRMED")
    elif semana_alta and UDVR >= UDVR_ACCUM_PATTERN:
        flags.append("ACCUMULATION PATTERN")
    elif semana_alta and UDVR >= UDVR_MILD_ACCUM:
        flags.append("MILD ACCUMULATION")
    if semana_queda and DDVR >= DDVR_DISTRIBUTION:
        flags.append("DISTRIBUTION CONFIRMED")
    if score is not None and score >= 60 and UDVR <= UDVR_TAPE_DISAGREES:
        flags.append("TAPE DISAGREES")
    flags.extend(_flag_top(ticker, fim_semana.date().isoformat(), score))
    return {
        "UDVR": round(UDVR, 2),
        "DDVR": round(DDVR, 2),
        "up_day_vol_pct": round(UDVR, 2),
        "down_day_vol_pct": round(DDVR, 2),
        "dias_alta": dias_alta_qtd,
        "dias_queda": dias_queda_qtd,
        "flags": flags,
    }
