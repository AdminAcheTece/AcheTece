"""One-shot smoke test for a single disposable Render database."""
import os
import secrets
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import psycopg
from psycopg import sql
from sqlalchemy import make_url
from cp045_admin import create_campaign_engine, validate_production_config

DB = 'achetece_cp045_hml'
HOST = 'dpg-dcg4na6q1p3s73ep4kvg-a'
ROOT = Path(__file__).resolve().parents[1]


def check(ok):
    if not ok:
        raise RuntimeError('CP045 guard failed')


def app_suite(admin, url, operator):
    from werkzeug.security import generate_password_hash
    password = secrets.token_hex(20)
    env = {k: os.environ[k] for k in ('PATH','HOME','PYTHONPATH','LD_LIBRARY_PATH') if k in os.environ}
    env.update(DATABASE_URL=url.update_query_dict({'sslmode':'require'}).render_as_string(hide_password=False),
               CP045_DATABASE_URL=operator.render_as_string(hide_password=False),
               CP045_EXPECTED_DATABASE=DB, CP045_CONNECTION_MODE='render-internal',
               CP045_TEST_PASSWORD=password, ADMIN_PASSWORD_HASH=generate_password_hash(password),
               SECRET_KEY=secrets.token_hex(32), ADMIN_EMAIL='admin@example.test',
               ED01_HOMOLOGACAO='true', CP045_PUBLIC_SIGNUPS_ENABLED='false', CP045_PROVIDER_ENABLED='false')
    # Preserve the empty 7.6B fixture. Flask creates its complete model on first request.
    if not admin.execute("SELECT to_regclass('public.cp045_empresa_fixture')").fetchone()[0]:
        check(admin.execute("SELECT count(*) FROM public.empresa").fetchone()[0] == 0)
        check(admin.execute("SELECT count(*) FROM information_schema.columns WHERE table_schema='public' AND table_name='empresa'").fetchone()[0] == 5)
        admin.execute("ALTER TABLE public.empresa RENAME TO cp045_empresa_fixture")
    for mode, marker in [('off','CP045_GATE_OFF_TESTS=7'), ('on','CP045_REAL_APP_TESTS=40')]:
        env['CP_CAMPAIGNS_ADMIN_ENABLED'] = str(mode == 'on').lower()
        result = subprocess.run([sys.executable, 'tests/test_cp045_real_app.py', mode],
                                env=env, capture_output=True, text=True, timeout=120, cwd=ROOT)
        if result.returncode or marker not in result.stdout.splitlines():
            import re
            passed = re.findall(r'^[A-Z0-9_]+_OK$', result.stdout, re.M)
            print('CP045_CHECK_FAILED',mode,len(passed),passed[-1:] or '-',flush=True)
            raise RuntimeError('Application test failed')
        print(marker,flush=True)
        if mode == 'off':
            admin.execute("GRANT SELECT (id,nome,apelido) ON public.empresa TO cp045_operador")
    admin.execute("INSERT INTO public.cp045_hml_marker VALUES (77)")


def exercise(admin, url):
    password = secrets.token_hex(32)
    admin.execute(sql.SQL("ALTER ROLE cp045_operador PASSWORD {} VALID UNTIL {}").format(
        sql.Literal(password), sql.Literal(str(admin.execute(
            "SELECT now()+interval '10 minutes'").fetchone()[0]))))
    try:
        operator = url.set(username='cp045_operador', password=password)
        engine = create_campaign_engine(operator.render_as_string(hide_password=False),
                                        DB, 'render-internal')
        try:
            validate_production_config(engine, DB)
            with engine.connect() as conn:
                tls = conn.exec_driver_sql("SELECT version FROM pg_stat_ssl WHERE pid=pg_backend_pid() AND ssl").scalar_one()
                print('CP045_OPERATOR_TLS', tls, flush=True)
                check(not conn.exec_driver_sql("SELECT has_column_privilege(current_user,'public.empresa','senha','SELECT') OR has_column_privilege(current_user,'public.empresa','email','SELECT')").scalar_one())
                cid = conn.exec_driver_sql("""SELECT public.cp_admin_save(
                    NULL,'CP045 HML','Synthetic administrative check',3,6,3700,
                    now()+interval '1 day',now()+interval '2 days','cp045-hml')""").scalar_one()
                check(conn.exec_driver_sql("SELECT count(*) FROM public.campanhas_promocionais WHERE id=%s AND status='rascunho'", (cid,)).scalar_one() == 1)
                conn.rollback()
            check(admin.execute("SELECT count(*) FROM public.campanhas_promocionais").fetchone()[0] == 0)
        finally:
            engine.dispose()
        app_suite(admin,url,operator)
    finally:
        admin.execute("ALTER ROLE cp045_operador PASSWORD NULL")


def run():
    url = make_url(os.environ.pop('HML_DATABASE_URL'))
    check(url.host == HOST and url.database == DB and url.port in (None,5432) and not url.query)
    with psycopg.connect(host=HOST, port=5432, dbname=DB, user=url.username,
                         password=url.password, sslmode='require', connect_timeout=10,
                         autocommit=True) as admin:
        check(admin.execute("""SELECT current_database()=%s AND NOT rolsuper AND rolcreaterole
              AND oid=(SELECT datdba FROM pg_database WHERE datname=current_database())
              AND current_setting('server_version_num')::int >= 180000
              AND (SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid())
              FROM pg_roles WHERE rolname=current_user""", (DB,)).fetchone()[0])
        check(admin.execute("SELECT pg_try_advisory_lock(4576)").fetchone()[0])
        if not admin.execute("SELECT to_regclass('public.cp045_hml_marker')").fetchone()[0]:
            check(admin.execute("""SELECT NOT EXISTS (SELECT FROM pg_tables WHERE schemaname='public')
                AND to_regrole('cp045_owner') IS NULL AND to_regrole('cp045_operador') IS NULL""").fetchone()[0])
            with admin.transaction():
                admin.execute("CREATE TABLE public.empresa(id integer PRIMARY KEY,nome text,apelido text,senha text,email text)")
                admin.execute("CREATE TABLE public.cp045_hml_marker(step integer PRIMARY KEY)")
        for step in range(1,5):
            if admin.execute("SELECT 1 FROM public.cp045_hml_marker WHERE step=%s",(step,)).fetchone():
                continue
            path, = (ROOT/'migrations').glob(f'{step:03}_*.sql')
            body, end = path.read_text().rsplit('COMMIT;',1)
            check(not end.strip())
            admin.execute(body + f'\nINSERT INTO public.cp045_hml_marker VALUES ({step}); COMMIT;')
            print('CP045_MIGRATION_OK',step,flush=True)
        if admin.execute("SELECT 1 FROM public.cp045_hml_marker WHERE step=77").fetchone():
            print("CP045_ALREADY_TESTED",flush=True)
            return
        exercise(admin, url)
        print('CP045_HML_OK',flush=True)


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    try:
        run()
    except Exception as exc:
        print('CP045_HML_FAILED',type(exc).__name__,getattr(exc,'sqlstate',None),flush=True)
    HTTPServer(('0.0.0.0',int(os.environ['PORT'])),Health).serve_forever()
