"""Acesso promocional em banco descartável. O cadastro continua disponível."""

from datetime import timezone
from zoneinfo import ZoneInfo

from sqlalchemy import column, func, select
from sqlalchemy.engine import make_url

UTC = timezone.utc
BR = ZoneInfo("America/Sao_Paulo")
ROTULOS = {
    "gratuita": "Gratuidade em vigor",
    "paga": "Mensalidade confirmada",
    "tolerancia": "Pagamento recusado — acesso temporário",
    "suspensa": "Publicação suspensa por falta de pagamento",
    "cancelar": "Publicação suspensa — cancelamento em processamento",
    "cancelada": "Assinatura cancelada",
    "aguardando": "Aguardando confirmação do pagamento",
    "conciliar": "Assinatura em análise",
}


def habilitado(env, uri):
    if env.get("CP045_ACCESS_HML") != "true":
        return False
    url = make_url(uri)
    if not (
        env.get("ED01_HOMOLOGACAO") == "true"
        and env.get("CP045_CONNECTION_MODE") == "loopback-test"
        and url.host == "127.0.0.1"
        and url.database == "achetece_cp045_ci"
        and url.get_backend_name() == "postgresql"
        and not url.query
        and not env.get("RENDER_SERVICE_ID")
    ):
        raise RuntimeError("CP045_ACCESS_HML exige o banco local de testes")
    return True


def relogio():
    return func.statement_timestamp()


def linhas():
    return func.cp045_fin.acessos(relogio()).table_valued(
        column("empresa_id"), column("estado"), column("liberado"), column("ate")
    )


def publica(empresa_id):
    a = linhas()
    return (
        select(a.c.empresa_id)
        .where(a.c.liberado.is_(True), a.c.empresa_id == empresa_id)
        .exists()
    )


def consultar(session, empresa_id):
    a = linhas()
    return session.execute(select(a).where(a.c.empresa_id == empresa_id)).one_or_none()


def bloqueia_checkout(acesso):
    return bool(acesso and (acesso.estado != "cancelada" or acesso.liberado))


def tem_contrato(empresa_id):
    a = linhas()
    return select(a.c.empresa_id).where(a.c.empresa_id == empresa_id).exists()
