"""Sondagem única de cronograma, sem cartão, autorização, checkout ou adesão."""

import os
import re
from datetime import datetime, timedelta
from uuid import uuid4

import requests

import cp045_mp_hml as mp
from cp045_730 import exigir, verificar
from cp045_finance import BR, mes
from cp045_vendedor import BASE, Vendedor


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


def executar(c):
    if datetime.now(BR).date().isoformat() != "2026-12-15":
        return
    verificar(c)
    exigir(c.autocommit)
    c.execute("""CREATE TABLE IF NOT EXISTS cp045_hml.sonda734 (
        rodada integer PRIMARY KEY, ref text UNIQUE NOT NULL, inicio timestamptz NOT NULL,
        sid text UNIQUE, estado text NOT NULL DEFAULT 'incerto')""")
    if c.execute("SELECT 1 FROM cp045_hml.sonda734").fetchone():
        return
    v = Vendedor()
    pid = os.environ["ACHETECE_HML_MP_TEST_PAYER_SOURCE_PAYMENT_ID"]
    exigir(re.fullmatch(r"[0-9]{6,32}", pid))
    pagamento = v("v1/payments", pid)
    payer = pagamento["payer"]
    email = payer["email"].lower()
    exigir(
        str(pagamento["id"]) == pid
        and pagamento["status"] == "approved"
        and pagamento["currency_id"] == "BRL"
        and str(pagamento["collector_id"]) == str(v.conta)
        and str(payer["id"]) == str(v.comprador)
        and re.fullmatch(
            r"(?:test_user_[a-z0-9]{4,24}|testuser[0-9]{6,15})@testuser\.com", email
        )
    )
    ref = "hml734-" + uuid4().hex
    inicio = mes(datetime.now(BR).replace(microsecond=0) + timedelta(minutes=30), 6)
    if not c.execute(
        """INSERT INTO cp045_hml.sonda734(rodada,ref,inicio) VALUES (1,%s,%s)
        ON CONFLICT DO NOTHING RETURNING rodada""",
        (ref, inicio),
    ).fetchone():
        return
    print("CP045HML734 proposta", inicio.isoformat(), flush=True)
    with requests.Session() as cliente:
        cliente.trust_env = False
        resp = cliente.post(
            "https://api.mercadopago.com/preapproval",
            headers={"Authorization": "Bearer " + v.token, "X-Idempotency-Key": ref},
            json=proposta(email, ref, inicio),
            allow_redirects=False,
            timeout=(3, 12),
        )
    print("CP045HML734 http", resp.status_code, flush=True)
    exigir(resp.status_code in (200, 201))
    sid = mp.identificador(resp.json()["id"])
    c.execute("UPDATE cp045_hml.sonda734 SET sid=%s WHERE ref=%s", (sid, ref))
    s = v("preapproval", sid)
    exigir(s["id"] == sid)
    print("CP045HML734 leitura", avaliar(s, v, ref, inicio), flush=True)
    f = v("authorized_payments/search", sid)
    total = f["paging"]["total"]
    print(
        "CP045HML734 sem_fatura",
        type(total) is int and total == 0 and f["results"] == [],
        flush=True,
    )
    c.execute("UPDATE cp045_hml.sonda734 SET estado='consultada' WHERE ref=%s", (ref,))
