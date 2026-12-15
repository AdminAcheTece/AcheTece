import unittest
from unittest.mock import Mock

from cp045_hml_check import conferir


class Consulta(unittest.TestCase):
    def setUp(self):
        self.env = dict(
            RENDER_SERVICE_ID="srv-dbpl0qrrjlhs738ajv80",
            ACHETECE_BILLING_ENV="sandbox",
            ACHETECE_MP_TEST_TOKEN_CONFIRMED="1",
            ACHETECE_HML_EXPECTED_DB_NAME="achetece_release_v1_test",
            ACHETECE_BILLING_CALLBACK_BASE_URL="https://achetece-assinaturas-hml.onrender.com",
            MP_COLLECTOR_ID="1234567",
            ACHETECE_HML_TEST_BUYER_USER_ID="8765432",
            MP_ACCESS_TOKEN="TEST-ficticio",
        )
        self.s = Mock()

    def test_ambiente(self):
        for key in self.env:
            conferir({**self.env, key: ""}, self.s)
        self.s.get.assert_not_called()

    def test_conta(self):
        self.s.get.return_value.status_code = 200
        self.s.get.return_value.json.return_value = dict(id=1234567, site_id="MLB")
        self.assertIn("nao_comprovado", conferir(self.env, self.s))
        self.assertEqual(self.s.get.call_count, 1)

    def test_checkout(self):
        plano = dict(
            id="4a6c9eb2afe14eae9892d270a375b37d",
            reason="AcheTece CP045 HML 6M BRL37",
            collector_id=1234567,
            status="active",
            init_point="https://www.mercadopago.com.br/subscriptions/checkout?preapproval_plan_id=4a6c9eb2afe14eae9892d270a375b37d",
            auto_recurring=dict(
                frequency=1,
                frequency_type="months",
                currency_id="BRL",
                transaction_amount=37,
                free_trial=dict(frequency=6, frequency_type="months"),
            ),
        )
        base = [
            dict(id=1234567, site_id="MLB", tags=["test_user"]),
            dict(results=[plano]),
            plano,
        ]
        sub = dict(
            id="sub01",
            preapproval_plan_id="4a6c9eb2afe14eae9892d270a375b37d",
            payer_id=8765432,
            status="authorized",
            collector_id=1234567,
            auto_recurring=plano["auto_recurring"],
            date_created="2026-08-31T12:00:00Z",
            next_payment_date="2027-02-28T12:00:00Z",
        )
        for dados, esperado in [
            (base + [dict(results=[])], "sem_adesao"),
            (base + [dict(results=[sub]), sub, dict(results=[])], "seis_meses=True"),
            (base + [dict(results=[sub]), dict(sub, payer_id=0)], "revisar_assinatura"),
        ]:
            self.s.get.side_effect = [
                Mock(status_code=200, json=Mock(return_value=d)) for d in dados
            ]
            self.assertIn(esperado, conferir(self.env, self.s))
        self.s.post.assert_not_called()
        self.s.put.assert_not_called()
        sub.update(
            date_created="2026-12-15T17:10:00Z",
            next_payment_date="2027-06-13T10:00:00Z",
        )
        sub["summarized"] = dict(
            charged_quantity=0,
            charged_amount=0,
            pending_charge_amount=0,
            pending_charge_quantity=0,
        )
        for autorizado, resultado in [(False, False), (True, True)]:
            dados = base + [
                dict(results=[sub]),
                sub,
                dict(results=[]),
                dict(results=[], paging={"total": 0}),
                dict(sub, status="cancelled"),
                dict(results=[]),
            ]
            self.s.get.side_effect = [
                Mock(status_code=200, json=Mock(return_value=d)) for d in dados
            ]
            self.s.put.return_value.status_code = 200
            r = conferir(self.env, self.s, encerrar=autorizado)
            self.assertEqual("cancelamento_confirmado=True" in r, resultado)
        self.s.put.assert_called_once()
