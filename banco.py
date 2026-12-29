import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "dados" / "fluxo_etfs.db"


def conectar():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(DB_PATH)


def criar_tabelas():
    with conectar() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS precos (
                ticker TEXT NOT NULL,
                data TEXT NOT NULL,
                abertura REAL,
                maxima REAL,
                minima REAL,
                fechamento REAL,
                volume INTEGER,
                fonte TEXT,
                PRIMARY KEY (ticker, data)
            )
            """
        )
        _garantir_coluna(conn, "precos", "fonte", "TEXT")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS scores (
                ticker TEXT NOT NULL,
                data_semana TEXT NOT NULL,
                score REAL,
                cf REAL,
                trend REAL,
                mom REAL,
                rs_ratio REAL,
                rs_momentum REAL,
                volume_relative REAL,
                UDVR REAL,
                DDVR REAL,
                up_day_vol_pct REAL,
                fechamento REAL,
                sma200 REAL,
                rsi14 REAL,
                acima_200 INTEGER,
                PRIMARY KEY (ticker, data_semana)
            )
            """
        )
        for coluna, tipo in (
            ("UDVR", "REAL"),
            ("DDVR", "REAL"),
            ("up_day_vol_pct", "REAL"),
            ("fechamento", "REAL"),
            ("sma200", "REAL"),
            ("rsi14", "REAL"),
            ("acima_200", "INTEGER"),
        ):
            _garantir_coluna(conn, "scores", coluna, tipo)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS macro (
                simbolo TEXT PRIMARY KEY,
                nome TEXT,
                data TEXT,
                valor REAL,
                var_5d REAL,
                var_20d REAL,
                atualizado_em TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS scores_tema (
                tema TEXT NOT NULL,
                data_semana TEXT NOT NULL,
                score REAL,
                cf REAL,
                trend REAL,
                mom REAL,
                rs_ratio REAL,
                rs_momentum REAL,
                volume_relative REAL,
                PRIMARY KEY (tema, data_semana)
            )
            """
        )


def _garantir_coluna(conn, tabela, coluna, tipo):
    colunas = {linha[1] for linha in conn.execute(f"PRAGMA table_info({tabela})").fetchall()}
    if coluna not in colunas:
        conn.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")


def salvar_precos(ticker, linhas, fonte=None):
    with conectar() as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO precos (
                ticker, data, abertura, maxima, minima, fechamento, volume, fonte
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    ticker,
                    linha["data"],
                    linha["abertura"],
                    linha["maxima"],
                    linha["minima"],
                    linha["fechamento"],
                    linha["volume"],
                    linha.get("fonte") or fonte,
                )
                for linha in linhas
            ],
        )


def apagar_precos(ticker):
    with conectar() as conn:
        conn.execute("DELETE FROM precos WHERE ticker = ?", (ticker,))


def gravar_score(ticker, data_semana, score, cf, trend, mom, rs_ratio, rs_momentum,
                 volume_relative, UDVR=None, DDVR=None, up_day_vol_pct=None,
                 fechamento=None, sma200=None, rsi14=None, acima_200=None):
    with conectar() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO scores (
                ticker, data_semana, score, cf, trend, mom,
                rs_ratio, rs_momentum, volume_relative,
                UDVR, DDVR, up_day_vol_pct, fechamento, sma200, rsi14, acima_200
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (ticker, data_semana, score, cf, trend, mom, rs_ratio, rs_momentum,
             volume_relative, UDVR, DDVR, up_day_vol_pct,
             fechamento, sma200, rsi14, acima_200),
        )


def gravar_score_tema(tema, data_semana, score, cf, trend, mom, rs_ratio, rs_momentum, volume_relative):
    with conectar() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO scores_tema (
                tema, data_semana, score, cf, trend, mom, rs_ratio, rs_momentum, volume_relative
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (tema, data_semana, score, cf, trend, mom, rs_ratio, rs_momentum, volume_relative),
        )
