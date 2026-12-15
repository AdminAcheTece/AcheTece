"""Verificação temporária de leitura, exclusiva do serviço isolado de assinaturas."""

import os
import re
import time
from decimal import Decimal

import requests


def conferir(env, sessao, *, encerrar=False):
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
    nome = "AcheTece CP045 HML 6M BRL37"
    candidatos = [x for x in planos.get("results", []) if x.get("reason") == nome]
    if p != 200 or len(candidatos) != 1:
        return f"planos_http={p} encontrados={len(candidatos)}"
    pid = candidatos[0]["id"]
    if not re.fullmatch("[A-Za-z0-9_-]{5,100}", pid):
        return "id_invalido"
    p, plano = ler("preapproval_plan/" + pid)

    def mensal(x):
        m = x.get("auto_recurring") or {}
        return (
            str(x.get("collector_id")) == vendedor
            and m.get("frequency") == 1
            and m.get("frequency_type") == "months"
            and m.get("currency_id") == "BRL"
            and m.get("transaction_amount") == 37
        )

    f = (plano.get("auto_recurring") or {}).get("free_trial") or {}
    if not (
        p == 200
        and plano.get("id") == pid
        and plano.get("reason") == nome
        and plano.get("status") == "active"
        and mensal(plano)
        and f.get("frequency") == 6
        and f.get("frequency_type") == "months"
    ):
        return "termos_divergentes"
    link = plano.get("init_point", "")
    if not re.fullmatch(
        r"https://(?:www\.|sandbox\.)?mercadopago\.com\.br/subscriptions/checkout\?preapproval_plan_id="
        + pid,
        link,
    ):
        return "checkout_formato_divergente"
    a, lista = ler("preapproval/search?preapproval_plan_id=" + pid + "&limit=100")
    if a != 200 or not isinstance(lista.get("results"), list):
        return f"consulta_http={a}"
    itens = lista["results"]
    if (lista.get("paging") or {}).get("total", len(itens)) > len(itens):
        return "consulta_incompleta"
    encontrados = [x for x in itens if x.get("preapproval_plan_id") == pid]
    if not encontrados:
        if itens and any(not x.get("preapproval_plan_id") for x in itens):
            return "vinculo_nao_verificado"
        return "sem_adesao"
    if len(encontrados) != 1:
        return "revisar_multiplas"
    sid = encontrados[0].get("id", "")
    if not re.fullmatch("[A-Za-z0-9_-]{4,128}", sid):
        return "assinatura_invalida"
    status, sub = ler("preapproval/" + sid)
    if not (
        status == 200
        and sub.get("id") == sid
        and sub.get("preapproval_plan_id") == pid
        and str(sub.get("payer_id")) == comprador
        and mensal(sub)
    ):
        return f"revisar_assinatura http={status} plano={sub.get('preapproval_plan_id') == pid} comprador={str(sub.get('payer_id')) == comprador} termos={mensal(sub)}"
    situacao = sub.get("status")
    if situacao not in ("authorized", "pending", "paused", "cancelled", "canceled"):
        return "estado_nao_previsto"
    resumo = sub.get("summarized") or {}
    sem_cobranca = all(
        resumo.get(k) == 0
        for k in (
            "charged_quantity",
            "charged_amount",
            "pending_charge_quantity",
            "pending_charge_amount",
        )
    )
    status, pagamentos = ler("authorized_payments/search?preapproval_id=" + sid)
    sem_faturas = (
        status == 200
        and pagamentos.get("results") == []
        and (pagamentos.get("paging") or {}).get("total", 0) == 0
    )
    registro = (
        f"estado={situacao} saldo_zero={sem_cobranca} sem_faturas={sem_faturas} "
        + calendario(sub)
    )
    if (
        not encerrar
        or situacao != "authorized"
        or pid != "4a6c9eb2afe14eae9892d270a375b37d"
    ):
        return registro
    registro += f" faturas_http={status} resumo_presente={bool(resumo)} valor_cobrado_zero={resumo.get('charged_amount') == 0} quantidade_zero={resumo.get('charged_quantity') == 0}"
    if not (
        sem_faturas
        and all(
            resumo.get(k) in (None, 0)
            for k in (
                "charged_amount",
                "charged_quantity",
                "pending_charge_quantity",
                "pending_charge_amount",
            )
        )
        and (
            "dias=180 " in registro
            or registro.endswith("seis_meses=True")
            or "seis_meses=True " in registro
        )
    ):
        return registro + " revisar"
    cod, extrato = ler(
        "v1/payments/search?range=date_created&begin_date=2026-12-15T17:20:00.000Z&end_date=NOW&limit=50"
    )
    total = (extrato.get("paging") or {}).get("total")
    registro += f" extrato_http={cod} extrato_vazio={total == 0 and extrato.get('results') == []}"
    resposta = "incerta"
    try:
        r = sessao.put(
            "https://api.mercadopago.com/preapproval/" + sid,
            headers={"Authorization": "Bearer " + token},
            json={"status": "cancelled"},
            allow_redirects=False,
            timeout=(3, 8),
        )
        resposta = str(r.status_code)
        if r.status_code == 400:
            msg = str(r.json().get("message", "")).lower()
            resposta += " " + "_".join(
                w
                for w in (
                    "status",
                    "invalid",
                    "allowed",
                    "collector",
                    "payer",
                    "cancel",
                    "authorized",
                    "cannot",
                    "card",
                    "plan",
                )
                if w in msg
            )
    except requests.RequestException:
        pass
    http, final = ler("preapproval/" + sid)
    confirmado = (
        http == 200
        and final.get("id") == sid
        and final.get("preapproval_plan_id") == pid
        and str(final.get("payer_id")) == comprador
        and str(final.get("collector_id")) == vendedor
        and final.get("status") in ("cancelled", "canceled")
    )
    fcode, fdata = ler("authorized_payments/search?preapproval_id=" + sid)
    vazio = (
        fcode == 200
        and fdata.get("results") == []
        and (fdata.get("paging") or {}).get("total", 0) == 0
    )
    return (
        registro
        + f" sem_faturas_final={vazio} cancelar_http={resposta} cancelamento_confirmado={confirmado} sem_agenda={final.get('next_payment_date') is None}"
    )


def calendario(sub):
    from calendar import monthrange
    from datetime import datetime
    from zoneinfo import ZoneInfo

    def local(campo):
        valor = datetime.fromisoformat(sub[campo].replace("Z", "+00:00"))
        if valor.tzinfo is None:
            raise ValueError
        return valor.astimezone(ZoneInfo("America/Sao_Paulo"))

    try:
        inicio = local("date_created")
        proxima = local("next_payment_date")
    except (AttributeError, KeyError, ValueError, TypeError):
        return "agenda_indisponivel"
    ano, mes = divmod(inicio.month - 1 + 6, 12)
    ano += inicio.year
    esperada = inicio.replace(
        year=ano, month=mes + 1, day=min(inicio.day, monthrange(ano, mes + 1)[1])
    )
    return f"inicio={inicio.isoformat()} proxima={proxima.isoformat()} dias={(proxima.date() - inicio.date()).days} seis_meses={esperada == proxima}"


def executar():
    if time.time() > 1797356200:
        return
    try:
        with requests.Session() as s:
            s.trust_env = False
            resultado = conferir(os.environ, s, encerrar=True)
    except Exception:
        resultado = "consulta_indisponivel"
    print("CP045HML726D " + resultado, flush=True)
