"""Motor de score dos ETFs — mesma matematica 40/30/30 do Flow Score.

Mudancas de confianca (28/12/2026):
- serie historica ponto no tempo (uma linha por semana fechada) gravada no
  banco; o CSV versionado e regerado inteiro a partir dela;
- "Entrando" deixa de ser so CF>=15: exige tambem score>=60 e preco acima da
  media de 200 dias. Rótulo de volume sem tendencia virava compra de queda;
- CF continua sendo proxy de volume e preco, nao captacao/resgate de cotas.
"""

import pandas as pd

from banco import gravar_score
from config import (
    BENCHMARK,
    FLUXO_ENTRANDO,
    FLUXO_ENTRANDO_FORTE,
    FLUXO_SAINDO,
    SCORE_FORTE,
    SCORE_MODERADO,
)
from metricas import (
    calcular_metricas_diarias,
    calcular_metricas_semanais,
    carregar_precos,
)
from tape import calcular_tape, serie_tape


def _limitar(valor, minimo, maximo):
    return max(minimo, min(maximo, valor))


def classificar_fluxo(cf, score=None, acima_200=None, regime_ok=True):
    """Sinal proxy: so e 'Entrando' com fluxo, score, tendencia E regime a favor.

    Mercado primeiro (TTI): com BOVA11 abaixo da media de 200 dias nao existe
    sinal de compra; no maximo watchlist. Por isso o rotulo "Entrando" exige
    regime_ok=True. Sem regime, fica Neutro (ou Saindo se o fluxo for fraco).
    """
    if regime_ok and acima_200 and score is not None and score >= SCORE_FORTE and cf >= 30.0:
        return "Entrando (forte)"
    if regime_ok and acima_200 and score is not None and score >= SCORE_MODERADO and cf >= FLUXO_ENTRANDO:
        return "Entrando"
    if cf <= FLUXO_SAINDO:
        return "Saindo"
    return "Neutro"


def calcular_capital_flow(volume_relative, relative_return):
    if volume_relative is None or volume_relative != volume_relative:
        return 0.0
    base = _limitar(volume_relative, 0.0, 2.0) * 20.0
    if relative_return is not None and relative_return == relative_return and relative_return < 0:
        base *= 0.45
    return _limitar(base, 0.0, 40.0)


def calcular_trend(ultima_diaria):
    close = ultima_diaria["fechamento"]
    sma20 = ultima_diaria["sma20"]
    sma50 = ultima_diaria["sma50"]
    sma200 = ultima_diaria["sma200"]
    sma200_slope = ultima_diaria["sma200_slope"]
    if any(valor != valor for valor in [close, sma20, sma50, sma200, sma200_slope]):
        return 0.0
    pontos = 0.0
    if sma200_slope > 0:
        pontos += 8.0
    if close > sma200:
        pontos += 6.0
    if close > sma50:
        pontos += 6.0
    elif close > sma200:
        pontos += 3.0
    if close > sma20:
        pontos += 5.0
    elif close > sma50:
        pontos += 2.0
    if sma20 > sma50 > sma200:
        pontos += 5.0
    return _limitar(pontos, 0.0, 30.0)


def calcular_momentum(rs_momentum, rsi):
    if any(valor is None or valor != valor for valor in [rs_momentum, rsi]):
        return 0.0
    rs_pontos = _limitar((rs_momentum - 80.0) / 20.0, 0.0, 1.0) * 18.0
    if rsi >= 50:
        rsi_pontos = 6.0 + _limitar((rsi - 50.0) / 20.0, 0.0, 1.0) * 6.0
    else:
        rsi_pontos = _limitar((rsi - 30.0) / 20.0, 0.0, 1.0) * 4.0
        rs_pontos *= 0.55
    return _limitar(rs_pontos + rsi_pontos, 0.0, 30.0)


def mapa_regime():
    return mapa_regime_semanal()


def mapa_regime_semanal():
    diario = calcular_metricas_diarias(BENCHMARK).dropna(subset=["sma200"])
    semanal = diario[["fechamento", "sma200"]].resample("W-FRI").last().dropna()
    return {idx.date().isoformat(): bool(float(linha["fechamento"]) > float(linha["sma200"])) for idx, linha in semanal.iterrows()}


def calcular_historico(ticker, benchmark=BENCHMARK, gravar=False):
    semanal = calcular_metricas_semanais(ticker, benchmark, completa=True)
    diario = calcular_metricas_diarias(ticker)
    tape_semanas = serie_tape(diario)
    base = semanal.dropna(subset=["rs_ratio", "rs_momentum", "volume_relative", "relative_return"])
    mapa_regime = mapa_regime_semanal()
    resultados = []
    for data_semana, linha in base.iterrows():
        diario_ate = diario.loc[:data_semana].dropna(
            subset=["rsi14", "sma20", "sma50", "sma200", "sma200_slope"]
        )
        if diario_ate.empty:
            continue
        diaria = diario_ate.iloc[-1]
        cf = calcular_capital_flow(float(linha["volume_relative"]), float(linha["relative_return"]))
        trend = calcular_trend(diaria)
        mom = calcular_momentum(float(linha["rs_momentum"]), float(diaria["rsi14"]))
        total = _limitar(cf + trend + mom, 0.0, 100.0)
        acima_200 = int(float(diaria["fechamento"]) > float(diaria["sma200"]))
        regime_ok = bool(mapa_regime.get(data_semana.date().isoformat(), False))
        tape_semana = tape_semanas.get(data_semana.date().isoformat(), {})
        resultados.append(
            {
                "ticker": ticker,
                "data_semana": data_semana.date().isoformat(),
                "score": round(total, 2),
                "cf": round(cf, 2),
                "trend": round(trend, 2),
                "mom": round(mom, 2),
                "rs_ratio": round(float(linha["rs_ratio"]), 2),
                "rs_momentum": round(float(linha["rs_momentum"]), 2),
                "volume_relative": round(float(linha["volume_relative"]), 2),
                "fechamento": round(float(diaria["fechamento"]), 2),
                "sma200": round(float(diaria["sma200"]), 2),
                "rsi14": round(float(diaria["rsi14"]), 2),
                "acima_200": acima_200,
                "regime_ok": regime_ok,
                "fluxo": classificar_fluxo(round(cf, 2), round(total, 2), acima_200, regime_ok),
                "UDVR": tape_semana.get("UDVR"),
                "DDVR": tape_semana.get("DDVR"),
                "up_day_vol_pct": tape_semana.get("up_day_vol_pct"),
                "down_day_vol_pct": tape_semana.get("down_day_vol_pct"),
                "flags": [],
            }
        )
    if not resultados:
        raise ValueError(f"sem semanas fechadas com historico suficiente para {ticker}")

    if gravar:
        for item in resultados:
            gravar_score(
                ticker=item["ticker"],
                data_semana=item["data_semana"],
                score=item["score"],
                cf=item["cf"],
                trend=item["trend"],
                mom=item["mom"],
                rs_ratio=item["rs_ratio"],
                rs_momentum=item["rs_momentum"],
                volume_relative=item["volume_relative"],
                UDVR=item["UDVR"],
                DDVR=item["DDVR"],
                up_day_vol_pct=item["up_day_vol_pct"],
                fechamento=item["fechamento"],
                sma200=item["sma200"],
                rsi14=item["rsi14"],
                acima_200=item["acima_200"],
            )

    ultimo = resultados[-1]
    try:
        tape = calcular_tape(ticker, data_semana=ultimo["data_semana"], score=ultimo["score"])
        ultimo.update(tape)
        if gravar:
            gravar_score(
                ticker=ultimo["ticker"],
                data_semana=ultimo["data_semana"],
                score=ultimo["score"],
                cf=ultimo["cf"],
                trend=ultimo["trend"],
                mom=ultimo["mom"],
                rs_ratio=ultimo["rs_ratio"],
                rs_momentum=ultimo["rs_momentum"],
                volume_relative=ultimo["volume_relative"],
                UDVR=ultimo["UDVR"],
                DDVR=ultimo["DDVR"],
                up_day_vol_pct=ultimo["up_day_vol_pct"],
                fechamento=ultimo["fechamento"],
                sma200=ultimo["sma200"],
                rsi14=ultimo["rsi14"],
                acima_200=ultimo["acima_200"],
            )
    except Exception as erro:
        print(f"{ticker}: tape indisponivel ({erro})")

    return resultados


def calcular_score(ticker, gravar=False):
    """Compatibilidade: devolve o resultado da ultima semana fechada."""
    resultados = calcular_historico(ticker, gravar=gravar)
    ultimo = resultados[-1]
    return ultimo, {"cf": ultimo["cf"], "trend": ultimo["trend"], "mom": ultimo["mom"]}
