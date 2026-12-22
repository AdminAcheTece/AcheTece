"""CP-PARCEIROS.03 — HTTP, integração e render em PostgreSQL de teste isolado."""
import hashlib
import importlib.util
from io import BytesIO
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from PIL import Image
import psycopg
from werkzeug.datastructures import MultiDict
from werkzeug.security import generate_password_hash

ROOT=Path(__file__).resolve().parents[1]
PUBLIC="/parceiros"
FORM=PUBLIC+"/solicitar"
ADMIN="/admin/parceiros"
EMAIL="admin@example.invalid"
PASSWORD="senha somente teste parceiros03"
SECRET="cp-parceiros03-test-secret-isolado-mais-de-32-caracteres"
OEEKIT_URL="https://oeekit.ai/?ref=achetece"
OEEKIT_SHA="203ca693fb6e143b9110485604da814f7f75a3126cd5f1102819396431894867"

class PublicParceirosTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn=os.getenv("ACHETECE_CP_PARCEIROS_PUBLIC_TEST_DSN","")
        u=urlsplit(dsn)
        if (u.scheme!="postgresql" or u.hostname!="127.0.0.1" or
            u.path!="/achetece_cp_parceiros_public_test" or not u.username or not u.password
            or not u.port or u.query or u.fragment):
            raise RuntimeError("Use somente o banco descartável no loopback.")
        cls.conn=psycopg.connect(dsn,autocommit=True)
        cls.addClassCleanup(cls.conn.close)
        if cls.scalar("SELECT current_database()")!="achetece_cp_parceiros_public_test":
            raise RuntimeError("Banco incorreto.")
        if cls.scalar("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"):
            raise RuntimeError("O banco de teste deve estar vazio.")
        spec=importlib.util.spec_from_file_location("achetece_test_parceiros_public",ROOT/"main.py")
        cls.m=importlib.util.module_from_spec(spec)
        sys.modules[spec.name]=cls.m
        cls.addClassCleanup(sys.modules.pop,spec.name,None)
        with patch.dict(os.environ,{"SQLALCHEMY_DATABASE_URI":dsn.replace("postgresql://","postgresql+psycopg://",1),
            "SECRET_KEY":SECRET,"ADMIN_EMAIL":EMAIL,"ADMIN_PASSWORD_HASH":generate_password_hash(PASSWORD)},clear=True):
            spec.loader.exec_module(cls.m)
        m=cls.m
        m.app.config.update(TESTING=True,SESSION_COOKIE_DOMAIN=None,SESSION_COOKIE_SECURE=False)
        def dispose():
            with m.app.app_context():
                m.db.session.remove();m.db.engine.dispose()
        cls.addClassCleanup(dispose)
        with m.app.app_context():
            m.db.create_all()
            m._init_analytics_table()
            e=m.Empresa(nome="Empresa fictícia isolada",email="teste@example.invalid",senha="teste",
                        plano="mensal",status_pagamento="pendente")
            m.db.session.add(e);m.db.session.flush()
            m.db.session.add(m.Tear(marca="Teste",modelo="Teste",tipo="MONO",finura=28,diametro=30,
                                   alimentadores=90,elastano="Sim",empresa_id=e.id))
            m.db.session.commit()
        m._BOOTSTRAP_DONE=True;m._ANALYTICS_READY=True
        cls.core=cls.dados_core()
        for file in ("cp_malhas_001_catalogo.sql","cp_parceiros_001.sql"):
            cls.conn.execute((ROOT/"migrations"/file).read_text(encoding="utf-8"))
        cls.seed_sql=(ROOT/"migrations/cp_parceiros_002_oeekit.sql").read_text(encoding="utf-8")
        cls.cat=cls.scalar("SELECT id FROM public.parceiros_categorias WHERE nome='Tecnologia e gestão'")
        cls.outro=cls.scalar("SELECT id FROM public.parceiros_categorias WHERE nome='Assistência técnica'")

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
        self.client=self.m.app.test_client()

    def tearDown(self):
        self.assertEqual(self.dados_core(),self.core)

    def seed(self):
        self.conn.execute(self.seed_sql)
        return self.scalar("SELECT id FROM public.parceiros WHERE nome='OEEKIT'")

    def login_admin(self):
        c=self.m.app.test_client();c.get("/admin/login")
        with c.session_transaction() as s: token=s["admin_csrf"]
        r=c.post("/admin/login",data={"email":EMAIL,"senha":PASSWORD,"csrf_token":token})
        self.assertEqual(r.status_code,302)
        self.assertEqual(c.get(ADMIN).status_code,200)
        with c.session_transaction() as s: token=s["admin_csrf"]
        return c,token

    def ativar(self,pid):
        c,token=self.login_admin()
        versao=self.scalar("SELECT versao FROM public.parceiros WHERE id=%s",(pid,))
        r=c.post(f"{ADMIN}/{pid}/status",data={"csrf_token":token,"acao":"ativar","versao":str(versao)})
        self.assertEqual(r.status_code,303)
        self.assertTrue(self.scalar("SELECT ativo FROM public.parceiros WHERE id=%s",(pid,)))

    def form_data(self,client=None,**overrides):
        c=client or self.client
        self.assertEqual(c.get(FORM).status_code,200)
        with c.session_transaction() as s: token=s["parceiros_csrf"]
        return dict(csrf_token=token,nome="Empresa candidata fictícia",categoria_id=str(self.cat),
                    site="https://example.invalid",responsavel="CONTATO_PRIVADO_TESTE",
                    email="privado@example.invalid",cnpj="",telefone="",descricao="Solução fictícia",
                    ciencia="1",website="",**{}) | overrides

    def contar(self):
        return self.scalar("SELECT count(*) FROM public.parceiros_solicitacoes")

    def outro_parceiro(self,nome,cat,ativo=True,site="https://example.invalid"):
        buf=BytesIO();Image.new("RGBA",(64,24),(23,100,168,255)).save(buf,"PNG")
        return self.scalar("""INSERT INTO public.parceiros(nome,categoria_id,site,descricao,logo_png,ativo)
                              VALUES (%s,%s,%s,'Descrição fictícia de teste.',%s,%s) RETURNING id""",
                           (nome,cat,site,buf.getvalue(),ativo))

    def test_01_diretorio_vazio_navegacao(self):
        r=self.client.get(PUBLIC); h=r.get_data(as_text=True)
        self.assertEqual(r.status_code,200)
        self.assertIn("Parceiros do AcheTece",h)
        self.assertIn("Nenhum parceiro",h)
        self.assertIn('href="/parceiros/solicitar"',h)
        self.assertIn('href="/#filtros"',h)
        self.assertEqual(r.headers["Cache-Control"],"no-store")
        for path in ("/","/quem_somos","/termos"):
            r=self.client.get(path);self.assertEqual(r.status_code,200, path)
            self.assertIn('href="/parceiros"',r.get_data(as_text=True))

    def test_02_oeekit_seed_original_rascunho(self):
        pid=self.seed()
        p=self.conn.execute("SELECT nome,site,logo_png,ativo FROM public.parceiros WHERE id=%s",(pid,)).fetchone()
        self.assertEqual(p[:2],("OEEKIT",OEEKIT_URL))
        self.assertEqual(hashlib.sha256(bytes(p[2])).hexdigest(),OEEKIT_SHA)
        self.assertFalse(p[3])
        self.assertNotIn('data-parceiro-id=',self.client.get(PUBLIC).get_data(as_text=True))
        self.assertEqual(self.client.get(f"{PUBLIC}/{pid}/logo").status_code,404)
        self.conn.execute(self.seed_sql)
        self.assertEqual(self.scalar("SELECT count(*) FROM public.parceiros"),1)

    def test_03_oeekit_ativo_logo_e_link(self):
        pid=self.seed();self.ativar(pid)
        r=self.client.get(PUBLIC);h=r.get_data(as_text=True)
        self.assertIn(f'data-parceiro-id="{pid}"',h);self.assertIn(OEEKIT_URL,h)
        self.assertIn('rel="noopener noreferrer"',h);self.assertIn('target="_blank"',h)
        self.assertNotIn('parceiros-filtros',h)
        logo=self.client.get(f"{PUBLIC}/{pid}/logo")
        self.assertEqual(logo.status_code,200);self.assertEqual(logo.mimetype,"image/png")
        self.assertEqual(logo.headers["Cache-Control"],"no-store")
        self.assertEqual(hashlib.sha256(logo.data).hexdigest(),OEEKIT_SHA)
        self.conn.execute(self.seed_sql)
        self.assertTrue(self.scalar("SELECT ativo FROM public.parceiros WHERE id=%s",(pid,)))

    def test_04_filtro_ordenacao_apenas_ativos(self):
        pid=self.seed();self.ativar(pid)
        a=self.outro_parceiro("A Fictício",self.outro)
        self.outro_parceiro("Z Inativo",self.cat,False)
        h=self.client.get(PUBLIC).get_data(as_text=True)
        self.assertIn("Todos os parceiros",h);self.assertIn("Assistência técnica",h)
        self.assertLess(h.index(f'data-parceiro-id="{a}"'),h.index(f'data-parceiro-id="{pid}"'))
        self.assertNotIn("Z Inativo",h)
        h=self.client.get(f"{PUBLIC}?categoria={self.outro}").get_data(as_text=True)
        self.assertIn(f'data-parceiro-id="{a}"',h);self.assertNotIn(f'data-parceiro-id="{pid}"',h)
        self.assertIn(f'data-parceiro-id="{pid}"',self.client.get(PUBLIC+"?categoria=inexistente").get_data(as_text=True))

    def test_05_desativacao_imediata(self):
        pid=self.seed();self.ativar(pid)
        c,t=self.login_admin()
        v=self.scalar("SELECT versao FROM public.parceiros WHERE id=%s",(pid,))
        c.post(f"{ADMIN}/{pid}/status",data={"csrf_token":t,"acao":"desativar","versao":str(v)})
        self.assertNotIn('data-parceiro-id=',self.client.get(PUBLIC).get_data(as_text=True))
        self.assertEqual(self.client.get(f"{PUBLIC}/{pid}/logo").status_code,404)

    def test_06_url_insegura_inserida_fora_app(self):
        self.outro_parceiro("Inseguro de teste",self.cat,site="https://user:pass@example.invalid")
        self.assertNotIn("Inseguro de teste",self.client.get(PUBLIC).get_data(as_text=True))

    def test_07_formulario_confirmacao_e_privacidade(self):
        d=self.form_data()
        r=self.client.post(FORM,data=d,follow_redirects=True)
        self.assertEqual(r.status_code,200); self.assertIn("Solicitação recebida!",r.get_data(as_text=True))
        self.assertEqual(self.contar(),1)
        s=self.conn.execute("SELECT status,responsavel,email,ciencia_em FROM public.parceiros_solicitacoes").fetchone()
        self.assertEqual(s[:3],("PENDENTE","CONTATO_PRIVADO_TESTE","privado@example.invalid"));self.assertIsNotNone(s[3])
        public=self.client.get(PUBLIC).get_data(as_text=True)
        self.assertNotIn("CONTATO_PRIVADO_TESTE",public);self.assertNotIn("privado@example.invalid",public)
        self.assertEqual(self.client.get(ADMIN).status_code,302)
        c,t=self.login_admin();sid=self.scalar("SELECT id FROM public.parceiros_solicitacoes")
        h=c.get(f"{ADMIN}?secao=solicitacoes&ver={sid}").get_data(as_text=True)
        self.assertIn("CONTATO_PRIVADO_TESTE",h)
        c.post(f"{ADMIN}/solicitacoes/{sid}/decidir",data={"csrf_token":t,"acao":"aprovar","nota":""})
        self.assertFalse(self.scalar("SELECT ativo FROM public.parceiros WHERE solicitacao_id=%s",(sid,)))
        self.assertNotIn("Empresa candidata fictícia",self.client.get(PUBLIC).get_data(as_text=True))

    def test_08_csrf_e_formato(self):
        d=self.form_data()
        self.assertEqual(self.client.post(FORM,data=d|{"csrf_token":"invalido"}).status_code,400)
        self.assertEqual(self.client.post(FORM,data=MultiDict(list(d.items())+[("email","x@example.invalid")])).status_code,400)
        self.assertEqual(self.client.post(FORM,data=d|{"ativo":"true"}).status_code,400)
        self.assertEqual(self.client.post(FORM,json=d).status_code,400)
        self.assertEqual(self.client.post(FORM,data=d|{"descricao":"x"*34000}).status_code,413)
        self.assertEqual(self.contar(),0)

    def test_09_csrf_expirado(self):
        d=self.form_data()
        with self.client.session_transaction() as s: s["parceiros_csrf_em"]=int(time.time())-1801
        self.assertEqual(self.client.post(FORM,data=d).status_code,400); self.assertEqual(self.contar(),0)

    def test_10_validacao_ciencia_e_campos(self):
        for invalid in ({"ciencia":"0"},{"site":"javascript:alert(1)"},{"email":"sem-arroba"},
                        {"categoria_id":"99999999"},{"nome":"<script>"},{"descricao":"x"*1001},
                        {"telefone":"abc"},{"cnpj":"123"}):
            d=self.form_data(**invalid)
            self.assertEqual(self.client.post(FORM,data=d).status_code,422,invalid)
        d=self.form_data();d.pop("ciencia")
        self.assertEqual(self.client.post(FORM,data=d).status_code,422)
        self.assertEqual(self.contar(),0)

    def test_11_categoria_e_contato_opcionais_validos(self):
        d=self.form_data(cnpj="12.345.678/0001-90",telefone="(47) 99999-9999")
        r=self.client.post(FORM,data=d)
        self.assertEqual(r.status_code,303)
        row=self.conn.execute("SELECT cnpj,telefone FROM public.parceiros_solicitacoes").fetchone()
        self.assertEqual(row,("12345678000190","(47) 99999-9999"))

    def test_12_honeypot_sem_persistencia(self):
        r=self.client.post(FORM,data=self.form_data(website="https://spam.invalid"),follow_redirects=True)
        self.assertIn("Solicitação recebida!",r.get_data(as_text=True));self.assertEqual(self.contar(),0)

    def test_13_duplicidade_entre_sessoes(self):
        for _ in range(2):
            c=self.m.app.test_client()
            r=c.post(FORM,data=self.form_data(c),follow_redirects=True)
            self.assertIn("Solicitação recebida!",r.get_data(as_text=True))
        self.assertEqual(self.contar(),1)

    def test_14_limite_por_email(self):
        for i in range(4):
            c=self.m.app.test_client()
            self.assertEqual(c.post(FORM,data=self.form_data(c,nome=f"Teste {i}",site=f"https://teste{i}.invalid")).status_code,303)
        self.assertEqual(self.contar(),3)

    def test_15_limite_global(self):
        self.conn.execute("""INSERT INTO public.parceiros_solicitacoes(nome,categoria_id,site,responsavel,email,descricao)
            SELECT 'Teste '||i,%s,'https://test.invalid','Teste','t'||i||'@example.invalid','Teste'
            FROM generate_series(1,40) i""",(self.cat,))
        r=self.client.post(FORM,data=self.form_data())
        self.assertEqual(r.status_code,429);self.assertEqual(r.headers["Retry-After"],"3600");self.assertEqual(self.contar(),40)

    def test_16_seed_colisao_segura(self):
        self.outro_parceiro("Outro fictício",self.cat)
        with self.assertRaises(psycopg.errors.RaiseException):self.conn.execute(self.seed_sql)
        self.conn.execute("ROLLBACK")
        self.assertEqual(self.scalar("SELECT count(*) FROM public.parceiros"),1)
        self.assertEqual(self.scalar("SELECT count(*) FROM public.parceiros WHERE nome='OEEKIT'"),0)

    def test_17_seed_edicao_nao_reintroduz(self):
        pid=self.seed()
        self.conn.execute("UPDATE public.parceiros SET nome='Editado',site='https://editado.invalid' WHERE id=%s",(pid,))
        with self.assertRaises(psycopg.errors.RaiseException):self.conn.execute(self.seed_sql)
        self.conn.execute("ROLLBACK")
        self.assertEqual(self.scalar("SELECT count(*) FROM public.parceiros"),1)

    def test_18_migracao_ausente_nao_expoe_ou_cria(self):
        self.conn.execute("ALTER TABLE public.parceiros RENAME TO parceiros_teste_indisponivel")
        try:
            r=self.client.get(PUBLIC)
            self.assertEqual(r.status_code,503);self.assertIn("temporariamente indisponível",r.get_data(as_text=True))
        finally:self.conn.execute("ALTER TABLE public.parceiros_teste_indisponivel RENAME TO parceiros")

    @unittest.skipUnless(os.getenv("CP_PARCEIROS_BROWSER")=="1","Requer Chromium do CI")
    def test_19_navegador_responsivo(self):
        from playwright.sync_api import sync_playwright
        from werkzeug.serving import make_server
        pid=self.seed();self.ativar(pid)
        server=make_server("127.0.0.1",0,self.m.app,threaded=True)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        out=Path(os.environ.get("CP_PARCEIROS_BROWSER_OUT","/tmp/cp-parceiros03-browser"));out.mkdir(parents=True,exist_ok=True)
        base=f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True,executable_path=os.getenv("CP_PARCEIROS_CHROMIUM") or None)
                for width,height in [(320,760),(390,844),(768,1024),(801,900),(1024,900),(1440,1000)]:
                    context=browser.new_context(viewport={"width":width,"height":height})
                    page=context.new_page()
                    errors=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(base+PUBLIC,wait_until="domcontentloaded")
                    page.locator(".parceiros-logo img").evaluate("(img) => img.decode()")
                    self.assertEqual(page.locator(".parceiros-card").count(),1)
                    self.assertEqual(page.locator(".parceiros-card a").get_attribute("href"),OEEKIT_URL)
                    self.assertTrue(page.locator(".parceiros-cta a").is_visible())
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),width+1, f"parceiros {width}px")
                    if width<=800:
                        page.locator(".home-v2-mobile-menu summary").click()
                        self.assertTrue(page.locator(".home-v2-mobile-menu nav").get_by_text("Parceiros",exact=True).is_visible())
                        page.locator(".home-v2-mobile-menu summary").click()
                    else:
                        self.assertTrue(page.locator(".home-v2-desktop-nav").get_by_text("Parceiros",exact=True).is_visible())
                    if width in (390,1440):page.screenshot(path=str(out/f"parceiros-{width}.png"),full_page=True)
                    page.locator(".parceiros-cta a").click()
                    self.assertTrue(page.get_by_role("heading",name="Seja um parceiro AcheTece").is_visible())
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),width+1,f"form {width}px")
                    if width in (390,1440):page.screenshot(path=str(out/f"formulario-{width}.png"),full_page=True)
                    self.assertEqual(errors,[])
                    # Conferir também home com o novo item de navegação.
                    page.goto(base+"/",wait_until="domcontentloaded")
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),width+1,f"home {width}px")
                    context.close()
                browser.close()
        finally:
            server.shutdown();thread.join(timeout=10);server.server_close()
