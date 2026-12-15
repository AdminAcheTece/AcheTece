"""Leitura exclusiva da conta de testes brasileira do serviço de homologação."""

import os, re
from decimal import Decimal
import requests
from cp045_mp_hml import exigir, identificador, objeto, validar

NOME = "AcheTece CP045 HML 6M BRL37"
BASE = "https://achetece-assinaturas-hml.onrender.com"


class Vendedor:
    def __init__(self):
        env = os.environ
        self.token = env["MP_ACCESS_TOKEN"].strip()
        self.conta = int(env["MP_COLLECTOR_ID"])
        self.comprador = int(env["ACHETECE_HML_TEST_BUYER_USER_ID"])
        exigir(
            env.get("RENDER_SERVICE_ID") == "srv-dbpl0qrrjlhs738ajv80"
            and env.get("ACHETECE_BILLING_ENV") == "sandbox"
            and env.get("ACHETECE_MP_TEST_TOKEN_CONFIRMED") == "1"
            and env.get("ACHETECE_HML_EXPECTED_DB_NAME") == "achetece_release_v1_test"
            and env.get("ACHETECE_BILLING_CALLBACK_BASE_URL") == BASE
            and self.token.startswith(("TEST-", "APP_USR-"))
            and self.comprador > 0
            and self.comprador != self.conta,
            "ambiente",
        )
        u = self._ler("users/me")
        exigir(
            u.get("id") == self.conta
            and u.get("site_id") == "MLB"
            and (
                "test_user" in (u.get("tags") or [])
                or u.get("user_type") == "test_user"
            ),
            "vendedor",
        )

    def _ler(self, path, **params):
        with requests.Session() as s:
            s.trust_env = False
            r = s.get(
                "https://api.mercadopago.com/" + path,
                params=params,
                headers={"Authorization": "Bearer " + self.token},
                timeout=(3, 6),
                allow_redirects=False,
            )
            exigir(r.status_code == 200, "consulta")
            return objeto(r.json(parse_float=Decimal))

    def __call__(self, tipo, codigo):
        exigir(
            tipo
            in (
                "preapproval",
                "preapproval_plan",
                "authorized_payments",
                "authorized_payments/search",
                "v1/payments",
            ),
            "tipo",
        )
        identificador(codigo)
        if tipo == "authorized_payments/search":
            return self._ler(tipo, preapproval_id=codigo, limit=100)
        return self._ler(tipo + "/" + codigo)

    def plano(self):
        itens = self._ler("preapproval_plan/search", limit=50)["results"]
        ids = [x["id"] for x in itens if x.get("reason") == NOME]
        exigir(len(ids) == 1, "plano")
        return self("preapproval_plan", ids[0])

    def listar(self, pid):
        page = self._ler(
            "preapproval/search", preapproval_plan_id=identificador(pid), limit=100
        )
        itens = page["results"]
        exigir(
            isinstance(itens, list) and page["paging"]["total"] == len(itens) <= 100,
            "paginacao",
        )
        return [
            self("preapproval", x["id"])
            for x in itens
            if x.get("preapproval_plan_id") == pid
            and str(x.get("payer_id")) == str(self.comprador)
        ]

    def validar_plano(self, p):
        pid = identificador(p["id"])
        rec = validar(p, pid, "active", self.conta, p.get("application_id"), 3700)
        trial = rec["free_trial"]
        exigir(
            p["reason"] == NOME
            and trial["frequency"] == 6
            and trial["frequency_type"] == "months"
            and re.fullmatch(
                r"https://(?:www\.|sandbox\.)?mercadopago\.com\.br/subscriptions/checkout\?preapproval_plan_id="
                + pid,
                p["init_point"],
            ),
            "termos",
        )


def sondar():
    print(
        "CP045HML731 admin",
        bool(os.getenv("ADMIN_EMAIL") and os.getenv("ADMIN_PASSWORD_HASH")),
        flush=True,
    )
    try:
        v = Vendedor()
        p = v.plano()
        itens = v.listar(p["id"])
        print(
            "CP045HML731 perfil",
            type(p.get("application_id")).__name__,
            type(p.get("collector_id")).__name__,
            len(itens),
            flush=True,
        )
        for item in itens[:3]:
            print(
                "CP045HML731 campos",
                type(item.get("application_id")).__name__,
                item.get("application_id") == p.get("application_id"),
                type(item.get("payer_id")).__name__,
                bool(item.get("external_reference")),
                item.get("status") in ("cancelled", "canceled"),
                flush=True,
            )
        v.validar_plano(p)
        print("CP045HML731 plano_ok", flush=True)
    except Exception as exc:
        print("CP045HML731 bloqueio", type(exc).__name__, flush=True)
