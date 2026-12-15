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

    def test_plano(self):
        plano = dict(
            collector_id=1234567,
            status="active",
            auto_recurring=dict(
                frequency=1,
                frequency_type="months",
                currency_id="BRL",
                transaction_amount=37,
                free_trial=dict(frequency=6, frequency_type="months"),
            ),
        )
        dados = [
            dict(id=1234567, site_id="MLB", tags=["test_user"]),
            dict(results=[plano, dict(plano, status="inactive")]),
            dict(results=[]),
        ]
        self.s.get.side_effect = [
            Mock(status_code=200, json=Mock(return_value=d)) for d in dados
        ]
        r = conferir(self.env, self.s)
        self.assertIn("compativeis=1", r)
        for val in ("1234567", "8765432", "TEST-ficticio"):
            self.assertNotIn(val, r)
        self.assertTrue(
            all(not c.kwargs["allow_redirects"] for c in self.s.get.call_args_list)
        )
        self.s.post.assert_not_called()

    def test_unico(self):
        self.s.post.return_value.status_code = 201
        self.s.post.return_value.json.return_value = {"id": "hml"}
        dados = [
            dict(id=1234567, site_id="MLB", tags=["test_user"]),
            dict(results=[]),
            dict(results=[]),
            dict(
                id="hml",
                reason="AcheTece CP045 HML 6M BRL37",
                collector_id=1234567,
                status="active",
                auto_recurring=dict(
                    frequency=1,
                    frequency_type="months",
                    transaction_amount=37,
                    currency_id="BRL",
                    free_trial=dict(frequency=6, frequency_type="months"),
                ),
            ),
        ]
        self.s.get.side_effect = [
            Mock(status_code=200, json=Mock(return_value=d)) for d in dados
        ]
        self.assertIn("termos=True", conferir(self.env, self.s))
        self.s.post.assert_called_once()
        self.assertEqual(
            self.s.post.call_args.args[0],
            "https://api.mercadopago.com/preapproval_plan",
        )
