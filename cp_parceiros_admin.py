"""CP-PARCEIROS.02 — administração institucional isolada, sem DDL/finanças."""
from functools import wraps
from io import BytesIO
import re
import unicodedata
from urllib.parse import urlsplit
import warnings

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_file, url_for
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

MAX_ID = 2_147_483_647
MAX_UPLOAD = 2 * 1024 * 1024


def texto(valor, limite, *, obrigatorio=True):
    if not isinstance(valor, str) or any(
        unicodedata.category(c).startswith("C") and c not in "\n\r\t" for c in valor
    ):
        raise ValueError("Texto inválido.")
    valor = unicodedata.normalize("NFC", " ".join(valor.split()))
    if (obrigatorio and not valor) or len(valor) > limite or "<" in valor or ">" in valor:
        raise ValueError(f"Informe um texto válido com até {limite} caracteres.")
    return valor


def url_validada(valor):
    if not isinstance(valor, str) or not valor or len(valor) > 2048:
        raise ValueError("Informe um endereço de site válido.")
    if any(c.isspace() or unicodedata.category(c).startswith("C") for c in valor) or any(c in valor for c in '\\<>"'):
        raise ValueError("Informe um endereço de site válido.")
    try:
        u = urlsplit(valor)
        host = u.hostname
        port = u.port
        if (u.scheme not in {"http", "https"} or not host or u.username is not None
                or u.password is not None or not re.fullmatch(r"[A-Za-z0-9.-]+", host)
                or "." not in host or host.endswith(".") or (port is not None and not 1 <= port <= 65535)):
            raise ValueError
    except ValueError:
        raise ValueError("Informe um endereço http ou https, sem credenciais.") from None
    return valor


def logo_validado(upload):
    if upload is None or not upload.filename:
        return None
    raw = upload.stream.read(MAX_UPLOAD + 1)
    if not raw or len(raw) > MAX_UPLOAD:
        raise ValueError("A logomarca deve ter até 2 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as im:
                if (im.format not in {"PNG", "JPEG", "WEBP"} or getattr(im, "n_frames", 1) != 1
                        or im.width > 4096 or im.height > 4096 or im.width < 1 or im.height < 1):
                    raise ValueError("Envie PNG, JPEG ou WebP estático de até 4096 × 4096 px.")
                im.load()
                converted = ImageOps.exif_transpose(im).convert("RGBA")
                converted.thumbnail((640, 640), Image.Resampling.LANCZOS)
                # Recriar pixels: não conservar EXIF, ICC, comentários ou metadados do upload.
                clean = Image.new("RGBA", converted.size)
                clean.paste(converted)
                out = BytesIO()
                clean.save(out, "PNG", optimize=True)
                result = out.getvalue()
                if len(result) > MAX_UPLOAD:
                    raise ValueError("A logomarca processada excede 2 MB.")
                return result
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning, SyntaxError, OverflowError):
        raise ValueError("Arquivo de imagem inválido.") from None


def criar_blueprint_parceiros(db, login_admin_requerido, csrf_admin, validar_csrf_admin):
    bp = Blueprint("cp_parceiros_admin", __name__, url_prefix="/admin/parceiros")

    def sql(stmt, params=None):
        return db.session.execute(text(stmt), params or {})

    def render(**kw):
        return render_template("admin_parceiros.html", csrf_token=csrf_admin(), **kw)

    def indisponivel(exc=None):
        db.session.rollback()
        if exc is not None:
            estado = getattr(getattr(exc, "orig", None), "sqlstate", None) or "indisponivel"
            current_app.logger.warning("[CP-PARCEIROS.02] Administração indisponível (%s)", estado)
        return render(indisponivel=True), 503

    def postgres(f):
        @wraps(f)
        def protegido(*args, **kwargs):
            try:
                secret = current_app.config.get("SECRET_KEY")
                if not isinstance(secret, str) or len(secret) < 32 or secret == "dev-key-unsafe":
                    return indisponivel()
                if db.engine.dialect.name != "postgresql":
                    return indisponivel()
                return f(*args, **kwargs)
            except SQLAlchemyError as exc:
                return indisponivel(exc)
        return protegido

    def post_valido(*campos, arquivo=False):
        esperados = {"csrf_token", *campos}
        if set(request.form.keys()) != esperados or any(
                len(request.form.getlist(k)) != 1 for k in esperados):
            abort(400, "Formulário inválido.")
        if arquivo:
            if set(request.files.keys()) - {"logo"} or len(request.files.getlist("logo")) > 1:
                abort(400, "Arquivo inválido.")
        elif request.files:
            abort(400, "Formulário inválido.")
        validar_csrf_admin()

    def id_validado(valor):
        try:
            n = int(valor)
        except (ValueError, TypeError):
            abort(404)
        if not 1 <= n <= MAX_ID:
            abort(404)
        return n

    def categoria_validada(valor):
        try:
            n = int(valor)
        except (ValueError, TypeError):
            raise ValueError("Selecione uma categoria.") from None
        if not 1 <= n <= MAX_ID or sql("SELECT id FROM public.parceiros_categorias WHERE id=:id", {"id":n}).scalar_one_or_none() is None:
            raise ValueError("Selecione uma categoria válida.")
        return n

    def categorias():
        return sql("SELECT id,nome FROM public.parceiros_categorias ORDER BY lower(nome),id").mappings().all()

    def voltar(secao="parceiros", **kw):
        return redirect(url_for("cp_parceiros_admin.index", secao=secao, **kw), code=303)

    def erro_integridade(exc):
        db.session.rollback()
        if getattr(getattr(exc,"orig",None),"sqlstate",None) == "23505":
            flash("Já existe um registro com esse nome ou vinculado a essa solicitação.", "error")
            return
        raise exc

    def parceiro(pid, *, lock=False):
        id_validado(pid)
        r = sql("""SELECT id,nome,categoria_id,descricao,site,ativo,versao,solicitacao_id,
                   logo_png IS NOT NULL AS tem_logo FROM public.parceiros WHERE id=:id"""
                + (" FOR UPDATE" if lock else ""), {"id":pid}).mappings().one_or_none()
        if r is None:
            abort(404)
        return r

    @bp.get("")
    @login_admin_requerido
    @postgres
    def index():
        secao = request.args.get("secao", "parceiros")
        if secao not in {"parceiros","solicitacoes","categorias"}:
            secao = "parceiros"
        ctx = dict(secao=secao, categorias=categorias(), indisponivel=False)
        if secao == "parceiros":
            registros = sql("""SELECT p.id,p.nome,p.descricao,p.site,p.ativo,p.versao,
                p.logo_png IS NOT NULL AS tem_logo,c.nome AS categoria
                FROM public.parceiros p JOIN public.parceiros_categorias c ON c.id=p.categoria_id
                ORDER BY lower(p.nome),p.id""").mappings().all()
            ctx["parceiros"] = registros
            ctx["editando"] = parceiro(id_validado(request.args["editar"])) if "editar" in request.args else None
        elif secao == "solicitacoes":
            status = request.args.get("status","PENDENTE")
            if status not in {"TODAS","PENDENTE","APROVADA","RECUSADA"}:
                status = "PENDENTE"
            ctx["status"] = status
            ctx["solicitacoes"] = sql("""SELECT s.id,s.nome,s.status,s.criado_em,c.nome AS categoria
                FROM public.parceiros_solicitacoes s JOIN public.parceiros_categorias c ON c.id=s.categoria_id
                WHERE (:status='TODAS' OR s.status=:status) ORDER BY s.criado_em DESC,s.id DESC""",
                {"status":status}).mappings().all()
            if "ver" in request.args:
                ctx["detalhe"] = sql("""SELECT s.*,c.nome AS categoria,p.id AS parceiro_id
                    FROM public.parceiros_solicitacoes s JOIN public.parceiros_categorias c ON c.id=s.categoria_id
                    LEFT JOIN public.parceiros p ON p.solicitacao_id=s.id WHERE s.id=:id""",
                    {"id":id_validado(request.args["ver"])}).mappings().one_or_none()
                if not ctx["detalhe"]:
                    abort(404)
        else:
            if "editar" in request.args:
                ctx["editar_categoria"] = next((c for c in ctx["categorias"]
                    if c["id"] == id_validado(request.args["editar"])),None)
                if ctx["editar_categoria"] is None:
                    abort(404)
        return render(**ctx)

    def dados_parceiro():
        return {"nome":texto(request.form["nome"],160),
                "categoria_id":categoria_validada(request.form["categoria_id"]),
                "descricao":texto(request.form["descricao"],220,obrigatorio=False),
                "site":url_validada(request.form["site"]),
                "logo":logo_validado(request.files.get("logo"))}

    @bp.post("/criar")
    @login_admin_requerido
    @postgres
    def criar():
        post_valido("nome","categoria_id","descricao","site",arquivo=True)
        try:
            d = dados_parceiro()
            pid = sql("""INSERT INTO public.parceiros(nome,categoria_id,descricao,site,logo_png)
                VALUES (:nome,:categoria_id,:descricao,:site,:logo) RETURNING id""",d).scalar_one()
            db.session.commit()
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc),"error")
            return voltar()
        except IntegrityError as exc:
            erro_integridade(exc)
            return voltar()
        flash("Parceiro cadastrado como inativo. Revise e ative quando estiver pronto.","success")
        return voltar(editar=pid)

    @bp.post("/<int:pid>/editar")
    @login_admin_requerido
    @postgres
    def editar(pid):
        post_valido("nome","categoria_id","descricao","site","versao",arquivo=True)
        atual = parceiro(pid,lock=True)
        versao = id_validado(request.form["versao"])
        if atual["versao"] != versao:
            db.session.rollback()
            flash("O registro mudou. Revise os dados antes de salvar novamente.","error")
            return voltar(editar=pid)
        try:
            d = dados_parceiro()
            if atual["ativo"] and not d["descricao"]:
                raise ValueError("Um parceiro ativo precisa de descrição.")
            d.update(id=pid)
            sql("""UPDATE public.parceiros SET nome=:nome,categoria_id=:categoria_id,descricao=:descricao,
                site=:site,logo_png=COALESCE(:logo,logo_png),versao=versao+1,atualizado_em=CURRENT_TIMESTAMP
                WHERE id=:id""",d)
            db.session.commit()
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc),"error")
            return voltar(editar=pid)
        except IntegrityError as exc:
            erro_integridade(exc)
            return voltar(editar=pid)
        flash("Parceiro atualizado.","success")
        return voltar(editar=pid)

    @bp.post("/<int:pid>/status")
    @login_admin_requerido
    @postgres
    def status(pid):
        post_valido("acao","versao")
        atual = parceiro(pid,lock=True)
        acao = request.form["acao"]
        if acao not in {"ativar","desativar"}:
            abort(400)
        alvo = acao == "ativar"
        if atual["ativo"] == alvo:
            db.session.rollback()
            return voltar()
        if atual["versao"] != id_validado(request.form["versao"]):
            db.session.rollback()
            flash("O registro mudou. Revise antes de alterar o status.","error")
            return voltar(editar=pid)
        if alvo and (not atual["tem_logo"] or not atual["descricao"]):
            db.session.rollback()
            flash("Para ativar, informe a descrição e a logomarca oficial.","error")
            return voltar(editar=pid)
        sql("""UPDATE public.parceiros SET ativo=:ativo,versao=versao+1,atualizado_em=CURRENT_TIMESTAMP
               WHERE id=:id""", {"id":pid,"ativo":alvo})
        db.session.commit()
        flash("Parceiro ativado." if alvo else "Parceiro desativado. O histórico foi preservado.","success")
        return voltar()

    @bp.get("/<int:pid>/logo")
    @login_admin_requerido
    @postgres
    def logo(pid):
        id_validado(pid)
        imagem = sql("SELECT logo_png FROM public.parceiros WHERE id=:id",{"id":pid}).scalar_one_or_none()
        if imagem is None:
            abort(404)
        resposta = send_file(BytesIO(bytes(imagem)),mimetype="image/png",download_name="logo-parceiro.png",
                             conditional=False,max_age=0)
        resposta.headers["X-Content-Type-Options"] = "nosniff"
        return resposta

    @bp.post("/solicitacoes/<int:sid>/decidir")
    @login_admin_requerido
    @postgres
    def decidir(sid):
        id_validado(sid)
        post_valido("acao","nota")
        acao = request.form["acao"]
        if acao not in {"aprovar","recusar"}:
            abort(400)
        s = sql("SELECT * FROM public.parceiros_solicitacoes WHERE id=:id FOR UPDATE",{"id":sid}).mappings().one_or_none()
        if not s:
            abort(404)
        if s["status"] != "PENDENTE":
            db.session.rollback()
            flash("Esta solicitação já foi analisada.","error")
            return voltar("solicitacoes",status="TODAS",ver=sid)
        try:
            nota = texto(request.form["nota"],1000,obrigatorio=False)
            if acao == "aprovar":
                nome = texto(s["nome"],160)
                site = url_validada(s["site"])
                # Apenas rascunho. Descrição longa requer resumo manual.
                desc = texto(s["descricao"],1000)
                sql("""INSERT INTO public.parceiros(solicitacao_id,nome,categoria_id,descricao,site)
                       VALUES (:sid,:nome,:cat,:desc,:site)""",
                    {"sid":sid,"nome":nome,"cat":s["categoria_id"],"desc":desc if len(desc)<=220 else "","site":site})
            sql("""UPDATE public.parceiros_solicitacoes SET status=:status,nota_interna=:nota,
                   decisao_em=CURRENT_TIMESTAMP WHERE id=:id""",
                {"id":sid,"status":"APROVADA" if acao=="aprovar" else "RECUSADA","nota":nota or None})
            db.session.commit()
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc),"error")
            return voltar("solicitacoes",ver=sid)
        except IntegrityError as exc:
            erro_integridade(exc)
            return voltar("solicitacoes",ver=sid)
        flash("Solicitação aprovada. Parceiro criado como inativo." if acao=="aprovar" else "Solicitação recusada.","success")
        return voltar("solicitacoes",status="TODAS",ver=sid)

    @bp.post("/categorias/criar")
    @login_admin_requerido
    @postgres
    def criar_categoria():
        post_valido("nome")
        try:
            nome = texto(request.form["nome"],100)
            sql("INSERT INTO public.parceiros_categorias(nome) VALUES (:nome)",{"nome":nome})
            db.session.commit()
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc),"error")
            return voltar("categorias")
        except IntegrityError as exc:
            erro_integridade(exc)
            return voltar("categorias")
        flash("Categoria cadastrada.","success")
        return voltar("categorias")

    @bp.post("/categorias/<int:cid>/editar")
    @login_admin_requerido
    @postgres
    def editar_categoria(cid):
        id_validado(cid)
        post_valido("nome","anterior")
        try:
            nome = texto(request.form["nome"],100)
            anterior = texto(request.form["anterior"],100)
            ok = sql("""UPDATE public.parceiros_categorias SET nome=:nome WHERE id=:id AND nome=:anterior RETURNING id""",
                     {"nome":nome,"id":cid,"anterior":anterior}).scalar_one_or_none()
            if ok is None:
                if not sql("SELECT id FROM public.parceiros_categorias WHERE id=:id",{"id":cid}).scalar_one_or_none():
                    abort(404)
                db.session.rollback()
                flash("Categoria alterada em outra sessão; confira o nome.","error")
                return voltar("categorias",editar=cid)
            db.session.commit()
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc),"error")
            return voltar("categorias",editar=cid)
        except IntegrityError as exc:
            erro_integridade(exc)
            return voltar("categorias",editar=cid)
        flash("Categoria atualizada.","success")
        return voltar("categorias")

    return bp
