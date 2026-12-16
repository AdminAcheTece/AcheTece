"""CP045-HML.7.41: pure contract builder/validator for individual preapproval.

No HTTP client, credentials, database, checkout opening, or provider side effects.
A separate, explicitly approved transport stage is required before any POST.
"""
from datetime import datetime
from decimal import Decimal
import re
from urllib.parse import urlsplit


class PreapprovalContractError(ValueError):
    pass


def _require(condition, field):
    if not condition:
        raise PreapprovalContractError(field)


def _identifier(value):
    _require(
        isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{16,128}", value),
        "external_reference",
    )
    return value


def _date(value):
    try:
        result = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise PreapprovalContractError("data") from None
    _require(result.tzinfo is not None, "fuso")
    return result


def _amount(value, cents):
    _require(
        type(value) in (int, Decimal)
        and Decimal(value).is_finite()
        and Decimal(value) == Decimal(cents) / Decimal(100),
        "transaction_amount",
    )


def _recurring(value, *, cents, trial_days):
    _require(isinstance(value, dict), "auto_recurring")
    _require(
        type(value.get("frequency")) is int
        and value["frequency"] == 1
        and value.get("frequency_type") == "months"
        and value.get("currency_id") == "BRL",
        "recorrencia",
    )
    _amount(value.get("transaction_amount"), cents)
    trial = value.get("free_trial")
    _require(
        isinstance(trial, dict)
        and type(trial.get("frequency")) is int
        and trial.get("frequency") == trial_days
        and trial.get("frequency_type") == "days",
        "free_trial",
    )


def montar_payload(
    *,
    external_reference,
    payer_email,
    mensalidade_centavos,
    trial_days,
    back_url,
    reason="AcheTece - campanha promocional",
):
    """Build pending, no-plan preapproval. Requires a test-buyer identity."""
    ref = _identifier(external_reference)
    _require(
        isinstance(payer_email, str)
        and len(payer_email) <= 254
        and re.fullmatch(r"[^@\s]+@testuser\.com", payer_email, re.I),
        "comprador_de_teste",
    )
    _require(type(mensalidade_centavos) is int and mensalidade_centavos > 0, "valor")
    _require(type(trial_days) is int and 1 <= trial_days <= 730, "trial_days")
    _require(
        isinstance(reason, str) and 1 <= len(reason) <= 60,
        "reason",
    )
    parsed = urlsplit(back_url) if isinstance(back_url, str) else None
    _require(
        parsed is not None
        and parsed.scheme == "https"
        and parsed.hostname in {"achetece.com.br", "www.achetece.com.br"}
        and parsed.username is None
        and parsed.password is None,
        "back_url",
    )
    return {
        "reason": reason,
        "external_reference": ref,
        "payer_email": payer_email,
        "status": "pending",
        "back_url": back_url,
        "auto_recurring": {
            "frequency": 1,
            "frequency_type": "months",
            "transaction_amount": Decimal(mensalidade_centavos) / Decimal(100),
            "currency_id": "BRL",
            "free_trial": {
                "frequency": trial_days,
                "frequency_type": "days",
            },
        },
    }


def validar_pendente(
    response,
    *,
    external_reference,
    seller_id,
    application_id,
    mensalidade_centavos,
    trial_days,
):
    """Validate POST response only; does not authorize benefit or access."""
    _require(isinstance(response, dict), "resposta")
    _require(
        isinstance(response.get("id"), str)
        and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", response["id"]),
        "preapproval_id",
    )
    _require(response.get("status") == "pending", "status")
    _require(response.get("live_mode") is False, "ambiente_real")
    _require(response.get("external_reference") == external_reference, "referencia")
    _require(
        type(response.get("collector_id")) is int
        and response["collector_id"] == seller_id,
        "seller_id",
    )
    _require(
        type(response.get("application_id")) is int
        and response["application_id"] == application_id,
        "application_id",
    )
    _require(response.get("preapproval_plan_id") is None, "plano_compartilhado")
    _recurring(
        response.get("auto_recurring"),
        cents=mensalidade_centavos,
        trial_days=trial_days,
    )
    _require(
        response.get("card_id") is None
        and response.get("payment_method_id") is None,
        "meio_pagamento_prematuro",
    )
    init_point = response.get("init_point")
    parsed = urlsplit(init_point) if isinstance(init_point, str) else None
    _require(
        parsed is not None
        and parsed.scheme == "https"
        and parsed.hostname is not None
        and (
            parsed.hostname == "mercadopago.com.br"
            or parsed.hostname.endswith(".mercadopago.com.br")
        ),
        "checkout_url",
    )
    _date(response.get("date_created"))
    return {
        "preapproval_id": response["id"],
        "status": "pending",
        "checkout_url_validado": True,
        "beneficio_confirmado": False,
        "acesso_liberado": False,
    }


def validar_autorizada(
    response,
    invoices,
    *,
    preapproval_id,
    external_reference,
    seller_id,
    application_id,
    payer_id,
    mensalidade_centavos,
    trial_days,
    minimo_primeira_cobranca,
):
    """Validate the post-checkout GET snapshot and a complete empty invoice search."""
    _require(isinstance(response, dict), "resposta")
    _require(response.get("id") == preapproval_id, "preapproval_id")
    _require(response.get("status") == "authorized", "status_nao_autorizado")
    _require(response.get("live_mode") is False, "ambiente_real")
    _require(response.get("external_reference") == external_reference, "referencia")
    _require(response.get("preapproval_plan_id") is None, "plano_compartilhado")
    _require(
        type(response.get("collector_id")) is int and response["collector_id"] == seller_id,
        "seller_id",
    )
    _require(
        type(response.get("application_id")) is int and response["application_id"] == application_id,
        "application_id",
    )
    _require(
        type(response.get("payer_id")) is int and response["payer_id"] == payer_id,
        "payer_id",
    )
    _recurring(
        response.get("auto_recurring"),
        cents=mensalidade_centavos,
        trial_days=trial_days,
    )
    created = _date(response.get("date_created"))
    next_charge = _date(response.get("next_payment_date"))
    minimum = _date(minimo_primeira_cobranca)
    _require(created <= next_charge and next_charge >= minimum, "primeira_cobranca_antecipada")
    summary = response.get("summarized")
    _require(isinstance(summary, dict), "summarized")
    for key in ("charged_quantity", "charged_amount", "pending_charge_quantity", "pending_charge_amount"):
        _require(type(summary.get(key)) in (int, Decimal) and summary[key] == 0, "resumo_nao_zero")
    _require(isinstance(invoices, dict), "faturas")
    paging = invoices.get("paging")
    results = invoices.get("results")
    _require(
        isinstance(paging, dict)
        and type(paging.get("total")) is int
        and paging["total"] == 0
        and results == [],
        "faturas_ausentes_ou_incompletas",
    )
    return {
        "preapproval_id": preapproval_id,
        "status": "authorized",
        "primeira_cobranca": next_charge.isoformat(),
        "zero_faturas_confirmado": True,
        "beneficio_pronto_para_etapa_de_confirmacao_financeira": True,
        "acesso_liberado": False,
    }
