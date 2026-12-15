"""Receptor de simulação sem acesso à base ou aos serviços de cobrança."""

import os
from cp045_signature import AssinaturaInvalida, validar_entrega
from flask import request


def registrar(app, csrf, limiter):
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
            _, assunto, _ = validar_entrega(request, segredo, simulador=True)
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
        print("CP045HML728 assinatura_valida " + assunto, flush=True)
        return "", 200
