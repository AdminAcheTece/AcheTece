"""Integração local do portal e da busca, somente no CI descartável."""

import hmac
import os
import time
from datetime import timedelta
from unittest.mock import patch

import individual_cp045
import psycopg
from flask import Flask
from sqlalchemy import literal

import cp045_finance as fin
import cp045_webhooks as wh
import main as m

if not m._ACESSO_CP045 or os.environ["PGDATABASE"] != "achetece_cp045_ci":
    raise SystemExit("Banco de teste obrigatório")
m.app.config["TESTING"] = True
with m.app.app_context():
    emp = m.Empresa(
        id=732001,
        nome="Malharia CP045",
        apelido="Malharia CP045",
        email="cp045@example.invalid",
        senha="teste",
    )
    m.db.session.add(emp)
    m.db.session.flush()
    eid = emp.id
    tear = m.Tear(
        empresa_id=eid,
        marca="Teste",
        modelo="Teste",
        tipo="Teste",
        elastano="Sim",
        finura=10,
        diametro=10,
        alimentadores=10,
        ativo=True,
    )
    m.db.session.add(tear)
    m.db.session.commit()
    assert not emp.assinatura_ativa


def evento(tipo, t, chave):
    with psycopg.connect("") as db, patch.object(fin, "_agora", return_value=t):
        if tipo == "cancelada":
            fin.registrar(db, "portal", chave, tipo, t)
        else:
            fin.registrar(
                db,
                "portal",
                chave,
                tipo,
                t,
                ciclo=1,
                pagamento="pagamento-portal",
                centavos=3700,
            )


with psycopg.connect("") as db:
    c = db.execute("""INSERT INTO public.campanhas_promocionais
        (nome,limite_vagas,meses_gratis,mensalidade_centavos,status,inicio_em,mp_plano_id)
        VALUES ('Teste portal',1,6,3700,'ativa',now(),'portal') RETURNING id""").fetchone()[
        0
    ]
    db.execute("INSERT INTO public.campanhas_vagas VALUES (%s,1,1)", (c,))
    db.execute(
        """INSERT INTO cp045_fin.elegibilidade VALUES
        ('99999999000199',%s,false,false,now(),now()+interval '1 day')""",
        (eid,),
    )
    individual_cp045.testar(db, c, eid)
    reserva = fin.reservar(db, c, eid, "99999999000199", "portal")
    a = reserva["id"]
    wh.preparar(db, a, conta=10, aplicativo=20, pagador=732002, aceite="v1")
    t = db.execute("SELECT clock_timestamp()").fetchone()[0]

# O teste passa pela rota assinada, fila, releitura do provedor e cálculo de acesso.
api = Flask(__name__)
segredo = b"ficticio-somente-teste"
api.register_blueprint(wh.criar_blueprint(lambda: psycopg.connect(""), segredo))
rec = {
    "frequency": 1,
    "frequency_type": "months",
    "transaction_amount": 37,
    "currency_id": "BRL",
}
plano = {
    "live_mode": False,
    "id": "portal",
    "collector_id": 10,
    "application_id": 20,
    "status": "active",
    "auto_recurring": {
        **rec,
        "free_trial": {"frequency": 6, "frequency_type": "months"},
    },
}
sub = {
    "live_mode": False,
    "id": "portal",
    "collector_id": 10,
    "application_id": 20,
    "status": "authorized",
    "payer_id": 732002,
    "auto_recurring": rec,
    "preapproval_plan_id": "portal",
    "external_reference": "portal",
    "date_created": t.isoformat(),
    "next_payment_date": fin.mes(t, 6).isoformat(),
    "summarized": {
        "charged_amount": 0,
        "charged_quantity": 0,
        "pending_charge_amount": 0,
        "pending_charge_quantity": 0,
    },
}


def notificar():
    ts = int(time.time() * 1000)
    sig = hmac.digest(
        segredo, f"id:portal;request-id:teste;ts:{ts};".encode(), "sha256"
    ).hex()
    return api.test_client().post(
        "/hml/cp045/webhook?data.id=portal",
        headers={"X-Request-Id": "teste", "X-Signature": f"ts={ts},v1={sig}"},
        json={
            "type": "subscription_preapproval",
            "live_mode": False,
            "data": {"id": "portal"},
        },
    )


assert notificar().status_code == 202
with psycopg.connect("") as db:
    assert (
        wh.processar(
            db,
            lambda tipo, codigo: {
                "preapproval": sub,
                "preapproval_plan": plano,
                "authorized_payments/search": {"paging": {"total": 0}, "results": []},
            }[tipo],
        )
        == "aplicado"
    )
assert notificar().status_code == 202
with psycopg.connect("") as db:
    assert wh.processar(db, None) is None
print("CP045_WEBHOOK_PORTAL_OK")

client = m.app.test_client()
with client.session_transaction() as sess:
    sess["empresa_id"] = eid


def conferir(agora, liberado, rotulo):
    with patch.object(m.campanha_access, "relogio", return_value=literal(agora)):
        with m.app.app_context():
            emp = m.db.session.get(m.Empresa, eid)
            assert emp.assinatura_ativa == liberado
            assert emp.data_pagamento is None
            assert m.db.session.query(m._situacao_assinatura_admin_sql()).select_from(
                m.Empresa
            ).filter(m.Empresa.id == eid).scalar() == (
                "ativa" if liberado else "vencida"
            )
            assert (
                m._teares_publicados().filter(m.Tear.empresa_id == eid).count() == 1
            ) == liberado
        r = client.get(
            "/painel_malharia?secao=financeiro", base_url="https://localhost"
        )
        assert r.status_code == 200 and rotulo.encode() in r.data, (
            r.status_code,
            rotulo,
        )
        print("PORTAL_OK", rotulo)


v = fin.mes(t, 6)
conferir(t + timedelta(days=1), True, "Gratuidade em vigor")
r = client.get("/checkout", base_url="https://localhost")
assert r.status_code == 302 and "financeiro" in r.location
evento("recusada", v, "recusa-portal")
conferir(v + timedelta(days=4), True, "Pagamento recusado")
conferir(v + timedelta(days=5), False, "Publicação suspensa")
evento("aprovada", v + timedelta(days=6), "regular-portal")
conferir(v + timedelta(days=7), True, "Mensalidade confirmada")
evento("cancelada", v + timedelta(days=8), "fim-portal")
conferir(v + timedelta(days=9), True, "Assinatura cancelada")
conferir(fin.mes(t, 7), False, "Assinatura cancelada")
with m.app.app_context():
    emp = m.db.session.get(m.Empresa, eid)
    m.db.session.add(m.EmpresaArquivamento(empresa_id=eid, administrador="teste"))
    m.db.session.flush()
    assert m._teares_publicados().filter(m.Tear.empresa_id == eid).count() == 0
    m.db.session.rollback()
    emp.status_pagamento = "ativo"
    emp.data_pagamento = m.datetime.utcnow()
    m.db.session.flush()
    with patch.object(
        m.campanha_access, "relogio", return_value=literal(fin.mes(t, 7))
    ):
        assert emp.assinatura_ativa
        assert m._teares_publicados().filter(m.Tear.empresa_id == eid).count() == 1
    m.db.session.rollback()
print("CP045_PORTAL_OK")
