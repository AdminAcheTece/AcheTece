"""Ensaio autorizado somente para o segundo comprador, sem meio de pagamento."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import requests

import cp045_mp_hml as mp
from cp045_730 import exigir, verificar
from cp045_734 import avaliar, proposta
from cp045_finance import BR, mes
from cp045_vendedor import Vendedor


def executar(c):
    if datetime.now(UTC) >= datetime(
        2026, 12, 15, 20, 30, tzinfo=UTC
    ):
        return
    verificar(c)
    exigir(c.autocommit)
    c.execute("""CREATE TABLE IF NOT EXISTS cp045_hml.individual734 (
       rodada integer PRIMARY KEY CHECK(rodada=1), ref text UNIQUE NOT NULL,
       inicio timestamptz NOT NULL, sid text UNIQUE, http integer)""")
    if c.execute("SELECT 1 FROM cp045_hml.individual734").fetchone():
        return
    v = Vendedor()
    novo = SimpleNamespace(conta=v.conta, comprador=3938808800)
    exigir(novo.comprador not in (v.comprador, v.conta))
    email = "test_user_1799649200285908039@testuser.com"
    inicio = mes(datetime.now(BR).replace(microsecond=0) + timedelta(minutes=30), 6)
    ref = str(uuid4())
    dados = proposta(email, ref, inicio)
    exigir(
        dados["status"] == "pending"
        and dados["payer_email"] == email
        and set(dados)
        == {
            "reason",
            "external_reference",
            "payer_email",
            "back_url",
            "status",
            "auto_recurring",
        }
    )
    if not c.execute(
        """INSERT INTO cp045_hml.individual734(rodada,ref,inicio)
         VALUES(1,%s,%s) ON CONFLICT DO NOTHING RETURNING rodada""",
        (ref, inicio),
    ).fetchone():
        return
    print("CP045HML734B inicio", inicio.isoformat(), flush=True)
    with requests.Session() as cliente:
        cliente.trust_env = False
        resp = cliente.post(
            "https://api.mercadopago.com/preapproval",
            headers={"Authorization": "Bearer " + v.token, "X-Idempotency-Key": ref},
            json=dados,
            allow_redirects=False,
            timeout=(3, 12),
        )
    print("CP045HML734B HTTP", resp.status_code, flush=True)
    c.execute(
        "UPDATE cp045_hml.individual734 SET http=%s WHERE rodada=1", (resp.status_code,)
    )
    if resp.status_code not in (200, 201):
        return
    sid = mp.identificador(resp.json()["id"])
    c.execute("UPDATE cp045_hml.individual734 SET sid=%s WHERE rodada=1", (sid,))
    s = v("preapproval", sid)
    exigir(s["id"] == sid)
    print("CP045HML734B leitura", avaliar(s, novo, ref, inicio), flush=True)
    for k in ("next_payment_date", "start_date"):
        data = (s if k == "next_payment_date" else s["auto_recurring"]).get(k)
        if data:
            print(
                "CP045HML734B", k, mp.data(data).astimezone(BR).isoformat(), flush=True
            )
    f = v("authorized_payments/search", sid)
    total = f["paging"]["total"]
    print(
        "CP045HML734B sem_fatura",
        type(total) is int and total == 0 and f["results"] == [],
        flush=True,
    )
