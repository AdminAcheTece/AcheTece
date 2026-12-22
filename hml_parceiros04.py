"""CP-PARCEIROS.04 — exclusivamente no serviço HML dedicado; nunca integrar à main."""
import hashlib
import os
from pathlib import Path
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit, unquote

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from flask import abort, request, redirect, url_for, Response

NAME = "achetece-parceiros-hml"
HOST = "dpg-dbpkudek1f9s73ff9ps0-a"
SOURCE_DB = "achetece_release_v1_test"
TARGET_DB = "achetece_parceiros_hml"
ROLE = "achetece_release_v1_test_user"
ROOT = Path(__file__).resolve().parent
MIGS = ("cp_malhas_001_catalogo.sql", "cp_parceiros_001.sql", "cp_parceiros_002_oeekit.sql")
TAG = "AcheTece CP-PARCEIROS.04 HML dedicado"
LOGO_SHA = "203ca693fb6e143b9110485604da814f7f75a3126cd5f1102819396431894867"

def stop(msg):
    raise RuntimeError("CP04_HML: " + msg)

def guarded_url():
    if os.environ.get("CP_PARCEIROS_HML") != "1" or os.environ.get("RENDER_SERVICE_NAME") != NAME:
        stop("serviço não autorizado")
    if os.environ.get("RENDER_EXTERNAL_HOSTNAME") != NAME + ".onrender.com":
        stop("domínio HML não autorizado")
    if os.environ.get("ALLOW_SQLITE_FALLBACK") != "0" or os.environ.get("MAIL_SUPPRESS_SEND") != "true" or os.environ.get("ED01_HOMOLOGACAO") != "true":
        stop("proteções HML ausentes")
    if any(os.environ.get(k) for k in ("MP_ACCESS_TOKEN", "ACHETECE_MP_ACCESS_TOKEN", "GOOGLE_CLIENT_SECRET", "RESEND_API_KEY", "SMTP_PASS")):
        stop("credencial externa indevida")
    if len(os.environ.get("SECRET_KEY","")) < 40 or not os.environ.get("ADMIN_PASSWORD_HASH"):
        stop("autenticação HML não configurada")
    raw = os.environ.get("HML_DATABASE_URL","")
    u = urlsplit(raw)
    if (u.scheme not in ("postgres","postgresql") or u.hostname != HOST
        or u.port not in (None,5432) or u.path != "/"+SOURCE_DB
        or unquote(u.username or "") != ROLE or not u.password or u.fragment):
        stop("URL do PostgreSQL não corresponde ao servidor HML autorizado")
    return urlunsplit(("postgresql",u.netloc,u.path,u.query,"")), urlunsplit(("postgresql",u.netloc,"/"+TARGET_DB,u.query,""))

def identity(c, expected):
    if c.execute("SELECT current_database(), current_user, current_setting('server_encoding')").fetchone() != (expected,ROLE,"UTF8"):
        stop("identidade PostgreSQL incorreta")

def initialize():
    source, target = guarded_url()
    # Não ler nem alterar nenhuma tabela de negócios no banco preexistente.
    with psycopg.connect(source,autocommit=True,connect_timeout=8) as c:
        identity(c,SOURCE_DB)
        c.execute("SELECT pg_advisory_lock(6410042026)")
        try:
            exists = c.execute("SELECT 1 FROM pg_database WHERE datname=%s",(TARGET_DB,)).fetchone()
            if not exists:
                c.execute(sql.SQL("CREATE DATABASE {} WITH TEMPLATE template0 ENCODING 'UTF8'").format(sql.Identifier(TARGET_DB)))
                with psycopg.connect(target,autocommit=True,connect_timeout=8) as d:
                    identity(d,TARGET_DB)
                    d.execute("CREATE TABLE public.cp_parceiros_hml_marker (tag text PRIMARY KEY, iniciado boolean NOT NULL DEFAULT false)")
                    d.execute("INSERT INTO public.cp_parceiros_hml_marker(tag) VALUES (%s)",(TAG,))
            with psycopg.connect(target,autocommit=True,connect_timeout=8) as d:
                identity(d,TARGET_DB)
                if not d.execute("SELECT to_regclass('public.cp_parceiros_hml_marker')").fetchone()[0]:
                    stop("base lógica pré-existente sem marcador HML")
                marker=d.execute("SELECT iniciado FROM public.cp_parceiros_hml_marker WHERE tag=%s",(TAG,)).fetchone()
                if marker is None:
                    stop("marcador HML incompatível")
                # A URL da aplicação é definida APENAS depois da verificação no servidor.
                os.environ["INTERNAL_DATABASE_URL"]=target
                os.environ["SQLALCHEMY_DATABASE_URI"]=target
                import main as m
                with m.app.app_context():
                    if not marker[0]:
                        m.db.create_all()
                        m._init_analytics_table()
                        for filename in MIGS:
                            d.execute((ROOT/"migrations"/filename).read_text(encoding="utf-8"))
                        if d.execute("SELECT count(*) FROM public.empresa").fetchone()[0] != 0 or d.execute("SELECT count(*) FROM public.tear").fetchone()[0] != 0:
                            stop("base HML semeada inesperadamente")
                        e=m.Empresa(nome="Malharia fictícia HML - somente teste", email="malharia-hml@example.invalid",
                            senha="não é uma conta real", plano="mensal", status_pagamento="pendente",
                            acesso_gratuito_ate=datetime.now(timezone.utc)+timedelta(days=30))
                        m.db.session.add(e); m.db.session.flush()
                        t=m.Tear(marca="Marca fictícia",modelo="Modelo HML",tipo="MONO",finura=28,diametro=30,
                                 alimentadores=90,elastano="Sim", empresa_id=e.id, ativo=True)
                        m.db.session.add(t); m.db.session.flush()
                        from sqlalchemy import text
                        m.db.session.execute(text("INSERT INTO public.teares_tipos_malhas(tear_id,tipo_malha_id) SELECT :tear,id FROM public.tipos_malhas WHERE nome='Meia malha'"),{"tear":t.id})
                        m.db.session.commit()
                        d.execute("UPDATE public.cp_parceiros_hml_marker SET iniciado=true WHERE tag=%s",(TAG,))
                    # Não executar o bootstrap genérico nem analytics de tráfego neste HML.
                    m._BOOTSTRAP_DONE=True
                    m._ANALYTICS_READY=True
                    row=d.execute("SELECT site,logo_png FROM public.parceiros WHERE nome='OEEKIT'").fetchone()
                    if not row or row[0]!="https://oeekit.ai/?ref=achetece" or hashlib.sha256(row[1]).hexdigest()!=LOGO_SHA:
                        stop("seed OEEKIT diverge da homologação")
                    print("CP04_HML_DB_OK: PostgreSQL dedicado; migrações e logo verificados.",flush=True)
        finally:
            c.execute("SELECT pg_advisory_unlock(6410042026)")
    return m

m=initialize()
app=m.app

# As rotas de escrita fora do módulo são bloqueadas nesta implantação de testes.
# O código de produção e os blueprints permanecem exatamente os da CP-PARCEIROS.03.
def hml_guard():
    path=request.path
    if path=="/__cp04_health":
        with m.db.engine.connect() as conn:
            db_name=conn.exec_driver_sql("SELECT current_database()").scalar_one()
            if db_name!=TARGET_DB:
                abort(503)
        return Response("CP04_HML_OK",mimetype="text/plain")
    if path=="/robots.txt":
        return Response("User-agent: *\nDisallow: /\n",mimetype="text/plain")
    if path=="/admin/empresas" and request.method=="GET":
        return redirect(url_for("cp_parceiros_admin.index"))
    if path.startswith("/admin/parceiros") or path.startswith("/parceiros") or path in ("/admin/login","/admin/logout"):
        return None
    if request.method in ("GET","HEAD") and (path.startswith("/static/") or path in
        ("/","/busca","/guia","/quem_somos","/quem-somos","/termos","/login","/cadastrar_empresa","/planos","/favicon.ico","/malharia_info")):
        return None
    abort(403)

# Inserir primeiro para nenhuma rota excluída executar hooks preexistentes.
app.before_request_funcs.setdefault(None,[]).insert(0,hml_guard)

@app.after_request
def hml_headers(response):
    response.headers["X-Robots-Tag"]="noindex, nofollow, noarchive"
    if request.path=="/parceiros/solicitar" and response.mimetype=="text/html" and not response.direct_passthrough:
        body=response.get_data(as_text=True)
        banner='<div role="status" style="background:#fff3cd;color:#6d4c00;padding:12px;text-align:center;font-weight:600">Ambiente de homologação — use somente dados fictícios.</div>'
        if "<main" in body:
            idx=body.find(">",body.index("<main"))+1
            response.set_data(body[:idx]+banner+body[idx:])
    return response
