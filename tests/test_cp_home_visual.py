"""CP-HOME: isolated Jinja template contract tests, without app/DB/payment imports."""
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

ROOT = Path(__file__).resolve().parents[1]
FILTERS = ("tipo", "galga", "diametro", "estado", "cidade", "alimentadores",
           "elastano", "pistas_cilindro", "pistas_disco", "codigo_malharia", "codigo_tear")
ENDPOINTS = {
    "index": "/", "buscar_teares": "/buscar-teares", "malharia_info": "/malharia_info",
    "guia_publico": "/guia", "contato": "/contato", "quem_somos": "/quem_somos",
    "termos": "/termos", "login": "/login", "painel_malharia": "/painel_malharia",
    "portal_identificar_visitante": "/identificar", "tear_whatsapp": "/whatsapp",
    "exportar": "/exportar",
}


def fake_url_for(endpoint, **kwargs):
    """Strict endpoint fixture; these paths are not assertions about production URLs."""
    if endpoint == "static":
        return "/static/" + kwargs["filename"]
    path = ENDPOINTS[endpoint]
    return path + ("?" + urlencode(kwargs) if kwargs else "")


def environment(root=ROOT):
    env = Environment(loader=FileSystemLoader(root / "templates"), undefined=StrictUndefined,
                      autoescape=select_autoescape())
    env.globals.update(url_for=fake_url_for, csrf_visitante=lambda: "TOKEN-DE-TESTE")
    return env


def context(auth=False, filters=None, results=False):
    f = dict.fromkeys(FILTERS, "")
    f.update(filters or {})
    empresa = SimpleNamespace(id=101, nome="Malharia de exemplo", apelido="Exemplo",
                              cidade="Jaraguá do Sul", estado="SC", codigo_achetece="M-000101")
    tear = SimpleNamespace(id=201, empresa=empresa, codigo_achetece="T-000201",
                          tipo="Mono", finura=28, diametro=30, alimentadores=90,
                          elastano="Sim", pistas_cilindro=4, pistas_disco=0)
    return dict(titulo_pagina="Buscar teares", filtros=f,
                cidades={"SC": ["Jaraguá do Sul", "Blumenau"], "SP": ["Americana"]},
                resultados=[tear] if results else [], total=4 if results else 0,
                malharias=1 if results else 0, filtrada=any(f.values()),
                pagina=2 if results else 1, paginas=3 if results else 1,
                inicio=1 if results else 0, por_pagina=1,
                tem_whatsapp=lambda empresa: True,
                request=SimpleNamespace(endpoint="index", form={}),
                session={"empresa_id": 101} if auth else {})


class FormParser(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.inside = False
        self.attrs = {}
        self.fields = {}
        self.ids = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "form" and attrs.get("id") == "filtros":
            self.inside = True
            self.attrs = attrs
        elif self.inside and tag in ("input", "select") and "name" in attrs:
            self.fields[attrs["name"]] = attrs

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False


class NavigationParser(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.ids = set()
        self.links = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag == "a" and "href" in attrs:
            self.links.append(attrs)


class TestHomeVisual(unittest.TestCase):
    def render(self, **kwargs):
        return environment().get_template("index.html").render(**context(**kwargs))

    def test_guest_render_and_anchors(self):
        html = self.render()
        self.assertIn('class="achetece-site achetece-home-v2"', html)
        self.assertIn('href="/static/achetece_home_v2.css"', html)
        self.assertIn('src="/static/achetece_busca.js"', html)
        self.assertIn('src="/static/achetece_home_v2.js"', html)
        for target in ("inicio", "filtros", "resultados", "como-funciona", "guia"):
            self.assertEqual(html.count('id="' + target + '"'), 1)
        for target in ("filtros", "como-funciona", "guia"):
            self.assertIn('href="#' + target + '"', html)
        self.assertIn('href="/guia"', html)
        self.assertIn("Área da Malharia", html)
        self.assertIn('href="/login"', html)
        self.assertIn('href="/malharia_info"', html)
        self.assertLess(html.index('id="filtros"'), html.index('id="resultados"'))
        self.assertLess(html.index('id="resultados"'), html.index('id="como-funciona"'))

    def test_navigation_destinations(self):
        # New links use existing Flask endpoints; fixture paths for those
        # endpoints match main.py at the audited production revision.
        for auth in (False, True):
            with self.subTest(auth=auth):
                page = NavigationParser(self.render(auth=auth))
                hrefs = [link["href"] for link in page.links]
                for href in hrefs:
                    if href.startswith("#"):
                        self.assertIn(href[1:], page.ids)
                for href in ("#inicio", "#filtros", "#como-funciona", "#guia",
                             "/malharia_info", "/guia", "/contato", "/quem_somos",
                             "/termos", "https://achetece.tawk.help",
                             "https://www.instagram.com/ache.tece/"):
                    self.assertIn(href, hrefs)
                self.assertEqual(hrefs.count("/painel_malharia" if auth else "/login"), 2)
                self.assertNotIn("/login" if auth else "/painel_malharia", hrefs)
                guide = next(link for link in page.links if link["href"] == "/guia")
                self.assertEqual(guide["target"], "_blank")
                self.assertIn("noopener", guide.get("rel", "").split())

    def test_filter_contract_and_values(self):
        html = self.render()
        form = FormParser(html)
        self.assertEqual(form.attrs["action"], "/#resultados")
        self.assertEqual(form.attrs["method"], "get")
        self.assertEqual(set(form.fields), set(FILTERS) | {"buscar", "pp"})
        self.assertEqual(form.fields["buscar"]["value"], "1")
        self.assertEqual(form.fields["pp"]["value"], "1")
        self.assertIn('value="Mono"', html)
        self.assertIn('value="Dupla"', html)
        self.assertIn("disabled", form.fields["cidade"])
        self.assertIn('id="cidades-por-uf"', html)
        self.assertIn('id="busca-status"', html)
        self.assertEqual(len(form.ids), len(set(form.ids)))

    def test_selected_filters_and_result_workflow(self):
        html = self.render(filters={"tipo": "Mono", "galga": "28", "estado": "SC",
                                    "cidade": "Jaraguá do Sul", "elastano": "Sim",
                                    "codigo_tear": "T-000201"}, results=True)
        form = FormParser(html)
        self.assertEqual(form.fields["galga"]["value"], "28")
        self.assertEqual(form.fields["codigo_tear"]["value"], "T-000201")
        self.assertNotIn("disabled", form.fields["cidade"])
        self.assertIn('value="Mono" selected', html)
        self.assertIn('value="Jaraguá do Sul" selected', html)
        self.assertIn('value="Sim" selected', html)
        self.assertEqual(html.count("<details open>"), 2)
        self.assertIn("T-000201", html)
        self.assertIn("M-000101", html)
        self.assertIn("Exibindo 2–2 de 4 teares.", html)
        self.assertIn("Baixar CSV", html)
        self.assertIn("Anterior", html)
        self.assertIn("Próxima", html)
        self.assertIn('data-identificar="Exemplo"', html)
        self.assertIn('id="cadastro-visitante"', html)
        self.assertIn('name="csrf_token" value="TOKEN-DE-TESTE"', html)
        self.assertIn('name="autorizar"', html)
        self.assertIn('href="/whatsapp?', html)
        self.assertIn('id="achetece-atendimento"', html)

    def test_authenticated_panel_link(self):
        html = self.render(auth=True)
        self.assertIn('href="/painel_malharia"', html)
        self.assertIn("Meu painel", html)
        self.assertNotIn('href="/login"', html)

    def test_empty_filtered_results(self):
        html = self.render(filters={"tipo": "Dupla"})
        self.assertIn("Nenhum tear encontrado", html)
        self.assertNotIn('id="cadastro-visitante"', html)

    def test_other_pages_keep_default_base(self):
        ctx = context()
        ctx["request"].endpoint = "malharia_info"
        html = environment().get_template("institucional_base.html").render(**ctx)
        self.assertIn('class="achetece-site"', html)
        self.assertIn('class="achetece-site-header ca05-header"', html)
        self.assertIn('class="achetece-site-footer"', html)
        self.assertNotIn("achetece_home_v2.css", html)
        self.assertNotIn("home-v2-header", html)

    def test_assets_present(self):
        for asset in ("hero.webp", "malharia.webp", "guia-capa.webp"):
            self.assertGreater((ROOT / "static/home_v2" / asset).stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
