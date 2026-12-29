"""Fluxo de ETFs Brasil — relatorio semanal de sabado.

Mudancas de confianca (28/12/2026):
- semana de referencia = ultima sexta ANTERIOR a hoje em SP;
- trava de duplicidade por historico/ultima_entrega.json;
- serie historica completa ponto no tempo gravada no banco e exportada para
  historico/semanal.csv;
- --dry-run gera PDF/HTML sem enviar ao Telegram.
"""

import argparse
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from banco import conectar, criar_tabelas
from coleta import coletar
from config import BENCHMARK, TEMAS_ETFS, TODOS_OS_TICKERS
from historico import exportar_historico, ler_ultima_entrega, marcar_entrega
from notificacao import enviar_pdf
from relatorio import gerar_relatorio
from score import calcular_historico
from tema import calcular_scores_por_tema


FUSO_SP = ZoneInfo("America/Sao_Paulo")


def hoje_sp():
    return datetime.now(FUSO_SP).date()


def semana_referencia(hoje=None):
    hoje = hoje or hoje_sp()
    dias = (hoje.weekday() - 4) % 7
    if dias == 0:
        dias = 7
    return hoje - timedelta(days=dias)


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
    with conectar() as conn:
        conn.execute("DELETE FROM scores")
    for ticker in TODOS_OS_TICKERS:
        try:
            calcular_historico(ticker, gravar=True)
            sucessos += 1
        except Exception as erro:
            falhas[ticker] = str(erro)
            print(f"{ticker}: erro no score ({erro})")
    return sucessos, falhas


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Gera HTML/PDF sem enviar ao Telegram.")
    parser.add_argument("--forcar", action="store_true", help="Ignora a trava de semana ja entregue.")
    args = parser.parse_args()

    data_semana = semana_referencia().isoformat()
    if not args.forcar and ler_ultima_entrega().get("data_semana") == data_semana:
        print(f"Semana {data_semana} ja entregue; nada a fazer.")
        return

    criar_tabelas()
    print("Coletando ETFs...")
    coletados, falhas_coleta = coletar_tudo()
    print(f"Coleta: {coletados} ETFs OK; falhas={falhas_coleta or 'nenhuma'}")

    print("Calculando scores por ETF (historico ponto no tempo)...")
    scores, falhas_scores = recalcular_scores()
    print(f"Scores: {scores} ETFs OK; falhas={falhas_scores or 'nenhuma'}")

    try:
        from camadas import coletar_macro
        coletar_macro()
    except Exception as erro:
        print(f"macro indisponivel ({erro})")

    print("Calculando scores por tema...")
    temas = calcular_scores_por_tema()
    print(f"Temas: {len(temas)}")

    n_hist = exportar_historico()

    print("Gerando relatorio...")
    html, pdf, resumo = gerar_relatorio()
    print()
    print(resumo)

    enviado = False
    if pdf:
        if args.dry_run:
            print(f"DRY-RUN: nao enviado ao Telegram ({pdf})")
            enviado = True
        else:
            enviado = enviar_pdf(pdf, resumo)
            print("Envio Telegram:", "OK" if enviado else "FALHOU")
    else:
        print("Sem PDF para enviar (relatorio ficou so em HTML).")

    if enviado:
        marcar_entrega(data_semana, [("Fluxo de ETFs", True)], dry_run=args.dry_run)
    print(f"Benchmark: {BENCHMARK} | historico: {n_hist} linhas")


if __name__ == "__main__":
    main()
