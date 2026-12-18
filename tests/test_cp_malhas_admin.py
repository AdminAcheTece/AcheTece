"""CP-MALHAS.03 — HTTP e integridade em PostgreSQL descartável no loopback."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import psycopg
from werkzeug.datastructures import MultiDict
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[1]
URL = "/admin/tipos-malhas"
SECRET = "cp-malhas03-test-secret-isolado-mais-de-32-caracteres"
EMAIL = "admin@example.invalid"
SENHA = "senha-somente-teste-cp-malhas03"


class AdminMalhasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.getenv("ACHETECE_CP_MALHAS_ADMIN_TEST_DSN", "")
        u = urlsplit(dsn)
        if (u.scheme != "postgresql" or u.hostname != "127.0.0.1"
                or u.path != "/achetece_cp_malhas_admin_test" or u.query or u.fragment
                or not u.username or not u.password or not u.port):
            raise RuntimeError("Use somente o banco descartável achetece_cp_malhas_admin_test no loopback.")
        cls.conn = psycopg.connect(dsn, autocommit=True)
        cls.addClassCleanup(cls.conn.close)
        if cls.scalar("SELECT current_database()") != "achetece_cp_malhas_admin_test":
            raise RuntimeError("Banco incorreto.")
        if cls.scalar("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"):
            raise RuntimeError("Banco de teste deve estar vazio.")
        spec = importlib.util.spec_from_file_location("achetece_test_admin_malhas", ROOT / "main.py")
        cls.m = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = cls.m
        cls.addClassCleanup(sys.modules.pop, spec.name, None)
        with patch.dict(os.environ, {
            "SQLALCHEMY_DATABASE_URI": dsn.replace("postgresql://", "postgresql+psycopg://", 1),
            "SECRET_KEY": SECRET, "ADMIN_EMAIL": EMAIL,
            "ADMIN_PASSWORD_HASH": generate_password_hash(SENHA),
        }, clear=True):
            spec.loader.exec_module(cls.m)
        m = cls.m
        m.app.config.update(TESTING=True, SESSION_COOKIE_DOMAIN=None, SESSION_COOKIE_SECURE=False)
        def dispose_engine():
            with m.app.app_context():
                m.db.session.remove()
                m.db.engine.dispose()
        cls.addClassCleanup(dispose_engine)
        with m.app.app_context():
            m.db.create_all()
            m._init_analytics_table()
            e = m.Empresa(nome="Empresa fictícia isolada", email="teste@example.invalid",
                          senha="somente-teste", plano="mensal", status_pagamento="pendente")
            m.db.session.add(e)
            m.db.session.flush()
            t = m.Tear(marca="Marca teste", modelo="Modelo teste", tipo="MONO",
                       finura=28, diametro=30, alimentadores=90, elastano="Sim", empresa_id=e.id)
            m.db.session.add(t)
            m.db.session.flush()
            cls.tear_id = t.id
            m.db.session.commit()
        m._BOOTSTRAP_DONE = True
        m._ANALYTICS_READY = True
        cls.original = cls.dados_base()
        cls.conn.execute((ROOT / "migrations/cp_malhas_001_catalogo.sql").read_text(encoding="utf-8"))
        cls.seed = cls.conn.execute("SELECT id,nome FROM public.tipos_malhas ORDER BY id").fetchall()
        cls.dry = next(i for i, n in cls.seed if n == "Dry")
        cls.malhao = next(i for i, n in cls.seed if n == "Malhão")

    @classmethod
    def scalar(cls, sql, args=None):
        return cls.conn.execute(sql, args).fetchone()[0]

    @classmethod
    def dados_base(cls):
        return [cls.conn.execute(f"SELECT row_to_json(t)::text FROM public.{table} t ORDER BY id").fetchall()
                for table in ("empresa", "tear", "usuario", "checkout_contrato")]

    def setUp(self):
        # Só o catálogo do banco fictício dedicado; cada caso começa com a semente.
        with self.conn.transaction():
            self.conn.execute("DELETE FROM public.teares_tipos_malhas")
            self.conn.execute("DELETE FROM public.tipos_malhas WHERE NOT (id=ANY(%s))",
                              ([i for i, _ in self.seed],))
            for tipo_id, nome in self.seed:
                self.conn.execute("UPDATE public.tipos_malhas SET nome=%s,ativo=true WHERE id=%s", (nome,tipo_id))
            self.conn.execute("INSERT INTO public.teares_tipos_malhas VALUES (%s,%s)", (self.tear_id,self.dry))
        self.client = self.m.app.test_client()

    def login(self):
        r = self.client.get("/admin/login")
        self.assertEqual(r.status_code, 200)
        with self.client.session_transaction() as s:
            token = s["admin_csrf"]
        r = self.client.post("/admin/login", data={"email":EMAIL,"senha":SENHA,"csrf_token":token})
        self.assertEqual(r.status_code, 302)
        self.assertIn("/admin/empresas", r.location)
        self.assertEqual(self.client.get(URL).status_code, 200)
        with self.client.session_transaction() as s:
            self.csrf = s["admin_csrf"]

    def post(self, path=URL, **data):
        return self.client.post(path, data={"csrf_token":self.csrf, **data}, follow_redirects=True)

    def nome(self, tipo_id):
        return self.scalar("SELECT nome FROM public.tipos_malhas WHERE id=%s", (tipo_id,))

    def ativo(self, tipo_id):
        return self.scalar("SELECT ativo FROM public.tipos_malhas WHERE id=%s", (tipo_id,))

    def vinculos(self, tipo_id):
        return self.scalar("SELECT count(*) FROM public.teares_tipos_malhas WHERE tipo_malha_id=%s", (tipo_id,))

    def count(self):
        return self.scalar("SELECT count(*) FROM public.tipos_malhas")

    def test_01_todas_rotas_exigem_admin(self):
        for path, method in ((URL,"GET"),(URL,"POST"),
                             (f"{URL}/{self.dry}/editar","POST"),
                             (f"{URL}/{self.dry}/status","POST")):
            r = self.client.open(path, method=method)
            self.assertEqual(r.status_code, 302)
            self.assertIn("/admin/login", r.location)
        # Uma sessão comum de cliente não concede acesso administrativo.
        with self.client.session_transaction() as s:
            s["auth_user_id"] = 1
            s["admin_email"] = EMAIL
            s["admin_auth_version"] = "v1"
        self.assertEqual(self.client.get(URL).status_code, 302)
        self.assertEqual(self.count(), 24)

    def test_02_menu_catalogo_24_contagem_e_cache(self):
        self.login()
        r = self.client.get(URL)
        h = r.get_data(as_text=True)
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        self.assertEqual(h.count("data-tipo-malha-id="), 24)
        self.assertIn('aria-current="page"', h)
        self.assertIn("Tipos de Malhas", h)
        self.assertIn("Teares vinculados", h)
        self.assertIn("Malhão", h)
        self.assertIn("Moletom 3 cabos", h)
        self.assertIn(f'data-tipo-malha-id="{self.dry}"', h)
        self.assertRegex(h, r'Dry</th>[\s\S]*?Teares vinculados</span>\s*1')
        self.assertIn(URL, self.client.get("/admin/empresas").get_data(as_text=True))
        self.assertEqual(self.count(), 24)

    def test_03_cadastrar_normaliza_nome_e_ativa(self):
        self.login()
        r = self.post(nome="  Malha   Nova & Cia  ")
        self.assertIn("cadastrado com sucesso", r.get_data(as_text=True))
        self.assertIn("Malha Nova &amp; Cia", r.get_data(as_text=True))
        self.assertTrue(self.scalar("SELECT ativo FROM public.tipos_malhas WHERE nome='Malha Nova & Cia'"))
        self.assertEqual(self.count(), 25)

    def test_04_duplicidade_ativa_e_inativa(self):
        self.login()
        self.post(f"{URL}/{self.malhao}/status", acao="desativar")
        for nome in ("MALHAO", "Malha\u0303o"):
            r = self.post(nome=nome)
            self.assertIn("Já existe um tipo de malha", r.get_data(as_text=True))
        self.assertFalse(self.ativo(self.malhao))
        self.assertEqual(self.count(), 24)

    def test_05_validacoes_nome_sem_escrita(self):
        self.login()
        for nome in ("", " " * 5, "x" * 101, "Malha\tControle", "<script>alert(1)</script>", "!"):
            self.assertIn("Informe um nome válido", self.post(nome=nome).get_data(as_text=True))
        self.assertEqual(self.count(), 24)

    def test_06_rename_preserva_id_vinculo_status_e_escapa_html(self):
        self.login()
        r = self.client.get(f"{URL}?editar={self.dry}")
        self.assertIn('name="nome_anterior" value="Dry"', r.get_data(as_text=True))
        r = self.post(f"{URL}/{self.dry}/editar", nome="Dry & conforto", nome_anterior="Dry")
        self.assertIn("Nome do tipo de malha atualizado", r.get_data(as_text=True))
        self.assertIn("Dry &amp; conforto", r.get_data(as_text=True))
        self.assertEqual(self.nome(self.dry), "Dry & conforto")
        self.assertTrue(self.ativo(self.dry))
        self.assertEqual(self.vinculos(self.dry), 1)

    def test_07_rename_duplicado_e_edicao_desatualizada(self):
        self.login()
        r = self.post(f"{URL}/{self.dry}/editar", nome="malhao", nome_anterior="Dry")
        self.assertIn("Já existe um tipo de malha", r.get_data(as_text=True))
        self.assertEqual(self.nome(self.dry), "Dry")
        r = self.post(f"{URL}/{self.dry}/editar", nome="Dry renovado", nome_anterior="Antigo")
        self.assertIn("O nome mudou", r.get_data(as_text=True))
        self.assertEqual(self.nome(self.dry), "Dry")

    def test_08_ativar_desativar_idempotente_sem_remover_vinculo(self):
        self.login()
        for acao, esperado in (("desativar",False),("desativar",False),("ativar",True),("ativar",True)):
            r = self.post(f"{URL}/{self.dry}/status", acao=acao)
            self.assertEqual(r.status_code,200)
            self.assertEqual(self.ativo(self.dry), esperado)
            self.assertEqual(self.vinculos(self.dry),1)
        self.assertEqual(self.count(),24)

    def test_09_busca_acento_status_e_sem_wildcards(self):
        self.login()
        self.post(f"{URL}/{self.malhao}/status", acao="desativar")
        for q, estado, total in (("malhao","inativos",1),("malhao","ativos",0),("moletom","todos",2),("%","todos",0)):
            r = self.client.get(URL,query_string={"q":q,"status":estado})
            self.assertEqual(r.get_data(as_text=True).count("data-tipo-malha-id="),total)

    def test_10_csrf_e_formularios_estritos(self):
        self.login()
        self.assertEqual(self.client.post(URL,data={"nome":"Teste sem token"}).status_code,400)
        self.assertEqual(self.client.post(URL,data={"nome":"Teste token falso","csrf_token":"x"}).status_code,400)
        self.assertEqual(self.client.post(URL,data=MultiDict([("nome","A"),("nome","B"),("csrf_token",self.csrf)])).status_code,400)
        self.assertEqual(self.client.post(URL,data={"nome":"Teste extra","csrf_token":self.csrf,"ativo":"false"}).status_code,400)
        self.assertEqual(self.client.post(f"{URL}/{self.dry}/status",data={"acao":"excluir","csrf_token":self.csrf}).status_code,400)
        self.assertEqual(self.count(),24)

    def test_11_ids_inexistentes_sem_get_mutavel_nem_exclusao(self):
        self.login()
        self.assertEqual(self.client.get(f"{URL}?editar=999999").status_code,404)
        self.assertEqual(self.client.get(f"{URL}?editar=abc").status_code,404)
        self.assertEqual(self.client.post(f"{URL}/999999/status",data={"acao":"ativar","csrf_token":self.csrf}).status_code,404)
        self.assertEqual(self.client.post(f"{URL}/999999/editar",data={"nome":"x","nome_anterior":"z","csrf_token":self.csrf}).status_code,404)
        self.assertEqual(self.client.get(f"{URL}/{self.dry}/status").status_code,405)
        self.assertEqual(self.client.delete(f"{URL}/{self.dry}").status_code,404)
        self.assertTrue(self.ativo(self.dry))

    def test_12_sem_migracao_indisponivel_sem_ddl_automatico(self):
        self.login()
        self.conn.execute("ALTER TABLE public.tipos_malhas RENAME TO tipos_malhas_temporario")
        try:
            r = self.client.get(URL)
            self.assertEqual(r.status_code,503)
            self.assertIn("temporariamente indisponível",r.get_data(as_text=True))
            r = self.client.post(URL,data={"nome":"Não gravar","csrf_token":self.csrf})
            self.assertEqual(r.status_code,503)
            self.assertIsNone(self.scalar("SELECT to_regclass('public.tipos_malhas')"))
            self.assertEqual(self.client.get("/admin/empresas").status_code,200)
        finally:
            self.conn.execute("ALTER TABLE public.tipos_malhas_temporario RENAME TO tipos_malhas")
        self.assertEqual(self.count(),24)

    def test_13_regressao_dados_e_rotas_publicas(self):
        self.login()
        self.post(nome="Tipo teste")
        self.post(f"{URL}/{self.dry}/status",acao="desativar")
        self.assertEqual(self.dados_base(),self.original)
        self.assertEqual(self.client.get("/").status_code,200)
        self.assertEqual(self.client.get("/?tipo=Mono").status_code,200)
        self.assertEqual(self.client.get("/admin/gratuidades").status_code,200)
        self.assertEqual(self.client.get("/malharia_info").status_code,200)

    def test_14_secret_inseguro_bloqueia_catalogo(self):
        app = self.m.app
        anterior = app.config["SECRET_KEY"]
        try:
            app.config["SECRET_KEY"] = "dev-key-unsafe"
            with self.client.session_transaction() as s:
                s["admin_email"] = EMAIL
                s["admin_auth_version"] = "v2"
                s["admin_csrf"] = "token-de-teste"
            self.assertEqual(self.client.get(URL).status_code, 503)
            self.assertEqual(self.client.post(URL, data={"nome":"Não gravar", "csrf_token":"token-de-teste"}).status_code, 503)
            self.assertEqual(self.count(),24)
        finally:
            app.config["SECRET_KEY"] = anterior

if __name__ == "__main__":
    unittest.main(verbosity=2)
