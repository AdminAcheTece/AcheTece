"""Executar em PostgreSQL descartável local com migrações do serviço de teste."""

from datetime import timedelta
from typing import ClassVar

import cp045_731 as m
from cp045_vendedor import NOME, Vendedor


class Fake:
    conta = 10
    comprador = 30
    validar_plano = Vendedor.validar_plano
    itens = ()
    mensal: ClassVar[dict] = {
        "frequency": 1,
        "frequency_type": "months",
        "currency_id": "BRL",
        "transaction_amount": 37,
    }

    def plano(self):
        return {
            "id": "1",
            "status": "active",
            "collector_id": 10,
            "application_id": 20,
            "reason": NOME,
            "init_point": "https://www.mercadopago.com.br/subscriptions/checkout?preapproval_plan_id=1",
            "auto_recurring": dict(
                self.mensal, free_trial={"frequency": 6, "frequency_type": "months"}
            ),
        }

    def listar(self, pid):
        return self.itens

    def __call__(self, tipo, codigo):
        return {
            "preapproval_plan": self.plano(),
            "preapproval": self.itens[0] if self.itens else None,
            "authorized_payments/search": {"results": [], "paging": {"total": 0}},
        }[tipo]


def testar(c):
    assert c.info.host == "127.0.0.1" and c.info.dbname == "achetece_release_v1_test"
    m.preparar(c)
    for modo in ["ok", "duas", "incompleto", "errado", "expirado", "cobranca", "prazo"]:
        with c.transaction(force_rollback=True):
            v = Fake()
            assert m.contratar(c, v) == v.plano()["init_point"]
            v.itens = [{"status": "cancelled"}]
            for acao in (m.retomar, m.contratar):
                try:
                    acao(c, v)
                except ValueError:
                    pass
                else:
                    raise AssertionError("comprador anterior")
            v.itens = []
            assert m.retomar(c, v) == v.plano()["init_point"]
            assert (
                c.execute("SELECT count(*) FROM public.campanhas_adesoes").fetchone()[0]
                == 1
            )
            try:
                m.contratar(c, v)
            except ValueError:
                pass
            else:
                raise AssertionError("duplicada")
            t = c.execute("select clock_timestamp()").fetchone()[0]
            if modo == "expirado":
                t += timedelta(hours=1)
            s = {
                "id": "sub",
                "status": "authorized",
                "preapproval_plan_id": "1",
                "collector_id": 10,
                "application_id": 20,
                "payer_id": 30,
                "auto_recurring": v.mensal,
                "date_created": t.isoformat(),
                "next_payment_date": (t + timedelta(days=180)).isoformat(),
                "summarized": {
                    "charged_quantity": 0,
                    "charged_amount": 0,
                    "pending_charge_quantity": 0,
                    "pending_charge_amount": 0,
                },
            }
            v.itens = [s]
            try:
                m.retomar(c, v)
            except ValueError:
                pass
            else:
                raise AssertionError("retomada indevida")
            if modo == "duas":
                v.itens.append(dict(s, id="outro"))
            if modo == "incompleto":
                del s["summarized"]
            if modo == "cobranca":
                s["summarized"]["charged_amount"] = 37
            if modo == "prazo":
                s["next_payment_date"] = (t + timedelta(days=31)).isoformat()
            if modo == "errado":
                s["payer_id"] = 31
            try:
                m.ciclo(c, lambda v=v: v)
            except ValueError:
                if modo != "errado":
                    raise
            if modo in ("cobranca", "prazo", "incompleto"):
                assert c.execute("select revisao from cp045_hml.ensaio").fetchone()[0]
                assert (
                    c.execute("select count(*) from cp045_fin.caixa").fetchone()[0] == 0
                )
            acesso = c.execute(
                "select estado,liberado from cp045_fin.acessos(clock_timestamp())"
            ).fetchall()
            assert acesso == ([("gratuita", True)] if modo == "ok" else []), (
                modo,
                acesso,
            )
            if modo == "ok":
                s.update(
                    status="cancelled",
                    last_modified=c.execute("select clock_timestamp()")
                    .fetchone()[0]
                    .isoformat(),
                )
                m.ciclo(c, lambda v=v: v)
                assert c.execute(
                    "select estado,liberado from cp045_fin.acessos(clock_timestamp())"
                ).fetchone() == ("cancelada", True)
            print("731_OK", modo)
