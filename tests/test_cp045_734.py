import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from cp045_734 import avaliar, consultar, proposta
from cp045_finance import BR, mes


class Individual(unittest.TestCase):
    def setUp(self):
        self.inicio = mes(datetime(2026, 8, 31, 16, 0, tzinfo=BR), 6)
        self.v = SimpleNamespace(conta=10, comprador=20)
        self.s = proposta("test@example.invalid", "unica", self.inicio)
        self.s.update(
            collector_id=10,
            payer_id=20,
            live_mode=False,
            next_payment_date=self.inicio.isoformat(),
        )

    def avaliar(self):
        return avaliar(self.s, self.v, "unica", self.inicio)

    def test_sem_cartao(self):
        self.assertEqual(self.inicio.date().isoformat(), "2027-02-28")
        self.assertNotIn("card_token_id", self.s)
        self.assertNotIn("preapproval_plan_id", self.s)
        self.assertTrue(self.avaliar()["proxima"])
        self.assertTrue(self.avaliar()["pendente"])

    def test_datas_independentes(self):
        self.s["next_payment_date"] = (self.inicio - timedelta(seconds=1)).isoformat()
        self.assertTrue(self.avaliar()["inicio"])
        self.assertFalse(self.avaliar()["proxima"])
        del self.s["next_payment_date"]
        self.assertFalse(self.avaliar()["proxima"])

    def test_vinculo(self):
        self.s["external_reference"] = "anterior"
        with self.assertRaises(ValueError):
            self.avaliar()

    def test_ambiente(self):
        del self.s["live_mode"]
        self.assertFalse(self.avaliar()["teste"])
        self.s.update(live_mode=True, preapproval_plan_id="plano", payer_id=21)
        self.assertFalse(self.avaliar()["individual"])
        self.assertFalse(self.avaliar()["comprador"])
        self.assertFalse(self.avaliar()["teste"])

    def test_leitura_sem_liberacao(self):
        self.s.update(id="pendente", application_id=11)
        pagina = {"paging": {"total": 0}, "results": []}

        def consultar_recurso(tipo, sid):
            self.assertEqual(sid, "pendente")
            return {"preapproval": self.s, "authorized_payments/search": pagina}[tipo]

        consultar_recurso.conta = 10
        consultar_recurso.comprador = 20
        for total in (0, 1, False):
            pagina["paging"]["total"] = total
            dados = consultar(consultar_recurso, "pendente", "unica", self.inicio, 11)
            self.assertEqual(dados["sem_fatura"], type(total) is int and total == 0)
            self.assertFalse(dados["checkout_liberado"])
