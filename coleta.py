from datetime import datetime

import requests
import yfinance as yf

from banco import salvar_precos
from config import TOKEN_BRAPI


class BrapiHistoricoError(Exception):
    def __init__(self, ticker, status_code, mensagem):
        self.ticker = ticker
        self.status_code = status_code
        self.mensagem = mensagem
        super().__init__(f"brapi {status_code}: {mensagem}")


def _coletar_brapi(ticker):
    url = f"https://brapi.dev/api/quote/{ticker}"
    params = {"range": "3mo", "interval": "1d"}
    if TOKEN_BRAPI and not TOKEN_BRAPI.startswith("COLOQUE_"):
        params["token"] = TOKEN_BRAPI
    resposta = requests.get(url, params=params, timeout=30)
    try:
        dados = resposta.json()
    except ValueError:
        dados = {}

    if resposta.status_code != 200:
        mensagem = dados.get("message") or dados.get("error") or resposta.reason
        raise BrapiHistoricoError(ticker, resposta.status_code, mensagem)

    resultados = dados.get("results") or []
    if not resultados:
        raise BrapiHistoricoError(ticker, 200, "sem results")
    historico = resultados[0].get("historicalDataPrice") or []
    if not historico:
        raise BrapiHistoricoError(ticker, 200, "sem historicalDataPrice")

    linhas = []
    for item in historico:
        linhas.append(
            {
                "data": datetime.fromtimestamp(item["date"]).date().isoformat(),
                "abertura": item.get("open"),
                "maxima": item.get("high"),
                "minima": item.get("low"),
                "fechamento": item.get("close"),
                "volume": item.get("volume"),
            }
        )
    return linhas


def _mesclar_historicos(linhas_yfinance, linhas_brapi):
    por_data = {linha["data"]: linha for linha in linhas_yfinance}
    for linha in linhas_brapi:
        por_data[linha["data"]] = linha
    return [por_data[data] for data in sorted(por_data)]


def _coletar_yfinance(ticker):
    ticker_yf = f"{ticker}.SA"
    df = yf.download(
        ticker_yf,
        period="1y",
        interval="1d",
        auto_adjust=False,
        progress=False,
    )
    if df.empty:
        raise ValueError(f"yfinance sem dados para {ticker_yf}")

    if getattr(df.columns, "nlevels", 1) > 1:
        if ticker_yf in df.columns.get_level_values(-1):
            df = df.xs(ticker_yf, axis=1, level=-1)
        else:
            df.columns = df.columns.get_level_values(0)

    linhas = []
    for data, row in df.iterrows():
        linhas.append(
            {
                "data": data.date().isoformat(),
                "abertura": float(row["Open"]),
                "maxima": float(row["High"]),
                "minima": float(row["Low"]),
                "fechamento": float(row["Close"]),
                "volume": int(row["Volume"]),
            }
        )
    return linhas


def coletar(ticker):
    try:
        linhas_brapi = _coletar_brapi(ticker)
        try:
            linhas_yfinance = _coletar_yfinance(ticker)
            linhas = _mesclar_historicos(linhas_yfinance, linhas_brapi)
            fonte = "brapi+yfinance"
        except Exception as erro_yfinance:
            linhas = linhas_brapi
            fonte = f"brapi (yfinance falhou: {erro_yfinance})"
    except Exception as erro_brapi:
        if isinstance(erro_brapi, BrapiHistoricoError):
            print(f"{ticker}: brapi {erro_brapi.status_code} ({erro_brapi.mensagem}); yfinance")
        else:
            print(f"{ticker}: brapi falhou ({erro_brapi}); yfinance")
        linhas = _coletar_yfinance(ticker)
        fonte = "yfinance"

    salvar_precos(ticker, linhas)
    print(f"{ticker}: fonte = {fonte} ({len(linhas)} dias)")
    return linhas