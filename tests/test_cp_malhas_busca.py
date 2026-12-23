"""CP-MALHAS.05 — busca HTTP, CSV e JSON em banco PostgreSQL efêmero."""
import csv
from datetime import datetime, timedelta, timezone
import importlib.util
import io
import os
from pathlib import Path
import re
import sys
import unittest
from urllib.parse import parse_qs, urlsplit
from html.parser import HTMLParser
from unittest.mock import patch
import psycopg
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[1]
ADMIN_EMAIL = "admin@example.invalid"
ADMIN_SENHA = "senha-teste-apenas-admin"


class Links(HTMLParser):
    def __init__(self, html):
        self.links = []
        super().__init__()
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(dict(attrs))


class BuscaMalhasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.getenv("ACHETECE_CP_MALHAS_BUSCA_TEST_DSN", "")
        u = urlsplit(dsn)
        if (u.scheme != "postgresql" or u.hostname != "127.0.0.1"
                or u.path != "/achetece_cp_malhas_busca_test" or u.query or u.fragment
                or not u.username or not u.password or not u.port):
            raise RuntimeError("Use somente o banco descartável achetece_cp_malhas_busca_test no loopback.")
        cls.conn = psycopg.connect(dsn, autocommit=True)
        cls.addClassCleanup(cls.conn.close)
        if cls.scalar("SELECT current_database()") != "achetece_cp_malhas_busca_test":
            raise RuntimeError("Banco incorreto.")
        if cls.scalar("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"):
            raise RuntimeError("Banco de teste deve estar vazio.")
        spec = importlib.util.spec_from_file_location("achetece_test_busca_malhas", ROOT / "main.py")
        cls.m = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = cls.m
        cls.addClassCleanup(sys.modules.pop, spec.name, None)
        with patch.dict(os.environ, {
            "SQLALCHEMY_DATABASE_URI": dsn.replace("postgresql://", "postgresql+psycopg://", 1),
            "SECRET_KEY": "cp-malhas05-ambiente-exclusivamente-de-teste-segredo",
            "ADMIN_EMAIL": ADMIN_EMAIL, "ADMIN_PASSWORD_HASH": generate_password_hash(ADMIN_SENHA),
        }, clear=True):
            spec.loader.exec_module(cls.m)
        m = cls.m
        m.app.config.update(TESTING=True, SESSION_COOKIE_DOMAIN=None, SESSION_COOKIE_SECURE=False)
        def dispose():
            with m.app.app_context():
                m.db.session.remove()
                m.db.engine.dispose()
        cls.addClassCleanup(dispose)
        agora = datetime.now(timezone.utc).replace(tzinfo=None)
        cls.empresas, cls.teares = {}, {}
        with m.app.app_context():
            m.db.create_all()
            m._init_analytics_table()
            empresas = [
                ("A", "ativo", 1, None, "SC", "Jaraguá do Sul", False),
                ("B", "pendente", None, 15, "SP", "Americana", False),
                ("C", "ativo", 1, None, "SC", "Blumenau", False),
                ("Pendente", "pendente", None, None, "SC", "Jaraguá do Sul", False),
                ("Vencida", "ativo", 100, None, "SC", "Jaraguá do Sul", False),
                ("Bloqueada", "bloqueado", 1, None, "SC", "Jaraguá do Sul", False),
                ("GratisVencida", "pendente", None, -1, "SC", "Jaraguá do Sul", False),
                ("[DEMO] Oculta", "ativo", 1, None, "SC", "Jaraguá do Sul", False),
                ("Arquivada", "ativo", 1, None, "SC", "Jaraguá do Sul", True),
                ("EmailDemo", "ativo", 1, None, "SC", "Jaraguá do Sul", False),
                ("SemTear", "ativo", 1, None, "SC", "Jaraguá do Sul", False),
            ]
            for n, status, atraso, gratis, uf, cidade, arquivada in empresas:
                email = "oculta@achetece.demo" if n == "EmailDemo" else f"teste{len(cls.empresas)}@example.invalid"
                e = m.Empresa(nome=n, apelido=n, email=email, senha="teste", plano="mensal",
                              status_pagamento=status, estado=uf, cidade=cidade,
                              data_pagamento=agora-timedelta(days=atraso) if atraso is not None else None,
                              acesso_gratuito_ate=agora+timedelta(days=gratis) if gratis is not None else None,
                              telefone="47999990000")
                m.db.session.add(e)
                m.db.session.flush()
                cls.empresas[n] = e.id
                if arquivada:
                    m.db.session.add(m.EmpresaArquivamento(empresa_id=e.id, administrador="teste"))
            def tear(nome, empresa, galga=28, tipo="MONO", ativo=True, diametro=30):
                t = m.Tear(empresa_id=cls.empresas[empresa], modelo=nome, marca="MarcaTeste",
                           tipo=tipo, finura=galga, diametro=diametro, alimentadores=90,
                           pistas_cilindro=4, pistas_disco=0, elastano="Sim", ativo=ativo)
                m.db.session.add(t)
                m.db.session.flush()
                cls.teares[nome] = t.id
            tear("A1", "A")
            tear("A2", "A", galga=24)
            tear("B1", "B", tipo="DUPLA")
            tear("C1", "C")
            tear("C2-Legado", "C")
            tear("A-inativo", "A", ativo=False)
            for n, *_ in empresas:
                if n not in ("A","B","C","SemTear"):
                    tear(n, n)
            m.db.session.commit()
        m._BOOTSTRAP_DONE = m._ANALYTICS_READY = True
        cls.conn.execute((ROOT / "migrations/cp_malhas_001_catalogo.sql").read_text(encoding="utf-8"))
        cls.seed = dict(cls.conn.execute("SELECT nome,id FROM public.tipos_malhas").fetchall())
        cls.dry = cls.seed["Dry"]
        cls.ribana = cls.seed["Ribana"]
        cls.malhao = cls.seed["Malhão"]
        cls.piquet = cls.seed["Piquet"]

    @classmethod
    def scalar(cls, sql, args=None):
        return cls.conn.execute(sql, args).fetchone()[0]

    def setUp(self):
        with self.conn.transaction():
            self.conn.execute("DELETE FROM public.teares_tipos_malhas")
            self.conn.execute("DELETE FROM public.tipos_malhas WHERE NOT (id=ANY(%s))", (list(self.seed.values()),))
            for nome, identificador in self.seed.items():
                self.conn.execute("UPDATE public.tipos_malhas SET nome=%s,ativo=true WHERE id=%s", (nome, identificador))
            for nome, tear in self.teares.items():
                tipos = [] if nome == "C2-Legado" else [self.ribana] if nome == "C1" else [self.dry]
                if nome == "A1":
                    tipos.append(self.ribana)
                if nome == "B1":
                    tipos.append(self.piquet)
                for tipo in tipos:
                    self.conn.execute("INSERT INTO public.teares_tipos_malhas VALUES (%s,%s)", (tear, tipo))
        self.client = self.m.app.test_client()
        self.m._limites_publicos.clear()

    def html(self, params=None, path="/"):
        r = self.client.get(path, query_string=params or {})
        self.assertEqual(r.status_code, 200)
        return r.get_data(as_text=True)

    def achados(self, html):
        return set(int(t) for t in re.findall(r'class="ca05-code">T-(\d+)</strong>', html))

    def esperados(self, *nomes):
        return {self.teares[n] for n in nomes}

    def csv(self, params=None):
        r = self.client.get("/exportar", query_string=params or {})
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/csv", r.content_type)
        return list(csv.DictReader(io.StringIO(r.get_data(as_text=True))))

    def api(self, **params):
        r = self.client.get("/utils/empresas_json", query_string={"escopo":"pagantes", **params})
        self.assertEqual(r.status_code, 200)
        return {item["id"]:item["teares"] for item in r.get_json()}

    def test_01_catalogo_alfabetico_ativo_e_primeiro_filtro(self):
        self.conn.execute("UPDATE public.tipos_malhas SET ativo=false WHERE id=%s", (self.ribana,))
        h = self.html()
        self.assertLess(h.index('name="tipo_malha"'), h.index('name="tipo"'))
        self.assertIn("Todas as malhas",h)
        trecho = h.split('id="tipo_malha"')[1].split("</select>")[0]
        self.assertNotIn(f'value="{self.ribana}"',trecho)
        self.assertEqual(trecho.count("<option "),24)
        self.assertLess(trecho.index("Canelado"), trecho.index("Dry"))
        self.assertIn("Moletom 3 cabos",trecho)

    def test_02_sem_filtro_preserva_teares_legados_e_visibilidade(self):
        h = self.html()
        self.assertEqual(self.achados(h),self.esperados("A1","A2","B1","C1","C2-Legado"))
        self.assertIn("5 teares em 3 malharias",h)
        self.assertEqual(self.achados(self.html({"tipo_malha":""})), self.achados(h))

    def test_03_filtra_por_tipo_sem_duplicar_ou_expor_ocultos(self):
        h = self.html({"tipo_malha":self.dry})
        self.assertEqual(self.achados(h),self.esperados("A1","A2","B1"))
        self.assertIn("3 teares em 2 malharias",h)
        self.assertIn("Remover filtro Tipo de malha Dry",h)
        self.assertIn(f'value="{self.dry}" selected',h)
        self.assertEqual(self.achados(self.html({"tipo_malha":self.ribana})),self.esperados("A1","C1"))

    def test_04_combinacao_mesmo_tear_e_localizacao(self):
        self.assertEqual(self.achados(self.html({"tipo_malha":self.dry,"galga":28,"estado":"SC",
                  "cidade":"Jaraguá do Sul","tipo":"Mono","diametro":30,"elastano":"Sim",
                  "pistas_cilindro":4,"pistas_disco":0,"alimentadores":90})),self.esperados("A1"))
        self.assertEqual(self.achados(self.html({"tipo_malha":self.ribana,"galga":24})),set())
        self.assertEqual(self.achados(self.html({"tipo_malha":self.dry,"tipo":"Dupla"})),self.esperados("B1"))

    def test_05_codigos_preservados_e_consulta_incompativel(self):
        h = self.html({"tipo_malha":self.dry,"codigo_malharia":f"M-{self.empresas['A']:06d}"})
        self.assertEqual(self.achados(h),self.esperados("A1","A2"))
        h = self.html({"tipo_malha":self.dry,"codigo_tear":f"T-{self.teares['C1']:06d}"})
        self.assertEqual(self.achados(h),set())

    def test_06_paginacao_e_remocao_preservam_demais_filtros(self):
        h1 = self.html({"tipo_malha":self.dry,"galga":28,"pp":1})
        self.assertIn("Página 1 de 2",h1)
        next_link = next(a["href"] for a in Links(h1).links if a.get("rel")=="next")
        params = parse_qs(urlsplit(next_link).query)
        self.assertEqual(params["tipo_malha"],[str(self.dry)])
        self.assertEqual(params["galga"],["28"])
        h2 = self.html({"tipo_malha":self.dry,"galga":28,"pp":1,"pagina":2})
        self.assertEqual(self.achados(h1)|self.achados(h2), self.esperados("A1","B1"))
        self.assertEqual(self.achados(h1)&self.achados(h2),set())
        chip = next(a["href"] for a in Links(h1).links if a.get("aria-label")=="Remover filtro Tipo de malha Dry")
        params = parse_qs(urlsplit(chip).query,keep_blank_values=True)
        self.assertEqual(params["tipo_malha"],[""])
        self.assertEqual(params["galga"],["28"])

    def test_07_csv_mesmo_conjunto_sem_mudar_colunas(self):
        dados = self.csv({"tipo_malha":self.dry,"galga":28})
        self.assertEqual({d["Modelo"] for d in dados},{"A1","B1"})
        self.assertEqual(list(dados[0]),["Empresa","Marca","Modelo","Tipo","Diâmetro","Galga","Alimentadores","Elastano","Estado","Cidade"])
        self.assertEqual(len(self.csv({"tipo_malha":self.dry})),3)
        self.assertEqual(len(self.csv()),5)

    def test_08_json_mantem_escopo_e_contagem_de_teares_compativeis(self):
        sem = self.api()
        self.assertEqual(sem,{self.empresas["A"]:2,self.empresas["B"]:1,self.empresas["C"]:2,self.empresas["SemTear"]:0})
        self.assertEqual(self.api(tipo_malha=self.dry),{self.empresas["A"]:2,self.empresas["B"]:1})
        self.assertEqual(self.api(tipo_malha=self.dry,uf="SP"),{self.empresas["B"]:1})
        self.assertEqual(self.api(tipo_malha=self.ribana),{self.empresas["A"]:1,self.empresas["C"]:1})
        r = self.client.get("/utils/empresas_json?escopo=demo&tipo_malha="+str(self.dry))
        self.assertEqual(r.get_json(),[])

    def test_09_inativo_inexistente_e_sem_vinculo_nao_ampliam(self):
        self.conn.execute("UPDATE public.tipos_malhas SET ativo=false WHERE id=%s", (self.dry,))
        for i in (self.dry,2147483647,self.malhao):
            with self.subTest(i=i):
                h = self.html({"tipo_malha":i})
                self.assertEqual(self.achados(h),set())
                self.assertIn("Nenhum tear encontrado",h)
                self.assertEqual(self.csv({"tipo_malha":i}),[])
                self.assertEqual(self.api(tipo_malha=i),{})
        self.assertIn("Tipo de malha indisponível",self.html({"tipo_malha":self.dry}))

    def test_10_ids_malformados_repetidos_e_injecao(self):
        for val in ("-1","0","1.5","1 OR 1=1","9999999999","<script>alert(1)</script>","01"):
            with self.subTest(val=val):
                h = self.html({"tipo_malha":val})
                self.assertEqual(self.achados(h),set())
                self.assertNotIn("<script>alert(1)</script>",h)
                self.assertEqual(self.api(tipo_malha=val),{})
        params = [("tipo_malha",str(self.dry)),("tipo_malha",str(self.ribana))]
        self.assertEqual(self.achados(self.html(params)),set())
        self.assertEqual(self.csv(params),[])

    def test_11_perfil_e_identificacao_preservam_contexto(self):
        h = self.html({"tipo_malha":self.dry,"galga":28,"pp":20})
        href = next(a["href"] for a in Links(h).links if a.get("data-identificar") == "A")
        self.assertEqual(parse_qs(urlsplit(href).query)["tipo_malha"],[str(self.dry)])
        self.assertEqual(self.client.get(href).status_code,200)
        with self.client.session_transaction() as sessao:
            token = sessao["portal_csrf"]
        r = self.client.post(href, data={"csrf_token":token,"nome":"Pessoa Teste","email":"visitante@example.invalid",
            "telefone":"47999990000","cep":"89250-000","rua":"Rua Teste","bairro":"Centro",
            "numero":"1","cidade":"Jaraguá do Sul","estado":"SC","autorizar":"sim"})
        self.assertEqual(r.status_code,302)
        self.assertEqual(parse_qs(urlsplit(r.location).query)["tipo_malha"],[str(self.dry)])
        perfil = self.html({"tipo_malha":self.dry,"pagina":2,"pp":1,"galga":28},
                           f"/empresa/{self.empresas['A']}")
        link = next(a["href"] for a in Links(perfil).links if "#resultados" in a.get("href",""))
        params = parse_qs(urlsplit(link).query)
        self.assertEqual(params["tipo_malha"],[str(self.dry)])
        self.assertEqual(params["galga"],["28"])
        self.assertEqual(params["pagina"],["2"])

    def test_12_alias_busca_preserva_tipo(self):
        r = self.client.get("/busca",query_string={"tipo_malha":self.dry,"galga":28},follow_redirects=True)
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.achados(r.get_data(as_text=True)),self.esperados("A1","B1"))

    def test_13_admin_inclusao_renomeacao_desativacao_reativacao(self):
        admin = self.m.app.test_client()
        self.assertEqual(admin.get("/admin/login").status_code,200)
        with admin.session_transaction() as s:
            token = s["admin_csrf"]
        self.assertEqual(admin.post("/admin/login",data={"email":ADMIN_EMAIL,"senha":ADMIN_SENHA,"csrf_token":token}).status_code,302)
        self.assertEqual(admin.get("/admin/tipos-malhas").status_code,200)
        with admin.session_transaction() as s:
            token = s["admin_csrf"]
        self.assertEqual(admin.post("/admin/tipos-malhas",data={"nome":"Malha nova teste","csrf_token":token}).status_code,303)
        novo = self.scalar("SELECT id FROM public.tipos_malhas WHERE nome='Malha nova teste'")
        self.assertIn("Malha nova teste",self.html())
        self.assertEqual(self.achados(self.html({"tipo_malha":novo})),set())
        self.conn.execute("INSERT INTO public.teares_tipos_malhas VALUES (%s,%s)",(self.teares["A1"],novo))
        self.assertEqual(self.achados(self.html({"tipo_malha":novo})),self.esperados("A1"))
        self.assertEqual(admin.post(f"/admin/tipos-malhas/{novo}/editar",data={"nome":"Renomeada teste","nome_anterior":"Malha nova teste","csrf_token":token}).status_code,303)
        self.assertIn("Remover filtro Tipo de malha Renomeada teste",self.html({"tipo_malha":novo}))
        self.assertEqual(admin.post(f"/admin/tipos-malhas/{novo}/status",data={"acao":"desativar","csrf_token":token}).status_code,303)
        self.assertEqual(self.achados(self.html({"tipo_malha":novo})),set())
        self.assertEqual(admin.post(f"/admin/tipos-malhas/{novo}/status",data={"acao":"ativar","csrf_token":token}).status_code,303)
        self.assertEqual(self.achados(self.html({"tipo_malha":novo})),self.esperados("A1"))

    def test_14_filtro_atualiza_apos_edicao_real_do_tear(self):
        with self.client.session_transaction() as s:
            s["empresa_id"] = self.empresas["A"]
        path = f"/editar_tear/{self.teares['A1']}"
        self.assertEqual(self.client.get(path).status_code,200)
        with self.client.session_transaction() as s:
            token = s["tear_csrf"]
        r = self.client.post(path,data={"csrf_token":token,"marca":"MarcaTeste","modelo":"A1",
             "tipo":"MONO","finura":"28","diametro":"30","alimentadores":"90",
             "pistas_cilindro":"4","pistas_disco":"0","elastano":"Sim",
             "tipos_malhas_form":"1","tipos_malhas":str(self.piquet)})
        self.assertEqual(r.status_code,302)
        self.assertEqual(self.achados(self.html({"tipo_malha":self.dry})),self.esperados("A2","B1"))
        self.assertEqual(self.achados(self.html({"tipo_malha":self.piquet})),self.esperados("A1","B1"))

    def test_15_sem_migracao_busca_antiga_preservada_e_filtro_fechado(self):
        self.conn.execute("ALTER TABLE public.teares_tipos_malhas RENAME TO vinculos_temporarios_teste")
        try:
            h = self.html()
            self.assertNotIn('name="tipo_malha"',h)
            self.assertEqual(h.count("Malhas temporariamente indisponíveis"), 5)
            self.assertEqual(self.achados(h),self.esperados("A1","A2","B1","C1","C2-Legado"))
            self.assertEqual(self.achados(self.html({"tipo_malha":self.dry})),set())
            self.assertEqual(self.csv({"tipo_malha":self.dry}),[])
            self.assertEqual(self.api(tipo_malha=self.dry),{})
        finally:
            self.conn.execute("ALTER TABLE public.vinculos_temporarios_teste RENAME TO teares_tipos_malhas")

    def test_16_catalogo_vazio_nao_bloqueia_busca_sem_filtro(self):
        self.conn.execute("UPDATE public.tipos_malhas SET ativo=false")
        h = self.html()
        self.assertEqual(self.achados(h),self.esperados("A1","A2","B1","C1","C2-Legado"))
        trecho = h.split('id="tipo_malha"')[1].split("</select>")[0]
        self.assertEqual(trecho.count("<option "),1)


    def malhas_exibidas(self, html):
        por_tear = {}
        for bloco in html.split('<li class="ca05-tear">')[1:]:
            codigo = int(re.search(r'class="ca05-code">T-(\d+)</strong>', bloco).group(1))
            lista = re.search(r'<ul class="ca05-malhas-lista"[^>]*>(.*?)</ul>', bloco, re.S)
            nomes = re.findall(r'<li>(.*?)</li>', lista.group(1), re.S) if lista else []
            if nomes:
                self.assertIn(f"Ver malhas ({len(nomes)})", bloco)
            else:
                self.assertNotIn("class=\"ca05-tear-malhas\"", bloco)
            por_tear[codigo] = nomes
        return por_tear

    def test_17_ver_malhas_por_tear_ordem_e_visibilidade(self):
        h = self.html()
        self.assertEqual(self.malhas_exibidas(h), {
            self.teares["A1"]: ["Dry", "Ribana"],
            self.teares["A2"]: ["Dry"],
            self.teares["B1"]: ["Dry", "Piquet"],
            self.teares["C1"]: ["Ribana"],
            self.teares["C2-Legado"]: [],
        })
        self.assertEqual(h.count("Malhas não informadas"), 1)
        self.assertEqual(h.count("Código do tear</dt>"), 5)
        self.assertEqual(h.count("Alimentadores</dt>"), 5)
        self.assertEqual(h.count("Ver malharia"), 5)
        filtrada = self.html({"tipo_malha":self.dry,"codigo_tear":f"T-{self.teares['A1']:06d}"})
        self.assertEqual(self.malhas_exibidas(filtrada), {self.teares["A1"]: ["Dry", "Ribana"]})

    def test_19_busca_layout_compacto_preserva_links_e_dados(self):
        h = self.html()
        header = h.split('class="ca05-list-head"')[1].split('</div>')[0]
        self.assertIn('>Malharia<', header)
        self.assertNotIn('Alim.', header)
        self.assertNotIn('Contato', header)
        for bloco in h.split('<li class="ca05-tear">')[1:]:
            row = bloco.split('class="ca05-tear-disclosures"')[0]
            self.assertNotIn('class="ca05-code"', row)
            self.assertNotIn('Alim.', row)
            self.assertLess(row.index('class="ca05-company-name"'), row.index('class="ca05-profile"'))
            links = Links(row).links
            nome, perfil = [a for a in links if a.get("data-identificar")]
            self.assertEqual(nome["href"], perfil["href"])
            wa = [a for a in links if a.get("class") == "ca05-whatsapp"]
            if wa:
                self.assertLess(row.index('class="ca05-profile"'), row.index('class="ca05-whatsapp"'))
                self.assertIn('WhatsApp do tear T-', wa[0]["aria-label"])
                self.assertIn('/whatsapp', wa[0]["href"])
            self.assertIn('>Mais</button>', row)
            self.assertIn('Código do tear</dt>', bloco)
            self.assertIn('Alimentadores</dt><dd>90</dd>', bloco)

    def test_18_ver_malhas_paginacao_renomeacao_e_inativacao(self):
        self.conn.execute("UPDATE public.tipos_malhas SET nome='Água teste' WHERE id=%s", (self.ribana,))
        a = self.html({"codigo_malharia":f"M-{self.empresas['A']:06d}","pp":1,"pagina":1})
        b = self.html({"codigo_malharia":f"M-{self.empresas['A']:06d}","pp":1,"pagina":2})
        self.assertEqual(self.malhas_exibidas(a)|self.malhas_exibidas(b), {
            self.teares["A1"]: ["Água teste", "Dry"], self.teares["A2"]: ["Dry"]})
        self.conn.execute("UPDATE public.tipos_malhas SET ativo=false WHERE id=%s", (self.ribana,))
        h = self.html()
        self.assertEqual(self.malhas_exibidas(h)[self.teares["A1"]], ["Dry"])
        self.assertEqual(self.malhas_exibidas(h)[self.teares["C1"]], [])
        self.assertEqual(h.count("Malhas não informadas"), 2)
        self.assertNotIn("Água teste", h)


if __name__ == "__main__":
    unittest.main()

