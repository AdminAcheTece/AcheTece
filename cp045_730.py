"""Instalação atômica exclusiva do serviço de homologação."""

import hashlib
import os
from pathlib import Path
import psycopg

BASE = "achetece_release_v1_test"
HOST = "dpg-dbpkudek1f9s73ff9ps0-a"
SHA = "eb301d011ba4acf1bb4eda5efdc8fef17b84691e64db483a7b12fce305c238f0"


def exigir(ok):
    if not ok:
        raise ValueError("condição de homologação")


def conectar(engine):
    u = engine.url
    exigir(
        os.getenv("RENDER_SERVICE_ID") == "srv-dbpl0qrrjlhs738ajv80"
        and os.getenv("ACHETECE_BILLING_ENV") == "sandbox"
        and os.getenv("ACHETECE_MP_TEST_TOKEN_CONFIRMED") == "1"
        and os.getenv("ACHETECE_HML_EXPECTED_DB_NAME") == BASE
        and u.database == BASE
        and u.host == HOST
        and (u.port or 5432) == 5432
    )
    return psycopg.connect(
        host=HOST,
        port=5432,
        user=u.username,
        password=u.password,
        dbname=BASE,
        sslmode="require",
        connect_timeout=5,
        autocommit=True,
    )


def verificar(c):
    exigir(
        c.execute("""SELECT count(*)=7 AND count(distinct left(version,3))=7
        AND bool_and(left(version,3) IN ('001','002','003','005','006','007','008'))
        FROM public.cp045_schema_migrations""").fetchone()[0]
    )
    exigir(
        c.execute("""SELECT to_regclass('cp045_fin.caixa') IS NOT NULL
        AND to_regclass('cp045_fin.contrato') IS NOT NULL
        AND to_regclass('cp045_fin.processamento') IS NOT NULL
        AND to_regprocedure('cp045_fin.acessos(timestamptz)') IS NOT NULL
        AND NOT has_schema_privilege('cp045_operador','cp045_fin','USAGE')
        AND NOT has_table_privilege('cp045_operador','public.empresa','SELECT')
        AND NOT EXISTS(SELECT FROM pg_attribute WHERE attrelid='public.empresa'::regclass
        AND attnum>0 AND NOT attisdropped AND has_column_privilege('cp045_operador',attrelid,attnum,'SELECT')
           <> (attname IN ('id','nome','apelido')))""").fetchone()[0]
    )


def instalar(c):
    arquivos = sorted(Path(__file__).with_name("sql730").glob("00[1-8]_*.sql"))
    scripts = [p.read_bytes() for p in arquivos]
    exigir(len(scripts) == 8 and hashlib.sha256(b"".join(scripts)).hexdigest() == SHA)
    with c.transaction():
        c.execute(
            "SET LOCAL lock_timeout='3s'; SET LOCAL statement_timeout='30s'; SELECT pg_advisory_xact_lock(450730)"
        )
        exigir(
            c.execute("""SELECT current_database()='achetece_release_v1_test'
          AND to_regclass('cp045_hml.recibos') IS NOT NULL AND to_regclass('public.billing_intent') IS NOT NULL
          AND to_regclass('public.empresa') IS NOT NULL""").fetchone()[0]
        )
        if c.execute(
            "SELECT to_regclass('public.cp045_schema_migrations') IS NOT NULL"
        ).fetchone()[0]:
            verificar(c)
            return "existente"
        exigir(
            c.execute("""SELECT to_regrole('cp045_owner') IS NULL AND to_regrole('cp045_operador') IS NULL
            AND to_regnamespace('cp045_fin') IS NULL""").fetchone()[0]
        )
        for i, b in enumerate(scripts, 1):
            linhas = b.decode().splitlines()
            exigir(
                linhas.count("BEGIN;") == linhas.count("COMMIT;") == 1
                and linhas[-1] == "COMMIT;"
            )
            try:
                c.execute("\n".join(linhas[linhas.index("BEGIN;") + 1 : -1]))
            except Exception:
                print("CP045HML730 etapa", i, flush=True)
                raise
        verificar(c)
        exigir(
            c.execute("SELECT count(*)=0 FROM cp045_fin.acessos(now())").fetchone()[0]
        )
    return "instalada"


def iniciar730(app, db):
    if "cp045_simulacao" not in app.view_functions:
        return
    try:
        with app.app_context(), conectar(db.engine) as c:
            verificar(c)
            from ensaio730 import executar

            executar(c)
            resultado = "verificada"
        print("CP045HML730", resultado, flush=True)
    except Exception as exc:
        print(
            "CP045HML730 bloqueada",
            type(exc).__name__,
            getattr(exc, "sqlstate", None),
            flush=True,
        )


def autorizado(c):
    return (c.info.host == "127.0.0.1" and c.info.dbname == "achetece_cp045_ci") or (
        c.info.host == HOST
        and c.info.dbname == BASE
        and c.execute(
            "SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()"
        ).fetchone()[0]
        and os.getenv("RENDER_SERVICE_ID") == "srv-dbpl0qrrjlhs738ajv80"
        and os.getenv("ACHETECE_BILLING_ENV") == "sandbox"
        and os.getenv("ACHETECE_MP_TEST_TOKEN_CONFIRMED") == "1"
        and os.getenv("ACHETECE_HML_EXPECTED_DB_NAME") == BASE
    )
