"""Sondagem única de cronograma, sem cartão, autorização, checkout ou adesão."""

import cp045_mp_hml as mp
from cp045_730 import exigir
from cp045_vendedor import BASE


def proposta(email, ref, inicio):
    return {
        "reason": "AcheTece HML 734 individual sem adesao",
        "external_reference": ref,
        "payer_email": email,
        "back_url": BASE + "/hml/cp045/adesao",
        "status": "pending",
        "auto_recurring": {
            "frequency": 1,
            "frequency_type": "months",
            "currency_id": "BRL",
            "transaction_amount": 37,
            "start_date": inicio.isoformat(timespec="milliseconds"),
        },
    }


def igual(data, inicio):
    try:
        return mp.data(data) == inicio
    except ValueError:
        return False


def avaliar(s, v, ref, inicio):
    exigir(s.get("external_reference") == ref and s.get("collector_id") == v.conta)
    r = s.get("auto_recurring") or {}
    return {
        "pendente": s.get("status") == "pending",
        "individual": s.get("preapproval_plan_id") is None,
        "teste": s.get("live_mode") is False,
        "modo_ausente": "live_mode" not in s,
        "comprador": s.get("payer_id") == v.comprador,
        "mensal": r.get("currency_id") == "BRL"
        and r.get("transaction_amount") == 37
        and r.get("frequency") == 1
        and r.get("frequency_type") == "months",
        "inicio": igual(r.get("start_date"), inicio),
        "proxima": igual(s.get("next_payment_date"), inicio),
        "sem_data": not s.get("next_payment_date"),
    }


def consultar(v, sid, ref, inicio, aplicativo):
    """Leitura de uma proposta existente. Não gera link nem libera contratação."""
    s = mp.objeto(v("preapproval", mp.identificador(sid)))
    exigir(
        s.get("id") == sid
        and type(aplicativo) is int
        and aplicativo > 0
        and s.get("application_id") == aplicativo
        and bool(ref)
    )
    dados = avaliar(s, v, ref, inicio)
    pagina = mp.objeto(v("authorized_payments/search", sid))
    total = mp.objeto(pagina.get("paging")).get("total")
    dados["sem_fatura"] = (
        type(total) is int and total == 0 and pagina.get("results") == []
    )
    dados["checkout_liberado"] = False
    return dados
