"""Relatorio de fluxo de ETFs do Brasil.

Gera um HTML estilizado (e um PDF, se o Chromium do Playwright estiver
instalado) mostrando: onde o dinheiro esta entrando por TEMA e, dentro de cada
tema, cada ETF discriminado por fluxo.
"""

import base64
from datetime import datetime
from pathlib import Path

import pandas as pd

from banco import conectar, criar_tabelas
from historico import carregar as carregar_historico
from metricas import carregar_precos
from tema import calcular_scores_por_tema

BASE_DIR = Path(__file__).resolve().parent
SAIDAS_DIR = BASE_DIR / "saidas"


def retorno_semanal(ticker, data_semana):
    try:
        df = carregar_precos(ticker)
    except ValueError:
        return None
    semanal = df["fechamento"].resample("W-FRI").last().dropna()
    alvo = pd.Timestamp(data_semana)
    if alvo not in semanal.index:
        return None
    idx = semanal.index.get_loc(alvo)
    if idx == 0:
        return None
    anterior = semanal.iloc[idx - 1]
    atual = semanal.iloc[idx]
    if anterior in (0, None):
        return None
    return (float(atual) / float(anterior) - 1.0) * 100.0


def _gauge(temas):
    fortes = sum(1 for t in temas if t["score"] >= 60)
    if fortes >= 6:
        return "Verde", "verde", fortes
    if fortes >= 4:
        return "Amarelo", "amarelo", fortes
    return "Vermelho", "vermelho", fortes


def _fluxo_classe(fluxo):
    if fluxo == "Entrando (forte)" or fluxo == "Entrando":
        return "fluxo-entrando"
    if fluxo == "Saindo":
        return "fluxo-saindo"
    return "fluxo-neutro"


CSS = """
  :root{--fundo:#0e1116;--card:#161b22;--borda:#2a3140;--texto:#e6e9ef;--cinza:#9aa4b2;
    --verde:#3fb950;--vermelho:#f85149;--amarelo:#d29922;--azul:#58a6ff}
  *{box-sizing:border-box}
  body{background:var(--fundo);color:var(--texto);font-family:'Segoe UI',system-ui,sans-serif;margin:0;padding:28px}
  h1{font-size:26px;margin:0 0 4px}
  .sub{color:var(--cinza);margin-bottom:20px;font-size:13px}
  .header-div{height:2px;background:linear-gradient(90deg,var(--azul),var(--verde));margin-bottom:20px}
  .cards{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:24px}
  .card{background:var(--card);border:1px solid var(--borda);border-radius:10px;padding:14px}
  .card .lbl{font-size:11px;color:var(--cinza);text-transform:uppercase;letter-spacing:.4px}
  .card .val{font-size:26px;font-weight:700;margin-top:4px}
  .verde{color:var(--verde)} .amarelo{color:var(--amarelo)} .vermelho{color:var(--vermelho)}
  h2{font-size:17px;margin:26px 0 10px;border-left:3px solid var(--azul);padding-left:9px}
  table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--borda);border-radius:10px;overflow:hidden;font-size:12.5px}
  th{background:#1c2330;color:var(--cinza);text-align:left;padding:8px 10px;font-size:11px;text-transform:uppercase;letter-spacing:.3px}
  td{padding:8px 10px;border-top:1px solid var(--borda)}
  .num{text-align:right;font-variant-numeric:tabular-nums}
  .bar{height:8px;border-radius:5px;background:#232a36;position:relative}
  .fill{height:8px;border-radius:5px}
  .fill.g{background:var(--verde)} .fill.y{background:var(--amarelo)} .fill.r{background:var(--vermelho)}
  .qb{padding:2px 8px;border-radius:20px;font-size:11px;font-weight:600}
  .q-leading{background:#12261a;color:var(--verde)} .q-improving{background:#1c2112;color:var(--amarelo)}
  .q-weakening{background:#2a1a1c;color:#f0883e} .q-lagging{background:#251a1a;color:var(--vermelho)}
  .fluxo-entrando{color:var(--verde);font-weight:600} .fluxo-saindo{color:var(--vermelho);font-weight:600} .fluxo-neutro{color:var(--cinza)}
  .conf{border-radius:20px;padding:2px 8px;font-size:11px}
  .conf-ampla{background:#12261a;color:var(--verde)} .conf-parcial{background:#1c2112;color:var(--amarelo)} .conf-fraca{background:#251a1a;color:var(--vermelho)}
  .tema-titulo{margin-top:14px;margin-bottom:4px;font-weight:700;font-size:14px}
  .flags{color:var(--amarelo);font-size:10.5px}
  .foot{margin-top:26px;font-size:11px;color:var(--cinza);border-top:1px solid var(--borda);padding-top:10px}
  .resumo{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-bottom:8px}
  .resumo h2{border-left-color:var(--verde)}
  .resumo .saindo h2{border-left-color:var(--vermelho)}
  li{margin-bottom:5px}
  .bloco{padding:2px 6px;border-radius:5px;font-size:10.5px}
  .b-entrando{background:#12261a;color:var(--verde)} .b-saindo{background:#251a1a;color:var(--vermelho)}
  .tl th,.tl td{border:1px solid var(--borda)}
  .tl .s{text-align:right;font-variant-numeric:tabular-nums;padding:6px 8px;min-width:38px}
  .tl .top{background:#12261a;font-weight:700}
  .tl .sem{color:#39404e}
"""


def _linha_do_tempo_html():
    """Grade dos ETFs que entraram no Top 3 nas ultimas semanas."""
    df = carregar_historico()
    if df is None or df.empty:
        return ""

    df = df.copy()
    df["data_semana"] = pd.to_datetime(df["data_semana"])
    semanas = sorted(df["data_semana"].dt.normalize().unique())[-6:]
    rotulos = [s.strftime("%d/%m") for s in semanas]

    por_semana = {}
    top_por_semana = {}
    for s in semanas:
        sub = df[df["data_semana"].dt.normalize() == s].sort_values("score", ascending=False)
        por_semana[s] = {
            r.ticker: (i, float(r.score)) for i, r in enumerate(sub.itertuples())
        }
        top_por_semana[s] = set(sub["ticker"].iloc[:3]) if not sub.empty else set()

    tickers_top = sorted({t for conjunto in top_por_semana.values() for t in conjunto})
    if not tickers_top:
        return ""

    def _tema(ticker):
        tema = df[df["ticker"] == ticker]["tema"]
        return tema.iloc[0] if not tema.empty else "Outro"

    def _celula(score, pos, s, ticker):
        if pos is None:
            return "<td class='tl s sem'>—</td>"
        cor = "var(--verde)" if score >= 60 else ("var(--amarelo)" if score >= 40 else "var(--vermelho)")
        cls = "top" if pos < 3 else ""
        return f"<td class='tl s {cls}' style='color:{cor}'>{score:.0f}</td>"

    linhas = []
    for ticker in tickers_top:
        ocorrencias = sum(1 for s in semanas if ticker in top_por_semana[s])
        cels = []
        for s in semanas:
            info = por_semana[s].get(ticker)
            cels.append(_celula(info[1] if info else None, info[0] if info else None, s, ticker))
        linhas.append(
            f"<tr><td style='font-weight:700'>{ticker}</td><td>{_tema(ticker)}</td>"
            f"{''.join(cels)}<td class='num'>{ocorrencias}/{len(semanas)}</td></tr>"
        )

    # ordena por numero de ocorrencias (desc) extraido da coluna Top
    def _n_top(linha):
        return int(linha.rsplit("<td class='num'>", 1)[1].split("/")[0])
    linhas.sort(key=_n_top, reverse=True)

    return (
        "<h2>🌐 Linha do tempo — ETFs que mais se destacaram</h2>"
        "<p style='font-size:12px;color:var(--cinza)'>Score semanal dos ETFs que "
        "entraram no Top 3 em uma das últimas semanas. Fundo verde-escuro = estava entre "
        "os 3 melhores daquela semana. Coluna Top = em quantas semanas entrou no pódio.</p>"
        "<table class='tl'><thead><tr><th>ETF</th><th>Tema</th>"
        + "".join(f"<th class='num'>{r}</th>" for r in rotulos)
        + "<th class='num'>Top</th></tr></thead><tbody>"
        + "".join(linhas)
        + "</tbody></table>"
    )


def _html(temas, data_semana):
    gauge_nome, gauge_classe, fortes = _gauge(temas)
    entrando = sorted([t for t in temas if t["cf"] >= 15], key=lambda t: t["cf"], reverse=True)
    saindo = sorted([t for t in temas if t["cf"] <= 8], key=lambda t: t["cf"])[:5]
    n_entrando = len(entrando)
    n_saindo = len(saindo)

    def tema_rows(t, dados):
        linhas = []
        for etf in dados["tickers"]:
            ret = retorno_semanal(etf["ticker"], data_semana)
            ret_fmt = f"{ret:+.1f}%" if ret is not None else "N/D"
            ret_cls = "verde" if (ret or 0) > 0 else ("vermelho" if (ret or 0) < 0 else "")
            flags = " · ".join(etf.get("flags", [])) or "—"
            linhas.append(
                f"<tr><td style='font-weight:700'>{etf['ticker']}</td>"
                f"<td class='num {ret_cls}'>{ret_fmt}</td>"
                f"<td class='num'><span class='fluxo-{_fluxo_classe(etf.get('fluxo','Neutro'))}'>{etf.get('cf',0):.1f}</span></td>"
                f"<td class='num'>{etf.get('trend',0):.1f}</td>"
                f"<td class='num'>{etf.get('mom',0):.1f}</td>"
                f"<td class='num'>{etf.get('score',0):.1f}</td>"
                f"<td>{_fluxo_badge(etf.get('fluxo','Neutro'))}</td>"
                f"<td class='num'>{etf.get('volume_relative',0):.1f}x</td>"
                f"<td class='num'>{etf.get('UDVR',0):.1f} | {etf.get('DDVR',0):.1f}</td>"
                f"<td class='flags'>{flags}</td></tr>"
            )
        return "\n".join(linhas)

    temas_html = []
    for t in temas:
        conf = t["confirmacao"]
        conf_cls = f"conf-{conf.lower()}"
        bar_cls = "g" if t["score"] >= 60 else ("y" if t["score"] >= 40 else "r")
        tickers_html = tema_rows(t, t)
        temas_html.append(
            f"<div class='tema-titulo'>{t['tema']} "
            f"<span class='qb q-{t['quadrante'].lower()}'>{t['quadrante']}</span></div>"
            f"<table><thead><tr><th>ETF</th><th class='num'>Ret.Sem</th><th class='num'>CF</th>"
            f"<th class='num'>Trend</th><th class='num'>Mom</th><th class='num'>Score</th>"
            f"<th>Fluxo</th><th class='num'>Vol.Rel</th><th class='num'>UDVR|DDVR</th><th>Sinais</th></tr></thead>"
            f"<tbody>{tickers_html}</tbody></table>"
        )

    entrando_items = "".join(
        f"<li><b>{t['tema']}</b> — CF {t['cf']:.0f}, score {t['score']:.0f}, "
        f"volume {t['volume_relative']:.1f}x, confirmação {t['confirmacao'].lower()}</li>"
        for t in entrando[:5]
    ) or "<li>Nenhum tema com entrada clara esta semana.</li>"

    saindo_items = "".join(
        f"<li><b>{t['tema']}</b> — CF {t['cf']:.0f}, score {t['score']:.0f}</li>"
        for t in saindo
    ) or "<li>Nenhum tema com saída marcante.</li>"

    linha_tempo = _linha_do_tempo_html()

    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Fluxo de ETFs — Brasil</title><style>{CSS}</style></head><body>
<h1>Fluxo de ETFs — Brasil</h1>
<div class="sub">Onde o dinheiro está entrando · Semana {data_semana}</div>
<div class="header-div"></div>
<div class="cards">
  <div class="card"><div class="lbl">Market Flow Gauge</div>
    <div class="val {gauge_classe}">{gauge_nome}</div>
    <div style="font-size:11px;color:var(--cinza)">{fortes} de {len(temas)} temas com score ≥ 60</div></div>
  <div class="card"><div class="lbl">Temas monitorados</div><div class="val">{len(temas)}</div>
    <div style="font-size:11px;color:var(--cinza)">fundos de índice B3</div></div>
  <div class="card"><div class="lbl">Temas com fluxo entrando</div><div class="val verde">{n_entrando}</div>
    <div style="font-size:11px;color:var(--cinza)">CF ≥ 15</div></div>
  <div class="card"><div class="lbl">Temas com fluxo saindo</div><div class="val vermelho">{n_saindo}</div>
    <div style="font-size:11px;color:var(--cinza)">CF ≤ 8</div></div>
</div>

<h2>Leitura rápida</h2>
<div class="resumo">
  <div><h2 style="margin-top:6px">📈 Onde o dinheiro está entrando</h2>
    <ul>{entrando_items}</ul></div>
  <div class="saindo"><h2 style="margin-top:6px">📉 Onde o dinheiro está saindo</h2>
    <ul>{saindo_items}</ul></div>
</div>

<h2>Ranking por tema</h2>
<table>
<thead><tr><th>#</th><th>Tema</th><th class="num">Score</th><th class="num">CF</th>
<th class="num">Trend</th><th class="num">Mom</th><th>Quadrante</th><th>Confirmação</th><th>Vol.Rel</th></tr></thead>
<tbody>{''.join(
  f"<tr><td class='num' style='color:var(--cinza)'>{i}</td><td style='font-weight:600'>{t['tema']}</td>"
  f"<td class='num'>{t['score']:.1f}</td><td class='num' style='color:var(--{'verde' if t['cf']>=15 else 'vermelho' if t['cf']<=8 else 'texto'})'>{t['cf']:.1f}</td>"
  f"<td class='num'>{t['trend']:.1f}</td><td class='num'>{t['mom']:.1f}</td>"
  f"<td><span class='qb q-{t['quadrante'].lower()}'>{t['quadrante']}</span></td>"
  f"<td><span class='conf {t['confirmacao'].lower() and 'conf-'+t['confirmacao'].lower()}'>{t['confirmacao']} ({t['n_entrando']}/{t['n_etfs']})</span></td>"
  f"<td class='num'>{t['volume_relative']:.1f}x</td></tr>"
  for i, t in enumerate(temas, 1))}</tbody></table>

<h2>Detalhe por tema — cada ETF discriminado</h2>
<p style="font-size:12px;color:var(--cinza)">CF = Capital Flow (0-40): mais alto = mais dinheiro entrando no fundo.
UDVR/DDVR = volume médio em dias de alta / baixa vs média 30 dias (&gt;1.5x indica acumulação/distribuição).</p>
{''.join(temas_html)}

{linha_tempo}

<div class="foot">Relatório educacional — não constitui recomendação de investimento.
Dados podem conter atrasos, falhas de fonte ou histórico insuficiente.</div>
</body></html>"""


def _fluxo_badge(fluxo):
    if fluxo == "Entrando (forte)":
        return "<span class='bloco b-entrando'>Entrando forte</span>"
    if fluxo == "Entrando":
        return "<span class='bloco b-entrando'>Entrando</span>"
    if fluxo == "Saindo":
        return "<span class='bloco b-saindo'>Saindo</span>"
    return "Neutro"


def gerar_relatorio():
    criar_tabelas()
    temas = calcular_scores_por_tema()
    if not temas:
        raise ValueError("nenhum tema com score; rode a coleta e os scores antes")

    data_semana = temas[0]["data_semana"]
    html = _html(temas, data_semana)

    data_nome = datetime.strptime(data_semana, "%Y-%m-%d").strftime("%Y%m%d")
    SAIDAS_DIR.mkdir(parents=True, exist_ok=True)
    caminho_html = SAIDAS_DIR / f"fluxo_etfs_{data_nome}.html"
    caminho_html.write_text(html, encoding="utf-8")
    print(f"HTML gerado: {caminho_html}")

    caminho_pdf = None
    try:
        from playwright.sync_api import sync_playwright

        caminho_pdf = SAIDAS_DIR / f"fluxo_etfs_{data_nome}.pdf"
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.set_content(html, wait_until="load")
            page.pdf(path=str(caminho_pdf), format="A4", print_background=True)
            browser.close()
        print(f"PDF gerado: {caminho_pdf}")
    except Exception as erro:
        print(f"PDF nao gerado (chromium do playwright ausente?): {erro}")

    resumo = "\n".join(
        [
            f"Fluxo de ETFs — Semana {data_semana}",
            f"{len(temas)} temas monitorados.",
            f"Entrando: {', '.join(t['tema'] for t in sorted([t for t in temas if t['cf']>=15], key=lambda t:t['cf'], reverse=True)[:5])}.",
            f"Saindo: {', '.join(t['tema'] for t in sorted([t for t in temas if t['cf']<=8], key=lambda t:t['cf'])[:3])}.",
        ]
    )
    return caminho_html, caminho_pdf, resumo


if __name__ == "__main__":
    html, pdf, resumo = gerar_relatorio()
    print()
    print(resumo)