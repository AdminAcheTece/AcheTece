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
        segredo = os.getenv("MP_WEBHOOK_SECRET", "").encode()
        if len(segredo) < 16:
            return "", 503
        try:
            _, assunto, _ = validar_entrega(request, segredo)
        except AssinaturaInvalida:
            return "", 401
        except OverflowError:
            return "", 413
        except (ValueError, RecursionError):
            return "", 400
        print("CP045HML728 assinatura_valida " + assunto, flush=True)
        return "", 200
