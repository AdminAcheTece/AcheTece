"""CP045 HML 7.41 integrated individual path; disposable PostgreSQL only."""
import os
import unittest
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import psycopg

from cp045_adapter_737b import Ambiente, Historico, Politica
from cp045_individual import Evidencia, Pedido, ensaiar
from cp045_trial_737a import Bloqueio, DAY


class IndividualIntegrated741(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert os.environ.get("GITHUB_ACTIONS") == "true"
        assert os.environ.get("CP045_DISPOSABLE") == "741"
        assert os.environ.get("PGHOST") == "127.0.0.1"
        assert os.environ.get("PGDATABASE") == "achetece_cp045_737c"
        assert not os.environ.get("RENDER_SERVICE_ID")
        cls.db = psycopg.connect(
            host="127.0.0.1", port=5432, dbname="achetece_cp045_737c",
            user="postgres", password="postgres", autocommit=True,
        )
        cls.addClassCleanup(cls.db.close)
        q = cls.db.execute
        assert q("SELECT count(*) FROM public.cp045_schema_migrations WHERE version='009_cp045_individual_hml'").fetchone()[0] == 1
        assert q("SELECT count(*) FROM public.cp045_schema_migrations WHERE version='010_cp045_eligibilidade_hml'").fetchone()[0] == 1

        cls.now = q("SELECT clock_timestamp()").fetchone()[0]
        cls.start = cls.now - DAY
        cls.valid_until = cls.now + timedelta(days=2)
        cls.company = 74101
        cls.cnpj = "74100000000141"
        cls.payer = 74112
        cls.account = 74111
        cls.application = 74113
        q("""INSERT INTO public.empresa
             (id,nome,apelido,senha,email,data_pagamento,status_pagamento)
             VALUES (%s,'CP045 HML 741','cp045-741','fixture','cp045-741@example.invalid',NULL,'pendente')""",
          (cls.company,))
        cls.campaign = q("""INSERT INTO public.campanhas_promocionais
             (nome,status,limite_vagas,meses_gratis,mensalidade_centavos,
              inicio_em,modalidade)
             VALUES ('individual 741','ativa',2,6,3700,%s,'individual')
             RETURNING id""", (cls.start,)).fetchone()[0]
        q("INSERT INTO public.campanhas_vagas SELECT %s,i,2 FROM generate_series(1,2) i", (cls.campaign,))
        q("""INSERT INTO cp045_fin.elegibilidade
             (cnpj,empresa_id,ja_pagou,ja_usou,verificada_em,valida_ate)
             VALUES (%s,%s,false,false,%s,%s)""",
          (cls.cnpj,cls.company,cls.start,cls.valid_until))

        cls.pedido = Pedido(
            cls.campaign,cls.company,cls.cnpj,cls.account,cls.application,
            cls.payer,"aceite-individual-741",6,3700,"v1",
        )
        cls.politica = Politica(
            "achetece-assinaturas-hml","achetece_release_v1_test",
            cls.account,cls.payer,cls.application,frozenset({74110}),frozenset({74130}),
        )
        cls.ambiente = Ambiente(
            "simulacao","achetece-assinaturas-hml","achetece_release_v1_test",
            {"id":cls.account,"site_id":"MLB","user_type":"test_user"},
            {"id":cls.payer,"site_id":"MLB","user_type":"test_user"},
            {"id":cls.application,"owner_id":cls.account,"dedicada_hml":True},
            "fixture-local",
        )

    def simulator(self, *, payer=None, live_mode=False, early=False):
        def run(proposta):
            historico = Historico(
                self.company,self.cnpj,self.payer,self.campaign,proposta.referencia,
                self.start,self.valid_until,True,0,0,0,0,"fixture-local",
            )
            proxima = proposta.primeira - timedelta(seconds=1) if early else proposta.primeira
            pending = {
                "id":"synthetic-741-sub",
                "status":"pending",
                "preapproval_plan_id":None,
                "live_mode":live_mode,
                "external_reference":proposta.referencia,
                "collector_id":self.account,
                "application_id":self.application,
                "payer_id":self.payer if payer is None else payer,
                "auto_recurring":{
                    "frequency":1,"frequency_type":"months","currency_id":"BRL",
                    "transaction_amount":Decimal(self.pedido.centavos)/100,
                    "free_trial":{"frequency":proposta.dias,"frequency_type":"days"},
                },
                "date_created":proposta.emitida.isoformat(),
                "next_payment_date":proxima.isoformat(),
                "summarized":{
                    "charged_quantity":0,"charged_amount":0,
                    "pending_charge_quantity":0,"pending_charge_amount":0,
                },
            }
            faturas={"consultada_para":"synthetic-741-sub","paging":{"total":0},"results":[]}
            return Evidencia(
                proposta,pending,True,0,True,True,True,0,0,0,
                self.politica,self.ambiente,historico,faturas,
            )
        return run

    def assert_rolled_back(self):
        q=self.db.execute
        self.assertEqual(q("SELECT count(*) FROM public.campanhas_adesoes WHERE campanha_id=%s",(self.campaign,)).fetchone()[0],0)
        self.assertEqual(q("""SELECT count(*) FROM cp045_fin.individual_termos t
            JOIN public.campanhas_adesoes a ON a.id=t.adesao
            WHERE a.campanha_id=%s""",(self.campaign,)).fetchone()[0],0)
        self.assertEqual(q("SELECT count(*) FROM cp045_fin.pagador_guard WHERE pagador=%s",(self.payer,)).fetchone()[0],0)
        for table in ("contrato","evento","tentativa","caixa"):
            self.assertEqual(q("SELECT count(*) FROM cp045_fin."+table).fetchone()[0],0)
        print("CP045_741_ROLLBACK_NO_FINANCIAL_EFFECT_OK",flush=True)

    def test_01_integrated_individual_terms_path(self):
        proposta=ensaiar(self.db,self.pedido,self.simulator())
        self.assertEqual(proposta.pedido,self.pedido)
        self.assertEqual(proposta.referencia and len(proposta.referencia),48)
        self.assertGreater(proposta.dias,0)
        self.assertGreaterEqual(proposta.primeira,proposta.expira)
        self.assert_rolled_back()
        print("CP045_741_INDIVIDUAL_INTEGRATION_OK",flush=True)

    def test_02_provider_identity_mismatch_rolls_back(self):
        with self.assertRaises(Bloqueio):
            ensaiar(self.db,self.pedido,self.simulator(payer=self.payer+1))
        self.assert_rolled_back()

    def test_03_live_mode_and_early_charge_are_rejected(self):
        with self.assertRaises(Bloqueio):
            ensaiar(self.db,self.pedido,self.simulator(live_mode=True))
        self.assert_rolled_back()
        with self.assertRaises(Bloqueio):
            ensaiar(self.db,self.pedido,self.simulator(early=True))
        self.assert_rolled_back()


if __name__ == "__main__":
    unittest.main(verbosity=2)
