"""PostgreSQL descartável. Cada caso reverte todas as alterações."""

import hmac
import time
import unittest
from contextlib import nullcontext
from datetime import timedelta
from unittest.mock import patch

from flask import Flask

import cp045_finance as f
import cp045_mp_hml as mp
import cp045_webhooks as wh

D = f.DIA
CNPJ = "12345678000195"


class Finance(unittest.TestCase):
    def setUp(self):
        self.q = self.db.execute
        self.c = self.campanha("1")
        self.c2 = self.campanha("2")
        self.q(
            """INSERT INTO cp045_fin.elegibilidade VALUES
            (%s,1,false,false,now(),now()+interval '1 day')""",
            (CNPJ,),
        )

    def campanha(self, nome):
        cid = self.q(
            "INSERT INTO public.campanhas_promocionais(nome,limite_vagas,meses_gratis,mensalidade_centavos) VALUES (%s,2,6,3700) RETURNING id",
            ("Teste " + nome,),
        ).fetchone()[0]
        self.q(
            """UPDATE public.campanhas_promocionais SET status='ativa',
            inicio_em=now()-interval '1 day',mp_plano_id=%s WHERE id=%s""",
            (nome, cid),
        )
        self.q(
            "INSERT INTO public.campanhas_vagas SELECT %s,i,2 FROM generate_series(1,2) i",
            (cid,),
        )
        return cid

    def evento(self, tipo, t, ciclo=1, pid="p", chave="e", valor=3700):
        with patch.object(f, "_agora", return_value=t):
            return f.registrar(
                self.db,
                "sub",
                chave,
                tipo,
                t,
                ciclo=ciclo,
                pagamento=pid,
                centavos=valor,
            )

    def estado(self, t):
        return f.situacao(self.db, "sub", t)

    def cancelar(self, t):
        with patch.object(f, "_agora", return_value=t):
            f.registrar(self.db, "sub", "cancel", "cancelada", t)

    def preparar_mp(self, calendario=None):
        self.a = f.reservar(self.db, self.c, 1, CNPJ, "ref")["id"]
        if calendario:
            wh.preparar(
                self.db,
                self.a,
                conta=10,
                aplicativo=20,
                pagador=30,
                aceite="v1",
                calendario=calendario,
            )
        else:
            f.encaminhar(self.db, self.a)
        inicio = self.q("SELECT clock_timestamp()").fetchone()[0]
        self.v = f.mes(inicio, 6)
        mensal = {
            "frequency": 1,
            "frequency_type": "months",
            "currency_id": "BRL",
            "transaction_amount": 37,
        }
        self.plano = {
            "live_mode": False,
            "id": "1",
            "status": "active",
            "collector_id": 10,
            "application_id": 20,
            "auto_recurring": {
                **mensal,
                "free_trial": {"frequency": 6, "frequency_type": "months"},
            },
        }
        self.sub = {
            "live_mode": False,
            "id": "sub",
            "status": "authorized",
            "preapproval_plan_id": "1",
            "external_reference": "ref",
            "collector_id": 10,
            "application_id": 20,
            "payer_id": 30,
            "auto_recurring": mensal,
            "date_created": inicio.isoformat(),
            "next_payment_date": self.v.isoformat(),
            "summarized": {
                "charged_quantity": 0,
                "charged_amount": 0,
                "pending_charge_quantity": 0,
                "pending_charge_amount": 0,
            },
        }

    def webhook(self, calendario="meses"):
        self.preparar_mp(calendario)
        self.segredo = b"segredo-apenas-para-testes"
        app = Flask(__name__)
        app.register_blueprint(
            wh.criar_blueprint(lambda: nullcontext(self.db), self.segredo)
        )
        self.client = app.test_client()
        self.api = {
            ("preapproval_plan", "1"): self.plano,
            ("authorized_payments/search", "sub"): {
                "paging": {"total": 0},
                "results": [],
            },
            ("preapproval", "sub"): self.sub,
        }

    def enviar(
        self,
        pedido="req",
        recurso="sub",
        assunto="subscription_preapproval",
        desvio=0,
        extra="",
        assinatura=None,
        **msg,
    ):
        ts = int(time.time()) + desvio
        digest = hmac.digest(
            self.segredo,
            f"id:{recurso.lower()};request-id:{pedido};ts:{ts};".encode(),
            "sha256",
        ).hex()
        return self.client.post(
            "/hml/cp045/webhook?data.id=" + recurso + extra,
            headers={
                "X-Signature": assinatura or f"ts={ts},v1={digest}",
                "X-Request-Id": pedido,
            },
            json={"data": {"id": recurso}, "type": assunto, "live_mode": False, **msg},
        ).status_code

    def processar(self):
        return wh.processar(self.db, lambda tipo, codigo: self.api[tipo, codigo])

    def test_wh_assinatura(self):
        self.webhook()
        for params in [
            {"assinatura": "ts=1,v1=00"},
            {"desvio": -310},
            {"desvio": 310},
            {"extra": "&data.id=sub"},
            {"assinatura": "ts=1,ts=2"},
        ]:
            self.assertEqual(self.enviar(**params), 401)
        self.assertEqual(self.enviar(live_mode=True), 400)
        self.assertEqual(self.enviar(data={"id": "outra"}), 400)
        self.assertIsNone(self.processar())
        self.assertFalse(
            self.q(
                "SELECT has_table_privilege('cp045_operador','cp045_fin.caixa','SELECT')"
            ).fetchone()[0]
        )

    def test_wh_reentrega(self):
        self.webhook()
        self.assertEqual(self.enviar(status="cancelled"), 202)
        self.assertEqual(self.enviar(), 202)
        self.assertEqual(self.enviar(recurso="outra"), 409)
        self.assertEqual(self.processar(), "aplicado")
        self.assertIsNone(self.processar())
        self.enviar("outro")
        self.assertEqual(self.processar(), "repetido")
        self.assertEqual(
            self.q("SELECT count(*) FROM cp045_fin.contrato").fetchone()[0], 1
        )

    def test_wh_cancelamento(self):
        self.webhook()
        self.enviar()
        self.assertEqual(self.processar(), "aplicado")
        self.sub.update(
            status="cancelled",
            last_modified=self.q("SELECT clock_timestamp()").fetchone()[0].isoformat(),
        )
        self.enviar("cancel")
        self.assertEqual(self.processar(), "aplicado")
        self.assertTrue(self.estado(self.v - D)["acesso"])
        self.assertFalse(self.estado(self.v)["acesso"])
        self.assertEqual(self.estado(self.v)["estado"], "cancelada")

    def acesso(self, agora, esperado, liberado):
        acesso = self.q(
            "SELECT estado,liberado,ate FROM cp045_fin.acessos(%s) WHERE empresa_id=1",
            (agora,),
        ).fetchone()
        self.assertIsNotNone(acesso)
        self.assertEqual(acesso[:2], (esperado, liberado))
        calculo = self.estado(agora)
        self.assertEqual(calculo["acesso"], liberado)
        self.assertEqual(calculo["estado"], esperado)
        if esperado != "conciliar":
            self.assertEqual(calculo["ate"], acesso[2])

    def test_acesso_inadimplencia(self):
        self.webhook()
        self.enviar()
        self.processar()
        self.acesso(self.v - D, "gratuita", True)
        self.acesso(self.v, "aguardando", False)
        self.evento("recusada", self.v)
        self.evento("recusada", self.v + D, pid="nova", chave="tentativa")
        self.acesso(self.v + 5 * D - timedelta(seconds=1), "tolerancia", True)
        self.acesso(self.v + 5 * D, "suspensa", False)
        self.acesso(self.v + 30 * D, "cancelar", False)
        self.cancelar(self.v + 30 * D)
        self.acesso(self.v + 31 * D, "cancelada", False)

    def test_acesso_regularizacao(self):
        self.webhook()
        self.enviar()
        self.processar()
        self.evento("recusada", self.v)
        self.acesso(self.v + 6 * D, "suspensa", False)
        self.evento("aprovada", self.v + 7 * D, chave="regular")
        self.acesso(self.v + 7 * D, "paga", True)
        self.cancelar(self.v + 8 * D)
        self.acesso(self.v + 9 * D, "cancelada", True)
        self.acesso(f.mes(mp.data(self.sub["date_created"]), 7), "cancelada", False)

    def test_acesso_cancelamento_dias(self):
        self.webhook("dias180")
        fim = mp.data(self.sub["date_created"]) + 180 * D
        self.sub["next_payment_date"] = fim.isoformat()
        self.enviar()
        self.processar()
        self.cancelar(fim - D)
        self.acesso(fim - timedelta(seconds=1), "cancelada", True)
        self.acesso(fim, "cancelada", False)
        self.assertFalse(
            self.q(
                "SELECT has_function_privilege('cp045_operador','cp045_fin.acessos(timestamptz)','EXECUTE')"
            ).fetchone()[0]
        )


def executar(c):
    from cp045_730 import autorizado, exigir

    exigir(autorizado(c))
    casos = (
        "wh_assinatura",
        "wh_reentrega",
        "wh_cancelamento",
        "acesso_inadimplencia",
        "acesso_regularizacao",
        "acesso_cancelamento_dias",
    )
    with c.transaction(force_rollback=True):
        c.execute(
            "SET LOCAL lock_timeout='2s'; SET LOCAL statement_timeout='5s'; SELECT pg_advisory_xact_lock(450731)"
        )
        c.execute(
            "LOCK TABLE public.campanhas_promocionais,cp045_fin.caixa IN SHARE ROW EXCLUSIVE MODE"
        )
        exigir(
            c.execute(
                "SELECT NOT EXISTS(SELECT FROM public.campanhas_promocionais) AND NOT EXISTS(SELECT FROM cp045_fin.caixa)"
            ).fetchone()[0]
        )
        for nome in casos:
            with c.transaction(force_rollback=True):
                teste = Finance("test_" + nome)
                teste.db = c
                teste.debug()
    exigir(
        c.execute(
            "SELECT NOT EXISTS(SELECT FROM public.campanhas_promocionais) AND NOT EXISTS(SELECT FROM cp045_fin.caixa) AND NOT EXISTS(SELECT FROM cp045_fin.contrato)"
        ).fetchone()[0]
    )
    print("CP045HML730 seis_casos_revertidos", flush=True)
