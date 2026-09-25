"""Ponto de entrada: coleta ETFs, calcula scores (por ETF e por tema) e gera relatorio."""

from banco import criar_tabelas
from coleta import coletar
from config import BENCHMARK, TEMAS_ETFS, TODOS_OS_TICKERS
from historico import gravar_retrato
from notificacao import enviar_pdf
from relatorio import gerar_relatorio
from score import calcular_score
from tema import calcular_scores_por_tema


def coletar_tudo():
    sucessos = 0
    falhas = {}
    for ticker in TODOS_OS_TICKERS:
        try:
            coletar(ticker)
            sucessos += 1
        except Exception as erro:
            falhas[ticker] = str(erro)
            print(f"{ticker}: erro na coleta ({erro})")
    return sucessos, falhas


def recalcular_scores():
    sucessos = 0
    falhas = {}
    for ticker in TODOS_OS_TICKERS:
        try:
            calcular_score(ticker, gravar=True)
            sucessos += 1
        except Exception as erro:
            falhas[ticker] = str(erro)
            print(f"{ticker}: erro no score ({erro})")
    return sucessos, falhas


def main():
    criar_tabelas()

    print("Coletando ETFs...")
    coletados, falhas_coleta = coletar_tudo()
    print(f"Coleta: {coletados} ETFs OK; falhas={falhas_coleta or 'nenhuma'}")

    print("Calculando scores por ETF...")
    scores, falhas_scores = recalcular_scores()
    print(f"Scores: {scores} ETFs OK; falhas={falhas_scores or 'nenhuma'}")

    print("Calculando scores por tema...")
    temas = calcular_scores_por_tema()
    print(f"Temas: {len(temas)}")

    if temas:
        gravar_retrato(temas[0]["data_semana"])

    print("Gerando relatorio...")
    html, pdf, resumo = gerar_relatorio()
    print()
    print(resumo)

    if pdf:
        enviado = enviar_pdf(pdf, resumo)
        print("Envio Telegram:", "OK" if enviado else "nao configurado/ignorado")
    else:
        print("Sem PDF para enviar (relatorio ficou so em HTML).")

    print(f"Benchmark: {BENCHMARK}")


if __name__ == "__main__":
    main()