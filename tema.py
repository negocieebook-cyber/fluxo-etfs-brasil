"""Score por tema (grupo de ETFs) e quadrante RRG.

Le valores ja calculados por ETF e consolida o TEMA pela media dos componentes
(cf, trend, mom). Simples e determinístico.
"""

from banco import conectar, gravar_score_tema
from config import TEMAS_ETFS, SCORE_MODERADO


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
    with conectar() as conn:
        linhas = conn.execute(
            """
            SELECT ticker, data_semana, score, cf, trend, mom,
                   rs_ratio, rs_momentum, volume_relative
            FROM scores
            WHERE data_semana = ?
            """,
            (data_semana,),
        ).fetchall()
    return {
        linha[0]: {
            "ticker": linha[0],
            "data_semana": linha[1],
            "score": float(linha[2]),
            "cf": float(linha[3]),
            "trend": float(linha[4]),
            "mom": float(linha[5]),
            "rs_ratio": float(linha[6]),
            "rs_momentum": float(linha[7]),
            "volume_relative": float(linha[8]),
        }
        for linha in linhas
    }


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

    entrando = sum(
        1 for t in disponiveis if por_ticker[t]["cf"] >= 15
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