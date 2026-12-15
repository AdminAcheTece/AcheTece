"""Executado com empresa do ORM em banco descartável."""

from dataclasses import replace
from datetime import timedelta

from cp045_individual import Evidencia, Pedido, ensaiar


def testar(db, c, eid):
    pedido = Pedido(c, eid, "99999999000199", 10, 20, 732002, "v1", 6, 3700)

    def prova(p):
        data = p.primeira.isoformat()
        sub = {
            "id": "individual",
            "status": "pending",
            "payer_id": 732002,
            "collector_id": 10,
            "application_id": 20,
            "external_reference": p.referencia,
            "live_mode": False,
            "auto_recurring": {
                "frequency": 1,
                "frequency_type": "months",
                "currency_id": "BRL",
                "transaction_amount": 37,
                "start_date": data,
            },
            "next_payment_date": data,
        }
        return Evidencia(p, sub, True, 0, True, True, True, 0, 0, 0)

    def recusar(simular, p=pedido):
        try:
            ensaiar(db, p, simular)
        except ValueError:
            return
        raise AssertionError("Ensaio deveria bloquear")

    recusar(lambda p: None)
    recusar(prova, replace(pedido, centavos=3600))
    recusar(prova, replace(pedido, cnpj="99999999000198"))
    for campo, valor in [
        ("imediato_centavos", 3700),
        ("imediato_centavos", False),
        ("teste", False),
        ("uso_unico", False),
        ("sem_conversao_paga", False),
        ("historico_completo", None),
        ("pagamentos_anteriores", 1),
        ("beneficios_anteriores", 1),
        ("assinaturas_comprador", 1),
    ]:
        recusar(lambda p, campo=campo, valor=valor: replace(prova(p), **{campo: valor}))
    recusar(lambda p: prova(replace(p, primeira=p.primeira - timedelta(seconds=1))))
    recusar(lambda p: prova(replace(p, pedido=replace(p.pedido, pagador=123))))
    with db.transaction(force_rollback=True):
        db.execute("UPDATE public.empresa SET data_pagamento=now() WHERE id=%s", (eid,))
        recusar(prova)
    for alteracao in [
        {"status": "authorized"},
        {"live_mode": True},
        {"payer_id": 1},
        {"preapproval_plan_id": "reutilizavel"},
        {"external_reference": "outra"},
        {"next_payment_date": "2026-12-15T12:00:00Z"},
    ]:
        recusar(
            lambda p, a=alteracao: replace(prova(p), pendente=prova(p).pendente | a)
        )
    anterior = ensaiar(db, pedido, prova)
    recusar(lambda p: prova(anterior))
    assert not db.execute(
        "SELECT 1 FROM public.campanhas_adesoes WHERE campanha_id=%s", (c,)
    ).fetchone()
    print("CP045_INDIVIDUAL_OK")
