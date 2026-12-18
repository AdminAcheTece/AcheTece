"""CP-MALHAS.03 — catálogo administrado; não executa DDL nem altera teares."""
from functools import wraps
import unicodedata

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

CATALOGO_URL = "/tipos-malhas"
MAX_ID = 2_147_483_647


def _chave_nome(nome):
    return "".join(c for c in unicodedata.normalize("NFKD", nome.casefold())
                   if not unicodedata.combining(c))


def _nome_validado(valor):
    # Preserva a grafia; normaliza espaço e Unicode sem admitir controles/markup.
    if not valor or any(unicodedata.category(c).startswith("C") for c in valor):
        raise ValueError("Informe um nome válido.")
    nome = unicodedata.normalize("NFC", " ".join(valor.split()))
    if not nome or len(nome) > 100 or not any(c.isalnum() for c in nome) or "<" in nome or ">" in nome:
        raise ValueError("Informe um nome válido de até 100 caracteres.")
    return nome


def criar_blueprint_malhas(db, login_admin_requerido, csrf_admin, validar_csrf_admin):
    bp = Blueprint("cp_malhas_admin", __name__, url_prefix="/admin")

    def indisponivel(exc=None):
        if exc is not None:
            db.session.rollback()
            # Não registrar SQL, parâmetros, dados da sessão ou credenciais.
            estado = getattr(getattr(exc, "orig", None), "sqlstate", None) or "indisponivel"
            current_app.logger.warning("[CP-MALHAS.03] Catálogo indisponível (%s)", estado)
        return render_template("admin_tipos_malhas.html", csrf_token=csrf_admin(),
                               indisponivel=True), 503

    def somente_postgres(f):
        @wraps(f)
        def protegido(*args, **kwargs):
            try:
                # Mesma exigência de segredo forte do login administrativo.
                secret = current_app.config.get("SECRET_KEY")
                if not isinstance(secret, str) or len(secret) < 32 or secret == "dev-key-unsafe":
                    return indisponivel()
                # Sem criação automática de tabelas nem escrita em fallback SQLite.
                if db.engine.dialect.name != "postgresql":
                    return indisponivel()
                return f(*args, **kwargs)
            except SQLAlchemyError as exc:
                return indisponivel(exc)
        return protegido

    def post_valido(*campos):
        esperados = {"csrf_token", *campos}
        if set(request.form.keys()) != esperados or any(
                len(request.form.getlist(chave)) != 1 for chave in esperados):
            abort(400, "Formulário de tipos de malhas inválido.")
        validar_csrf_admin()

    def id_valido(tipo_id):
        if not 1 <= tipo_id <= MAX_ID:
            abort(404)

    def voltar_edicao(tipo_id=None):
        return redirect(url_for("cp_malhas_admin.index", **({"editar": tipo_id} if tipo_id else {})) +
                        "#cadastro-malha", code=303)

    def duplicado(exc):
        orig = getattr(exc, "orig", None)
        return (getattr(orig, "sqlstate", None) == "23505"
                and getattr(getattr(orig, "diag", None), "constraint_name", None)
                == "uq_tipos_malhas_nome_normalizado")

    @bp.get(CATALOGO_URL)
    @login_admin_requerido
    @somente_postgres
    def index():
        termo = (request.args.get("q") or "").strip()[:100]
        status = request.args.get("status") or "todos"
        if status not in {"todos", "ativos", "inativos"}:
            status = "todos"
        registros = db.session.execute(text("""
            SELECT m.id, m.nome, m.ativo, count(v.tear_id) AS teares
            FROM public.tipos_malhas AS m
            LEFT JOIN public.teares_tipos_malhas AS v ON v.tipo_malha_id = m.id
            GROUP BY m.id, m.nome, m.ativo
        """)).mappings().all()
        registros = sorted(registros, key=lambda r: (_chave_nome(r["nome"]), r["id"]))
        ativos = sum(1 for r in registros if r["ativo"])
        editando = None
        editar = request.args.get("editar")
        if editar is not None:
            try:
                tipo_id = int(editar)
            except ValueError:
                abort(404)
            id_valido(tipo_id)
            editando = next((r for r in registros if r["id"] == tipo_id), None)
            if editando is None:
                abort(404)
        chave = _chave_nome(termo)
        linhas = [r for r in registros
                  if (not chave or chave in _chave_nome(r["nome"]))
                  and (status == "todos" or r["ativo"] == (status == "ativos"))]
        return render_template("admin_tipos_malhas.html", csrf_token=csrf_admin(),
                               indisponivel=False, linhas=linhas, editando=editando,
                               q=termo, status=status, total=len(registros),
                               ativos=ativos, inativos=len(registros) - ativos)

    @bp.post(CATALOGO_URL)
    @login_admin_requerido
    @somente_postgres
    def criar():
        post_valido("nome")
        try:
            nome = _nome_validado(request.form["nome"])
        except ValueError as exc:
            flash(str(exc), "error")
            return voltar_edicao()
        try:
            tipo_id = db.session.execute(text("""
                INSERT INTO public.tipos_malhas(nome) VALUES (:nome) RETURNING id
            """), {"nome": nome}).scalar_one()
            db.session.commit()
        except IntegrityError as exc:
            db.session.rollback()
            if not duplicado(exc):
                raise
            flash("Já existe um tipo de malha com esse nome. Confira também os inativos.", "error")
            return voltar_edicao()
        current_app.logger.info("[CP-MALHAS.03] Tipo de malha cadastrado ID %s", tipo_id)
        flash("Tipo de malha cadastrado com sucesso.", "success")
        return redirect(url_for("cp_malhas_admin.index"), code=303)

    @bp.post(CATALOGO_URL + "/<int:tipo_id>/editar")
    @login_admin_requerido
    @somente_postgres
    def editar(tipo_id):
        id_valido(tipo_id)
        post_valido("nome", "nome_anterior")
        anterior = request.form["nome_anterior"]
        if not anterior or len(anterior) > 100:
            abort(400, "Nome anterior inválido.")
        try:
            nome = _nome_validado(request.form["nome"])
        except ValueError as exc:
            flash(str(exc), "error")
            return voltar_edicao(tipo_id)
        try:
            # A edição só se aplica à versão do nome que o administrador abriu.
            alterado = db.session.execute(text("""
                UPDATE public.tipos_malhas SET nome=:nome
                WHERE id=:id AND nome=:anterior RETURNING id
            """), {"id": tipo_id, "nome": nome, "anterior": anterior}).scalar_one_or_none()
            if alterado is None:
                existe = db.session.execute(text("SELECT id FROM public.tipos_malhas WHERE id=:id"),
                                            {"id": tipo_id}).scalar_one_or_none()
                db.session.rollback()
                if existe is None:
                    abort(404)
                flash("O nome mudou desde que você abriu o formulário. Confira e edite novamente.", "error")
                return voltar_edicao(tipo_id)
            db.session.commit()
        except IntegrityError as exc:
            db.session.rollback()
            if not duplicado(exc):
                raise
            flash("Já existe um tipo de malha com esse nome. Confira também os inativos.", "error")
            return voltar_edicao(tipo_id)
        current_app.logger.info("[CP-MALHAS.03] Tipo de malha editado ID %s", tipo_id)
        flash("Nome do tipo de malha atualizado.", "success")
        return redirect(url_for("cp_malhas_admin.index"), code=303)

    @bp.post(CATALOGO_URL + "/<int:tipo_id>/status")
    @login_admin_requerido
    @somente_postgres
    def status(tipo_id):
        id_valido(tipo_id)
        post_valido("acao")
        acao = request.form["acao"]
        if acao not in {"ativar", "desativar"}:
            abort(400, "Ação de status inválida.")
        ativo = acao == "ativar"
        # Alvo explícito e idempotente: não faz toggle em reenvios.
        alterado = db.session.execute(text("""
            UPDATE public.tipos_malhas SET ativo=:ativo WHERE id=:id RETURNING id
        """), {"id": tipo_id, "ativo": ativo}).scalar_one_or_none()
        if alterado is None:
            db.session.rollback()
            abort(404)
        db.session.commit()
        current_app.logger.info("[CP-MALHAS.03] Tipo de malha ID %s ativo=%s", tipo_id, ativo)
        flash("Tipo de malha ativado." if ativo else
              "Tipo de malha desativado. Os vínculos existentes foram preservados.", "success")
        return redirect(url_for("cp_malhas_admin.index"), code=303)

    return bp
