"""CP-HOME.06: isolated, disposable, public read-only preview entrypoint.

Only on the hml/cp-home-visual-2 branch. Never use as a production entrypoint.
"""
import os
import re
import secrets
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

if os.environ.get("ACHE_HOME_HML") != "isolated-preview":
    raise RuntimeError("Dedicated CP-HOME preview opt-in required")
# Fail before importing the application, which selects its database at import.
for key, value in tuple(os.environ.items()):
    if value and (
        key in {"DATABASE_URL", "DATABASE_URL_INTERNAL", "INTERNAL_DATABASE_URL",
                "SQLALCHEMY_DATABASE_URI", "CP045_DATABASE_URL", "ADMIN_PASSWORD_HASH",
                "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "SMTP_USER", "SMTP_PASS",
                "RESEND_API_KEY", "SENDGRID_API_KEY", "MAILGUN_API_KEY",
                "ED02_MP_WEBHOOK_SECRET", "CONTACT_TO", "EMAIL_FROM"}
        or re.search(r"(^MP_|^ACHETECE_MP_|^CP045_.*(?:TOKEN|DATABASE|SECRET))", key)
    ):
        raise RuntimeError(f"Unexpected external integration setting: {key}")
base = os.environ.get("RENDER_EXTERNAL_URL", "http://localhost")
host = urlparse(base).hostname or ""
if not (host == "localhost" or host.endswith(".onrender.com")):
    raise RuntimeError("Preview must not use a production domain")
folder = tempfile.TemporaryDirectory(prefix="achetece-home-hml-")
path = Path(folder.name, "preview.sqlite")
os.environ.update(
    SQLALCHEMY_DATABASE_URI=f"sqlite:///{path}",
    ALLOW_SQLITE_FALLBACK="0", ED01_HOMOLOGACAO="true",
    MAIL_SUPPRESS_SEND="true", CP_CAMPAIGNS_ADMIN_ENABLED="false",
    ACHETECE_BILLING_ENV="disabled", SECRET_KEY=secrets.token_hex(32),
    SITE_URL=base, PUBLIC_BASE_URL=base,
    ADMIN_EMAIL="disabled@example.invalid", OTP_DEV_FALLBACK="false",
)

import main as m
from flask import abort, jsonify, request
from werkzeug.security import generate_password_hash

app = m.app
app.config.update(MAIL_SUPPRESS_SEND=True, SESSION_COOKIE_DOMAIN=None, PUBLIC_BASE_URL=base)
# No automatic schema upgrades or analytics on the preview.
m._BOOTSTRAP_DONE = m._ANALYTICS_READY = True
m.track_event = lambda *args, **kwargs: None

with app.app_context():
    if m.db.engine.url.get_backend_name() != "sqlite" or Path(m.db.engine.url.database) != path:
        raise RuntimeError("Refusing to use a non-disposable database")
    m.db.create_all()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for key, city, state, status, paid, free, specs in (
        ("A", "Jaraguá do Sul", "SC", "ativo", now, None, [("MONO",28,30,90,"Sim",4,None),("MONO",24,30,96,"Não",4,None)]),
        ("B", "Blumenau", "SC", "pendente", None, now+timedelta(days=30), [("DUPLA",24,30,72,"Sim",4,2),("MONO",32,32,96,"Sim",4,None)]),
        ("C", "São Paulo", "SP", "ativo", now, None, [("DUPLA",18,30,60,"Não",2,2)]),
        ("OCULTA", "Curitiba", "PR", "pendente", None, None, [("MONO",28,30,90,"Sim",4,None)]),
    ):
        name = f"Malharia fictícia HML {key}"
        emp = m.Empresa(nome=name, apelido=name, email=f"hml-{key.lower()}@example.invalid",
                        senha=generate_password_hash(secrets.token_urlsafe(32)), plano="mensal",
                        status_pagamento=status, data_pagamento=paid, acesso_gratuito_ate=free,
                        cidade=city, estado=state, telefone=None)
        m.db.session.add(emp)
        m.db.session.flush()
        for tipo, galga, diametro, alims, elastano, pc, pd in specs:
            m.db.session.add(m.Tear(marca="Exemplo", modelo="HML", tipo=tipo, finura=galga,
                                    diametro=diametro, alimentadores=alims, elastano=elastano,
                                    pistas_cilindro=pc, pistas_disco=pd, empresa_id=emp.id))
    m.db.session.commit()

_ALLOWED = {
    "/", "/busca", "/malharia_info", "/planos", "/login", "/login/", "/login/metodo",
    "/login/método", "/login/metodo/", "/login/codigo", "/login/senha",
    "/cadastro", "/cadastrar_empresa", "/criar_conta_cliente", "/painel_malharia",
    "/esqueci_senha", "/contato", "/quem_somos", "/quem_somos/", "/quem-somos",
    "/quem-somos/", "/quem_somos.html", "/termos", "/guia", "/exportar",
    "/fale_conosco", "/suporte", "/api/cidades", "/favicon.ico", "/robots.txt",
    "/__home_hml_health",
}
def preview_guard():
    p = request.path
    if p == "/api/track" and request.method == "POST":
        return "", 204  # ignore browser telemetry
    if request.method not in {"GET", "HEAD"}:
        return "Homologação somente leitura. Não envie dados pessoais.", 405
    if p == "/robots.txt":
        return "User-agent: *\nDisallow: /\n", 200, {"Content-Type": "text/plain"}
    if p == "/api/cidades":
        # Avoid any network access for unsupported state codes.
        return jsonify(m._CIDADES_ESTATICO.get(request.args.get("uf", "").upper(), []))
    if p in _ALLOWED or re.fullmatch(r"/(?:empresa|empresas)/\d+(?:/acesso)?", p):
        return None
    if p.startswith("/static/") and not p.startswith(("/static/uploads/", "/static/treinamento/")):
        return None
    abort(404)

app.before_request_funcs.setdefault(None, []).insert(0, preview_guard)

@app.get("/__home_hml_health")
def preview_health():
    with m.db.engine.connect() as conn:
        conn.exec_driver_sql("SELECT 1")
    return jsonify(status="ok", environment="HML", database="disposable", mode="read-only")

@app.after_request
def preview_headers(response):
    location = response.headers.get("Location", "")
    if location and (urlparse(location).netloc and urlparse(location).hostname != host):
        response.status_code = 403
        response.headers.pop("Location", None)
        response.set_data("Destino externo bloqueado na homologação.")
    response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
    response.headers["X-AcheTece-Environment"] = "HML-read-only"
    # Prevent third-party support/analytics embeds, while keeping local UI JS.
    response.headers["Content-Security-Policy"] = (
        "script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-src 'none'; form-action 'self'; object-src 'none'"
    )
    return response
