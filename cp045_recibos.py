"""Recibos técnicos em homologação. Sem efeitos de cobrança ou acesso."""

import os
from flask import request
from cp045_signature import validar_entrega, AssinaturaInvalida


def destino(conn):
    conn.exec_driver_sql("SET LOCAL statement_timeout='3s'")
    if (
        conn.exec_driver_sql("SELECT current_database()").scalar()
        != "achetece_release_v1_test"
    ):
        raise RuntimeError("destino")


def preparar(app, db):
    if "cp045_simulacao" not in app.view_functions:
        return
    try:
        with app.app_context(), db.engine.begin() as c:
            destino(c)
            c.exec_driver_sql("SELECT pg_advisory_xact_lock(450729)")
            c.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS cp045_hml")
            c.exec_driver_sql("""CREATE TABLE IF NOT EXISTS cp045_hml.recibos (
                chave text PRIMARY KEY CHECK(chave ~ '^[0-9a-f]{64}$'),
                assunto text NOT NULL CHECK(assunto IN ('simulacao_v8','subscription_preapproval','subscription_authorized_payment','payment')),
                recebido_em timestamptz NOT NULL DEFAULT clock_timestamp())""")
            c.exec_driver_sql("REVOKE ALL ON SCHEMA cp045_hml FROM PUBLIC")
            c.exec_driver_sql("REVOKE ALL ON TABLE cp045_hml.recibos FROM PUBLIC")
        print("CP045HML729 recibos_prontos", flush=True)
    except Exception:
        print("CP045HML729 recibos_indisponiveis", flush=True)


def gravar(db, chave, assunto):
    from sqlalchemy import text

    with db.engine.begin() as c:
        destino(c)
        criado = c.execute(
            text("""INSERT INTO cp045_hml.recibos(chave,assunto)
        VALUES(:chave,:assunto) ON CONFLICT(chave) DO NOTHING RETURNING true"""),
            dict(chave=chave, assunto=assunto),
        ).scalar()
    print("CP045HML729", assunto, "gravado" if criado else "repetido", flush=True)


def amostra(db):
    secret = os.getenv("CP045_HML_WEBHOOK_SECRET", "").strip().encode()
    try:
        chave, assunto, _ = validar_entrega(request, secret, simulador=True)
        if assunto != "simulacao_v8":
            return "", 400
        gravar(db, chave, assunto)
    except AssinaturaInvalida:
        return "", 401
    except OverflowError:
        return "", 413
    except (ValueError, RecursionError):
        return "", 400
    except Exception:
        return "", 503
    return "", 200
