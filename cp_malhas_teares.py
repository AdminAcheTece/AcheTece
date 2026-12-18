"""CP-MALHAS.04 — seleção de capacidades, sem DDL nem commit independente."""
import re
import unicodedata

from sqlalchemy import text


MARCADOR = "tipos_malhas_form"
CAMPO = "tipos_malhas"


class SelecaoMalhasInvalida(ValueError):
    def __init__(self, mensagem, status=400):
        super().__init__(mensagem)
        self.status = status


def catalogo_disponivel(db):
    if db.engine.dialect.name != "postgresql":
        return False
    return bool(db.session.execute(text("""
        SELECT to_regclass('public.tipos_malhas') IS NOT NULL
           AND to_regclass('public.teares_tipos_malhas') IS NOT NULL
    """)).scalar_one())


def _ids_validos(valores):
    ids = set()
    for valor in valores:
        if not re.fullmatch(r"[1-9][0-9]{0,9}", valor) or int(valor) > 2147483647:
            raise SelecaoMalhasInvalida("Confira os tipos de malhas selecionados.")
        ids.add(int(valor))
    return sorted(ids)


def _chave(nome):
    return "".join(c for c in unicodedata.normalize("NFKD", nome.casefold())
                   if not unicodedata.combining(c))


def contexto_malhas(db, form, tear_id=None):
    """Somente tipos ativos e inativos que já pertencem a este tear."""
    if not catalogo_disponivel(db):
        return {"catalogo_malhas_disponivel": False, "opcoes_malhas": []}
    linhas = db.session.execute(text("""
        SELECT m.id, m.nome, m.ativo, (v.tear_id IS NOT NULL) AS vinculado
        FROM public.tipos_malhas m
        LEFT JOIN public.teares_tipos_malhas v
            ON v.tipo_malha_id=m.id AND v.tear_id=:tear_id
        WHERE m.ativo OR v.tear_id IS NOT NULL
    """), {"tear_id": tear_id}).mappings().all()
    # Após erro de validação, mantém escolhas válidas enviadas pelo formulário.
    enviados = None
    if form.getlist(MARCADOR) == ["1"]:
        enviados = {v for v in form.getlist(CAMPO)}
    opcoes = [
        {"id": r["id"], "nome": r["nome"], "ativo": r["ativo"],
         "marcado": (str(r["id"]) in enviados if enviados is not None and r["ativo"]
                     else r["vinculado"])}
        for r in sorted(linhas, key=lambda r: (_chave(r["nome"]), r["id"]))
    ]
    return {"catalogo_malhas_disponivel": True, "opcoes_malhas": opcoes}


def preparar_selecao(db, form, empresa_id, tear_id=None):
    """None = formulário legado (não alterar vínculos); [] = seleção vazia explícita."""
    marcador = form.getlist(MARCADOR)
    valores = form.getlist(CAMPO)
    if not marcador and not valores:
        return None
    if marcador != ["1"]:
        raise SelecaoMalhasInvalida("Abra novamente o formulário de tipos de malhas.")
    if not catalogo_disponivel(db):
        raise SelecaoMalhasInvalida("Catálogo temporariamente indisponível. Tente novamente.", 503)
    ids = _ids_validos(valores)
    if tear_id is not None:
        # Serializa edições da seleção; verifica novamente a propriedade sob lock.
        dono = db.session.execute(text("""
            SELECT id FROM public.tear
            WHERE id=:tear_id AND empresa_id=:empresa_id FOR UPDATE
        """), {"tear_id": tear_id, "empresa_id": empresa_id}).scalar_one_or_none()
        if dono is None:
            raise SelecaoMalhasInvalida("Tear indisponível para alteração.", 404)
    if ids:
        # O admin não pode desativar/excluir um tipo selecionado entre validação e commit.
        ativos = db.session.execute(text("""
            SELECT id FROM public.tipos_malhas
            WHERE ativo AND id=ANY(CAST(:ids AS integer[]))
            ORDER BY id FOR SHARE
        """), {"ids": ids}).scalars().all()
        if ativos != ids:
            raise SelecaoMalhasInvalida(
                "Um ou mais tipos escolhidos não estão disponíveis. Confira a lista atual.")
    return ids


def aplicar_selecao(db, tear_id, ids):
    if ids is None:
        return
    # Mantém os vínculos históricos de tipos inativos, independentemente do POST.
    db.session.execute(text("""
        DELETE FROM public.teares_tipos_malhas v
        USING public.tipos_malhas m
        WHERE v.tear_id=:tear_id AND v.tipo_malha_id=m.id AND m.ativo
          AND NOT (v.tipo_malha_id=ANY(CAST(:ids AS integer[])))
    """), {"tear_id": tear_id, "ids": ids})
    if ids:
        db.session.execute(text("""
            INSERT INTO public.teares_tipos_malhas (tear_id, tipo_malha_id)
            SELECT :tear_id, unnest(CAST(:ids AS integer[]))
            ON CONFLICT (tear_id, tipo_malha_id) DO NOTHING
        """), {"tear_id": tear_id, "ids": ids})
