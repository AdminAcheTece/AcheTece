"""Verificação temporária de leitura, exclusiva do serviço isolado de assinaturas."""

import os
import re
import time
from decimal import Decimal

import requests


def conferir(env, sessao):
    vendedor = env.get("MP_COLLECTOR_ID", "").strip()
    comprador = env.get("ACHETECE_HML_TEST_BUYER_USER_ID", "").strip()
    token = env.get("MP_ACCESS_TOKEN", "").strip()
    if not (
        env.get("RENDER_SERVICE_ID") == "srv-dbpl0qrrjlhs738ajv80"
        and env.get("ACHETECE_BILLING_ENV") == "sandbox"
        and env.get("ACHETECE_MP_TEST_TOKEN_CONFIRMED") == "1"
        and env.get("ACHETECE_HML_EXPECTED_DB_NAME") == "achetece_release_v1_test"
        and env.get("ACHETECE_BILLING_CALLBACK_BASE_URL")
        == "https://achetece-assinaturas-hml.onrender.com"
        and vendedor.isdigit()
        and comprador.isdigit()
        and comprador != vendedor
        and token.startswith(("TEST-", "APP_USR-"))
    ):
        return "ambiente_incompativel"

    def ler(path):
        r = sessao.get(
            "https://api.mercadopago.com/" + path,
            headers={"Authorization": "Bearer " + token},
            allow_redirects=False,
            timeout=(3, 5),
        )
        return r.status_code, r.json(
            parse_float=Decimal
        ) if r.status_code == 200 else {}

    status, u = ler("users/me")
    if status != 200:
        return f"conta_http={status}"
    if str(u.get("id")) != vendedor or u.get("site_id") != "MLB":
        return "vendedor_divergente"
    if "test_user" not in (u.get("tags") or []) and u.get("user_type") != "test_user":
        return "vendedor_teste_nao_comprovado"
    p, planos = ler("preapproval_plan/search?limit=50")
    a, assinaturas = ler("preapproval/search?limit=1")
    resumo = f"vendedor_teste_br=ok planos_http={p} assinaturas_http={a}"
    if a == 200:
        resumo += f" lista_assinaturas={isinstance(assinaturas.get('results'), list)}"
    if p == 200 and isinstance(planos.get("results"), list):
        itens = planos["results"]

        def compativel(x):
            m = x.get("auto_recurring") or {}
            f = m.get("free_trial") or {}
            return (
                str(x.get("collector_id")) == vendedor
                and x.get("status") == "active"
                and m.get("frequency") == 1
                and m.get("frequency_type") == "months"
                and m.get("currency_id") == "BRL"
                and m.get("transaction_amount") == 37
                and isinstance(f, dict)
                and f.get("frequency") == 6
                and f.get("frequency_type") == "months"
            )

        resumo += f" examinados={len(itens)} compativeis={sum(map(compativel, itens))}"
        if itens or a != 200 or not isinstance(assinaturas.get("results"), list):
            return resumo
        if (planos.get("paging") or {}).get("total", 0) != 0:
            return resumo + " revisar_paginacao"
        nome = "AcheTece CP045 HML 6M BRL37"
        r = sessao.post(
            "https://api.mercadopago.com/preapproval_plan",
            headers={
                "Authorization": "Bearer " + token,
                "X-Idempotency-Key": "5a5ec95f-da9a-41a2-b07c-a124289f09f2",
            },
            json={
                "reason": nome,
                "back_url": "https://achetece-assinaturas-hml.onrender.com/",
                "auto_recurring": {
                    "frequency": 1,
                    "frequency_type": "months",
                    "transaction_amount": 37,
                    "currency_id": "BRL",
                    "free_trial": {"frequency": 6, "frequency_type": "months"},
                },
            },
            timeout=(3, 8),
            allow_redirects=False,
        )
        resumo += f" criar_http={r.status_code}"
        if r.status_code not in (200, 201):
            return resumo
        codigo = r.json().get("id", "")
        if not re.fullmatch("[A-Za-z0-9_-]{1,100}", codigo):
            return resumo + " revisar_id"
        status, real = ler("preapproval_plan/" + codigo)
        ok = (
            status == 200
            and real.get("id") == codigo
            and real.get("reason") == nome
            and compativel(real)
        )
        return (
            resumo
            + f" releitura_http={status} termos={ok} checkout={bool(real.get('init_point'))}"
        )
    return resumo


def executar():
    if time.time() > 1797354296:
        return
    try:
        with requests.Session() as s:
            s.trust_env = False
            resultado = conferir(os.environ, s)
    except Exception:
        resultado = "erro_consulta"
    print("CP045PLANO726 " + resultado, flush=True)
