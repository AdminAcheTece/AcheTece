"""CP045-HML.7.39B: simulações determinísticas; sem rede, MP ou banco."""
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from cp045_calendar_739b import (
    DAY, Bloqueio, planejar, payload_simulado, validar_preflight_simulado
)

BR = ZoneInfo("America/Sao_Paulo")
SELLER, APP, BUYER = 111, 222, 333


def dt(y, m, d, h=12, minute=0, second=0):
    return datetime(y, m, d, h, minute, second, tzinfo=BR)


def fixture(plano, *, next_payment=None, start_date=None, live_mode=None,
            offset=None, invoices=None, changes=None):
    created = plano.reserva_inicio + timedelta(minutes=5)
    recurring = {
        "frequency": 1, "frequency_type": "months", "currency_id": "BRL",
        "transaction_amount": Decimal("37.00"),
        "free_trial": {"frequency": plano.dias_trial, "frequency_type": "days"},
    }
    if start_date is not None:
        recurring["start_date"] = start_date.isoformat()
    response = {
        "id": "synthetic-739b",
        "status": "pending",
        "preapproval_plan_id": None,
        "collector_id": SELLER,
        "application_id": APP,
        "payer_id": BUYER,
        "date_created": created.isoformat(),
        "next_payment_date": (next_payment or created + timedelta(days=plano.dias_trial)).isoformat(),
        "first_invoice_offset": plano.dias_trial if offset is None else offset,
        "auto_recurring": recurring,
    }
    if live_mode is not None:
        response["live_mode"] = live_mode
    if changes:
        response.update(changes)
    invoices = invoices or {"paging": {"total": 0}, "results": []}
    return response, invoices


class Calendar739B(unittest.TestCase):
    def test_historical_december_case_corrects_30_minute_early_charge(self):
        start = dt(2026, 12, 15, 17, 2, 51)
        expires = start + timedelta(minutes=30)
        p = planejar(start, expires)
        self.assertEqual(p.minimo_calendario, dt(2027, 6, 15, 17, 32, 51).astimezone(p.minimo_calendario.tzinfo))
        self.assertEqual(p.dias_trial, 183)
        old_182 = start + timedelta(days=182)
        self.assertLess(old_182, p.minimo_calendario)
        self.assertEqual(p.minimo_calendario - old_182, timedelta(minutes=30))
        self.assertEqual(start + timedelta(days=183) - p.minimo_calendario, timedelta(hours=23, minutes=30))

    def test_ten_year_daily_sweep_three_times_and_three_creation_instants(self):
        fixed_180_failures = 0
        fixed_182_failures = 0
        min_days = 999
        max_days = 0
        scenarios = 0
        for year in range(2027, 2037):
            day = datetime(year, 1, 1, tzinfo=BR).date()
            while day.year == year:
                for hour, minute, second in ((0, 0, 0), (12, 34, 56), (23, 59, 30)):
                    start = datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=BR)
                    expires = start + timedelta(minutes=30)
                    p = planejar(start, expires)
                    min_days = min(min_days, p.dias_trial)
                    max_days = max(max_days, p.dias_trial)
                    if start + timedelta(days=180) < p.minimo_calendario:
                        fixed_180_failures += 1
                    if start + timedelta(days=182) < p.minimo_calendario:
                        fixed_182_failures += 1
                    for created in (start, start + timedelta(minutes=15), expires - timedelta(microseconds=1)):
                        first = created + timedelta(days=p.dias_trial)
                        self.assertGreaterEqual(first, p.minimo_calendario)
                        self.assertLessEqual(first, p.primeira_data_maxima)
                        scenarios += 1
                day += timedelta(days=1)
        self.assertEqual(scenarios, 32877)
        self.assertEqual(min_days, 182)
        self.assertEqual(max_days, 185)
        self.assertEqual(fixed_180_failures, 10959)
        self.assertGreater(fixed_182_failures, 0)
        print("CP045_739B_DAILY_SWEEP_OK scenarios=32877 trial_days=182..185 fixed180_early=10959 fixed182_early=" + str(fixed_182_failures), flush=True)

    def test_reservation_crossing_midnight_at_month_end(self):
        start = dt(2027, 3, 30, 23, 59, 30)
        expires = start + timedelta(minutes=30)
        p = planejar(start, expires)
        expected = dt(2027, 9, 30, 23, 59, 59).replace(microsecond=999999)
        self.assertEqual(p.minimo_calendario, expected.astimezone(p.minimo_calendario.tzinfo))
        self.assertEqual(p.dias_trial, 185)
        latest_create = expires - timedelta(microseconds=1)
        first = latest_create + timedelta(days=p.dias_trial)
        self.assertGreaterEqual(first, p.minimo_calendario)
        self.assertLessEqual(first, p.primeira_data_maxima)
        self.assertLessEqual(first - p.minimo_calendario, timedelta(hours=24, minutes=30))
        print("CP045_739B_MIDNIGHT_MONTH_END_OK days=185 max_slack<=24h30m", flush=True)

    def test_month_end_and_leap_year_examples(self):
        cases = [
            (dt(2027, 1, 31), dt(2027, 7, 31)),
            (dt(2027, 7, 31), dt(2028, 1, 31)),
            (dt(2027, 8, 31), dt(2028, 2, 29)),
            (dt(2028, 2, 29), dt(2028, 8, 29)),
            (dt(2028, 8, 31), dt(2029, 2, 28)),
            (dt(2027, 12, 31), dt(2028, 6, 30)),
        ]
        for start, expected in cases:
            with self.subTest(start=start):
                p = planejar(start, start + timedelta(minutes=30))
                self.assertEqual(p.minimo_calendario.date(), expected.date())
                self.assertGreaterEqual(start + timedelta(days=p.dias_trial), p.minimo_calendario)

    def test_payload_uses_dynamic_days_and_omits_start_date(self):
        start = dt(2026, 12, 15, 17, 2, 51)
        p = planejar(start, start + timedelta(minutes=30))
        body = payload_simulado(p, "CP045-739B-FIXTURE")
        self.assertEqual(body["auto_recurring"]["free_trial"], {"frequency": 183, "frequency_type": "days"})
        self.assertNotIn("start_date", body["auto_recurring"])
        self.assertEqual(body["auto_recurring"]["transaction_amount"], Decimal("37"))
        self.assertEqual(body["status"], "pending")
        self.assertNotIn("init_point", body)
        print("CP045_739B_DYNAMIC_PAYLOAD_OK days=183 start_date=omitted", flush=True)

    def test_preflight_accepts_safe_simulated_response_but_never_releases_checkout(self):
        start = dt(2026, 12, 15, 17, 2, 51)
        p = planejar(start, start + timedelta(minutes=30))
        response, invoices = fixture(p)
        result = validar_preflight_simulado(
            p, response, invoices, vendedor=SELLER, aplicativo=APP,
            comprador=BUYER, conta_teste_comprovada=True
        )
        self.assertTrue(result["preflight_aprovado_em_simulacao"])
        self.assertFalse(result["checkout_liberado"])
        self.assertFalse(result["requisicao_externa_executada"])

    def test_preflight_rejects_early_next_payment_even_if_start_date_is_later(self):
        start = dt(2026, 12, 15, 17, 2, 51)
        p = planejar(start, start + timedelta(minutes=30))
        response, invoices = fixture(
            p, next_payment=p.minimo_calendario - timedelta(minutes=30),
            start_date=p.minimo_calendario
        )
        with self.assertRaises(Bloqueio):
            validar_preflight_simulado(p, response, invoices, vendedor=SELLER,
                aplicativo=APP, comprador=BUYER, conta_teste_comprovada=True)

    def test_preflight_rejects_offset_and_next_payment_mismatch(self):
        start = dt(2026, 12, 15, 17, 2, 51)
        p = planejar(start, start + timedelta(minutes=30))
        response, invoices = fixture(p, next_payment=start + timedelta(days=p.dias_trial))
        with self.assertRaises(Bloqueio):
            validar_preflight_simulado(p, response, invoices, vendedor=SELLER,
                aplicativo=APP, comprador=BUYER, conta_teste_comprovada=True)

    def test_preflight_rejects_start_date_after_next_payment(self):
        start = dt(2026, 12, 15, 17, 2, 51)
        p = planejar(start, start + timedelta(minutes=30))
        response, invoices = fixture(p, start_date=p.minimo_calendario + timedelta(days=2))
        with self.assertRaises(Bloqueio):
            validar_preflight_simulado(p, response, invoices, vendedor=SELLER,
                aplicativo=APP, comprador=BUYER, conta_teste_comprovada=True)

    def test_preflight_rejects_wrong_trial_offset_identity_or_live_mode(self):
        start = dt(2026, 12, 15, 17, 2, 51)
        p = planejar(start, start + timedelta(minutes=30))
        for response, invoices, kwargs in [
            (*fixture(p, offset=p.dias_trial - 1), {}),
            (*fixture(p, live_mode=True), {}),
            (*fixture(p), {"vendedor": 999}),
            (*fixture(p), {"conta_teste_comprovada": False}),
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaises(Bloqueio):
                validar_preflight_simulado(p, response, invoices,
                    vendedor=kwargs.get("vendedor", SELLER), aplicativo=APP,
                    comprador=BUYER, conta_teste_comprovada=kwargs.get("conta_teste_comprovada", True))

    def test_preflight_rejects_incomplete_or_nonzero_invoices(self):
        start = dt(2026, 12, 15, 17, 2, 51)
        p = planejar(start, start + timedelta(minutes=30))
        response, _ = fixture(p)
        for invoices in (
            {"paging": {"total": 1}, "results": [{"id": "synthetic"}]},
            {"paging": {"total": 0}, "results": [{"id": "unexpected"}]},
            {"results": []},
        ):
            with self.subTest(invoices=invoices), self.assertRaises(Bloqueio):
                validar_preflight_simulado(p, response, invoices, vendedor=SELLER,
                    aplicativo=APP, comprador=BUYER, conta_teste_comprovada=True)

    def test_reservation_window_is_strictly_limited_to_30_minutes(self):
        start = dt(2026, 12, 15)
        with self.assertRaises(Bloqueio):
            planejar(start, start)
        with self.assertRaises(Bloqueio):
            planejar(start, start + timedelta(minutes=30, microseconds=1))
        with self.assertRaises(Bloqueio):
            planejar(start.replace(tzinfo=None), start + timedelta(minutes=30))


if __name__ == "__main__":
    unittest.main(verbosity=2)
