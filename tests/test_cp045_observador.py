import hmac
import os
import time
import unittest
from unittest.mock import patch

from flask import Flask
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect

from cp045_observador import registrar


class TestObservador(unittest.TestCase):
    def client(self):
        app = Flask(__name__)
        app.secret_key = "teste"
        registrar(
            app,
            CSRFProtect(app),
            Limiter(key_func=get_remote_address, app=app, storage_uri="memory://"),
        )
        return app.test_client()

    def test_isolamento(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.client().post("/hml/cp045/webhook").status_code, 404)

    def test_assinatura(self):
        chave = "teste-local-ficticio"
        with patch.dict(
            os.environ,
            dict(
                RENDER_SERVICE_ID="srv-dbpl0qrrjlhs738ajv80",
                ACHETECE_BILLING_ENV="sandbox",
                ACHETECE_MP_TEST_TOKEN_CONFIRMED="1",
                ACHETECE_HML_EXPECTED_DB_NAME="achetece_release_v1_test",
                MP_WEBHOOK_SECRET=chave,
            ),
        ):
            c = self.client()
            url = "/hml/cp045/webhook?data.id=abc"
            body = {
                "type": "subscription_preapproval",
                "live_mode": False,
                "data": {"id": "abc"},
            }
            self.assertEqual(c.post(url, json=body).status_code, 401)
            for scale in (1, 1000):
                ts = int(time.time() * scale)
                sig = hmac.digest(
                    chave.encode(), f"id:abc;request-id:xyz;ts:{ts};".encode(), "sha256"
                ).hex()
                headers = {"x-signature": f"ts={ts},v1={sig}", "x-request-id": "xyz"}
                self.assertEqual(
                    c.post(url, json=body, headers=headers).status_code, 200
                )
                self.assertEqual(
                    c.post(
                        url, json=dict(body, live_mode=True), headers=headers
                    ).status_code,
                    400,
                )
                self.assertEqual(
                    c.post(
                        url + "&type=payment", json=body, headers=headers
                    ).status_code,
                    400,
                )
            sample = dict(
                type="subscription_preapproval",
                entity="preapproval",
                version=8,
                action="updated",
                data={"id": "123456"},
            )
            url = "/hml/cp045/webhook?data.id=123456"
            self.assertEqual(c.post(url, json=sample, headers=headers).status_code, 401)
            sig = hmac.digest(
                chave.encode(), f"id:123456;request-id:xyz;ts:{ts};".encode(), "sha256"
            ).hex()
            headers["x-signature"] = f"ts={ts},v1={sig}"
            self.assertEqual(c.post(url, json=sample, headers=headers).status_code, 200)
            self.assertEqual(
                c.post(
                    url, json=dict(sample, live_mode=True), headers=headers
                ).status_code,
                400,
            )
            with patch.dict(
                os.environ, {"CP045_HML_WEBHOOK_SECRET": "outra-chave-de-teste"}
            ):
                self.assertEqual(
                    c.post(url, json=sample, headers=headers).status_code, 401
                )
            mp = url + "&type=subscription_authorized_payment"
            self.assertEqual(c.post(mp, json=sample, headers=headers).status_code, 200)
            self.assertEqual(c.post(mp, json=sample).status_code, 401)
            for changes in (
                {"live_mode": True},
                {"data": {"id": "987"}},
                {"action": "created"},
                {"version": 7},
            ):
                self.assertEqual(
                    c.post(
                        mp, json=dict(sample, **changes), headers=headers
                    ).status_code,
                    400,
                )
            self.assertEqual(
                c.post(mp + "&type=payment", json=sample, headers=headers).status_code,
                400,
            )
