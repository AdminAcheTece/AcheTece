"""CP-MALHAS.04 — integração real dos formulários, exclusivamente banco descartável."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import psycopg
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from werkzeug.datastructures import MultiDict
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[1]
CADASTRO = "/teares/cadastrar"
ALIAS = "/painel/teares"
SEGREDO = "cp-malhas04-teste-isolado-segredo-mais-de-32"
ADMIN_EMAIL = "admin@example.invalid"
ADMIN_SENHA = "senha-admin-apenas-teste"
BASE = {"marca": "Teste", "modelo": "Circular", "tipo": "MONO",
        "finura": "28", "diametro": "30", "alimentadores": "90",
        "pistas_cilindro": "4", "pistas_disco": "0", "elastano": "Sim"}


class TearMalhasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.getenv("ACHETECE_CP_MALHAS_TEARES_TEST_DSN", "")
        u = urlsplit(dsn)
        if (u.scheme != "postgresql" or u.hostname != "127.0.0.1"
                or u.path != "/achetece_cp_malhas_teares_test" or u.query or u.fragment
                or not u.username or not u.password or not u.port):
            raise RuntimeError("Use somente o banco descartável achetece_cp_malhas_teares_test no loopback.")
        cls.conn = psycopg.connect(dsn, autocommit=True)
        cls.addClassCleanup(cls.conn.close)
        if cls.scalar("SELECT current_database()") != "achetece_cp_malhas_teares_test":
            raise RuntimeError("Banco incorreto.")
        if cls.scalar("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"):
            raise RuntimeError("Banco de teste deve estar vazio.")
        spec = importlib.util.spec_from_file_location("achetece_test_tear_malhas", ROOT / "main.py")
        cls.m = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = cls.m
        cls.addClassCleanup(sys.modules.pop, spec.name, None)
        with patch.dict(os.environ, {
            "SQLALCHEMY_DATABASE_URI": dsn.replace("postgresql://", "postgresql+psycopg://", 1),
            "SECRET_KEY": SEGREDO, "ADMIN_EMAIL": ADMIN_EMAIL,
            "ADMIN_PASSWORD_HASH": generate_password_hash(ADMIN_SENHA),
        }, clear=True):
            spec.loader.exec_module(cls.m)
        m = cls.m
        m.app.config.update(TESTING=True, SESSION_COOKIE_DOMAIN=None, SESSION_COOKIE_SECURE=False)
        def dispose():
            with m.app.app_context():
                m.db.session.remove()
                m.db.engine.dispose()
        cls.addClassCleanup(dispose)
        with m.app.app_context():
            m.db.create_all()
            m._init_analytics_table()
            cls.empresas = []
            for i in (1, 2):
                u = m.Usuario(email=f"teste{i}@example.invalid", senha_hash=generate_password_hash("teste123"), is_active=True)
                m.db.session.add(u)
                m.db.session.flush()
                e = m.Empresa(nome=f"Empresa fictícia {i}", email=u.email, senha=u.senha_hash,
                              user_id=u.id, plano="mensal", status_pagamento="pendente")
                m.db.session.add(e)
                m.db.session.flush()
                cls.empresas.append(e.id)
            m.db.session.commit()
        m._BOOTSTRAP_DONE = True
        m._ANALYTICS_READY = True
        cls.conn.execute((ROOT / "migrations/cp_malhas_001_catalogo.sql").read_text(encoding="utf-8"))
        cls.seed = dict(cls.conn.execute("SELECT nome,id FROM public.tipos_malhas").fetchall())
        cls.dry = cls.seed["Dry"]
        cls.ribana = cls.seed["Ribana"]
        cls.malhao = cls.seed["Malhão"]

    @classmethod
    def scalar(cls, sql, args=None):
        return cls.conn.execute(sql, args).fetchone()[0]

    def setUp(self):
        with self.conn.transaction():
            self.conn.execute("DELETE FROM public.tear")
            self.conn.execute("DELETE FROM public.tipos_malhas WHERE NOT (id=ANY(%s))", (list(self.seed.values()),))
            self.conn.execute("UPDATE public.tipos_malhas SET ativo=true")
            self.tear = self.conn.execute("""
                INSERT INTO public.tear (empresa_id,marca,modelo,tipo,finura,diametro,alimentadores,
                    pistas_cilindro,pistas_disco,elastano,codigo_interno,ativo)
                VALUES (%s,'Tear antigo','Antigo','MONO',28,30,90,4,0,'Sim','ANTIGO',true) RETURNING id
            """, (self.empresas[0],)).fetchone()[0]
            self.outro = self.conn.execute("""
                INSERT INTO public.tear (empresa_id,marca,modelo,tipo,finura,diametro,alimentadores,
                    pistas_cilindro,pistas_disco,elastano,codigo_interno,ativo)
                VALUES (%s,'Tear alheio','Antigo','MONO',28,30,90,4,0,'Sim','OUTRO',true) RETURNING id
            """, (self.empresas[1],)).fetchone()[0]
            self.conn.execute("INSERT INTO public.teares_tipos_malhas VALUES (%s,%s),(%s,%s)",
                              (self.tear,self.dry,self.outro,self.ribana))
        self.client = self.m.app.test_client()
        self.editar = f"/editar_tear/{self.tear}"
        with self.client.session_transaction() as s:
            s["empresa_id"] = self.empresas[0]
        r = self.client.get(CADASTRO)
        self.assertEqual(r.status_code, 200)
        with self.client.session_transaction() as s:
            self.csrf = s["tear_csrf"]

    def post(self, url=CADASTRO, ids=(), marcador=True, **extras):
        data = MultiDict({**BASE, "csrf_token": self.csrf, **extras})
        if marcador:
            data.add("tipos_malhas_form", "1")
        for i in ids:
            data.add("tipos_malhas", str(i))
        return self.client.post(url, data=data)

    def vinculos(self, tear):
        return set(i for i, in self.conn.execute(
            "SELECT tipo_malha_id FROM public.teares_tipos_malhas WHERE tear_id=%s", (tear,)).fetchall())

    def qtd(self):
        return self.scalar("SELECT count(*) FROM public.tear")

    def novo(self):
        return self.scalar("SELECT max(id) FROM public.tear")

    def row(self):
        return self.scalar("SELECT row_to_json(t)::text FROM public.tear t WHERE id=%s", (self.tear,))

    def test_01_catalogo_ativo_alfabetico_ambas_rotas(self):
        self.conn.execute("UPDATE public.tipos_malhas SET ativo=false WHERE id=%s", (self.dry,))
        novo = self.scalar("INSERT INTO public.tipos_malhas(nome) VALUES ('Algodão teste') RETURNING id")
        for url in (CADASTRO, ALIAS):
            h = self.client.get(url).get_data(as_text=True)
            self.assertIn('name="tipos_malhas_form" value="1"', h)
            self.assertIn(f'name="tipos_malhas" value="{novo}"', h)
            self.assertNotIn(f'name="tipos_malhas" value="{self.dry}"', h)
            self.assertLess(h.index("Algodão teste"), h.index("Canelado"))
            self.assertEqual(h.count('name="tipos_malhas"'), 24)

    def test_02_edicao_exibe_vinculos_do_proprio_tear(self):
        h = self.client.get(self.editar).get_data(as_text=True)
        self.assertIn(f'name="tipos_malhas" value="{self.dry}" checked', h)
        self.assertNotIn(f'name="tipos_malhas" value="{self.ribana}" checked', h)

    def test_03_cadastro_multiplos_sem_duplicados(self):
        r = self.post(ALIAS, (self.dry, self.ribana, self.dry, self.malhao))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.qtd(), 3)
        self.assertEqual(self.vinculos(self.novo()), {self.dry,self.ribana,self.malhao})
        self.assertEqual(self.scalar("SELECT empresa_id FROM public.tear WHERE id=%s",(self.novo(),)), self.empresas[0])
        self.assertEqual(self.vinculos(self.outro), {self.ribana})

    def test_04_todos_os_tipos_sem_limite_arbitrario(self):
        self.assertEqual(self.post(ids=self.seed.values()).status_code, 302)
        self.assertEqual(len(self.vinculos(self.novo())), 24)

    def test_05_cadastro_opcional_e_legado(self):
        self.assertEqual(self.post().status_code, 302)
        self.assertEqual(self.vinculos(self.novo()), set())
        self.assertEqual(self.post(marcador=False).status_code, 302)
        self.assertEqual(self.vinculos(self.novo()), set())

    def test_06_editor_altera_e_limpa_selecao(self):
        self.assertEqual(self.post(self.editar, (self.ribana,self.malhao), marca="Atualizado").status_code, 302)
        self.assertEqual(self.vinculos(self.tear), {self.ribana,self.malhao})
        self.assertEqual(self.scalar("SELECT marca FROM public.tear WHERE id=%s",(self.tear,)), "Atualizado")
        self.assertEqual(self.post(self.editar).status_code, 302)
        self.assertEqual(self.vinculos(self.tear), set())
        self.assertEqual(self.vinculos(self.outro), {self.ribana})

    def test_07_edicao_legado_sem_marcador_preserva_vinculo(self):
        self.assertEqual(self.post(self.editar, marcador=False, marca="Legado").status_code, 302)
        self.assertEqual(self.vinculos(self.tear), {self.dry})

    def test_08_inativo_historico_preservado_e_sem_novo_vinculo(self):
        self.conn.execute("UPDATE public.tipos_malhas SET ativo=false WHERE id=%s", (self.dry,))
        h = self.client.get(self.editar).get_data(as_text=True)
        self.assertIn(f'name="tipos_malhas" value="{self.dry}" checked disabled', h)
        self.assertIn("vínculo preservado", h)
        self.assertEqual(self.post(self.editar, (self.ribana,)).status_code, 302)
        self.assertEqual(self.vinculos(self.tear), {self.dry,self.ribana})
        self.assertEqual(self.post(ids=(self.dry,)).status_code, 400)
        self.assertEqual(self.qtd(), 2)
        self.assertEqual(self.post(self.editar).status_code, 302)
        self.assertEqual(self.vinculos(self.tear), {self.dry})

    def test_09_ids_invalidos_sem_gravar_caracteristicas(self):
        before = self.row()
        for valor in ("0", "-1", "1.0", "x", "9999999999", "2147483647"):
            with self.subTest(valor=valor):
                self.assertEqual(self.post(ids=(self.dry, valor)).status_code, 400)
                self.assertEqual(self.post(self.editar, (valor,), marca="Não gravar").status_code, 400)
                self.assertEqual(self.row(), before)
                self.assertEqual(self.vinculos(self.tear), {self.dry})
                self.assertEqual(self.qtd(), 2)

    def test_10_marcador_obrigatorio_quando_envia_ids(self):
        self.assertEqual(self.post(ids=(self.dry,), marcador=False).status_code, 400)
        data = MultiDict({**BASE, "csrf_token":self.csrf})
        data.add("tipos_malhas_form", "1")
        data.add("tipos_malhas_form", "1")
        self.assertEqual(self.client.post(CADASTRO,data=data).status_code, 400)
        self.assertEqual(self.qtd(), 2)

    def test_11_autenticacao_csrf_propriedade(self):
        anon = self.m.app.test_client()
        self.assertEqual(anon.get(CADASTRO).status_code, 302)
        self.assertEqual(anon.post(CADASTRO,data=BASE).status_code, 302)
        self.assertEqual(self.client.get(f"/editar_tear/{self.outro}").status_code, 403)
        self.assertEqual(self.post(f"/editar_tear/{self.outro}",(self.dry,)).status_code, 403)
        self.assertEqual(self.post(ids=(self.dry,), csrf_token="incorreto").status_code, 400)
        self.assertEqual(self.vinculos(self.outro), {self.ribana})
        self.assertEqual(self.qtd(), 2)

    def test_12_conflito_codigo_preserva_selecao_sem_gravar(self):
        r = self.post(ids=(self.ribana,), codigo_interno="ANTIGO")
        self.assertEqual(r.status_code, 409)
        h = r.get_data(as_text=True)
        self.assertIn(f'name="tipos_malhas" value="{self.ribana}" checked', h)
        self.assertEqual(self.qtd(), 2)

    def test_13_rollback_atomico_cadastro_e_edicao(self):
        before = self.row()
        def falha(db, tear_id, ids):
            db.session.execute(text("INSERT INTO public.teares_tipos_malhas VALUES (:id, 2147483647)"),
                               {"id":tear_id})
        with patch.object(self.m, "aplicar_selecao", falha):
            with self.assertRaises(IntegrityError):
                self.post(ids=(self.dry,))
            with self.assertRaises(IntegrityError):
                self.post(self.editar,(self.malhao,), marca="Não gravar")
        self.assertEqual(self.qtd(), 2)
        self.assertEqual(self.row(), before)
        self.assertEqual(self.vinculos(self.tear), {self.dry})

    def test_14_exclusao_tear_existing_cascade(self):
        r = self.client.post(f"/tear/{self.tear}/excluir", data={"csrf_token":self.csrf})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.vinculos(self.tear), set())
        self.assertEqual(self.vinculos(self.outro), {self.ribana})
        self.assertEqual(self.scalar("SELECT count(*) FROM public.tipos_malhas"), 24)

    def test_15_sem_migracao_form_legado_continua_sem_perder_dados(self):
        self.conn.execute("ALTER TABLE public.teares_tipos_malhas RENAME TO vinculos_temporarios_teste")
        try:
            h = self.client.get(CADASTRO)
            self.assertEqual(h.status_code, 200)
            self.assertNotIn('name="tipos_malhas_form"', h.get_data(as_text=True))
            self.assertEqual(self.post(ids=(self.dry,)).status_code, 503)
            self.assertEqual(self.post(self.editar, (self.dry,)).status_code, 503)
            self.assertEqual(self.post(marcador=False).status_code, 302)
            self.assertEqual(self.post(self.editar, marcador=False).status_code, 302)
        finally:
            self.conn.execute("ALTER TABLE public.vinculos_temporarios_teste RENAME TO teares_tipos_malhas")
        self.assertEqual(self.vinculos(self.tear), {self.dry})

    def test_16_cadastro_admin_novo_tipo_aparece_sem_codigo(self):
        admin = self.m.app.test_client()
        self.assertEqual(admin.get("/admin/login").status_code, 200)
        with admin.session_transaction() as sessao:
            token = sessao["admin_csrf"]
        self.assertEqual(admin.post("/admin/login", data={"email":ADMIN_EMAIL, "senha":ADMIN_SENHA,
                                                        "csrf_token":token}).status_code, 302)
        self.assertEqual(admin.get("/admin/tipos-malhas").status_code,200)
        with admin.session_transaction() as sessao:
            token = sessao["admin_csrf"]
        self.assertEqual(admin.post("/admin/tipos-malhas",data={"nome":"Tipo novo de teste",
                                                               "csrf_token":token}).status_code, 303)
        novo = self.scalar("SELECT id FROM public.tipos_malhas WHERE nome='Tipo novo de teste'")
        h = self.client.get(ALIAS).get_data(as_text=True)
        self.assertIn("Tipo novo de teste",h)
        self.assertEqual(self.post(ids=(novo,)).status_code,302)
        self.assertEqual(self.vinculos(self.novo()), {novo})
        self.assertEqual(admin.post(f"/admin/tipos-malhas/{novo}/status",
                                    data={"acao":"desativar","csrf_token":token}).status_code, 303)
        self.assertNotIn("Tipo novo de teste", self.client.get(ALIAS).get_data(as_text=True))
        self.assertEqual(self.vinculos(self.novo()), {novo})
        self.assertEqual(admin.post(f"/admin/tipos-malhas/{novo}/status",
                                    data={"acao":"ativar","csrf_token":token}).status_code, 303)
        self.assertIn("Tipo novo de teste", self.client.get(ALIAS).get_data(as_text=True))

    def test_17_catalogo_sem_ativos_permite_salvar(self):
        self.conn.execute("UPDATE public.tipos_malhas SET ativo=false")
        h = self.client.get(CADASTRO).get_data(as_text=True)
        self.assertIn("Nenhum tipo de malha disponível", h)
        self.assertEqual(h.count('name="tipos_malhas"'),0)
        self.assertEqual(self.post().status_code,302)
        self.assertEqual(self.post(self.editar).status_code,302)
        self.assertEqual(self.vinculos(self.tear), {self.dry})

    def test_18_edicao_conflito_codigo_nao_modifica_vinculos(self):
        self.assertEqual(self.post(ids=(self.ribana,), codigo_interno="NOVO").status_code,302)
        antes = self.row()
        r = self.post(self.editar,(self.malhao,), codigo_interno="NOVO", marca="Não gravar")
        self.assertEqual(r.status_code,409)
        self.assertIn(f'name="tipos_malhas" value="{self.malhao}" checked',r.get_data(as_text=True))
        self.assertEqual(self.vinculos(self.tear),{self.dry})
        self.assertEqual(self.row(),antes)


if __name__ == "__main__":
    unittest.main()
