"""Camada 4 — amplitude da cesta e apetite a risco (o 'resto' do Blueprint).

O metodo top-down do TTI faz cinco perguntas: tendencia, amplitude (breadth),
rotacao, condicoes e apetite a risco. O Flow Map/Score responde tendencia e
rotacao; este modulo mede as outras duas com dado publico e disponivel:

- amplitude: % da cesta acima da 200/50 dias, altas x quedas da semana,
  novos altos x novos baixos (52 semanas) e volume em dias de alta x baixa.
  E a amplitude da NOSSA cesta (74 acoes), nao da B3 inteira.
- apetite a risco: VIX, dolar global (DXY), juro 10 anos EUA, USD/BRL,
  EWZ e Ibovespa. Leitura simplificada e explicita: VIX < 20 com DXY em
  queda = favoravel; VIX > 28 ou VIX >= 20 com DXY subindo > 1% = defensivo;
  o resto = neutro. E contexto de regime, nao sinal de acao.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from banco import conectar, criar_tabelas
try:
    from config import BENCHMARK
except ModuleNotFoundError:
    from config_base import BENCHMARK


FUSO_SP = ZoneInfo("America/Sao_Paulo")
UA = "Mozilla/5.0 (BuildersBot-Hamilton-TTI)"
YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"

MACRO_SIMBOLOS = [
    ("^VIX", "VIX", "Volatilidade EUA (apego a risco)"),
    ("DX-Y.NYB", "DXY", "Dolar global"),
    ("^TNX", "US 10Y", "Juro 10 anos EUA"),
    ("USDBRL=X", "USD/BRL", "Dolar em reais"),
    ("EWZ", "EWZ", "ETF Brasil em NY"),
    ("^BVSP", "Ibovespa", "Indice local"),
]


def _series_yahoo(simbolo, range_="3mo"):
    resposta = requests.get(
        YAHOO_CHART.format(symbol=simbolo),
        params={"range": range_, "interval": "1d", "includeAdjustedClose": "true"},
        headers={"User-Agent": UA, "Accept": "application/json"},
        timeout=30,
    )
    resposta.raise_for_status()
    chart = (resposta.json().get("chart") or {})
    resultado = (chart.get("result") or [None])[0]
    if not resultado:
        raise ValueError("Yahoo sem series")
    ts = resultado.get("timestamp") or []
    indicadores = resultado.get("indicators") or {}
    quote = (indicadores.get("quote") or [{}])[0]
    closes = quote.get("close") or []
    adj = ((indicadores.get("adjclose") or [{}])[0]).get("adjclose") or []
    serie = []
    for i, t in enumerate(ts):
        c = None
        if i < len(closes) and closes[i] is not None:
            c = float(closes[i])
        if c is None and i < len(adj) and adj[i] is not None:
            c = float(adj[i])
        if c is None or c <= 0:
            continue
        data = datetime.fromtimestamp(float(t), tz=FUSO_SP).strftime("%Y-%m-%d")
        serie.append((data, c))
    if len(serie) < 22:
        raise ValueError(f"serie curta ({len(serie)} dias)")
    return serie


def _variacao(serie, dias):
    if len(serie) <= dias:
        return None
    atual = serie[-1][1]
    base = serie[-1 - dias][1]
    if not base:
        return None
    return (atual / base - 1.0) * 100.0


def coletar_macro():
    criar_tabelas()
    ok = 0
    agora = datetime.now(FUSO_SP).isoformat(timespec="seconds")
    for simbolo, nome, _desc in MACRO_SIMBOLOS:
        try:
            serie = _series_yahoo(simbolo)
            data, valor = serie[-1]
            var5 = _variacao(serie, 5)
            var20 = _variacao(serie, 20)
            with conectar() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO macro (simbolo, nome, data, valor, var_5d, var_20d, atualizado_em) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (simbolo, nome, data, valor, round(var5, 2) if var5 is not None else None,
                     round(var20, 2) if var20 is not None else None, agora),
                )
            ok += 1
        except Exception as erro:
            print(f"macro {simbolo}: indisponivel ({erro})")
    print(f"macro: {ok}/{len(MACRO_SIMBOLOS)} indicadores coletados")
    return ok


def painel_macro():
    with conectar() as conn:
        linhas = conn.execute("SELECT simbolo, nome, data, valor, var_5d, var_20d FROM macro").fetchall()
    por_simbolo = {l[0]: l for l in linhas}
    itens = []
    for simbolo, nome, desc in MACRO_SIMBOLOS:
        linha = por_simbolo.get(simbolo)
        if not linha:
            continue
        itens.append({
            "simbolo": simbolo, "nome": nome, "descricao": desc, "data": linha[2],
            "valor": round(float(linha[3]), 2) if linha[3] is not None else None,
            "var_5d": float(linha[4]) if linha[4] is not None else None,
            "var_20d": float(linha[5]) if linha[5] is not None else None,
        })
    vix = next((i for i in itens if i["simbolo"] == "^VIX"), None)
    dxy = next((i for i in itens if i["simbolo"] == "DX-Y.NYB"), None)
    apetite = {"label": "Sem dado", "classe": "neutro",
               "regra": "VIX < 20 e DXY em queda em 20 dias = favoravel; VIX > 28 ou VIX >= 20 com DXY subindo > 1% = defensivo."}
    if vix and vix["valor"] is not None:
        dxy_var = (dxy or {}).get("var_20d")
        if vix["valor"] > 28 or (vix["valor"] >= 20 and dxy_var is not None and dxy_var > 1.0):
            apetite.update({"label": "Defensivo", "classe": "defensivo"})
        elif vix["valor"] < 20 and (dxy_var is None or dxy_var <= 0):
            apetite.update({"label": "Favoravel", "classe": "favoravel"})
        else:
            apetite.update({"label": "Neutro", "classe": "neutro"})
    return {"itens": itens, "apetite": apetite}


def amplitude_mercado(data_semana=None):
    """Amplitude dos ETFs monitorados (exclui o benchmark BOVA11)."""
    with conectar() as conn:
        df = pd.read_sql_query(
            "SELECT ticker, data, fechamento, volume FROM precos WHERE ticker != ? ORDER BY ticker, data",
            conn, params=(BENCHMARK,), parse_dates=["data"],
        )
    if df.empty:
        return None
    if data_semana:
        df = df[df["data"] <= pd.Timestamp(data_semana)]
    n_analisados = 0
    n_200 = 0
    acima200 = 0
    acima50 = 0
    avancam = 0
    caem = 0
    novos_altos = 0
    novos_baixos = 0
    vol_alta_total = 0.0
    vol_queda_total = 0.0
    for _ticker, g in df.groupby("ticker"):
        g = g.sort_values("data")
        close = g["fechamento"].astype(float).reset_index(drop=True)
        vol = g["volume"].astype(float).reset_index(drop=True)
        if len(close) < 60:
            continue
        n_analisados += 1
        ultimo = close.iloc[-1]
        if len(close) >= 200:
            n_200 += 1
            if ultimo > close.rolling(200).mean().iloc[-1]:
                acima200 += 1
        if len(close) >= 50 and ultimo > close.rolling(50).mean().iloc[-1]:
            acima50 += 1
        if len(close) >= 6:
            var_sem = ultimo / close.iloc[-6] - 1.0
            if var_sem > 0:
                avancam += 1
            elif var_sem < 0:
                caem += 1
        janela = close.tail(252)
        if ultimo >= janela.max():
            novos_altos += 1
        if ultimo <= janela.min():
            novos_baixos += 1
        ultimos5 = g.tail(5).copy()
        ultimos5["ant"] = g["fechamento"].astype(float).shift(1).loc[ultimos5.index]
        ultimos5["vol_fin"] = ultimos5["volume"].astype(float) * ultimos5["fechamento"].astype(float)
        vol_alta_total += float(ultimos5.loc[ultimos5["fechamento"] > ultimos5["ant"], "vol_fin"].sum())
        vol_queda_total += float(ultimos5.loc[ultimos5["fechamento"] < ultimos5["ant"], "vol_fin"].sum())
    total_vol = vol_alta_total + vol_queda_total
    return {
        "n": n_analisados,
        "pct_acima_200": round(acima200 / n_200 * 100.0, 1) if n_200 else None,
        "pct_acima_50": round(acima50 / n_analisados * 100.0, 1) if n_analisados else None,
        "avancam": avancam,
        "caem": caem,
        "novos_altos": novos_altos,
        "novos_baixos": novos_baixos,
        "vol_dias_alta_pct": round(vol_alta_total / total_vol * 100.0, 1) if total_vol > 0 else None,
    }
