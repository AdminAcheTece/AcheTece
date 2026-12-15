import unittest
from unittest.mock import MagicMock, patch

from flask import Flask
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect

from cp045_integracao import integrar


class Integracao(unittest.TestCase):
    def test_isolamento(self):
        app = Flask(__name__)
        app.secret_key = "teste"
        csrf = CSRFProtect(app)
        limiter = Limiter(key_func=get_remote_address, app=app, storage_uri="memory://")
        db = MagicMock()
        with (
            patch.dict(
                "os.environ", {"CP045_HML_WEBHOOK_SECRET": "somente-teste-sintetico"}
            ),
            patch("cp045_integracao.conectar") as conectar,
            patch("cp045_integracao.verificar"),
        ):
            integrar(app, db, csrf, limiter)
            conectar.assert_not_called()
            app.view_functions["cp045_simulacao"] = lambda: None
            integrar(app, db, csrf, limiter)
            self.assertEqual(
                app.test_client().post("/hml/cp045/financeiro").status_code, 401
            )
            self.assertEqual(conectar.call_count, 1)
