"""Observador de teste sem efeitos comerciais. Registra apenas recibos técnicos."""

import os
from cp045_signature import AssinaturaInvalida, validar_entrega
from flask import request


def registrar(app, csrf, limiter, db=None):
    if (
        os.getenv("RENDER_SERVICE_ID") != "srv-dbpl0qrrjlhs738ajv80"
        or os.getenv("ACHETECE_BILLING_ENV") != "sandbox"
        or os.getenv("ACHETECE_MP_TEST_TOKEN_CONFIRMED") != "1"
        or os.getenv("ACHETECE_HML_EXPECTED_DB_NAME") != "achetece_release_v1_test"
    ):
        return

    @app.post("/hml/cp045/webhook")
    @csrf.exempt
    @limiter.limit("60 per minute")
    def cp045_simulacao():
        segredo = (
            os.getenv("CP045_HML_WEBHOOK_SECRET", os.getenv("MP_WEBHOOK_SECRET", ""))
            .strip()
            .encode()
        )
        if len(segredo) < 16:
            return "", 503
        try:
            chave, assunto, _ = validar_entrega(request, segredo, simulador=True)
        except AssinaturaInvalida as exc:
            motivo = (
                "sem_assinatura"
                if not request.headers.get("X-Signature")
                else "sem_request_id"
                if not request.headers.get("X-Request-Id")
                else str(exc)
            )
            print("CP045HML728 rejeitada " + motivo, flush=True)
            return "", 401
        except OverflowError:
            return "", 413
        except (ValueError, RecursionError):
            print("CP045HML728 formato_incompativel", flush=True)
            return "", 400
        if db is not None:
            from cp045_recibos import gravar

            try:
                gravar(db, chave, assunto)
            except Exception:
                return "", 503
        print("CP045HML728 assinatura_valida " + assunto, flush=True)
        return "", 200


def auditar(app, db):
    if "cp045_simulacao" not in app.view_functions:
        return
    try:
        with app.app_context(), db.engine.connect() as conn:
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            conn.exec_driver_sql("SET LOCAL statement_timeout='3s'")
            if (
                conn.exec_driver_sql("SELECT current_database()").scalar()
                != "achetece_release_v1_test"
            ):
                print("CP045HML729 destino_incorreto", flush=True)
                return
            flags = conn.exec_driver_sql("""
                SELECT to_regclass('public.empresa') IS NOT NULL,
                       to_regclass('public.billing_intent') IS NOT NULL,
                       to_regclass('public.campanhas_promocionais') IS NOT NULL,
                       to_regclass('public.cp045_schema_migrations') IS NOT NULL,
                       to_regclass('cp045_fin.contrato') IS NOT NULL,
                       to_regclass('cp045_fin.intencao') IS NOT NULL,
                       to_regprocedure('cp045_fin.acessos(timestamptz)') IS NOT NULL
            """).one()
            print(
                "CP045HML729 schema " + "".join(str(int(v)) for v in flags), flush=True
            )
    except Exception:
        print("CP045HML729 indisponivel", flush=True)
