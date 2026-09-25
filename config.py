"""Configuracao do projeto de fluxo de ETFs do Brasil.

Os ETFs sao agrupados por TEMA (o que o fundo representa: Ibovespa amplo,
small caps, financeiro, agro, ouro, EUA, cripto etc). O "setor" da versao de
acoes vira o TEMA. Ajuste livremente as listas de tickers.
As chaves de API vem de variaveis de ambiente (TOKEN_BRAPI, TOKEN_TELEGRAM).
"""

import os

# Segredos locais: se o arquivo segredos.py existir, carrega dele (sobrescreve env).
try:
    from segredos import (
        CHAT_ID_TELEGRAM as _CHAT_LOCAL,
        TOKEN_BRAPI as _BRAPI_LOCAL,
        TOKEN_TELEGRAM as _TOKEN_LOCAL,
    )
except Exception:
    _CHAT_LOCAL = _BRAPI_LOCAL = _TOKEN_LOCAL = ""

TOKEN_BRAPI = os.environ.get("TOKEN_BRAPI", "") or _BRAPI_LOCAL
TOKEN_TELEGRAM = os.environ.get("TOKEN_TELEGRAM", "") or _TOKEN_LOCAL
CHAT_ID_TELEGRAM = os.environ.get("CHAT_ID_TELEGRAM", "") or _CHAT_LOCAL

# Benchmark de referencia para o calculo de forca relativa (mercado BR amplo).
BENCHMARK = "BOVA11"

# Representa "onde o dinheiro esta entrando" por tema.
TEMAS_ETFS = {
    "Ibovespa (Amplo BR)": ["BOVV11", "BOVB11", "BRAZ11"],
    "Dividendos / Valor": ["DIVO11", "TIRB11"],
    "Small Caps": ["SMAL11", "SMAB11", "SMAC11"],
    "Financeiro": ["FIND11"],
    "ESG / Sustentabilidade": ["ISUS11"],
    "Agro / Commodities": ["BBOI11"],
    "EUA (S&P 500)": ["IVVB11", "SPXI11", "SPXB11"],
    "Global": ["WRLD11"],
    "Nasdaq / Tecnologia": ["NASD11", "UTEC11"],
    "Ouro": ["GOLD11"],
    "Cripto": ["BITH11", "HASH11", "CRPT11"],
    "China": ["XINA11"],
}

# Todos os tickers coletados = benchmark + cada ETF dos temas.
TODOS_OS_TICKERS = [BENCHMARK] + [
    ticker for tickers_do_tema in TEMAS_ETFS.values() for ticker in tickers_do_tema
]

# Regras de classificacao de fluxo (baseadas no Capital Flow, 0-40).
FLUXO_ENTRANDO_FORTE = 25.0
FLUXO_ENTRANDO = 15.0
FLUXO_SAINDO = 8.0

# Niveis de score.
SCORE_FORTE = 70
SCORE_MODERADO = 60