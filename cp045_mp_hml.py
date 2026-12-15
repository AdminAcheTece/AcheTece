"""Validação experimental de assinaturas CP045. Sem rotas ou criação remota."""

import re
from datetime import datetime
from decimal import Decimal

import requests
from psycopg.rows import dict_row

import cp045_finance as fin
from cp045_730 import autorizado


class Conciliar(ValueError):
    """Evidência ausente ou divergente. Não repetir a contratação."""


def exigir(condicao, campo):
    if not condicao:
        raise Conciliar(campo)


def identificador(valor):
    exigir(
        isinstance(valor, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", valor),
        "identificador",
    )
    return valor


def consulta_teste(token):
    """Somente leitura, credencial de teste fornecida explicitamente pelo chamador."""
    exigir(
        isinstance(token, str) and token.startswith("TEST-") and len(token) > 5,
        "ambiente",
    )

    def consultar(recurso, codigo):
        exigir(
            recurso
            in (
                "preapproval",
                "preapproval_plan",
                "authorized_payments",
                "authorized_payments/search",
                "v1/payments",
            ),
            "recurso",
        )
        identificador(codigo)
        url = f"https://api.mercadopago.com/{recurso}"
        if recurso == "authorized_payments/search":
            url += f"?preapproval_id={codigo}&limit=100"
        else:
            url += "/" + codigo
        try:
            with requests.Session() as sessao:
                sessao.trust_env = False
                r = sessao.get(
                    url,
                    headers={"Authorization": "Bearer " + token},
                    timeout=(3, 8),
                    allow_redirects=False,
                )
                exigir(r.status_code == 200, "consulta indisponível")
                return r.json(parse_float=Decimal)
        except (requests.RequestException, ValueError):
            raise Conciliar("consulta não confirmada") from None

    return consultar


def data(valor):
    try:
        t = datetime.fromisoformat(valor)
    except (AttributeError, TypeError, ValueError):
        raise Conciliar("data inválida") from None
    exigir(t.tzinfo is not None, "fuso")
    return t


def objeto(v):
    exigir(isinstance(v, dict), "resposta incompleta")
    return v


def valor(v, centavos):
    exigir(
        type(v) in (int, Decimal)
        and Decimal(v).is_finite()
        and Decimal(v) == Decimal(centavos) / 100,
        "valor",
    )


def validar(recurso, codigo, status, conta, app, centavos):
    r = objeto(recurso)
    exigir(r.get("id") == codigo and r.get("status") == status, "identidade ou estado")
    for chave, esperado in (("collector_id", conta), ("application_id", app)):
        exigir(
            type(esperado) is int
            and esperado > 0
            and type(r.get(chave)) is int
            and r[chave] == esperado,
            chave,
        )
    exigir(r.get("live_mode", False) is False, "produção")
    rec = objeto(r.get("auto_recurring"))
    exigir(
        type(rec.get("frequency")) is int
        and rec["frequency"] == 1
        and rec.get("frequency_type") == "months"
        and rec.get("currency_id") == "BRL",
        "mensalidade",
    )
    valor(rec.get("transaction_amount"), centavos)
    return rec


def verificar(
    db,
    adesao,
    assinatura,
    *,
    conta,
    app,
    pagador,
    aceite,
    consultar,
    calendario="meses",
):
    """Somente CI local ou serviço de homologação validado. IDs esperados vêm do servidor, nunca do retorno do navegador."""
    exigir(
        autorizado(db),
        "banco de teste",
    )
    identificador(assinatura)
    with db.cursor(row_factory=dict_row) as q:
        a = q.execute(
            """SELECT a.referencia_externa,c.mp_plano_id,c.mensalidade_centavos,c.meses_gratis
           FROM public.campanhas_adesoes a JOIN public.campanhas_promocionais c
           ON a.campanha_id=c.id WHERE a.id=%s AND a.status IN ('aguardando_provedor','autorizada')""",
            (adesao,),
        ).fetchone()
    exigir(a, "reserva")
    plano = identificador(a["mp_plano_id"])
    termos = (conta, app, a["mensalidade_centavos"])
    rec = validar(consultar("preapproval_plan", plano), plano, "active", *termos)
    trial = objeto(rec.get("free_trial"))
    exigir(
        type(trial.get("frequency")) is int
        and trial["frequency"] == a["meses_gratis"]
        and trial.get("frequency_type") == "months",
        "gratuidade",
    )
    sub = objeto(consultar("preapproval", assinatura))
    validar(sub, assinatura, "authorized", *termos)
    referencia = sub.get("external_reference")
    if referencia in (None, ""):
        from cp045_730 import BASE

        exigir(
            db.info.dbname == BASE
            and db.execute(
                """SELECT 1 FROM cp045_hml.ensaio WHERE adesao=%s AND sid=%s AND NOT revisao""",
                (adesao, assinatura),
            ).fetchone(),
            "vínculo",
        )
        referencia = a["referencia_externa"]
    exigir(
        sub.get("preapproval_plan_id") == plano
        and referencia == a["referencia_externa"],
        "vínculo",
    )
    exigir(
        type(pagador) is int
        and pagador > 0
        and type(sub.get("payer_id")) is int
        and sub["payer_id"] == pagador,
        "pagador",
    )
    resumo = objeto(sub.get("summarized"))
    for campo in (
        "charged_quantity",
        "charged_amount",
        "pending_charge_quantity",
        "pending_charge_amount",
    ):
        valor(resumo.get(campo), 0)
    inicio = data(sub.get("date_created"))
    proxima = data(sub.get("next_payment_date"))
    exigir(calendario in ("meses", "dias180"), "calendário")
    if calendario == "meses":
        exigir(proxima == fin.mes(inicio, a["meses_gratis"]), "primeira cobrança")
    else:
        exigir(
            a["meses_gratis"] == 6 and fin.prazo_180(inicio, proxima),
            "primeira cobrança",
        )
    return fin.confirmar(
        db,
        adesao,
        assinatura,
        aceite,
        "mp:autorizada:" + assinatura,
        inicio,
        fim_dias=proxima if calendario == "dias180" else None,
    )
