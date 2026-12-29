"""Coleta de precos dos ETFs — fonte unica Yahoo Finance (2 anos).

Sem brapi no meio: antes alguns tickers tinham 3 meses de brapi sobrescrevendo
o yfinance e outros ficavam so com yfinance. Agora todos vem do mesmo lugar
(Yahoo chart; yfinance como reserva) e a fonte fica gravada no banco.
"""

import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests
import yfinance as yf

from banco import apagar_precos, salvar_precos


UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"


def _simbolo_yahoo(ticker):
    if ticker.startswith("^") or "." in ticker:
        return ticker
    return f"{ticker}.SA"


def _aplicar_splits_se_necessario(por_data, eventos_splits):
    """Ajusta splits/bonus que o Yahoo deixou sem ajuste retroativo.

    O Yahoo normalmente ja entrega o historico ajustado; em alguns casos (ex.:
    split 8:1 do SPXI11 em 22/01/2026) o close antigo continua em outra escala.
    So ajusta quando o salto de preco na data do evento confirma que a serie
    esta crua. Se o historico ja esta ajustado, nao toca.
    """
    import math
    splits = []
    for valor in (eventos_splits or {}).values():
        try:
            numerador = float(valor.get("numerator")); denominador = float(valor.get("denominator"))
            if not numerador or not denominador:
                continue
            fator = numerador / denominador
            if fator == 1:
                continue
            data_split = datetime.fromtimestamp(float(valor["date"]), tz=timezone.utc).date().isoformat()
            splits.append((data_split, fator))
        except Exception:
            continue
    for data_split, fator in sorted(splits):
        antes = [d for d in por_data if d < data_split]
        depois = [d for d in por_data if d >= data_split]
        if not antes or not depois:
            continue
        c_antes = por_data[max(antes)]["fechamento"]
        c_depois = por_data[min(depois)]["fechamento"]
        if not c_antes or not c_depois:
            continue
        razao = c_antes / c_depois
        log_razao = math.log(razao) if razao > 0 else 0.0
        log_fator = math.log(fator)
        # mesmo sentido e magnitude comparavel em log => serie crua
        if log_razao * log_fator > 0 and abs(log_razao) > 0.5 * abs(log_fator):
            for d in antes:
                barra = por_data[d]
                for campo in ("abertura", "maxima", "minima", "fechamento"):
                    if barra.get(campo) is not None:
                        barra[campo] = barra[campo] / fator
                if barra.get("volume") is not None:
                    barra["volume"] = int(round(barra["volume"] * fator))
    return por_data


def _coletar_yahoo_chart(ticker):
    simbolo = _simbolo_yahoo(ticker)
    params = {"range": "2y", "interval": "1d", "events": "div,splits", "includeAdjustedClose": "false"}
    ultimo_erro = None
    for tentativa in range(1, 4):
        try:
            resposta = requests.get(
                YAHOO_CHART.format(symbol=simbolo),
                params=params,
                headers={"User-Agent": UA, "Accept": "application/json"},
                timeout=30,
            )
            resposta.raise_for_status()
            chart = resposta.json().get("chart") or {}
            if chart.get("error"):
                raise ValueError(f"Yahoo chart error: {chart['error']}")
            resultado = (chart.get("result") or [None])[0]
            if not resultado:
                raise ValueError("Yahoo chart sem result")
            timestamps = resultado.get("timestamp") or []
            indicadores = resultado.get("indicators") or {}
            quotes = indicadores.get("quote") or []
            if not timestamps or not quotes:
                raise ValueError("Yahoo chart sem series")
            quote = quotes[0]
            adj_series = ((indicadores.get("adjclose") or [{}])[0]).get("adjclose") or []
            por_data = {}
            for i, ts in enumerate(timestamps):
                fechamento = quote.get("close", [None] * len(timestamps))[i]
                volume = quote.get("volume", [None] * len(timestamps))[i]
                if fechamento is None or not volume or int(volume) <= 0:
                    continue
                data = datetime.fromtimestamp(float(ts), tz=ZoneInfo("America/Sao_Paulo")).strftime("%Y-%m-%d")
                abertura = quote.get("open", [None] * len(timestamps))[i]
                maxima = quote.get("high", [None] * len(timestamps))[i]
                minima = quote.get("low", [None] * len(timestamps))[i]
                fech = float(fechamento)
                fator = 1.0
                if i < len(adj_series) and adj_series[i] is not None and fechamento:
                    try:
                        adj = float(adj_series[i])
                        if adj > 0:
                            fator = adj / fech
                            fech = adj
                    except Exception:
                        fator = 1.0
                por_data[data] = {
                    "data": data,
                    "abertura": float(abertura) * fator if abertura is not None else None,
                    "maxima": float(maxima) * fator if maxima is not None else None,
                    "minima": float(minima) * fator if minima is not None else None,
                    "fechamento": fech,
                    "volume": int(volume),
                    "fonte": "yahoo_chart",
                }
            if len(por_data) < 60:
                raise ValueError(f"Yahoo chart com historico curto ({len(por_data)} dias)")
            eventos_splits = (resultado.get("events") or {}).get("splits") or {}
            por_data = _aplicar_splits_se_necessario(por_data, eventos_splits)
            return [por_data[d] for d in sorted(por_data)]
        except Exception as erro:
            ultimo_erro = erro
            if tentativa < 3:
                time.sleep(2 * tentativa)
    raise ValueError(f"Yahoo chart falhou para {simbolo}: {ultimo_erro}")


def _coletar_yfinance(ticker):
    ticker_yf = _simbolo_yahoo(ticker)
    df = yf.download(ticker_yf, period="2y", interval="1d", auto_adjust=True, progress=False, threads=False)
    if df is None or df.empty:
        raise ValueError(f"yfinance sem dados para {ticker_yf}")
    if getattr(df.columns, "nlevels", 1) > 1:
        if ticker_yf in df.columns.get_level_values(-1):
            df = df.xs(ticker_yf, axis=1, level=-1)
        else:
            df.columns = df.columns.get_level_values(0)
    linhas = []
    for data, row in df.iterrows():
        try:
            fechamento = float(row["Close"])
        except Exception:
            continue
        if fechamento != fechamento:
            continue
        volume = row.get("Volume")
        vol_int = int(volume) if volume == volume and volume is not None else 0
        if vol_int <= 0:
            continue
        linhas.append(
            {
                "data": data.date().isoformat(),
                "abertura": float(row["Open"]) if row["Open"] == row["Open"] else None,
                "maxima": float(row["High"]) if row["High"] == row["High"] else None,
                "minima": float(row["Low"]) if row["Low"] == row["Low"] else None,
                "fechamento": fechamento,
                "volume": vol_int,
                "fonte": "yfinance",
            }
        )
    if len(linhas) < 60:
        raise ValueError(f"yfinance com historico curto para {ticker_yf} ({len(linhas)} dias)")
    return linhas


def coletar(ticker):
    erros = []
    linhas = None
    for funcao in (_coletar_yahoo_chart, _coletar_yfinance):
        try:
            linhas = funcao(ticker)
            break
        except Exception as erro:
            erros.append(str(erro))
    if linhas is None:
        raise ValueError("; ".join(erros))
    apagar_precos(ticker)
    salvar_precos(ticker, linhas, fonte=linhas[0].get("fonte"))
    print(f"{ticker}: fonte = {linhas[0].get('fonte')} ({len(linhas)} dias; ultimo {linhas[-1]['data']})")
    return linhas
