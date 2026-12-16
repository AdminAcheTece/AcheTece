import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from cp045_mp_individual_741 import (
    PreapprovalContractError, montar_payload, validar_pendente, validar_autorizada,
)


class Preapproval741(unittest.TestCase):
    def setUp(self):
        self.ref = "cp045-hml741-individual-0001"
        self.email = "buyer.741@testuser.com"
        self.now = datetime(2026, 12, 16, 15, 0, tzinfo=timezone(timedelta(hours=-3)))
        self.minimum = self.now + timedelta(days=183)
        self.payload = montar_payload(
            external_reference=self.ref, payer_email=self.email,
            mensalidade_centavos=3700, trial_days=183,
            back_url="https://achetece.com.br/retorno-assinatura",
        )
        self.pending = {
            "id": "preapproval-hml741-0001",
            "status": "pending", "live_mode": False,
            "external_reference": self.ref, "collector_id": 74001,
            "application_id": 74003, "payer_id": 74002,
            "preapproval_plan_id": None, "card_id": None, "payment_method_id": None,
            "date_created": self.now.isoformat(),
            "init_point": "https://www.mercadopago.com.br/subscriptions/checkout/test",
            "auto_recurring": {
                "frequency": 1, "frequency_type": "months",
                "transaction_amount": Decimal("37.00"), "currency_id": "BRL",
                "free_trial": {"frequency": 183, "frequency_type": "days"},
            },
        }
        self.authorized = {
            **self.pending,
            "status": "authorized",
            "next_payment_date": self.minimum.isoformat(),
            "summarized": {
                "charged_quantity": 0, "charged_amount": 0,
                "pending_charge_quantity": 0, "pending_charge_amount": 0,
            },
        }
        self.invoices = {"paging": {"total": 0}, "results": []}

    def test_payload_is_pending_without_plan_or_payment_method(self):
        self.assertEqual(self.payload["status"], "pending")
        self.assertNotIn("preapproval_plan_id", self.payload)
        self.assertNotIn("card_token_id", self.payload)
        self.assertNotIn("account_money", self.payload)
        self.assertEqual(self.payload["auto_recurring"]["free_trial"]["frequency"], 183)

    def test_rejects_real_buyer_email(self):
        with self.assertRaises(PreapprovalContractError):
            montar_payload(
                external_reference=self.ref, payer_email="customer@gmail.com",
                mensalidade_centavos=3700, trial_days=183,
                back_url="https://achetece.com.br/retorno-assinatura",
            )

    def test_rejects_open_redirect_back_url(self):
        with self.assertRaises(PreapprovalContractError):
            montar_payload(
                external_reference=self.ref, payer_email=self.email,
                mensalidade_centavos=3700, trial_days=183,
                back_url="https://evil.example/return",
            )

    def test_pending_response_is_not_benefit_authorization(self):
        result = validar_pendente(
            self.pending, external_reference=self.ref, seller_id=74001,
            application_id=74003, mensalidade_centavos=3700, trial_days=183,
        )
        self.assertFalse(result["beneficio_confirmado"])
        self.assertFalse(result["acesso_liberado"])

    def test_pending_rejects_live_mode(self):
        bad = {**self.pending, "live_mode": True}
        with self.assertRaises(PreapprovalContractError):
            validar_pendente(
                bad, external_reference=self.ref, seller_id=74001,
                application_id=74003, mensalidade_centavos=3700, trial_days=183,
            )

    def test_pending_rejects_wrong_application_and_shared_plan(self):
        for bad in (
            {**self.pending, "application_id": 999},
            {**self.pending, "preapproval_plan_id": "shared-plan"},
        ):
            with self.assertRaises(PreapprovalContractError):
                validar_pendente(
                    bad, external_reference=self.ref, seller_id=74001,
                    application_id=74003, mensalidade_centavos=3700, trial_days=183,
                )

    def test_authorized_requires_exact_payer_and_zero_complete_invoices(self):
        result = validar_autorizada(
            self.authorized, self.invoices, preapproval_id=self.pending["id"],
            external_reference=self.ref, seller_id=74001, application_id=74003,
            payer_id=74002, mensalidade_centavos=3700, trial_days=183,
            minimo_primeira_cobranca=self.minimum.isoformat(),
        )
        self.assertTrue(result["zero_faturas_confirmado"])
        self.assertFalse(result["acesso_liberado"])

    def test_authorized_rejects_early_charge_and_nonzero_invoice(self):
        early = {**self.authorized, "next_payment_date": (self.now + timedelta(days=20)).isoformat()}
        nonzero = {"paging": {"total": 1}, "results": [{"id": "invoice-1"}]}
        for response, invoices in ((early, self.invoices), (self.authorized, nonzero)):
            with self.assertRaises(PreapprovalContractError):
                validar_autorizada(
                    response, invoices, preapproval_id=self.pending["id"],
                    external_reference=self.ref, seller_id=74001, application_id=74003,
                    payer_id=74002, mensalidade_centavos=3700, trial_days=183,
                    minimo_primeira_cobranca=self.minimum.isoformat(),
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
