"""Comparação somente leitura da proposta individual 734B."""

from datetime import UTC
from types import SimpleNamespace

import cp045_mp_hml as mp
from cp045_730 import exigir
from cp045_734 import avaliar
from cp045_finance import BR, mes
from cp045_vendedor import Vendedor


def comparar(s, inicio):
    r = s["auto_recurring"]
    criado = mp.data(s["date_created"]).astimezone(BR)
    previsto = mp.data(s["next_payment_date"]).astimezone(BR)
    solicitado = inicio.astimezone(BR)
    registrado = mp.data(r["start_date"]).astimezone(BR)
    return {
        "criado": criado.isoformat(),
        "pedido": solicitado.isoformat(),
        "registrado": registrado.isoformat(),
        "proxima": previsto.isoformat(),
        "delta_s": (previsto - solicitado).total_seconds(),
        "delta_criacao_6m_s": (previsto - mes(criado, 6)).total_seconds(),
        "coincide": registrado == solicitado == previsto,
    }


def ler(c):
    from datetime import datetime

    if datetime.now(UTC) >= datetime(
        2026, 12, 15, 20, 20, tzinfo=UTC
    ):
        return
    sid, ref, inicio = c.execute(
        "SELECT sid,ref,inicio FROM cp045_hml.individual734 WHERE rodada=1 AND http=201"
    ).fetchone()
    v = Vendedor()
    s = v("preapproval", mp.identificador(sid))
    exigir(s["id"] == sid)
    dados = avaliar(
        s, SimpleNamespace(conta=v.conta, comprador=3938808800), ref, inicio
    )
    print("CP045HML735 estado", dados, flush=True)
    print("CP045HML735 datas", comparar(s, inicio), flush=True)
    r = s["auto_recurring"]
    trial = r.get("free_trial") or {}
    if isinstance(trial, dict):
        n = trial.get("frequency")
        unidade = trial.get("frequency_type")
        print(
            "CP045HML735 periodo",
            n if type(n) is int else None,
            unidade if unidade in ("days", "months") else None,
            flush=True,
        )
    for chave in (
        "first_invoice_offset",
        "billing_day",
        "billing_day_proportional",
        "frequency",
        "frequency_type",
        "free_trial",
    ):
        for nome, item in (("sub", s), ("rec", r)):
            if chave in item:
                valor = item[chave]
                print(
                    "CP045HML735",
                    nome,
                    chave,
                    valor
                    if valor is None
                    or type(valor) in (bool, int)
                    or str(valor).isdigit()
                    or valor == "months"
                    else type(valor).__name__,
                    flush=True,
                )
    f = v("authorized_payments/search", sid)
    total = f["paging"]["total"]
    print(
        "CP045HML735 sem_fatura",
        type(total) is int and total == 0 and f["results"] == [],
        flush=True,
    )
