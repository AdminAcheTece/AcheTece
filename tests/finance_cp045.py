"""PostgreSQL descartável. Cada caso reverte todas as alterações."""

import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import psycopg

import cp045_finance as f
import cp045_mp_hml as mp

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

    def preparar_mp(self):
        self.a = f.reservar(self.db, self.c, 1, CNPJ, "ref")["id"]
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

    def test_ancora(self):
        t = datetime(2028, 1, 31, 12, tzinfo=f.BR)
        self.assertEqual(f.mes(t, 1).day, 29)
        self.assertEqual(f.mes(t, 2).day, 31)


if __name__ == "__main__":
    unittest.main(verbosity=2)
