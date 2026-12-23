"""CP-PARCEIROS.02: integração HTTP e PostgreSQL exclusivamente descartável."""
import importlib.util
from io import BytesIO
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from PIL import Image
import psycopg
from werkzeug.datastructures import MultiDict
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[1]
URL = "/admin/parceiros"
EMAIL = "admin@example.invalid"
PASSWORD = "senha-apenas-teste-parceiros"
SECRET = "cp-parceiros02-test-secret-isolado-mais-de-32-caracteres"


class ParceirosTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.getenv("ACHETECE_CP_PARCEIROS_TEST_DSN", "")
        u = urlsplit(dsn)
        if (u.scheme != "postgresql" or u.hostname != "127.0.0.1" or
            u.path != "/achetece_cp_parceiros_test" or not u.username or not u.password
            or not u.port or u.query or u.fragment):
            raise RuntimeError("Use somente o PostgreSQL de teste descartável no loopback.")
        cls.conn = psycopg.connect(dsn,autocommit=True)
        cls.addClassCleanup(cls.conn.close)
        if cls.scalar("SELECT current_database()") != "achetece_cp_parceiros_test":
            raise RuntimeError("Banco incorreto.")
        if cls.scalar("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"):
            raise RuntimeError("O banco de teste deve estar vazio.")
        spec = importlib.util.spec_from_file_location("achetece_test_parceiros",ROOT/"main.py")
        cls.m = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = cls.m
        cls.addClassCleanup(sys.modules.pop,spec.name,None)
        with patch.dict(os.environ, {
            "SQLALCHEMY_DATABASE_URI":dsn.replace("postgresql://","postgresql+psycopg://",1),
            "SECRET_KEY":SECRET,"ADMIN_EMAIL":EMAIL,"ADMIN_PASSWORD_HASH":generate_password_hash(PASSWORD)
        },clear=True):
            spec.loader.exec_module(cls.m)
        m=cls.m
        m.app.config.update(TESTING=True,SESSION_COOKIE_DOMAIN=None,SESSION_COOKIE_SECURE=False)
        def dispose():
            with m.app.app_context():
                m.db.session.remove()
                m.db.engine.dispose()
        cls.addClassCleanup(dispose)
        with m.app.app_context():
            m.db.create_all()
            m._init_analytics_table()
            e=m.Empresa(nome="Empresa fictícia isolada",email="teste@example.invalid",
                        senha="somente-teste",plano="mensal",status_pagamento="pendente")
            m.db.session.add(e)
            m.db.session.flush()
            t=m.Tear(marca="Teste",modelo="Teste",tipo="MONO",finura=28,diametro=30,
                     alimentadores=90,elastano="Sim",empresa_id=e.id)
            m.db.session.add(t)
            m.db.session.commit()
        m._BOOTSTRAP_DONE=True
        m._ANALYTICS_READY=True
        cls.core=cls.dados_core()
        cls.migration=(ROOT/"migrations/cp_parceiros_001.sql").read_text(encoding="utf-8")
        cls.conn.execute(cls.migration)
        cls.seed=cls.conn.execute("SELECT id,nome FROM public.parceiros_categorias ORDER BY id").fetchall()
        cls.cat=next(i for i,n in cls.seed if n=="Tecnologia e gestão")

    @classmethod
    def scalar(cls,sql,args=None):
        return cls.conn.execute(sql,args).fetchone()[0]

    @classmethod
    def dados_core(cls):
        return [cls.conn.execute(f"SELECT row_to_json(t)::text FROM public.{t} t ORDER BY id").fetchall()
                for t in ("empresa","tear","usuario","checkout_contrato")]

    def setUp(self):
        with self.conn.transaction():
            self.conn.execute("DELETE FROM public.parceiros")
            self.conn.execute("DELETE FROM public.parceiros_solicitacoes")
            self.conn.execute("DELETE FROM public.parceiros_categorias WHERE NOT (id=ANY(%s))",([i for i,n in self.seed],))
            for i,n in self.seed:
                self.conn.execute("UPDATE public.parceiros_categorias SET nome=%s WHERE id=%s",(n,i))
        self.client=self.m.app.test_client()

    def tearDown(self):
        self.assertEqual(self.dados_core(),self.core,"Dados de malharias/teares/usuários/checkout alterados")

    def login(self):
        self.assertEqual(self.client.get("/admin/login").status_code,200)
        with self.client.session_transaction() as s: token=s["admin_csrf"]
        r=self.client.post("/admin/login",data={"email":EMAIL,"senha":PASSWORD,"csrf_token":token})
        self.assertEqual(r.status_code,302)
        self.assertIn("/admin/empresas",r.location)
        self.assertEqual(self.client.get(URL).status_code,200)
        with self.client.session_transaction() as s: self.csrf=s["admin_csrf"]

    def post(self,path,**d):
        return self.client.post(URL+path,data={"csrf_token":self.csrf,**d},follow_redirects=True)

    @staticmethod
    def image():
        buf=BytesIO()
        Image.new("RGBA",(100,60),(10,90,170,128)).save(buf,"PNG")
        buf.seek(0)
        return buf,"logo.png"

    def criar(self,nome="OEEKIT de teste",logo=False,desc="Monitoramento industrial",site="https://oeekit.ai/?ref=achetece"):
        d=dict(nome=nome,categoria_id=str(self.cat),descricao=desc,site=site)
        if logo: d["logo"]=self.image()
        return self.post("/criar",**d)

    def parceiro(self):
        return self.conn.execute("SELECT id,ativo,versao,nome,descricao,site,logo_png FROM public.parceiros ORDER BY id").fetchall()

    def solicitacao(self,nome="Empresa candidata de teste",desc="Solução para produtividade"):
        return self.scalar("""INSERT INTO public.parceiros_solicitacoes
            (nome,categoria_id,site,responsavel,email,descricao,cnpj,telefone)
            VALUES (%s,%s,'https://example.invalid','Contato privado fictício','privado@example.invalid',%s,
            '00000000000000','000000000') RETURNING id""",(nome,self.cat,desc))

    def test_01_migracao_aditiva_idempotente(self):
        self.assertEqual(len(self.seed),7)
        self.assertEqual(self.scalar("SELECT count(*) FROM public.parceiros"),0)
        self.conn.execute("UPDATE public.parceiros_categorias SET nome='Tecnologia aplicada' WHERE id=%s",(self.cat,))
        self.conn.execute(self.migration)
        self.assertEqual(self.scalar("SELECT nome FROM public.parceiros_categorias WHERE id=%s",(self.cat,)),"Tecnologia aplicada")
        self.assertEqual(self.scalar("SELECT count(*) FROM public.parceiros_categorias"),7)
        self.assertEqual(self.scalar("""
            SELECT count(*) FROM information_schema.columns WHERE table_schema='public'
            AND table_name IN ('parceiros','parceiros_solicitacoes','parceiros_categorias')
            AND column_name IN ('plano','valor','mensalidade','pagamento','comissao')"""),0)

    def test_02_rotas_protegidas(self):
        for path,method in [("", "GET"),("/criar","POST"),("/1/editar","POST"),("/1/status","POST"),
            ("/1/logo","GET"),("/solicitacoes/1/decidir","POST"),("/categorias/criar","POST"),("/categorias/1/editar","POST")]:
            response=self.client.open(URL+path,method=method)
            self.assertEqual(response.status_code,302,(path,response.status_code))
            self.assertIn("/admin/login",response.location)
        with self.client.session_transaction() as s:
            s["admin_email"]=EMAIL; s["admin_auth_version"]="v1"; s["auth_user_id"]=1
        self.assertEqual(self.client.get(URL).status_code,302)

    def test_03_menu_listas_privadas(self):
        self.login()
        r=self.client.get(URL)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.headers["Cache-Control"],"no-store")
        self.assertIn("Nenhum parceiro cadastrado",r.get_data(as_text=True))
        self.assertIn(URL,self.client.get("/admin/empresas").get_data(as_text=True))
        self.assertIn("Tecnologia e gestão",self.client.get(URL+"?secao=categorias").get_data(as_text=True))
        self.assertIn("Nenhuma solicitação",self.client.get(URL+"?secao=solicitacoes").get_data(as_text=True))

    def test_04_csrf_campos_extras_duplicados(self):
        self.login()
        dados={"nome":"Teste","categoria_id":str(self.cat),"descricao":"","site":"https://example.invalid"}
        self.assertEqual(self.client.post(URL+"/criar",data=dados).status_code,400)
        self.assertEqual(self.client.post(URL+"/criar",data={**dados,"csrf_token":"invalido"}).status_code,400)
        self.assertEqual(self.client.post(URL+"/criar",data={**dados,"csrf_token":self.csrf,"ativo":"true"}).status_code,400)
        duplo=MultiDict(list(dados.items())+[("nome","Outro"),("csrf_token",self.csrf)])
        self.assertEqual(self.client.post(URL+"/criar",data=duplo).status_code,400)
        self.assertFalse(self.parceiro())

    def test_05_criar_inativo_ref_preservada(self):
        self.login()
        r=self.criar()
        self.assertEqual(r.status_code,200)
        row=self.parceiro()[0]
        self.assertFalse(row[1])
        self.assertEqual(row[5],"https://oeekit.ai/?ref=achetece")
        self.assertIsNone(row[6])
        self.assertIn("cadastrado como inativo",r.get_data(as_text=True))
        self.criar(nome="oeekit de teste")
        self.assertEqual(len(self.parceiro()),1)

    def test_06_validacao_url_texto_categoria(self):
        self.login()
        for site in ["javascript:alert(1)","https://user:password@example.invalid","//example.invalid",
                     "https://example.invalid\\@malicious.invalid","https://example.invalid/\nerr"]:
            self.criar(site=site)
        self.criar(nome="<script>")
        self.criar(desc="x"*221)
        self.post("/criar",nome="Teste",categoria_id="99999999",descricao="Teste",site="https://example.invalid")
        self.assertFalse(self.parceiro())

    def test_07_logo_processado_privado(self):
        self.login()
        self.criar(logo=True)
        pid,active,v,name,desc,site,logo=self.parceiro()[0]
        self.assertFalse(active)
        self.assertTrue(bytes(logo).startswith(b"\x89PNG\r\n\x1a\n"))
        r=self.client.get(f"{URL}/{pid}/logo")
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.mimetype,"image/png")
        self.assertEqual(r.headers["Cache-Control"],"no-store")
        self.assertEqual(r.headers["X-Content-Type-Options"],"nosniff")
        self.assertEqual(self.m.app.test_client().get(f"{URL}/{pid}/logo").status_code,302)
        r=self.post(f"/{pid}/editar",nome=name,categoria_id=str(self.cat),descricao="Nova descrição",site=site,versao=str(v))
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.parceiro()[0][6],logo)

    def test_08_logo_invalido_nao_grava(self):
        self.login()
        for raw,filename in [(b"<svg onload='alert(1)'/>","x.svg"),(b"nao-imagem","x.png"),(b"a"*(2*1024*1024+1),"x.png")]:
            self.post("/criar",nome="Test",categoria_id=str(self.cat),descricao="Teste",
                      site="https://example.invalid",logo=(BytesIO(raw),filename))
        self.assertFalse(self.parceiro())

    def test_09_ativacao_exige_logo_descricao_e_versao(self):
        self.login()
        self.criar()
        pid,act,v,name,desc,site,logo=self.parceiro()[0]
        self.post(f"/{pid}/status",acao="ativar",versao=str(v))
        self.assertFalse(self.parceiro()[0][1])
        self.post(f"/{pid}/editar",nome=name,categoria_id=str(self.cat),descricao=desc,site=site,versao=str(v),logo=self.image())
        self.post(f"/{pid}/status",acao="ativar",versao=str(v))
        self.assertFalse(self.parceiro()[0][1])
        v=self.parceiro()[0][2]
        self.post(f"/{pid}/status",acao="ativar",versao=str(v))
        self.assertTrue(self.parceiro()[0][1])
        self.post(f"/{pid}/status",acao="ativar",versao=str(v))  # repetição idempotente
        self.assertTrue(self.parceiro()[0][1])
        self.post(f"/{pid}/status",acao="desativar",versao=str(self.parceiro()[0][2]))
        self.assertFalse(self.parceiro()[0][1])
        self.assertIsNotNone(self.parceiro()[0][6])

    def test_10_solicitacao_aprovada_rascunho_privacidade(self):
        sid=self.solicitacao()
        self.login()
        r=self.client.get(URL+"?secao=solicitacoes")
        self.assertNotIn("privado@example.invalid",r.get_data(as_text=True))
        r=self.client.get(URL+f"?secao=solicitacoes&ver={sid}")
        self.assertIn("privado@example.invalid",r.get_data(as_text=True))
        self.assertEqual(r.headers["Cache-Control"],"no-store")
        self.post(f"/solicitacoes/{sid}/decidir",acao="aprovar",nota="Revisar logomarca")
        self.assertEqual(self.scalar("SELECT status FROM public.parceiros_solicitacoes WHERE id=%s",(sid,)),"APROVADA")
        self.assertIsNotNone(self.scalar("SELECT decisao_em FROM public.parceiros_solicitacoes WHERE id=%s",(sid,)))
        self.assertFalse(self.parceiro()[0][1])
        self.assertNotIn("privado@example.invalid",self.client.get(URL).get_data(as_text=True))
        self.post(f"/solicitacoes/{sid}/decidir",acao="aprovar",nota="")
        self.assertEqual(len(self.parceiro()),1)
        self.assertEqual(self.scalar("SELECT solicitacao_id FROM public.parceiros"),sid)

    def test_11_recusa_preserva_historico(self):
        sid=self.solicitacao()
        self.login()
        self.post(f"/solicitacoes/{sid}/decidir",acao="recusar",nota="Não se enquadra")
        self.assertEqual(self.scalar("SELECT status FROM public.parceiros_solicitacoes WHERE id=%s",(sid,)),"RECUSADA")
        self.assertEqual(self.scalar("SELECT nota_interna FROM public.parceiros_solicitacoes WHERE id=%s",(sid,)),"Não se enquadra")
        self.assertFalse(self.parceiro())

    def test_12_duplicidade_aprovacao_rollback(self):
        sid=self.solicitacao(nome="OEEKIT de teste")
        self.login()
        self.criar()
        self.post(f"/solicitacoes/{sid}/decidir",acao="aprovar",nota="")
        self.assertEqual(self.scalar("SELECT status FROM public.parceiros_solicitacoes WHERE id=%s",(sid,)),"PENDENTE")
        self.assertEqual(len(self.parceiro()),1)

    def test_13_categoria_edicao_duplicidade(self):
        self.login()
        self.post("/categorias/criar",nome="Nova área")
        cid=self.scalar("SELECT id FROM public.parceiros_categorias WHERE nome='Nova área'")
        self.post("/categorias/criar",nome="nova area")
        self.assertEqual(self.scalar("SELECT count(*) FROM public.parceiros_categorias"),8)
        self.post(f"/categorias/{cid}/editar",nome="Nova classificação",anterior="Nova área")
        self.assertEqual(self.scalar("SELECT nome FROM public.parceiros_categorias WHERE id=%s",(cid,)),"Nova classificação")
        self.post(f"/categorias/{cid}/editar",nome="Outra",anterior="Nova área")
        self.assertEqual(self.scalar("SELECT nome FROM public.parceiros_categorias WHERE id=%s",(cid,)),"Nova classificação")

    def test_14_integridade_db_publicacao(self):
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.conn.execute("""INSERT INTO public.parceiros(nome,categoria_id,site,ativo)
               VALUES ('Invalido',%s,'https://example.invalid',true)""",(self.cat,))
        self.assertFalse(self.parceiro())

    def test_15_tabela_ausente_fail_closed(self):
        self.login()
        # Renomeia exclusivamente tabela nova no banco descartável e restaura ao final.
        self.conn.execute("ALTER TABLE public.parceiros RENAME TO parceiros_teste_indisponivel")
        try:
            r=self.client.get(URL)
            self.assertEqual(r.status_code,503)
            self.assertIn("temporariamente indisponível",r.get_data(as_text=True))
        finally:
            self.conn.execute("ALTER TABLE public.parceiros_teste_indisponivel RENAME TO parceiros")
        self.assertEqual(self.client.get(URL).status_code,200)

    def test_16_migracao_colisao_incompleta_interrompe(self):
        self.conn.execute("ALTER TABLE public.parceiros RENAME TO parceiros_teste_colisao")
        try:
            with self.assertRaises(psycopg.errors.RaiseException):
                self.conn.execute(self.migration)
            self.conn.execute("ROLLBACK")
            self.assertIsNone(self.scalar("SELECT to_regclass('public.parceiros')"))
            self.assertEqual(self.scalar("SELECT count(*) FROM public.parceiros_categorias"),7)
        finally:
            self.conn.execute("ALTER TABLE public.parceiros_teste_colisao RENAME TO parceiros")
        self.conn.execute(self.migration)

    def test_17_edicao_ativa_preserva_logo_e_obriga_descricao(self):
        self.login()
        self.criar(logo=True)
        pid,active,v,name,desc,site,logo=self.parceiro()[0]
        self.post(f"/{pid}/status",acao="ativar",versao=str(v))
        v=self.parceiro()[0][2]
        self.post(f"/{pid}/editar",nome=name,categoria_id=str(self.cat),descricao="",site=site,versao=str(v))
        self.assertEqual(self.parceiro()[0][4],desc)
        self.assertTrue(self.parceiro()[0][1])
        self.post(f"/{pid}/editar",nome=name,categoria_id=str(self.cat),descricao="Descrição revisada",site=site,versao=str(v))
        self.assertEqual(self.parceiro()[0][4],"Descrição revisada")
        self.assertEqual(self.parceiro()[0][6],logo)

    def test_18_solicitacao_longa_exige_resumo_manual(self):
        sid=self.solicitacao(desc="x"*300)
        self.login()
        self.post(f"/solicitacoes/{sid}/decidir",acao="aprovar",nota="")
        p=self.parceiro()[0]
        self.assertFalse(p[1])
        self.assertEqual(p[4],"")
        self.assertEqual(self.scalar("SELECT descricao FROM public.parceiros_solicitacoes WHERE id=%s",(sid,)),"x"*300)

    def test_19_logout_revoga_sessao(self):
        self.login()
        self.criar(logo=True)
        pid=self.parceiro()[0][0]
        response=self.client.post("/admin/logout",data={"csrf_token":self.csrf})
        self.assertEqual(response.status_code,302)
        self.assertEqual(self.client.get(URL).status_code,302)
        self.assertEqual(self.client.get(f"{URL}/{pid}/logo").status_code,302)
