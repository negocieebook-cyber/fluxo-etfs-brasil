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


def _regime():
    from metricas import calcular_metricas_diarias
    diario = calcular_metricas_diarias("BOVA11").dropna(subset=["sma200", "sma200_slope"])
    if diario.empty:
        return {"favoravel": False, "texto": "REGIME INDEFINIDO - BOVA11 sem historico para a media de 200 dias"}
    u = diario.iloc[-1]
    fech = float(u["fechamento"]); media = float(u["sma200"]); dist = (fech / media - 1) * 100
    favoravel = fech > media
    if favoravel:
        texto = f"REGIME FAVORAVEL - BOVA11 {fech:.2f} acima da media de 200 dias ({media:.2f}; {dist:+.2f}%)"
    else:
        texto = f"REGIME DEFENSIVO - BOVA11 {fech:.2f} abaixo da media de 200 dias ({media:.2f}; {dist:+.2f}%): sem novos longs, so watchlist"
    return {"favoravel": favoravel, "texto": texto}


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


def _grafico_evolucao_html():
    """Grafico de linhas SVG: evolucao do score por ETF ao longo do ano.

    Mostra as semanas do ano da ultima semana registrada (acumula no CSV, que
    guarda historicos anteriores para consulta). ETFs = os que ja entraram no
    Top 3. Cor da linha = ganhando forca (verde) / perdendo forca (vermelho) /
    estavel (amarelo).
    """
    df = carregar_historico()
    if df is None or df.empty:
        return ""

    df = df.copy()
    df["data_semana"] = pd.to_datetime(df["data_semana"])
    todas = sorted(df["data_semana"].dt.normalize().unique())
    ano = todas[-1].year
    semanas = sorted({s for s in todas if s.year == ano})
    if len(semanas) < 1:
        semanas = todas[-26:]

    # ETFs que ja entraram no Top 3 em alguma semana do ano (para nao poluir)
    top_por_semana = {}
    for s in semanas:
        sub = df[df["data_semana"].dt.normalize() == s].sort_values("score", ascending=False)
        top_por_semana[s] = set(sub["ticker"].iloc[:3]) if not sub.empty else set()
    tickers = sorted({t for conjunto in top_por_semana.values() for t in conjunto})[:10]
    if not tickers:
        return ""

    def _tema(ticker):
        tema = df[df["ticker"] == ticker]["tema"]
        return tema.iloc[0] if not tema.empty else "Outro"

    def _serie(ticker):
        sub = df[df["ticker"] == ticker]
        pontos = []
        for s in semanas:
            reg = sub[sub["data_semana"].dt.normalize() == s]
            if not reg.empty:
                pontos.append((s, float(reg["score"].iloc[0])))
        return pontos

    def _tendencia(pontos):
        """Compara as ultimas 3 semanas com as 3 anteriores (estavel p/ poucos dados)."""
        if len(pontos) < 2:
            return "estavel", 0.0
        if len(pontos) >= 6:
            recente = sum(p for _, p in pontos[-3:]) / 3
            anterior = sum(p for _, p in pontos[-6:-3]) / 3
            delta = recente - anterior
        else:
            delta = pontos[-1][1] - pontos[0][1]
        if delta >= 3:
            return "sobe", delta
        if delta <= -3:
            return "desce", delta
        return "estavel", delta

    # geometria do SVG (proporcao 16:7)
    W, H = 920, 380
    L, R, T, B = 54, 18, 20, 46
    pw, ph = W - L - R, H - T - B
    y_max = 100.0

    def px(i):
        return L + (pw * i) / (len(semanas) - 1) if len(semanas) > 1 else L + pw / 2

    def py(score):
        return T + ph * (1 - score / y_max)

    constr = []
    for nivel in range(0, 101, 25):
        constr.append(
            f"<line x1='{L}' y1='{py(nivel):.1f}' x2='{L + pw}' y2='{py(nivel):.1f}' "
            f"stroke='#2a3140' stroke-width='1'/>"
            f"<text x='{L - 8}' y='{py(nivel) + 3:.1f}' text-anchor='end' "
            f"fill='#9aa4b2' font-size='11'>{nivel}</text>"
        )

    xlabels = ""
    if len(semanas) <= 16:
        passo = 1
    elif len(semanas) <= 30:
        passo = 2
    else:
        passo = 4
    for i, s in enumerate(semanas):
        if i % passo != 0 and i != len(semanas) - 1:
            continue
        xlabels += (
            f"<text x='{px(i):.1f}' y='{H - 22}' text-anchor='middle' "
            f"fill='#9aa4b2' font-size='10.5'>{s.strftime('%d/%m')}</text>"
        )

    linhas_svg = []
    legenda = []
    for ticker in tickers:
        pontos = _serie(ticker)
        if not pontos:
            continue
        tend, delta = _tendencia(pontos)
        cor = {"sobe": "#3fb950", "desce": "#f85149", "estavel": "#d29922"}[tend]
        coords = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, (_, v) in enumerate(pontos) if _ in semanas)
        if len(pontos) >= 2:
            linhas_svg.append(
                f"<polyline points='{coords}' fill='none' stroke='{cor}' stroke-width='2.5' "
                f"stroke-linejoin='round' stroke-linecap='round'/>"
            )
        ult_x, ult_y = px(pontos[-1][0] and semanas.index(pontos[-1][0])), py(pontos[-1][1])
        linhas_svg.append(
            f"<circle cx='{ult_x:.1f}' cy='{ult_y:.1f}' r='4' fill='{cor}' "
            f"stroke='#0e1116' stroke-width='1.5'/>"
        )
        seta = "▲" if tend == "sobe" else ("▼" if tend == "desce" else "◆")
        legenda.append(
            f"<li><span style='display:inline-block;width:10px;height:10px;border-radius:2px;"
            f"background:{cor};margin-right:7px;vertical-align:middle'></span>"
            f"<b>{ticker}</b> <span style='color:var(--cinza)'>{_tema(ticker)}</span>"
            f" — score <b>{pontos[-1][1]:.0f}</b> "
            f"{seta} {abs(delta):.0f} pts"
            f"<span style='color:var(--cinza);font-size:11px'> · {len(pontos)} sem</span></li>"
        )

    svg = (
        f"<div style='background:var(--card);border:1px solid var(--borda);border-radius:10px;padding:12px'>"
        f"<svg viewBox='0 0 {W} {H}' width='100%' style='display:block'>"
        + "".join(constr) + "" + xlabels + "".join(linhas_svg)
        + f"</svg></div>"
    )

    return (
        "<h2>📈 Evolução — quem está subindo e quem perde força</h2>"
        f"<p style='font-size:12px;color:var(--cinza)'>Score semanal dos ETFs que já "
        f"lideraram neste ano ({ano}). Verde = ganhando força · vermelho = perdendo força "
        f"· amarelo = estável. O histórico completo é acumulado no repositório a cada "
        f"sábado e permanece para consulta (anos anteriores não são apagados).</p>"
        + svg
        + f"<ul style='list-style:none;padding:0;margin:12px 0 0;columns:2;column-gap:24px'>{''.join(legenda)}</ul>"
    )


def _camada_amplitude_html(data_semana):
    """Camada 4: amplitude dos ETFs monitorados + apetite a risco (dado Yahoo)."""
    try:
        from camadas import amplitude_mercado, painel_macro
        amp = amplitude_mercado(data_semana)
        macro = painel_macro()
    except Exception as erro:
        print(f"camada amplitude/macro indisponivel: {erro}")
        return ""
    partes = ["<h2>Camada 4 — Amplitude dos ETFs e apetite a risco</h2>"]
    if amp:
        partes.append(
            "<p style='font-size:12px;color:var(--cinza)'>Amplitude dos "
            f"{amp['n']} ETFs monitorados (sem o BOVA11): quantos estão acima das médias, "
            "sobem x caem na semana, novos altos x novos baixos em 52 semanas e onde o volume rolou.</p>"
            "<div class='cards'>"
            f"<div class='card'><div class='lbl'>Acima da média de 200 dias</div><div class='val'>{amp['pct_acima_200']}%</div></div>"
            f"<div class='card'><div class='lbl'>Acima da média de 50 dias</div><div class='val'>{amp['pct_acima_50']}%</div></div>"
            f"<div class='card'><div class='lbl'>Sobem x caem na semana</div><div class='val'>{amp['avancam']} x {amp['caem']}</div></div>"
            f"<div class='card'><div class='lbl'>Novos altos x baixos (52 sem)</div><div class='val'>{amp['novos_altos']} x {amp['novos_baixos']}</div></div>"
            f"<div class='card'><div class='lbl'>Volume em dias de alta</div><div class='val'>{amp['vol_dias_alta_pct']}%</div></div>"
            "</div>"
        )
    if macro and macro.get("itens"):
        a = macro["apetite"]
        cor = {"favoravel": ("#2e7d5b", "#eaf5ee", "#1b5e20"), "defensivo": ("#b23b2e", "#fbeceb", "#9e3b2e")}.get(a["classe"], ("#b58a2e", "#fdf6e3", "#7a5a12"))
        partes.append(
            f"<div style='margin:8px 0;padding:8px 12px;border-radius:8px;font-weight:600;border:1px solid {cor[0]};background:{cor[1]};color:{cor[2]};'>"
            f"Apetite a risco: {a['label']} &nbsp;·&nbsp; {a['regra']}</div>"
            "<table><thead><tr><th>Indicador</th><th>O que mede</th><th class='num'>Último</th><th class='num'>Δ 5 sessões</th><th class='num'>Δ 20 sessões</th></tr></thead><tbody>"
        )
        for m in macro["itens"]:
            v5 = f"{m['var_5d']:+.2f}%" if m["var_5d"] is not None else "n/d"
            v20 = f"{m['var_20d']:+.2f}%" if m["var_20d"] is not None else "n/d"
            partes.append(
                f"<tr><td style='font-weight:700'>{m['nome']}</td><td style='font-size:9.5px'>{m['descricao']}</td>"
                f"<td class='num'>{m['valor']:.2f}</td><td class='num'>{v5}</td><td class='num'>{v20}</td></tr>"
            )
        partes.append("</tbody></table><p style='font-size:11px;color:var(--cinza)'>Série de fechamento Yahoo Finance. Contexto de regime, não sinal de compra.</p>")
    return "".join(partes)


def _html(temas, data_semana):
    gauge_nome, gauge_classe, fortes = _gauge(temas)
    regime = _regime()
    todos_etfs = [etf for t in temas for etf in t["tickers"]]
    entrando = sorted([e for e in todos_etfs if e.get("fluxo", "").startswith("Entrando")], key=lambda e: e["cf"], reverse=True)
    saindo = sorted([e for e in todos_etfs if e.get("fluxo") == "Saindo"], key=lambda e: e["cf"])[:5]
    watchlist = sorted([e for e in todos_etfs if e.get("acima_200") and e["score"] >= 60], key=lambda e: e["score"], reverse=True)[:5]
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
                f"<td class='num'>{etf.get('UDVR',0):.0f}% | {etf.get('DDVR',0):.0f}%</td>"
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
            f"<th>Fluxo</th><th class='num'>Vol.Rel</th><th class='num'>UDVR % | DDVR %</th><th>Sinais</th></tr></thead>"
            f"<tbody>{tickers_html}</tbody></table>"
        )

    entrando_items = "".join(
        f"<li><b>{e['ticker']}</b> ({e['tema']}) - CF {e['cf']:.1f}, score {e['score']:.1f}, "
        f"volume {e['volume_relative']:.2f}x, {e['fluxo'].lower()}</li>"
        for e in entrando[:8]
    ) or "<li>Nenhum ETF passou nos tres criterios (CF, score e acima da 200) esta semana.</li>"

    saindo_items = "".join(
        f"<li><b>{e['ticker']}</b> ({e['tema']}) - CF {e['cf']:.1f}, score {e['score']:.1f}</li>"
        for e in saindo
    ) or "<li>Nenhum ETF com CF <= 8 esta semana.</li>"

    watch_items = ", ".join(f"{e['ticker']} ({e['score']:.0f})" for e in watchlist)
    watch_html = ""
    if watch_items and not regime["favoravel"]:
        watch_html = f"<p class='sub' style='margin-top:6px'><b>Watchlist (for&ccedil;a relativa sem sinal de compra em regime defensivo):</b> {watch_items}. S&oacute; viram sinal quando o BOVA11 voltar a fechar acima da m&eacute;dia de 200 dias.</p>"

    linha_tempo = _grafico_evolucao_html()
    camada_html = _camada_amplitude_html(data_semana)

    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Fluxo de ETFs — Brasil</title><style>{CSS}</style></head><body>
<h1>Fluxo de ETFs - Brasil</h1>
<div class="sub">Press&atilde;o de volume e pre&ccedil;o (proxy) &mdash; Semana {data_semana}</div>
<div class="header-div"></div>
<div style="margin:8px 0 14px;padding:10px 14px;border-radius:8px;font-weight:600;border:1px solid {'#2e7d5b' if regime['favoravel'] else '#b23b2e'};background:{'#eaf5ee' if regime['favoravel'] else '#fbeceb'};color:{'#1b5e20' if regime['favoravel'] else '#9e3b2e'};">
  {regime['texto']}{'' if regime['favoravel'] else ' &nbsp;|&nbsp; Os sinais abaixo s&atilde;o watchlist: n&atilde;o s&atilde;o ordem de compra.'}
</div>
<div class="cards">
  <div class="card"><div class="lbl">Market Flow Gauge</div>
    <div class="val {gauge_classe}">{gauge_nome}</div>
    <div style="font-size:11px;color:var(--cinza)">{fortes} de {len(temas)} temas com score ≥ 60</div></div>
  <div class="card"><div class="lbl">Temas monitorados</div><div class="val">{len(temas)}</div>
    <div style="font-size:11px;color:var(--cinza)">fundos de índice B3</div></div>
  <div class="card"><div class="lbl">Temas com press&atilde;o compradora (proxy)</div><div class="val verde">{n_entrando}</div>
    <div style="font-size:11px;color:var(--cinza)">CF ≥ 15</div></div>
  <div class="card"><div class="lbl">Temas com press&atilde;o vendedora (proxy)</div><div class="val vermelho">{n_saindo}</div>
    <div style="font-size:11px;color:var(--cinza)">CF ≤ 8</div></div>
</div>

<h2>Leitura rápida</h2>
<div class="resumo">
  <div><h2 style="margin-top:6px">ETFs com press&atilde;o compradora (proxy)</h2>
    <ul>{entrando_items}</ul></div>
  <div class="saindo"><h2 style="margin-top:6px">ETFs com press&atilde;o vendedora</h2>
    <ul>{saindo_items}</ul></div>
</div>
{watch_html}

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
<p style="font-size:12px;color:var(--cinza)">CF (0-40) &eacute; um <b>proxy de press&atilde;o de volume e pre&ccedil;o</b>: volume relativo da semana ponderado pelo retorno contra o BOVA11. N&atilde;o &eacute; fluxo institucional nem capta&ccedil;&atilde;o/resgate de cotas. UDVR/DDVR = % do volume financeiro da semana em dias de alta/baixa (r&eacute;gua TTI: 61-68% leve; 80-83% padr&atilde;o; 83-89% confirmada; &le;41% tape contra; queda &ge;67% distribui&ccedil;&atilde;o confirmada). Sinal "Entrando" exige CF &ge; 15, score &ge; 60, pre&ccedil;o acima da m&eacute;dia de 200 dias E BOVA11 acima da m&eacute;dia de 200 dias (regime).</p>
{''.join(temas_html)}

{camada_html}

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

    regime = _regime()
    todos_etfs = [etf for t in temas for etf in t["tickers"]]
    entrando_etfs = sorted([e for e in todos_etfs if e.get("fluxo", "").startswith("Entrando")], key=lambda e: e["cf"], reverse=True)
    saindo_etfs = sorted([e for e in todos_etfs if e.get("fluxo") == "Saindo"], key=lambda e: e["cf"])[:5]
    watch_etfs = sorted([e for e in todos_etfs if e.get("acima_200") and e["score"] >= 60], key=lambda e: e["score"], reverse=True)[:5]
    linhas = [
        regime["texto"],
        f"Fluxo de ETFs - Semana {data_semana} (proxy de volume e preco)",
        f"{len(temas)} temas monitorados; {len(todos_etfs)} ETFs com score.",
        f"Entrando (CF>=15 + score>=60 + acima da 200 + regime): {', '.join(e['ticker'] for e in entrando_etfs[:8]) or 'nenhum ETF passou nos tres criterios e no regime'}.",
        f"Saindo (CF<=8): {', '.join(e['ticker'] for e in saindo_etfs) or 'nenhum'}.",
    ]
    if watch_etfs and not regime["favoravel"]:
        linhas.append("Watchlist (sem sinal de compra em regime defensivo): " + ", ".join(f"{e['ticker']} ({e['score']:.0f})" for e in watch_etfs) + ".")
    try:
        from camadas import amplitude_mercado, painel_macro
        amp = amplitude_mercado(data_semana)
        if amp:
            linhas.append(
                f"Amplitude dos ETFs ({amp['n']}): {amp['pct_acima_200']}% acima da 200 dias; "
                f"{amp['avancam']} sobem x {amp['caem']} caem; {amp['novos_altos']} novos altos x {amp['novos_baixos']} novos baixos; "
                f"{amp['vol_dias_alta_pct']}% do volume em dias de alta."
            )
        macro = painel_macro()
        vix = next((i for i in macro.get("itens", []) if i["simbolo"] == "^VIX"), None)
        if vix:
            linhas.append(f"Apetite a risco: {macro['apetite']['label']} (VIX {vix['valor']:.2f}; {vix['var_20d']:+.1f}% em 20 dias).")
    except Exception as erro:
        print(f"resumo amplitude/macro indisponivel: {erro}")
    resumo = "\n".join(linhas)
    return caminho_html, caminho_pdf, resumo


if __name__ == "__main__":
    html, pdf, resumo = gerar_relatorio()
    print()
    print(resumo)