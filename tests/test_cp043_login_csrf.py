"""CP-04.3: exercise the exact patched admin login helpers from a disposable copy."""
import ast
import copy
import hmac
import secrets
import sys
import unittest
from functools import wraps
from pathlib import Path

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from jinja2 import DictLoader
from werkzeug.security import check_password_hash, generate_password_hash

_args = sys.argv[1:3]
if len(_args) != 2:
    raise SystemExit("Informe main.py e admin_login.html da cópia temporária")
SOURCE = Path(_args[0])
TEMPLATE = Path(_args[1])
sys.argv = [sys.argv[0]]
NAMES = {
    "_admin_autenticado", "login_admin_requerido", "admin_login",
    "admin_logout", "_csrf_admin", "_validar_csrf_admin",
}


def load_helpers(app, email, password):
    tree = ast.parse(SOURCE.read_text(encoding="utf-8-sig"))
    nodes = [copy.deepcopy(n) for n in tree.body
             if isinstance(n, ast.FunctionDef) and n.name in NAMES]
    if len(nodes) != len(NAMES) or {n.name for n in nodes} != NAMES:
        raise RuntimeError("Funções administrativas originais divergentes")
    for node in nodes:
        node.decorator_list = []
    env = dict(
        app=app, ADMIN_EMAIL=email,
        ADMIN_PASSWORD_HASH=generate_password_hash(password),
        hmac=hmac, secrets=secrets, wraps=wraps, session=session,
        request=request, abort=abort, flash=flash, redirect=redirect,
        url_for=url_for, check_password_hash=check_password_hash,
        render_template=render_template,
    )
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<cp043-auth>", "exec"), env)
    return env


class LoginCsrfTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config.update(TESTING=True, SECRET_KEY=secrets.token_hex(32))
        # The real template is statically checked below. This minimal template
        # exercises the exact csrf_token argument passed by admin_login().
        self.app.jinja_loader = DictLoader({
            "admin_login.html": '<form><input type="hidden" name="csrf_token" value="{{ csrf_token }}"></form>'
        })
        self.email = "admin-cp043@example.invalid"
        self.password = secrets.token_urlsafe(24)
        self.env = load_helpers(self.app, self.email, self.password)
        self.app.add_url_rule("/admin/login", "admin_login", self.env["admin_login"], methods=["GET", "POST"])
        self.app.add_url_rule("/admin/empresas", "admin_empresas", lambda: "ok")
        self.client = self.app.test_client()
        self.template_source = TEMPLATE.read_text(encoding="utf-8-sig")

    def token(self):
        response = self.client.get("/admin/login")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'name="csrf_token"', response.data)
        with self.client.session_transaction() as state:
            return state.get("admin_csrf")

    def post(self, token, password=None):
        return self.client.post("/admin/login", data={
            "email": self.email,
            "senha": self.password if password is None else password,
            "csrf_token": token,
        })

    def test_01_template_contains_hidden_csrf_field(self):
        self.assertIn('name="csrf_token" value="{{ csrf_token }}"', self.template_source)

    def test_02_get_generates_csrf_token(self):
        token = self.token()
        self.assertIsInstance(token, str)
        self.assertGreaterEqual(len(token), 32)

    def test_03_missing_csrf_rejected(self):
        self.token()
        response = self.client.post("/admin/login", data={"email": self.email, "senha": self.password})
        self.assertEqual(response.status_code, 400)
        with self.client.session_transaction() as state:
            self.assertNotIn("admin_email", state)
            self.assertNotIn("admin_auth_version", state)

    def test_04_wrong_csrf_rejected(self):
        self.token()
        self.assertEqual(self.post("wrong-token").status_code, 400)
        with self.client.session_transaction() as state:
            self.assertNotIn("admin_email", state)
            self.assertNotIn("admin_auth_version", state)

    def test_05_duplicate_csrf_field_rejected(self):
        from werkzeug.datastructures import MultiDict
        token = self.token()
        data = MultiDict([
            ("email", self.email), ("senha", self.password),
            ("csrf_token", token), ("csrf_token", token),
        ])
        self.assertEqual(self.client.post("/admin/login", data=data).status_code, 400)
        with self.client.session_transaction() as state:
            self.assertNotIn("admin_email", state)
            self.assertNotIn("admin_auth_version", state)

    def test_06_valid_login_uses_csrf_and_clears_old_session(self):
        with self.client.session_transaction() as state:
            state["user_id"] = 991
            state["admin_csrf"] = "old-token"
        token = self.token()
        response = self.post(token)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.endswith("/admin/empresas"))
        with self.client.session_transaction() as state:
            self.assertNotIn("user_id", state)
            self.assertEqual(state.get("admin_email"), self.email)
            self.assertEqual(state.get("admin_auth_version"), "v2")
            self.assertNotIn("admin_csrf", state)

    def test_07_invalid_password_does_not_authenticate(self):
        token = self.token()
        response = self.post(token, password="wrong-password")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.endswith("/admin/login"))
        with self.client.session_transaction() as state:
            self.assertNotIn("admin_email", state)
            self.assertNotIn("admin_auth_version", state)

    def test_08_json_post_is_rejected(self):
        self.token()
        response = self.client.post("/admin/login", json={"email": self.email, "senha": self.password})
        self.assertEqual(response.status_code, 400)

    def test_09_weak_secret_blocks_admin_login(self):
        self.app.config["SECRET_KEY"] = "dev-key-unsafe"
        response = self.client.get("/admin/login")
        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main(verbosity=2)
