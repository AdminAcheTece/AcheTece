"""CP-MALHAS.05 — filtro público de capacidades, sem alterar elegibilidade."""
import re
import unicodedata

from sqlalchemy import Boolean, Integer, column, exists, false, select, table, text

from cp_malhas_teares import catalogo_disponivel

CAMPO = "tipo_malha"
INVALIDO = "invalido"

_catalogo = table("tipos_malhas", column("id", Integer), column("ativo", Boolean),
                 schema="public")
_vinculos = table("teares_tipos_malhas", column("tear_id", Integer),
                  column("tipo_malha_id", Integer), schema="public")


def ler_tipo_malha(args):
    """Um único ID por busca; valores repetidos ou malformados nunca ampliam resultados."""
    valores = args.getlist(CAMPO)
    if not valores or valores == [""]:
        return ""
    if len(valores) != 1 or not re.fullmatch(r"[1-9][0-9]{0,9}", valores[0]):
        return INVALIDO
    if int(valores[0]) > 2147483647:
        return INVALIDO
    return valores[0]


def opcoes_publicas(db):
    """None = migração ausente; [] = catálogo instalado sem tipos ativos."""
    if not catalogo_disponivel(db):
        return None
    registros = db.session.execute(text("""
        SELECT id, nome FROM public.tipos_malhas WHERE ativo
    """)).mappings().all()
    def chave(r):
        nome = "".join(c for c in unicodedata.normalize("NFKD", r["nome"].casefold())
                       if not unicodedata.combining(c))
        return nome, r["id"]
    return [{"id": str(r["id"]), "nome": r["nome"]} for r in sorted(registros, key=chave)]


def filtrar_tipo_malha(query, db, Tear, valor):
    """Restringe a consulta existente por EXISTS, sem multiplicar teares."""
    if not valor:
        return query
    if (not re.fullmatch(r"[1-9][0-9]{0,9}", valor) or int(valor) > 2147483647
            or not catalogo_disponivel(db)):
        return query.filter(false())
    vinculo_ativo = exists(select(1).select_from(
        _vinculos.join(_catalogo, _vinculos.c.tipo_malha_id == _catalogo.c.id)
    ).where(
        _vinculos.c.tear_id == Tear.id,
        _catalogo.c.id == int(valor),
        _catalogo.c.ativo.is_(True),
    ))
    return query.filter(vinculo_ativo)
