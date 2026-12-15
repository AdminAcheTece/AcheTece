"""PostgreSQL descartável. Cada caso reverte todas as alterações."""

import hmac
import os
import time
import unittest
from contextlib import nullcontext
from datetime import datetime, timedelta
from unittest.mock import patch

import psycopg
from flask import Flask

import cp045_finance as f
import cp045_mp_hml as mp
import cp045_webhooks as wh

D = f.DIA
CNPJ = "12345678000195"


class Finance(unittest.TestCase):
    def setUp(self):
        self.assertEqual(os.getenv("PGDATABASE"), "achetece_cp045_ci")
        self.assertEqual(os.getenv("PGHOST"), "127.0.0.1")
        self.db = psycopg.connect("")
        self.addCleanup(self.db.close)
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

    def iniciar(self):
        self.a = f.reservar(self.db, self.c, 1, CNPJ, "ref")["id"]
        self.assertEqual(f.encaminhar(self.db, self.a), "ref")
        with self.assertRaises(ValueError):
            f.encaminhar(self.db, self.a)
        self.t = self.q(
            "SELECT criado_em FROM public.campanhas_adesoes WHERE id=%s", (self.a,)
        ).fetchone()[0]
        self.v = f.mes(self.t, 6)
        self.assertTrue(f.confirmar(self.db, self.a, "sub", "v1", "aut", self.t))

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

    def test_732_mudanca_entre_reserva_e_envio(self):
        r = f.reservar(self.db, self.c, 1, CNPJ, "alterada")
        self.q("UPDATE cp045_fin.elegibilidade SET ja_pagou=true")
        with self.assertRaises(ValueError):
            wh.preparar(
                self.db, r["id"], conta=10, aplicativo=20, pagador=30, aceite="v1"
            )
        self.assertIsNone(self.q("SELECT FROM cp045_fin.intencao").fetchone())
        self.assertEqual(
            self.q("SELECT status FROM public.campanhas_adesoes").fetchone()[0],
            "reservada",
        )

    def test_732_empresa_e_pagador_entre_campanhas(self):
        self.preparar_mp("meses")
        outro = "22222222000122"
        self.q(
            "INSERT INTO cp045_fin.elegibilidade VALUES (%s,1,false,false,now(),now()+interval '1 hour')",
            (outro,),
        )
        with self.assertRaises(ValueError):
            f.reservar(self.db, self.c2, 1, outro, "outra")
        self.q(
            "UPDATE cp045_fin.elegibilidade SET empresa_id=2 WHERE cnpj=%s", (outro,)
        )
        a = f.reservar(self.db, self.c2, 2, outro, "outra")
        with self.assertRaisesRegex(mp.Conciliar, "pagador"):
            wh.preparar(
                self.db, a["id"], conta=10, aplicativo=20, pagador=30, aceite="v1"
            )
        self.assertEqual(
            self.q("SELECT count(*) FROM cp045_fin.intencao").fetchone()[0], 1
        )

    def test_732_sem_prova_de_teste(self):
        self.preparar_mp()
        for recurso in (self.plano, self.sub):
            for valor in (True, None, 0, "false"):
                with (
                    patch.dict(recurso, {"live_mode": valor}),
                    self.assertRaises(mp.Conciliar),
                ):
                    self.verificar_mp()
            with patch.dict(recurso), self.assertRaises(mp.Conciliar):
                del recurso["live_mode"]
                self.verificar_mp()
        self.assertIsNone(self.q("SELECT FROM cp045_fin.contrato").fetchone())

    def test_732_fatura_ou_consulta_incompleta(self):
        self.webhook()
        for i, pagina in enumerate(
            [
                {},
                {"paging": {"total": 1}, "results": []},
                {"paging": {"total": False}, "results": []},
                {"paging": {"total": 0}, "results": [{"id": "cobrada"}]},
            ]
        ):
            self.api["authorized_payments/search", "sub"] = pagina
            self.enviar("request" + str(i))
            self.assertEqual(self.processar(), "pendente")
        self.assertIsNone(self.q("SELECT FROM cp045_fin.contrato").fetchone())

    def test_732_sem_antecipacao_de_um_segundo(self):
        self.webhook("dias180")
        inicio = mp.data(self.sub["date_created"])
        self.sub["next_payment_date"] = (
            inicio + 180 * D - timedelta(seconds=1)
        ).isoformat()
        self.enviar()
        self.assertEqual(self.processar(), "pendente")
        self.assertIsNone(self.q("SELECT FROM cp045_fin.contrato").fetchone())

    def test_cnpj(self):
        self.iniciar()
        self.assertFalse(f.confirmar(self.db, self.a, "sub", "v1", "aut", self.t))
        self.cancelar(self.t + D)
        self.assertTrue(self.estado(self.v - D)["acesso"])
        self.assertFalse(self.estado(self.v)["acesso"])
        with self.assertRaises(psycopg.errors.UniqueViolation):
            f.reservar(self.db, self.c2, 1, CNPJ, "outra")

    def test_elegibilidade(self):
        for coluna in ("ja_pagou", "ja_usou"):
            self.q("UPDATE cp045_fin.elegibilidade SET " + coluna + "=true")
            with self.assertRaises(ValueError):
                f.reservar(self.db, self.c, 1, CNPJ, "outro")
            self.q("UPDATE cp045_fin.elegibilidade SET " + coluna + "=false")
        self.q("DELETE FROM cp045_fin.elegibilidade")
        with self.assertRaises(ValueError):
            f.reservar(self.db, self.c, 1, CNPJ, "ref")

    def test_reserva(self):
        f.reservar(self.db, self.c, 1, CNPJ, "r")
        self.assertEqual(
            self.q(
                "SELECT reserva_expira_em-criado_em FROM public.campanhas_adesoes WHERE referencia_externa='r'"
            ).fetchone()[0],
            timedelta(minutes=30),
        )
        with self.assertRaises(psycopg.errors.UniqueViolation):
            f.reservar(self.db, self.c2, 1, CNPJ, "outra")

    def test_dias(self):
        self.iniciar()
        self.evento("recusada", self.v)
        self.evento("recusada", self.v + D, pid="b", chave="b")
        for dias, esperado in [
            (4, "tolerancia"),
            (5, "suspensa"),
            (29, "suspensa"),
            (30, "cancelar"),
        ]:
            self.assertEqual(self.estado(self.v + dias * D)["estado"], esperado)
        with self.assertRaises(ValueError):
            self.evento("aprovada", self.v + 30 * D, chave="tardia")

    def test_cancelamento_pendente(self):
        self.iniciar()
        self.evento("recusada", self.v)
        self.assertEqual(
            self.q("SELECT solicitar_em FROM cp045_fin.cancelamentos").fetchone()[0],
            self.v + 30 * D,
        )
        self.cancelar(self.v + 30 * D)
        self.assertIsNone(self.q("SELECT * FROM cp045_fin.cancelamentos").fetchone())
        self.assertEqual(self.estado(self.v + 31 * D)["estado"], "cancelada")

    def test_chave_em_conflito(self):
        self.iniciar()
        self.evento("recusada", self.v)
        with self.assertRaises(ValueError):
            self.evento("aprovada", self.v + D)
        self.assertEqual(self.estado(self.v + D)["pagas"], 0)

    def test_limite_reserva(self):
        r = f.reservar(self.db, self.c, 1, CNPJ, "limite")
        f.encaminhar(self.db, r["id"])
        fim = r["reserva_expira_em"]
        with patch.object(f, "_agora", return_value=fim), self.assertRaises(ValueError):
            f.confirmar(
                self.db, r["id"], "sub", "v1", "aut", fim - timedelta(minutes=1)
            )
        self.assertIsNone(self.q("SELECT FROM cp045_fin.contrato").fetchone())

    def test_entrega_reutilizada(self):
        self.iniciar()
        self.evento("recusada", self.v)
        self.assertFalse(self.evento("recusada", self.v, chave="segunda"))
        with self.assertRaises(ValueError):
            self.evento("aprovada", self.v + D, chave="segunda")
        self.assertEqual(self.estado(self.v + D)["pagas"], 0)
        self.assertFalse(f.confirmar(self.db, self.a, "sub", "v1", "outro", self.t))
        self.assertEqual(
            self.q("SELECT count(*) FROM cp045_fin.entrega").fetchone()[0], 4
        )

    def test_ciclo(self):
        self.iniciar()
        self.evento("recusada", self.v)
        self.evento("aprovada", self.v + 6 * D, chave="rec")
        self.assertTrue(self.estado(self.v + 6 * D)["acesso"])
        self.assertEqual(self.estado(self.v + 6 * D)["ate"], f.mes(self.t, 7))
        self.evento("aprovada", f.mes(self.t, 7), 2, "p2", "ok2")
        self.cancelar(f.mes(self.t, 7) + D)
        self.assertTrue(self.estado(f.mes(self.t, 8) - D)["acesso"])
        self.assertFalse(self.estado(f.mes(self.t, 8))["acesso"])
        self.assertEqual(
            self.q(
                "SELECT count(distinct tipo),count(*) FROM cp045_fin.aviso"
            ).fetchone(),
            (11, 12),
        )

    def test_repeticao(self):
        self.iniciar()
        self.assertTrue(self.evento("aprovada", self.v))
        self.assertFalse(self.evento("aprovada", self.v))
        self.assertFalse(self.evento("aprovada", self.v, chave="reenvio"))
        with self.assertRaises(ValueError):
            self.evento("aprovada", self.v, pid="p2", chave="outra")
        self.assertEqual(self.estado(self.v)["pagas"], 1)
        self.evento("estornada", self.v + D, chave="ext")
        self.assertEqual(self.estado(self.v + D)["estado"], "conciliar")

    def test_invalido(self):
        self.iniciar()
        for instante, valor in [(self.v - D, 3700), (self.v, 1)]:
            with self.assertRaises(ValueError):
                self.evento("aprovada", instante, valor=valor)
        self.assertEqual(self.estado(self.v)["pagas"], 0)

    def test_historico(self):
        self.iniciar()
        with self.assertRaises(psycopg.Error), self.db.transaction():
            self.q("DELETE FROM cp045_fin.evento")
        with self.assertRaises(psycopg.errors.RaiseException), self.db.transaction():
            self.q("TRUNCATE cp045_fin.evento CASCADE")
        self.assertFalse(
            self.q(
                "SELECT has_schema_privilege('cp045_operador','cp045_fin','USAGE')"
            ).fetchone()[0]
        )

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

    def verificar_mp(self):
        def simular(recurso, codigo):
            return {
                ("preapproval_plan", "1"): self.plano,
                ("authorized_payments/search", "sub"): {
                    "paging": {"total": 0},
                    "results": [],
                },
                ("preapproval", "sub"): self.sub,
            }[recurso, codigo]

        return mp.verificar(
            self.db,
            self.a,
            "sub",
            conta=10,
            app=20,
            pagador=30,
            aceite="v1",
            consultar=simular,
        )

    def test_mp_180_dias_nao_sao_seis_meses(self):
        self.preparar_mp()
        inicio = datetime(2026, 12, 15, 14, 27, 22, tzinfo=f.BR)
        proxima = datetime(2027, 6, 13, 14, 27, 21, tzinfo=f.BR)
        self.assertEqual((proxima.date() - inicio.date()).days, 180)
        self.assertEqual(f.mes(inicio, 6).day, 15)
        self.sub.update(
            date_created=inicio.isoformat(), next_payment_date=proxima.isoformat()
        )
        with self.assertRaisesRegex(mp.Conciliar, "primeira cobrança"):
            self.verificar_mp()
        self.assertIsNone(self.q("SELECT 1 FROM cp045_fin.contrato").fetchone())

    def test_mp_resumo_ausente_nao_equivale_a_zero(self):
        self.preparar_mp()
        self.sub["summarized"] = {}
        with self.assertRaises(mp.Conciliar):
            self.verificar_mp()
        self.assertIsNone(self.q("SELECT 1 FROM cp045_fin.contrato").fetchone())

    def test_mp_autorizacao(self):
        self.preparar_mp()
        self.assertTrue(self.verificar_mp())
        self.assertFalse(self.verificar_mp())
        self.assertEqual(self.estado(self.v - D)["estado"], "gratuita")
        self.assertEqual(self.estado(self.v)["pagas"], 0)

    def test_mp_divergencias(self):
        self.preparar_mp()
        for alvo, campo, v in [
            (self.sub, "live_mode", True),
            (self.sub, "status", "pending"),
            (self.sub, "payer_id", 31),
            (self.sub, "collector_id", 11),
            (self.plano, "application_id", 21),
            (self.sub, "external_reference", "outra"),
            (self.sub, "preapproval_plan_id", "2"),
            (self.plano["auto_recurring"]["free_trial"], "frequency", 5),
            (self.sub["auto_recurring"], "transaction_amount", 38),
            (self.plano["auto_recurring"], "currency_id", "USD"),
            (self.sub["summarized"], "charged_amount", 37),
            (self.sub["summarized"], "pending_charge_quantity", 1),
            (self.sub, "next_payment_date", (self.v - D).isoformat()),
            (self.sub, "next_payment_date", None),
        ]:
            with (
                self.subTest(campo=campo),
                patch.dict(alvo, {campo: v}),
                self.assertRaises(mp.Conciliar),
            ):
                self.verificar_mp()
        self.assertIsNone(self.q("SELECT 1 FROM cp045_fin.contrato").fetchone())

    def test_mp_sem_reenvio(self):
        self.preparar_mp()
        with self.assertRaises(mp.Conciliar):
            mp.consulta_teste("invalido")
        with patch("cp045_mp_hml.requests.Session") as sessao:
            get = sessao.return_value.__enter__.return_value.get
            get.side_effect = mp.requests.Timeout()
            with self.assertRaises(mp.Conciliar):
                mp.verificar(
                    self.db,
                    self.a,
                    "sub",
                    conta=10,
                    app=20,
                    pagador=30,
                    aceite="v1",
                    consultar=mp.consulta_teste("TEST-ficticio"),
                )
            self.assertEqual(get.call_count, 1)
        self.assertIsNone(self.q("SELECT 1 FROM cp045_fin.contrato").fetchone())
        with self.assertRaises(ValueError):
            f.encaminhar(self.db, self.a)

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

    def test_wh_calendario_dias(self):
        self.webhook("dias180")
        inicio = mp.data(self.sub["date_created"])
        fim = inicio + 180 * D
        self.sub["next_payment_date"] = fim.isoformat()
        self.enviar()
        self.assertEqual(self.processar(), "aplicado")
        self.assertEqual(self.estado(fim)["ate"], fim)
        self.assertEqual(
            self.q(
                "SELECT programado FROM cp045_fin.aviso WHERE tipo='fim_15'"
            ).fetchone()[0],
            fim - 15 * D,
        )
        self.evento("aprovada", fim)
        self.assertEqual(self.estado(fim)["ate"], f.mes(fim, 1))

    def test_wh_revisao(self):
        self.webhook()
        self.sub["payer_id"] = 999
        self.enviar()
        for n in range(5):
            self.q("UPDATE cp045_fin.caixa SET proxima=now()")
            self.assertEqual(self.processar(), "revisar" if n == 4 else "pendente")
        self.assertIsNone(self.processar())
        self.assertEqual(
            self.q("SELECT count(*) FROM cp045_fin.processamento").fetchone()[0], 5
        )
        self.assertIsNone(self.q("SELECT 1 FROM cp045_fin.contrato").fetchone())

    def fatura(self):
        self.webhook()
        self.api["authorized_payments", "fat"] = {
            "live_mode": False,
            "id": "fat",
            "preapproval_id": "sub",
            "payment": {"id": 55, "status": "approved"},
            "external_reference": "ref",
            "currency_id": "BRL",
            "transaction_amount": 37,
            "debit_date": self.v.isoformat(),
        }
        self.api["v1/payments", "55"] = {
            "id": 55,
            "authorized_payment_id": "fat",
            "payer": {"id": 30},
            "live_mode": False,
            "collector_id": 10,
            "external_reference": "ref",
            "currency_id": "BRL",
            "transaction_amount": 37,
            "transaction_amount_refunded": 0,
            "captured": True,
            "status": "approved",
            "date_approved": self.v.isoformat(),
        }

    def test_wh_fatura_antes_da_assinatura(self):
        self.fatura()
        self.enviar("fat", "fat", "subscription_authorized_payment")
        self.assertEqual(self.processar(), "pendente")
        self.enviar()
        self.assertEqual(self.processar(), "aplicado")
        self.q("UPDATE cp045_fin.caixa SET proxima=now()")
        with patch.object(f, "_agora", return_value=self.v):
            self.assertEqual(self.processar(), "aplicado")
            self.enviar("pag", "55", "payment")
            self.assertEqual(self.processar(), "repetido")
        self.assertEqual(self.estado(self.v)["pagas"], 1)
        self.assertEqual(
            self.q(
                "SELECT count(*) FROM cp045_fin.aviso WHERE tipo='aprovacao'"
            ).fetchone()[0],
            1,
        )

    def test_wh_pagamento_invalido(self):
        self.fatura()
        self.enviar()
        self.assertEqual(self.processar(), "aplicado")
        with patch.object(f, "_agora", return_value=self.v):
            for campo, valor in {
                "live_mode": True,
                "transaction_amount": 38,
                "collector_id": 99,
                "payer": {"id": 31},
                "currency_id": "USD",
                "captured": False,
                "authorized_payment_id": "divergente",
                "external_reference": "outra",
                "date_approved": (self.v - D).isoformat(),
            }.items():
                with patch.dict(self.api["v1/payments", "55"], {campo: valor}):
                    self.enviar(campo, "fat", "subscription_authorized_payment")
                    self.assertEqual(self.processar(), "pendente")
        self.assertEqual(self.estado(self.v)["pagas"], 0)

    def test_wh_recuperar_sem_notificacao(self):
        self.fatura()
        self.enviar()
        self.assertEqual(self.processar(), "aplicado")
        pagina = {
            "results": [{"id": "fat", "preapproval_id": "sub"}],
            "paging": {"total": 2},
        }

        def buscar(tipo, sid):
            self.assertEqual((tipo, sid), ("authorized_payments/search", "sub"))
            return pagina

        with self.assertRaises(mp.Conciliar):
            wh.reconciliar(self.db, "sub", buscar)
        self.assertIsNone(self.processar())
        pagina["paging"]["total"] = 1
        with patch.object(f, "_agora", return_value=self.v):
            self.assertEqual(wh.reconciliar(self.db, "sub", buscar), 2)
            self.assertEqual(self.processar(), "repetido")
            self.assertEqual(self.processar(), "aplicado")
        self.assertEqual(self.estado(self.v)["pagas"], 1)

    def test_wh_contrato_preservado(self):
        self.webhook()
        self.enviar()
        self.assertEqual(self.processar(), "aplicado")
        self.sub["next_payment_date"] = (self.v - 2 * D).isoformat()
        self.enviar("ajuste")
        self.assertEqual(self.processar(), "pendente")
        self.assertEqual(self.estado(self.v - D)["ate"], self.v)
        with self.assertRaises(psycopg.errors.RaiseException), self.db.transaction():
            self.q("UPDATE cp045_fin.intencao SET calendario='dias180'")

    def test_wh_estorno(self):
        self.fatura()
        self.enviar()
        self.processar()
        with patch.object(f, "_agora", return_value=self.v + D):
            self.enviar("p1", "55", "payment")
            self.assertEqual(self.processar(), "aplicado")
            self.api["v1/payments", "55"].update(
                status="refunded", date_last_updated=(self.v + D).isoformat()
            )
            self.enviar("p2", "55", "payment")
            self.assertEqual(self.processar(), "aplicado")
        self.assertEqual(self.estado(self.v + D)["estado"], "conciliar")

    def test_dias_nao_antecipa_data_local(self):
        inicio = datetime(2026, 12, 15, 0, 0, 0, tzinfo=f.BR)
        self.assertFalse(f.prazo_180(inicio, inicio + 180 * D - timedelta(seconds=1)))
        self.assertTrue(f.prazo_180(inicio, inicio + 180 * D))

    def test_wh_mes_bloqueia_oferta_em_dias(self):
        self.webhook()
        self.sub["next_payment_date"] = (
            mp.data(self.sub["date_created"]) + 180 * D
        ).isoformat()
        self.enviar()
        self.assertEqual(self.processar(), "pendente")
        self.assertEqual(
            self.q("SELECT motivo FROM cp045_fin.caixa").fetchone()[0],
            "primeira cobrança",
        )
        self.assertIsNone(self.q("SELECT 1 FROM cp045_fin.contrato").fetchone())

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

    def test_ancora(self):
        t = datetime(2028, 1, 31, 12, tzinfo=f.BR)
        self.assertEqual(f.mes(t, 1).day, 29)
        self.assertEqual(f.mes(t, 2).day, 31)


if __name__ == "__main__":
    unittest.main(verbosity=2)
