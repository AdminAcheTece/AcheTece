"""PostgreSQL integration for CP045-HML.7.40; synthetic identities only."""
import os
import unittest
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta

import psycopg
import cp045_finance as fin
import cp045_webhooks as wh
from cp045_adapter_737b import (
    Ambiente, Historico, Oferta, Politica, Reserva,
)
from cp045_individual_740 import (
    preparar_adesao_individual, projetar_calendario_individual,
)
from cp045_trial_737a import Bloqueio, DAY


class Individual740(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert os.environ.get("GITHUB_ACTIONS") == "true"
        assert os.environ.get("CP045_DISPOSABLE") == "740"
        assert os.environ.get("CP045_CONNECTION_MODE") == "loopback-test"
        assert os.environ.get("PGHOST") == "127.0.0.1"
        assert os.environ.get("PGDATABASE") == "achetece_cp045_737c"
        assert not os.environ.get("RENDER_SERVICE_ID")
        cls.db = psycopg.connect(
            host="127.0.0.1", port=5432, dbname="achetece_cp045_737c",
            user="postgres", password="postgres", autocommit=True,
        )
        cls.addClassCleanup(cls.db.close)
        cls.now = cls.db.execute("SELECT clock_timestamp()").fetchone()[0]
        cls.start = cls.now - DAY
        cls.valid_until = cls.now + DAY
        cls.policy = Politica(
            "achetece-assinaturas-hml", "achetece_release_v1_test",
            74001, 74002, 74003, frozenset({10}), frozenset({30}),
        )
        cls.environment = Ambiente(
            "simulacao", cls.policy.servico, cls.policy.banco,
            {"id": 74001, "site_id": "MLB", "user_type": "test_user"},
            {"id": 74002, "site_id": "MLB", "user_type": "test_user"},
            {"id": 74003, "owner_id": 74001, "dedicada_hml": True},
            "fixture-local",
        )
        cls.cnpj = "74000000000140"
        cls.reference = "cp045-hml740-individual-0001"
        cls.campaign = cls.db.execute(
            """INSERT INTO public.campanhas_promocionais
               (nome,status,limite_vagas,meses_gratis,mensalidade_centavos,
                inicio_em,modalidade)
               VALUES('CP045 740 individual','ativa',2,6,3700,%s,'individual')
               RETURNING id""",
            (cls.start,),
        ).fetchone()[0]
        cls.db.execute(
            "INSERT INTO public.campanhas_vagas SELECT %s,i,2 FROM generate_series(1,2) i",
            (cls.campaign,),
        )
        cls.db.execute(
            "INSERT INTO cp045_fin.elegibilidade VALUES (%s,74011,false,false,%s,%s)",
            (cls.cnpj, cls.start, cls.valid_until),
        )
        cls.history = Historico(
            74011, cls.cnpj, 74002, cls.campaign, cls.reference,
            cls.start, cls.valid_until, True, 0, 0, 0, 0, "fixture-local",
        )
        cls.result = preparar_adesao_individual(
            cls.db, politica=cls.policy, ambiente=cls.environment,
            campanha=cls.campaign, empresa=74011, cnpj=cls.cnpj,
            referencia=cls.reference, aceite="aceite-hml-740-v1",
            versao="hml-740-v1", historico=cls.history,
        )
        cls.offer = Oferta(
            cls.campaign, "hml-740-v1", 6, 3700, 2,
            cls.start, None, True,
        )
        cls.reservation = Reserva(
            cls.campaign, "hml-740-v1", 74011, cls.cnpj, 74002,
            6, 3700, cls.result.vaga, cls.reference, "aceite-hml-740-v1",
            cls.result.criado_em, cls.result.reserva_expira_em,
        )
        cls.response = {
            "id": "synthetic-cp045-740",
            "status": "pending",
            "preapproval_plan_id": None,
            "live_mode": False,
            "collector_id": 74001,
            "application_id": 74003,
            "payer_id": 74002,
            "date_created": cls.result.criado_em.isoformat(),
            "next_payment_date": cls.result.minimo.isoformat(),
            "summarized": {
                "charged_quantity": 0, "charged_amount": 0,
                "pending_charge_quantity": 0, "pending_charge_amount": 0,
            },
            **cls.result.__dict__,
        }
        cls.response.update(cls.result.__dict__)
        cls.response.update(cls.result.payload if hasattr(cls.result, "payload") else {})
        cls.response["id"] = "synthetic-cp045-740"
        cls.response["status"] = "pending"
        cls.response["preapproval_plan_id"] = None
        cls.response["live_mode"] = False
        cls.response["collector_id"] = 74001
        cls.response["application_id"] = 74003
        cls.response["payer_id"] = 74002
        cls.response["date_created"] = cls.result.criado_em.isoformat()
        cls.response["next_payment_date"] = cls.result.minimo.isoformat()
        cls.response["summarized"] = {
            "charged_quantity": 0, "charged_amount": 0,
            "pending_charge_quantity": 0, "pending_charge_amount": 0,
        }
        cls.payload = {
            "external_reference": cls.reference,
            "auto_recurring": {
                "frequency": 1, "frequency_type": "months",
                "currency_id": "BRL", "transaction_amount": 37,
                "free_trial": {
                    "frequency": cls.result.dias_trial,
                    "frequency_type": "days",
                },
            },
        }
        cls.response.update(cls.payload)
        cls.invoices = {
            "consultada_para": "synthetic-cp045-740",
            "paging": {"total": 0}, "results": [],
        }

    def test_01_individual_reservation_terms_and_payer_guard(self):
        row = self.db.execute(
            """SELECT a.status,a.mp_assinatura_id,a.confirmada_em,c.modalidade,
                      c.mp_plano_id
               FROM public.campanhas_adesoes a
               JOIN public.campanhas_promocionais c ON c.id=a.campanha_id
               WHERE a.id=%s""",
            (self.result.adesao,),
        ).fetchone()
        self.assertEqual(row, ("reservada", None, None, "individual", None))
        self.assertEqual(self.result.status, "reservada")
        self.assertFalse(self.result.checkout_liberado)
        self.assertFalse(self.result.acesso_liberado)
        self.assertFalse(self.result.contrato_confirmado)
        self.assertEqual(
            self.db.execute(
                "SELECT adesao,modalidade FROM cp045_fin.pagador_guard WHERE pagador=74002"
            ).fetchone(),
            (self.result.adesao, "individual"),
        )
        self.assertEqual(
            self.db.execute(
                "SELECT count(*) FROM cp045_fin.intencao WHERE adesao=%s",
                (self.result.adesao,),
            ).fetchone()[0],
            0,
        )
        print("CP045_740_INDIVIDUAL_TERMS_AND_GUARD_OK", flush=True)

    def test_02_shared_webhook_transition_remains_blocked_for_individual(self):
        with self.assertRaises(psycopg.errors.CheckViolation):
            wh.preparar(
                self.db, self.result.adesao, conta=74001, aplicativo=74003,
                pagador=74002, aceite="aceite-hml-740-v1", calendario="meses",
            )
        self.assertEqual(
            self.db.execute(
                "SELECT status FROM public.campanhas_adesoes WHERE id=%s",
                (self.result.adesao,),
            ).fetchone()[0],
            "reservada",
        )
        self.assertEqual(
            self.db.execute(
                "SELECT count(*) FROM cp045_fin.intencao WHERE adesao=%s",
                (self.result.adesao,),
            ).fetchone()[0],
            0,
        )
        print("CP045_740_INDIVIDUAL_SHARED_TRANSITION_BLOCKED_OK", flush=True)

    def test_03_calendar_projection_is_read_only_and_pre_provider(self):
        projected = projetar_calendario_individual(
            self.db, self.result.adesao, self.policy, self.environment,
            self.offer, self.reservation, self.history, self.response, self.invoices,
        )
        self.assertGreaterEqual(projected["primeira_prevista"], self.result.minimo)
        self.assertFalse(projected["checkout_liberado"])
        self.assertFalse(projected["acesso_liberado"])
        self.assertFalse(projected["contrato_confirmado"])
        self.assertEqual(projected["simulacao_compativel"], True)
        print("CP045_740_CALENDAR_PROJECTION_OK", flush=True)

    def test_04_terms_are_immutable(self):
        with self.assertRaises(psycopg.Error):
            self.db.execute(
                "UPDATE cp045_fin.individual_termos SET dias=dias+1 WHERE adesao=%s",
                (self.result.adesao,),
            )
        print("CP045_740_TERMS_IMMUTABLE_OK", flush=True)

    def test_05_invalid_history_rolls_back_reservation_atomically(self):
        cnpj = "74000000000240"
        campaign = self.db.execute(
            """INSERT INTO public.campanhas_promocionais
               (nome,status,limite_vagas,meses_gratis,mensalidade_centavos,
                inicio_em,modalidade)
               VALUES('CP045 740 rollback','ativa',1,6,3700,%s,'individual')
               RETURNING id""",
            (self.start,),
        ).fetchone()[0]
        self.db.execute(
            "INSERT INTO public.campanhas_vagas SELECT %s,1,1",
            (campaign,),
        )
        self.db.execute(
            "INSERT INTO cp045_fin.elegibilidade VALUES (%s,74022,false,false,%s,%s)",
            (cnpj, self.start, self.valid_until),
        )
        ref = "cp045-hml740-individual-rollback"
        bad = Historico(
            74022, cnpj, 74023, campaign, ref,
            self.start, self.valid_until, False, 0, 0, 0, 0, "fixture-local",
        )
        policy = replace(self.policy, comprador=74023)
        bad_environment = replace(
            self.environment,
            comprador={"id": 74023, "site_id": "MLB", "user_type": "test_user"},
        )
        with self.assertRaises(Bloqueio):
            preparar_adesao_individual(
                self.db, politica=policy, ambiente=bad_environment,
                campanha=campaign, empresa=74022, cnpj=cnpj,
                referencia=ref, aceite="aceite-invalid", versao="hml-740-v1",
                historico=bad,
            )
        self.assertEqual(
            self.db.execute(
                "SELECT count(*) FROM public.campanhas_adesoes WHERE campanha_id=%s",
                (campaign,),
            ).fetchone()[0],
            0,
        )
        print("CP045_740_INVALID_HISTORY_ROLLBACK_OK", flush=True)

    def test_06_shared_mode_path_is_preserved(self):
        cnpj = "74000000000440"
        campaign = self.db.execute(
            """INSERT INTO public.campanhas_promocionais
               (nome,status,limite_vagas,meses_gratis,mensalidade_centavos,
                inicio_em,mp_plano_id)
               VALUES('CP045 740 shared','ativa',1,6,3700,%s,'fixture-shared-plan-740')
               RETURNING id""",
            (self.start,),
        ).fetchone()[0]
        self.db.execute(
            "INSERT INTO public.campanhas_vagas SELECT %s,1,1",
            (campaign,),
        )
        self.db.execute(
            "INSERT INTO cp045_fin.elegibilidade VALUES (%s,74044,false,false,%s,%s)",
            (cnpj, self.start, self.valid_until),
        )
        ref = "cp045-hml740-shared-0001"
        reserved = fin.reservar(self.db, campaign, 74044, cnpj, ref)
        wh.preparar(
            self.db, reserved["id"], conta=74001, aplicativo=74003,
            pagador=74045, aceite="shared-accept-740", calendario="meses",
        )
        self.assertEqual(
            self.db.execute(
                "SELECT status FROM public.campanhas_adesoes WHERE id=%s",
                (reserved["id"],),
            ).fetchone()[0],
            "aguardando_provedor",
        )
        self.assertEqual(
            self.db.execute(
                "SELECT adesao,modalidade FROM cp045_fin.pagador_guard WHERE pagador=74045"
            ).fetchone(),
            (reserved["id"], "compartilhada"),
        )
        print("CP045_740_SHARED_PATH_PRESERVED_OK", flush=True)

    def test_07_no_financial_contract_or_access_created(self):
        for table in ("contrato", "evento", "tentativa", "caixa"):
            self.assertEqual(
                self.db.execute("SELECT count(*) FROM cp045_fin." + table).fetchone()[0],
                0,
                table,
            )
        self.assertEqual(
            self.db.execute(
                "SELECT count(*) FROM cp045_fin.acessos(%s)", (self.now,)
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute(
                """SELECT count(*) FROM public.campanhas_adesoes
                   WHERE confirmada_em IS NOT NULL OR mp_assinatura_id IS NOT NULL"""
            ).fetchone()[0],
            0,
        )
        print("CP045_740_NO_FINANCIAL_EFFECT_OK", flush=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
