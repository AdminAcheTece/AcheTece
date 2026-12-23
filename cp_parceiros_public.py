"""CP-PARCEIROS.03 — diretório e solicitação pública gratuitos, sem rastreamento."""
from functools import wraps
from io import BytesIO
import re
import secrets
import time
import unicodedata

from flask import Blueprint, abort, current_app, redirect, render_template, request, send_file, session, url_for
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from cp_parceiros_admin import MAX_ID, texto, url_validada

FORM_KEYS = {"csrf_token", "nome", "categoria_id", "site", "responsavel", "email", "cnpj",
             "telefone", "descricao", "ciencia", "website"}
TOKEN_TTL = 1800
MAX_FORM_SIZE = 32 * 1024
MAX_HORA = 40
MAX_EMAIL_DIA = 3
EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,63}$")


def chave_nome(nome):
    return "".join(c for c in unicodedata.normalize("NFKD", nome.casefold())
                   if not unicodedata.combining(c))


def csrf():
    now = int(time.time())
    token, criado = session.get("parceiros_csrf"), session.get("parceiros_csrf_em", 0)
    if not isinstance(token, str) or not isinstance(criado, int) or not 0 <= now-criado <= TOKEN_TTL:
        token = secrets.token_urlsafe(32)
        session["parceiros_csrf"] = token
        session["parceiros_csrf_em"] = now
    return token


def csrf_valido(enviado):
    token, criado = session.get("parceiros_csrf"), session.get("parceiros_csrf_em", 0)
    return (isinstance(token, str) and isinstance(criado, int)
            and 0 <= int(time.time())-criado <= TOKEN_TTL
            and isinstance(enviado, str) and len(enviado) <= 128
            and secrets.compare_digest(token.encode(), enviado.encode()))


def email_validado(valor):
    valor = texto(valor, 254).lower()
    if not EMAIL_RE.fullmatch(valor) or len(valor.split("@")[0]) > 64 or ".." in valor:
        raise ValueError("Informe um e-mail comercial válido.")
    return valor


def cnpj_validado(valor):
    valor = texto(valor, 20, obrigatorio=False)
    if not valor:
        return None
    limpo = re.sub(r"[./-]", "", valor).upper()
    if not re.fullmatch(r"[A-Z0-9]{12}[0-9]{2}", limpo):
        raise ValueError("Informe um CNPJ válido em formato de 14 caracteres ou deixe em branco.")
    return limpo


def telefone_validado(valor):
    valor = texto(valor, 30, obrigatorio=False)
    if valor and (not re.fullmatch(r"[0-9+(). -]+", valor)
                  or not 8 <= len(re.sub(r"\D", "", valor)) <= 15):
        raise ValueError("Informe um telefone válido ou deixe em branco.")
    return valor or None


def criar_blueprint_parceiros_publico(db):
    bp = Blueprint("cp_parceiros_public", __name__, url_prefix="/parceiros")

    def sql(stmt, params=None):
        return db.session.execute(text(stmt), params or {})

    def indisponivel(exc=None):
        if exc is not None:
            db.session.rollback()
            estado = getattr(getattr(exc, "orig", None), "sqlstate", None) or "indisponivel"
            current_app.logger.warning("[CP-PARCEIROS.03] Diretório indisponível (%s)", estado)
        return render_template("parceiros.html", indisponivel=True), 503

    def postgres(f):
        @wraps(f)
        def protegido(*args, **kwargs):
            try:
                if db.engine.dialect.name != "postgresql":
                    return indisponivel()
                return f(*args, **kwargs)
            except SQLAlchemyError as exc:
                return indisponivel(exc)
        return protegido

    def categorias():
        return sorted(sql("SELECT id,nome FROM public.parceiros_categorias").mappings().all(),
                      key=lambda c:(chave_nome(c["nome"]),c["id"]))

    @bp.after_request
    def sem_cache(resposta):
        # Um parceiro desativado não deve continuar visível por cache do portal.
        resposta.headers["Cache-Control"] = "no-store"
        resposta.headers["X-Content-Type-Options"] = "nosniff"
        return resposta

    @bp.get("")
    @postgres
    def index():
        # Somente campos de publicação. Nunca selecionar o contato da solicitação.
        rows = sql("""SELECT p.id,p.nome,p.descricao,p.site,c.id AS categoria_id,c.nome AS categoria
                      FROM public.parceiros p JOIN public.parceiros_categorias c ON c.id=p.categoria_id
                      WHERE p.ativo AND p.logo_png IS NOT NULL AND length(btrim(p.descricao)) > 0""").mappings().all()
        parceiros = []
        for r in rows:
            try:
                url_validada(r["site"])
            except ValueError:
                # Defesa adicional contra URL inválida inserida fora da aplicação.
                continue
            parceiros.append(r)
        parceiros.sort(key=lambda r:(chave_nome(r["nome"]),r["id"]))
        cats = {p["categoria_id"]:p["categoria"] for p in parceiros}
        filtros = sorted(cats.items(),key=lambda c:(chave_nome(c[1]),c[0]))
        escolhido = request.args.get("categoria","")
        categoria = next((k for k in cats if str(k)==escolhido),None)
        filtrados = [p for p in parceiros if categoria is None or p["categoria_id"]==categoria]
        return render_template("parceiros.html",indisponivel=False,parceiros=filtrados,
                               filtros=filtros,categoria=categoria,total=len(parceiros))

    @bp.get("/<int:pid>/logo")
    @postgres
    def logo(pid):
        if not 1 <= pid <= MAX_ID:
            abort(404)
        imagem = sql("""SELECT logo_png FROM public.parceiros WHERE id=:id AND ativo
                       AND logo_png IS NOT NULL AND length(btrim(descricao)) > 0""",{"id":pid}).scalar_one_or_none()
        if imagem is None:
            abort(404)
        return send_file(BytesIO(bytes(imagem)),mimetype="image/png",download_name="logo-parceiro.png",
                         conditional=False,max_age=0)

    def form(*, erros=None, valores=None, status=200, recebida=False):
        return render_template("parceiros_solicitar.html",categorias=categorias(),
                               csrf_token=csrf(),erros=erros or [],
                               valores=valores or {},recebida=recebida),status

    def sucesso():
        session.pop("parceiros_csrf",None)
        session.pop("parceiros_csrf_em",None)
        session["parceiros_recebida"] = True
        return redirect(url_for("cp_parceiros_public.solicitar"),code=303)

    @bp.route("/solicitar",methods=["GET","POST"])
    @postgres
    def solicitar():
        secret = current_app.config.get("SECRET_KEY")
        if not isinstance(secret,str) or len(secret)<32 or secret=="dev-key-unsafe":
            return indisponivel()
        if request.method=="GET":
            return form(recebida=bool(session.pop("parceiros_recebida",False)))
        if request.content_length is None or request.content_length > MAX_FORM_SIZE:
            abort(413)
        if request.mimetype!="application/x-www-form-urlencoded":
            abort(400)
        # Apenas a caixa de ciência pode estar ausente, para retorno de validação legível.
        campos = set(request.form.keys())
        if (campos not in (FORM_KEYS,FORM_KEYS-{"ciencia"})
                or any(len(request.form.getlist(c))!=1 for c in campos)):
            abort(400)
        if not csrf_valido(request.form.get("csrf_token")):
            return form(erros=["Sua sessão expirou. Abra o formulário novamente e tente de novo."],status=400)
        # Campo invisível para visitantes; envios automatizados são descartados sem persistência.
        if request.form["website"]:
            return sucesso()
        valores={k:request.form.get(k,"")[:lim] for k,lim in
                (("nome",160),("categoria_id",12),("site",2048),("responsavel",160),("email",254),
                 ("cnpj",20),("telefone",30),("descricao",1000),("ciencia",1))}
        try:
            if request.form.get("ciencia") != "1":
                raise ValueError("Confirme a ciência sobre o uso dos dados da solicitação.")
            cat_raw = request.form["categoria_id"]
            if not re.fullmatch(r"[0-9]{1,10}",cat_raw):
                raise ValueError("Selecione uma categoria válida.")
            cat = int(cat_raw)
            if not 1 <= cat <= MAX_ID or sql("SELECT id FROM public.parceiros_categorias WHERE id=:id",{"id":cat}).scalar_one_or_none() is None:
                raise ValueError("Selecione uma categoria válida.")
            dados={"nome":texto(request.form["nome"],160),"categoria_id":cat,
                   "site":url_validada(request.form["site"]),"responsavel":texto(request.form["responsavel"],160),
                   "email":email_validado(request.form["email"]),"cnpj":cnpj_validado(request.form["cnpj"]),
                   "telefone":telefone_validado(request.form["telefone"]),
                   "descricao":texto(request.form["descricao"],1000)}
        except ValueError as exc:
            db.session.rollback()
            return form(erros=[str(exc)],valores=valores,status=422)
        # Limites compartilhados pelos workers, sem coletar IP nem fingerprint.
        # Serialização curta do check+insert previne duplicação concorrente.
        sql("SELECT pg_advisory_xact_lock(33626,3)")
        repetida = sql("""SELECT 1 FROM public.parceiros_solicitacoes
                            WHERE lower(email)=:email AND status='PENDENTE'
                            AND (lower(nome)=lower(:nome) OR site=:site) LIMIT 1""",dados).scalar_one_or_none()
        email_dia = sql("""SELECT count(*) FROM public.parceiros_solicitacoes WHERE lower(email)=:email
                          AND criado_em >= CURRENT_TIMESTAMP - interval '24 hours'""",dados).scalar_one()
        if repetida or email_dia >= MAX_EMAIL_DIA:
            # Resposta igual ao sucesso: não expõe se um contato já solicitou parceria.
            db.session.rollback()
            return sucesso()
        hora = sql("""SELECT count(*) FROM public.parceiros_solicitacoes
                      WHERE criado_em >= CURRENT_TIMESTAMP - interval '1 hour'""").scalar_one()
        if hora >= MAX_HORA:
            db.session.rollback()
            resposta,status=form(erros=["O formulário está temporariamente ocupado. Tente novamente mais tarde."],
                                  valores=valores,status=429)
            return resposta,status,{"Retry-After":"3600"}
        sql("""INSERT INTO public.parceiros_solicitacoes(nome,categoria_id,site,responsavel,email,
                     cnpj,telefone,descricao,ciencia_em)
               VALUES (:nome,:categoria_id,:site,:responsavel,:email,:cnpj,:telefone,:descricao,CURRENT_TIMESTAMP)""",dados)
        db.session.commit()
        return sucesso()

    return bp
