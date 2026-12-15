import os
import re
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from flask import Flask
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect

import cp045_731 as m


class TestConvite(unittest.TestCase):
    def test_convite(self):
        app = Flask(
            __name__,
            template_folder=str(Path(__file__).resolve().parents[1] / "templates"),
        )
        app.secret_key = "somente-local"
        app.config.update(PREFERRED_URL_SCHEME="https", SESSION_COOKIE_SECURE=True)
        CSRFProtect(app)
        app.view_functions["cp045_webhooks.receber"] = lambda: None
        limiter = Limiter(key_func=get_remote_address, app=app, storage_uri="memory://")
        url = "/hml/cp045/adesao"
        with (
            patch.dict(os.environ, {"CP045_HML_CONVITE": "x" * 40}),
            patch.object(m, "conectar") as cn,
            patch.object(m, "verificar"),
            patch.object(m, "preparar"),
            patch.object(m, "Vendedor") as vendedor,
        ):
            cn.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = None
            m.registrar(app, MagicMock(), limiter)
            c = app.test_client()

            page = c.get(url)
            self.assertTrue(page.request.is_secure)
            self.assertEqual(page.headers["Referrer-Policy"], "same-origin")
            self.assertIn('name="referrer" content="same-origin"', page.text)
            ref = page.request.url

            def token():
                return re.search('name="csrf_token" value="([^"]+)"', c.get(url).text)[
                    1
                ]

            def post(path, data):
                return c.post(path, data=data, headers={"Referer": ref})

            for headers in ({}, {"Referer": "https://example.org/"}):
                r = c.post(
                    url,
                    data={"csrf_token": token(), "convite": "x" * 40},
                    headers=headers,
                )
                self.assertEqual(r.status_code, 400)
            self.assertEqual(post(url, data={"convite": "x" * 40}).status_code, 400)
            self.assertEqual(
                post(
                    url, data={"csrf_token": token(), "convite": "errado"}
                ).status_code,
                403,
            )
            self.assertEqual(
                post(
                    url, data={"csrf_token": token(), "convite": "x" * 40}
                ).status_code,
                303,
            )
            self.assertIn("Contratação suspensa", c.get(url).text)
            self.assertNotIn("mercadopago.com", c.get(url).text)
            with c.session_transaction() as sess:
                sess["csrf_token"] = "stale"
            from itsdangerous import URLSafeTimedSerializer

            anterior = URLSafeTimedSerializer(
                app.secret_key, salt="wtf-csrf-token"
            ).dumps("stale")
            for dados in [{"aceite": m.ACEITE}, {"retomar": "sim"}]:
                self.assertEqual(
                    post(url, data={"csrf_token": anterior, **dados}).status_code, 409
                )
            vendedor.assert_not_called()
