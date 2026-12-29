"""Score por tema (grupo de ETFs) e quadrante RRG.

O tema e a media simples dos ETFs que o compoem. Cada ETF carrega o seu proprio
sinal (fluxo + score + acima da 200); a confirmacao do tema e a fracao de ETFs
com sinal "Entrando" de verdade.
"""

from banco import conectar, gravar_score_tema
from config import TEMAS_ETFS, SCORE_MODERADO
from score import classificar_fluxo, mapa_regime


def quadrante_rrg(rs_ratio, rs_momentum):
    if rs_ratio >= 100 and rs_momentum >= 100:
        return "Leading"
    if rs_ratio >= 100 and rs_momentum < 100:
        return "Weakening"
    if rs_ratio < 100 and rs_momentum >= 100:
        return "Improving"
    return "Lagging"


def _ultima_semana():
    with conectar() as conn:
        data = conn.execute("SELECT MAX(data_semana) FROM scores").fetchone()[0]
    if not data:
        raise ValueError("scores vazios; calcule os scores por ETF antes do tema")
    return data


def _scores_por_ticker(data_semana):
    regime_ok = bool(mapa_regime().get(data_semana, False))
    with conectar() as conn:
        linhas = conn.execute(
            """
            SELECT ticker, data_semana, score, cf, trend, mom,
                   rs_ratio, rs_momentum, volume_relative,
                   UDVR, DDVR, acima_200
            FROM scores
            WHERE data_semana = ?
            """,
            (data_semana,),
        ).fetchall()
    saida = {}
    for linha in linhas:
        ticker = linha[0]
        score = float(linha[2])
        cf = float(linha[3])
        acima_200 = int(linha[11] or 0)
        udvr = float(linha[9] or 0)
        ddvr = float(linha[10] or 0)
        flags = []
        if ddvr >= 67.0:
            flags.append("DISTRIBUIÇÃO")
        if udvr >= 83.0:
            flags.append("ACUMULAÇÃO CONFIRMADA")
        elif udvr >= 80.0:
            flags.append("PADRÃO DE ACUMULAÇÃO")
        elif udvr >= 61.0:
            flags.append("ACÚMULO LEVE")
        if score >= 60.0 and udvr <= 41.0 and acima_200:
            flags.append("TAPE CONTRA")
        saida[ticker] = {
            "ticker": ticker,
            "data_semana": linha[1],
            "score": score,
            "cf": cf,
            "trend": float(linha[4]),
            "mom": float(linha[5]),
            "rs_ratio": float(linha[6]),
            "rs_momentum": float(linha[7]),
            "volume_relative": float(linha[8]),
            "UDVR": udvr,
            "DDVR": ddvr,
            "acima_200": acima_200,
            "regime_ok": regime_ok,
            "fluxo": classificar_fluxo(cf, score, acima_200, regime_ok),
            "flags": flags,
        }
    return saida


def calcular_tema(tema, tickers, por_ticker, data_semana, gravar=True):
    disponiveis = [ticker for ticker in tickers if ticker in por_ticker]
    if not disponiveis:
        raise ValueError(f"tema {tema} sem ETFs com score no banco")

    medias = {
        "cf": sum(por_ticker[t]["cf"] for t in disponiveis) / len(disponiveis),
        "trend": sum(por_ticker[t]["trend"] for t in disponiveis) / len(disponiveis),
        "mom": sum(por_ticker[t]["mom"] for t in disponiveis) / len(disponiveis),
        "score": sum(por_ticker[t]["score"] for t in disponiveis) / len(disponiveis),
        "rs_ratio": sum(por_ticker[t]["rs_ratio"] for t in disponiveis) / len(disponiveis),
        "rs_momentum": sum(por_ticker[t]["rs_momentum"] for t in disponiveis) / len(disponiveis),
        "volume_relative": sum(por_ticker[t]["volume_relative"] for t in disponiveis) / len(disponiveis),
    }

    for t in disponiveis:
        por_ticker[t]["tema"] = tema
    entrando = sum(
        1 for t in disponiveis if por_ticker[t]["fluxo"].startswith("Entrando")
    )
    confirmacao_pct = (entrando / len(disponiveis)) * 100.0
    if confirmacao_pct >= 60.0:
        confirmacao = "Ampla"
    elif confirmacao_pct >= 40.0:
        confirmacao = "Parcial"
    else:
        confirmacao = "Fraca"

    resultado = {
        "tema": tema,
        "data_semana": data_semana,
        "score": round(medias["score"], 2),
        "cf": round(medias["cf"], 2),
        "trend": round(medias["trend"], 2),
        "mom": round(medias["mom"], 2),
        "rs_ratio": round(medias["rs_ratio"], 2),
        "rs_momentum": round(medias["rs_momentum"], 2),
        "volume_relative": round(medias["volume_relative"], 2),
        "quadrante": quadrante_rrg(medias["rs_ratio"], medias["rs_momentum"]),
        "confirmacao": confirmacao,
        "tickers": [por_ticker[t] for t in disponiveis],
        "n_etfs": len(disponiveis),
        "n_entrando": entrando,
    }

    if gravar:
        gravar_score_tema(
            tema=resultado["tema"],
            data_semana=resultado["data_semana"],
            score=resultado["score"],
            cf=resultado["cf"],
            trend=resultado["trend"],
            mom=resultado["mom"],
            rs_ratio=resultado["rs_ratio"],
            rs_momentum=resultado["rs_momentum"],
            volume_relative=resultado["volume_relative"],
        )

    return resultado


def calcular_scores_por_tema(gravar=True):
    data_semana = _ultima_semana()
    por_ticker = _scores_por_ticker(data_semana)
    resultados = []
    for tema, tickers in TEMAS_ETFS.items():
        try:
            resultados.append(calcular_tema(tema, tickers, por_ticker, data_semana, gravar=gravar))
        except ValueError as erro:
            print(f"tema {tema}: {erro}")
    return sorted(resultados, key=lambda item: item["score"], reverse=True)
