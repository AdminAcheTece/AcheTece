"""CP-MALHAS.02 — PostgreSQL descartável; nunca aponta para produção."""
import importlib.util
import os
from datetime import UTC, datetime
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import psycopg

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = (ROOT / "migrations/cp_malhas_001_catalogo.sql").read_text(encoding="utf-8")
CATALOG = [
    "Canelado", "Dry", "Interlock", "Jacquard", "Listrado", "Malhão",
    "Meia malha", "Meia malha com elastano", "Moletinho", "Moletom",
    "Moletom 3 cabos", "Neoprene", "Piquet", "Plush", "Ponto Roma",
    "Ribana", "Ribana com elastano", "Sarja de malha", "Suedine", "Suplex",
    "Tela", "Tricot", "Tweed de malha", "Viscolycra",
]
NEW_TABLES = {"tipos_malhas", "teares_tipos_malhas"}


class CatalogoMalhasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.getenv("ACHETECE_CP_MALHAS_TEST_DSN", "")
        u = urlsplit(dsn)
        if (u.scheme != "postgresql" or u.hostname != "127.0.0.1"
                or u.path != "/achetece_cp_malhas_test" or u.query or u.fragment
                or not u.username or not u.password or not u.port):
            raise RuntimeError("Informe somente PostgreSQL descartável achetece_cp_malhas_test no loopback.")
        cls.conn = psycopg.connect(dsn, autocommit=True)
        cls.addClassCleanup(cls.conn.close)
        if cls.scalar("SELECT current_database()") != "achetece_cp_malhas_test" or cls.tables():
            raise RuntimeError("O banco de testes deve estar vazio e isolado.")
        # Aplicação real, com ambiente limpo, sem segredos nem serviços de produção.
        spec = importlib.util.spec_from_file_location("achetece_cp_malhas_test_app", ROOT / "main.py")
        cls.m = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = cls.m
        cls.addClassCleanup(sys.modules.pop, spec.name, None)
        with patch.dict(os.environ, {
            "SQLALCHEMY_DATABASE_URI": dsn.replace("postgresql://", "postgresql+psycopg://", 1),
            "SECRET_KEY": "somente-teste-local-cp-malhas",
        }, clear=True):
            spec.loader.exec_module(cls.m)
        m = cls.m
        m.app.config.update(TESTING=True, SESSION_COOKIE_DOMAIN=None)
        def dispose_engine():
            with m.app.app_context():
                m.db.session.remove()
                m.db.engine.dispose()
        cls.addClassCleanup(dispose_engine)
        with m.app.app_context():
            m.db.create_all()
            m._init_analytics_table()
            for i, status in enumerate(("ativo", "pendente"), 1):
                e = m.Empresa(nome=f"Empresa isolada {i}", apelido=f"Isolada {i}",
                              email=f"teste{i}@example.invalid", senha="somente-teste",
                              estado="SC", cidade="Jaraguá do Sul", plano="mensal",
                              status_pagamento=status,
                              data_pagamento=datetime.now(UTC).replace(tzinfo=None) if status == "ativo" else None)
                m.db.session.add(e)
                m.db.session.flush()
                m.db.session.add(m.Tear(marca="Marca fictícia", modelo="Modelo", tipo="MONO",
                                        finura=28, diametro=30, alimentadores=90, elastano="Sim",
                                        empresa_id=e.id))
            m.db.session.commit()
        m._BOOTSTRAP_DONE = True
        m._ANALYTICS_READY = True
        cls.client = m.app.test_client()
        cls.antes_tabelas = cls.tables()
        cls.antes_schema = cls.schema_base()
        cls.antes_dados = cls.dados_base()
        cls.antes_resultado = cls.client.get("/").get_data(as_text=True)
        cls.conn.execute(MIGRATION)

    @classmethod
    def scalar(cls, sql, args=None):
        return cls.conn.execute(sql, args).fetchone()[0]

    @classmethod
    def tables(cls):
        return {r[0] for r in cls.conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"
        )}

    @classmethod
    def schema_base(cls):
        # Colunas, defaults, restrições e índices de todas as tabelas preexistentes.
        sqls = (
            """SELECT table_name,column_name,ordinal_position,data_type,is_nullable,column_default
               FROM information_schema.columns WHERE table_schema='public'
               AND table_name NOT IN ('tipos_malhas','teares_tipos_malhas')
               ORDER BY table_name,ordinal_position""",
            """SELECT conrelid::regclass::text,conname,pg_get_constraintdef(oid)
               FROM pg_constraint WHERE connamespace='public'::regnamespace
               AND conrelid NOT IN (COALESCE(to_regclass('public.tipos_malhas'),0::oid),
                                    COALESCE(to_regclass('public.teares_tipos_malhas'),0::oid))
               ORDER BY 1,2""",
            """SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname='public'
               AND tablename NOT IN ('tipos_malhas','teares_tipos_malhas') ORDER BY 1,2""",
        )
        return [cls.conn.execute(sql).fetchall() for sql in sqls]

    @classmethod
    def dados_base(cls):
        return [
            cls.conn.execute(f"SELECT row_to_json(t)::text FROM public.{table} t ORDER BY id").fetchall()
            for table in ("empresa", "tear", "usuario", "checkout_contrato")
        ]

    def id_malha(self, nome):
        return self.scalar("SELECT id FROM public.tipos_malhas WHERE nome=%s", (nome,))

    def tears(self):
        return [r[0] for r in self.conn.execute("SELECT id FROM public.tear ORDER BY id")]

    def link(self, tear, malha):
        self.conn.execute("INSERT INTO public.teares_tipos_malhas VALUES (%s,%s)", (tear, malha))

    def falha(self, error, sql, args=None):
        with self.assertRaises(error):
            with self.conn.transaction():
                self.conn.execute(sql, args)

    def test_01_catalogo_inicial_e_tabelas(self):
        self.assertEqual(self.tables() - self.antes_tabelas, NEW_TABLES)
        self.assertEqual(self.antes_tabelas - self.tables(), set())
        rows = self.conn.execute("SELECT nome,ativo FROM public.tipos_malhas ORDER BY id").fetchall()
        self.assertEqual(rows, [(nome, True) for nome in CATALOG])
        self.assertEqual(self.scalar("SELECT count(*) FROM public.teares_tipos_malhas"), 0)

    def test_02_preserva_schema_dados_e_filtros_existentes(self):
        self.assertEqual(self.schema_base(), self.antes_schema)
        self.assertEqual(self.dados_base(), self.antes_dados)
        self.assertIn("1 tear em 1 malharia", self.antes_resultado)
        for path in ("/", "/?tipo=Mono&galga=28"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200)
            self.assertIn("1 tear em 1 malharia", resp.get_data(as_text=True))
            self.assertNotIn("Isolada 2", resp.get_data(as_text=True))
        self.assertEqual(self.client.get("/exportar?tipo=Mono").status_code, 200)
        self.assertEqual(self.client.get("/admin/empresas").status_code, 302)
        self.assertEqual(self.client.get("/painel_malharia").status_code, 302)

    def test_03_nomes_duplicados_case_acento_unicode(self):
        for nome in ("MEIA MALHA", "malhao", "MALHÃO", "Malha\u0303o"):
            self.falha(psycopg.errors.UniqueViolation,
                       "INSERT INTO public.tipos_malhas(nome) VALUES (%s)", (nome,))

    def test_04_nomes_invalidos(self):
        for nome in ("", " ", " Dry", "Dry ", "Nova  malha", "Tab\tMalha"):
            self.falha(psycopg.errors.CheckViolation,
                       "INSERT INTO public.tipos_malhas(nome) VALUES (%s)", (nome,))
        self.falha(psycopg.errors.NotNullViolation, "INSERT INTO public.tipos_malhas(nome) VALUES (NULL)")

    def test_05_muitos_para_muitos_e_indices(self):
        a, b = self.tears()
        malha, outra = self.id_malha("Meia malha"), self.id_malha("Piquet")
        with self.conn.transaction(force_rollback=True):
            self.link(a, malha)
            self.link(a, outra)
            self.link(b, malha)
            self.assertEqual(self.scalar("SELECT count(*) FROM public.teares_tipos_malhas WHERE tear_id=%s", (a,)), 2)
            self.assertEqual(self.scalar("SELECT count(*) FROM public.teares_tipos_malhas WHERE tipo_malha_id=%s", (malha,)), 2)
            self.falha(psycopg.errors.UniqueViolation, "INSERT INTO public.teares_tipos_malhas VALUES (%s,%s)", (a, malha))
        self.assertIsNotNone(self.scalar("SELECT to_regclass('public.ix_teares_tipos_malhas_tipo_tear')"))

    def test_06_fk_impede_vinculos_orfaos(self):
        a, _ = self.tears()
        m = self.id_malha("Dry")
        for pair in ((-999, m), (a, -999)):
            self.falha(psycopg.errors.ForeignKeyViolation, "INSERT INTO public.teares_tipos_malhas VALUES (%s,%s)", pair)

    def test_07_desativacao_restricao_e_limpeza_de_tear(self):
        a, b = self.tears()
        malha = self.id_malha("Meia malha")
        with self.conn.transaction(force_rollback=True):
            self.link(a, malha)
            self.link(b, malha)
            self.conn.execute("UPDATE public.tipos_malhas SET ativo=false WHERE id=%s", (malha,))
            self.assertEqual(self.scalar("SELECT count(*) FROM public.teares_tipos_malhas WHERE tipo_malha_id=%s", (malha,)), 2)
            self.assertEqual(self.scalar("""SELECT count(*) FROM public.teares_tipos_malhas v
                JOIN public.tipos_malhas t ON t.id=v.tipo_malha_id WHERE t.ativo AND t.id=%s""", (malha,)), 0)
            # PostgreSQL 18 reports ON DELETE RESTRICT as SQLSTATE 23001;
            # PostgreSQL 16 reports 23503. Both must reject the same deletion.
            self.falha((psycopg.errors.ForeignKeyViolation, psycopg.errors.RestrictViolation),
                       "DELETE FROM public.tipos_malhas WHERE id=%s", (malha,))
            self.conn.execute("DELETE FROM public.tear WHERE id=%s", (a,))
            self.assertEqual(self.scalar("SELECT count(*) FROM public.teares_tipos_malhas WHERE tear_id=%s", (a,)), 0)
            self.assertEqual(self.scalar("SELECT count(*) FROM public.teares_tipos_malhas WHERE tear_id=%s", (b,)), 1)

    def test_08_reexecucao_nao_reverte_edicoes_do_admin(self):
        malha = self.id_malha("Dry")
        outra = self.id_malha("Malhão")
        try:
            self.conn.execute("UPDATE public.tipos_malhas SET ativo=false WHERE id=%s", (malha,))
            self.conn.execute("UPDATE public.tipos_malhas SET nome='Malhão especial' WHERE id=%s", (outra,))
            novo = self.scalar("INSERT INTO public.tipos_malhas(nome) VALUES ('Nova malha') RETURNING id")
            self.conn.execute(MIGRATION)
            self.conn.execute(MIGRATION)
            self.assertFalse(self.scalar("SELECT ativo FROM public.tipos_malhas WHERE id=%s", (malha,)))
            self.assertEqual(self.scalar("SELECT nome FROM public.tipos_malhas WHERE id=%s", (outra,)), "Malhão especial")
            self.assertEqual(self.scalar("SELECT count(*) FROM public.tipos_malhas"), 25)
            self.assertEqual(self.id_malha("Nova malha"), novo)
        finally:
            self.conn.execute("UPDATE public.tipos_malhas SET ativo=true WHERE id=%s", (malha,))
            self.conn.execute("UPDATE public.tipos_malhas SET nome='Malhão' WHERE id=%s", (outra,))
            self.conn.execute("DELETE FROM public.tipos_malhas WHERE nome='Nova malha'")

    def test_09_parcial_incompativel_aborta_sem_mudancas(self):
        # A transação da própria migração deve abortar antes de qualquer DDL.
        # Simula instalação incompatível somente neste banco descartável.
        self.conn.execute("COMMENT ON TABLE public.tipos_malhas IS 'simulacao incompatibilidade'")
        try:
            with self.assertRaises(psycopg.errors.RaiseException):
                self.conn.execute(MIGRATION)
            self.conn.execute("ROLLBACK")
            self.assertEqual(self.scalar("SELECT count(*) FROM public.tipos_malhas"), 24)
            self.assertEqual(self.tables() - self.antes_tabelas, NEW_TABLES)
        finally:
            self.conn.execute("ROLLBACK")
            self.conn.execute("COMMENT ON TABLE public.tipos_malhas IS 'AcheTece CP-MALHAS.02/v1 catalogo'")

    def test_10_sem_grants_publicos_nos_novos_objetos(self):
        self.assertEqual(self.scalar("""
            SELECT count(*) FROM pg_class c
            CROSS JOIN LATERAL aclexplode(coalesce(c.relacl,
                acldefault(CASE WHEN c.relkind='S' THEN 's'::"char" ELSE 'r'::"char" END,c.relowner))) a
            WHERE c.oid IN ('public.tipos_malhas'::regclass,
                'public.teares_tipos_malhas'::regclass,
                'public.tipos_malhas_id_seq'::regclass) AND a.grantee=0
        """), 0)

if __name__ == "__main__":
    unittest.main(verbosity=2)
