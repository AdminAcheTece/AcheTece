"""CP-HOME.05: actual Flask HTTP smoke checks, using an isolated SQLite DB.

No production settings, payment provider, email, or network calls are used.
The already-existing PostgreSQL public suite remains the search parity gate.
"""
import importlib.util
import os
import socket
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
FIELDS = {"buscar", "pp", "tipo", "galga", "diametro", "estado", "cidade",
          "alimentadores", "elastano", "pistas_cilindro", "pistas_disco",
          "codigo_malharia", "codigo_tear"}


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links, self.ids, self.fields = [], [], set()
        self.form = None
        self.inside = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "a" and "href" in a:
            self.links.append(a)
        if tag == "form" and a.get("id") == "filtros":
            self.form, self.inside = a, True
        elif self.inside and tag in ("input", "select") and "name" in a:
            self.fields.add(a["name"])

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False


class CPHomeHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="cp-home05-")
        cls.addClassCleanup(tmp.cleanup)
        # Every request is a Flask test_client call; forbid Python socket I/O.
        for method in ("connect", "connect_ex"):
            p = patch.object(socket.socket, method, side_effect=AssertionError("Unexpected network I/O"))
            p.start()
            cls.addClassCleanup(p.stop)
        dns_guard = patch.object(socket, "getaddrinfo", side_effect=AssertionError("Unexpected DNS I/O"))
        dns_guard.start()
        cls.addClassCleanup(dns_guard.stop)
        env = {
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp.name}/home.sqlite",
            "SECRET_KEY": "cp-home05-test-only",
            "ADMIN_EMAIL": "admin@example.invalid",
            "MAIL_SUPPRESS_SEND": "true",
        }
        name = "achetece_cp_home_http_test"
        spec = importlib.util.spec_from_file_location(name, ROOT / "main.py")
        cls.m = importlib.util.module_from_spec(spec)
        sys.modules[name] = cls.m
        cls.addClassCleanup(sys.modules.pop, name, None)
        with patch.dict(os.environ, env, clear=True):
            spec.loader.exec_module(cls.m)
        m = cls.m
        m.app.config.update(TESTING=True, SESSION_COOKIE_DOMAIN=None, MAIL_SUPPRESS_SEND=True)
        m._BOOTSTRAP_DONE = m._ANALYTICS_READY = True
        with m.app.app_context():
            if (m.db.engine.url.get_backend_name() != "sqlite"
                    or Path(m.db.engine.url.database).resolve() != Path(tmp.name, "home.sqlite").resolve()):
                raise RuntimeError("CP-HOME.05 requires its own disposable SQLite database")
            m.db.create_all()
            now = datetime.now(UTC).replace(tzinfo=None)
            cls.company_ids, cls.tear_ids = {}, {}
            for key, status, paid, free in (
                ("PAGA", "ativo", now, None),
                ("GRATUITA", "pendente", None, now + timedelta(days=30)),
                ("VENCIDA", "ativo", now - timedelta(days=100), None),
                ("GRATUIDADE_ENCERRADA", "pendente", None, now - timedelta(days=2)),
                ("PENDENTE", "pendente", None, None),
            ):
                emp = m.Empresa(nome="CPHOME-" + key, apelido="CPHOME-" + key,
                                email=key.lower() + "@example.invalid", senha="fixture",
                                plano="mensal", status_pagamento=status, data_pagamento=paid,
                                acesso_gratuito_ate=free, estado="SC", cidade="Jaraguá do Sul",
                                telefone="47999990000")
                m.db.session.add(emp)
                m.db.session.flush()
                tear = m.Tear(marca="Fixture", modelo="CPHOME", tipo="MONO", finura=28,
                              diametro=30, alimentadores=90, elastano="Sim",
                              pistas_cilindro=4, empresa_id=emp.id)
                m.db.session.add(tear)
                m.db.session.flush()
                cls.company_ids[key], cls.tear_ids[key] = emp.id, tear.id
            m.db.session.commit()

    def setUp(self):
        self.client = self.m.app.test_client()
        self.m._limites_publicos.clear()

    def get_html(self, path, **kwargs):
        response = self.client.get(path, **kwargs)
        self.assertEqual(response.status_code, 200, path)
        return response.get_data(as_text=True)

    def test_home_real_route_and_get_form(self):
        html = self.get_html("/")
        page = Page(html)
        self.assertIn("achetece-home-v2", html)
        self.assertEqual(page.form["method"], "get")
        self.assertEqual(page.form["action"], "/#resultados")
        self.assertEqual(page.fields, FIELDS)
        for link in page.links:
            href = link["href"]
            if href.startswith("#"):
                self.assertEqual(page.ids.count(href[1:]), 1)
        hrefs = [a["href"] for a in page.links]
        for route in ("/malharia_info", "/login", "/guia", "/contato", "/quem_somos", "/termos"):
            self.assertIn(route, hrefs)

    def test_paid_and_free_visibility_with_real_code_filters(self):
        html = self.get_html("/")
        self.assertIn("2 teares em 2 malharias", html)
        for key in ("PAGA", "GRATUITA"):
            self.assertIn("CPHOME-" + key, html)
        for key in ("VENCIDA", "GRATUIDADE_ENCERRADA", "PENDENTE"):
            self.assertNotIn("CPHOME-" + key, html)
        for key in ("PAGA", "GRATUITA"):
            for filter_name, code in (
                ("codigo_malharia", f"M-{self.company_ids[key]:06d}"),
                ("codigo_tear", f"T-{self.tear_ids[key]:06d}"),
            ):
                with self.subTest(key=key, filter_name=filter_name):
                    filtered = self.get_html("/",query_string={filter_name: code})
                    self.assertIn("1 tear em 1 malharia", filtered)
                    self.assertIn("CPHOME-" + key, filtered)
        for key in ("VENCIDA", "GRATUIDADE_ENCERRADA", "PENDENTE"):
            filtered = self.get_html("/", query_string={"codigo_tear": f"T-{self.tear_ids[key]:06d}"})
            self.assertIn("Nenhum tear encontrado", filtered)

    def test_public_destination_pages_do_not_load_home_styles(self):
        for route in ("/malharia_info", "/login", "/contato", "/quem_somos", "/termos",
                      "/cadastrar_empresa"):
            with self.subTest(route=route):
                html = self.get_html(route)
                self.assertNotIn("achetece_home_v2.css", html)
        self.assertEqual(self.client.get("/painel_malharia").status_code, 302)
        self.assertEqual(self.client.get("/admin/empresas").status_code, 302)
        self.assertEqual(self.client.get("/checkout").status_code, 302)

    def test_authenticated_home_and_visitor_route(self):
        cid = self.company_ids["PAGA"]
        with self.client.session_transaction() as s:
            s["empresa_id"] = cid
        page = Page(self.get_html("/"))
        self.assertIn("/painel_malharia", [a["href"] for a in page.links])
        self.assertIn("Meu painel", self.get_html("/"))
        self.assertEqual(self.client.get("/painel_malharia").status_code, 200)
        # New guest session; no personal data is submitted.
        self.client = self.m.app.test_client()
        access = self.get_html(f"/empresa/{cid}/acesso")
        self.assertIn("csrf_token", access)
        self.assertEqual(self.client.get(f"/empresa/{self.company_ids['VENCIDA']}/acesso").status_code, 404)

    def test_prices_display_equivalent_independently_of_capitalization(self):
        # The legacy test in test_ux2_publico checks mixed-case text, while
        # the production markup renders uppercase. Check the meaning instead.
        for monthly, yearly, expected in ((2.,2.,False),(37.,2.,False),(47.,479.4,True),(37.,377.4,True)):
            with self.subTest(monthly=monthly, yearly=yearly), patch.multiple(
                self.m, PLAN_MONTHLY=monthly, PLAN_YEARLY=yearly
            ):
                html = self.get_html("/malharia_info")
                self.assertIn(f"R$ {monthly:.2f}".replace(".",","), html)
                self.assertIn(f"R$ {yearly:.2f}".replace(".",","), html)
                self.assertEqual("economia de 15%" in html.casefold(), expected)
                self.assertNotIn("12x", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
