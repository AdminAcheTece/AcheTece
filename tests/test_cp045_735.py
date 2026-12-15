import unittest
from datetime import datetime

from cp045_735 import comparar


class Calendario(unittest.TestCase):
    def setUp(self):
        self.inicio = datetime.fromisoformat("2027-06-15T17:32:51-03:00")
        self.s = {
            "date_created": "2026-12-15T17:02:51-03:00",
            "auto_recurring": {"start_date": "2027-06-15T20:32:51Z"},
            "next_payment_date": "2027-06-15T17:02:51-03:00",
        }

    def test_reserva(self):
        resultado = comparar(self.s, self.inicio)
        self.assertEqual(resultado["delta_s"], -1800)
        self.assertEqual(resultado["delta_criacao_6m_s"], 0)
        self.assertFalse(resultado["coincide"])

    def test_mesmo_instante(self):
        self.s["next_payment_date"] = "2027-06-15T16:32:51-04:00"
        self.assertTrue(comparar(self.s, self.inicio)["coincide"])

    def test_sem_fuso(self):
        self.s["next_payment_date"] = "2027-06-15T17:32:51"
        with self.assertRaises(ValueError):
            comparar(self.s, self.inicio)

    def test_antecipacao_minima(self):
        self.s["next_payment_date"] = "2027-06-15T17:32:50.999-03:00"
        self.assertFalse(comparar(self.s, self.inicio)["coincide"])
