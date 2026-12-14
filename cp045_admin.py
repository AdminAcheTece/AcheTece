"""CP045 production adapter.

Fail-closed integration for the authenticated administrative campaign panel.
It never applies migrations, creates public sign-up routes, calls payment
providers, or starts background jobs.
"""
from __future__ import annotations

import os
import re
from typing import Any

try:
    from sqlalchemy import text as _sql_text
except ImportError:  # pragma: no cover - only for isolated adapter tests
    def _sql_text(statement: str) -> str:
        return statement

_TRUE = {"1", "true", "t", "yes", "y", "on"}
_DB_NAME = re.compile(r"^[a-zA-Z0-9_]{1,63}$")


def _enabled(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in _TRUE


_SCHEMA_CHECK = _sql_text("""
SELECT
    current_database() AS database_name,
    current_user AS database_user,
    current_setting('server_version_num')::integer AS server_version_num,
    to_regclass('public.campanhas_promocionais') IS NOT NULL AS campaigns_table,
    to_regclass('public.campanhas_vagas') IS NOT NULL AS slots_table,
    to_regclass('public.campanhas_adesoes') IS NOT NULL AS joins_table,
    to_regclass('public.campanhas_eventos') IS NOT NULL AS events_table,
    to_regclass('public.campanhas_notificacoes') IS NOT NULL AS notifications_table,
    to_regprocedure('public.cp_admin_save(bigint,text,text,integer,integer,integer,timestamp with time zone,timestamp with time zone,text)') IS NOT NULL AS save_function,
    to_regprocedure('public.cp_admin_transition(bigint,text,text,boolean)') IS NOT NULL AS transition_function,
    to_regprocedure('public.cp_proteger_termos()') IS NOT NULL AS terms_guard_function,
    to_regprocedure('public.cp_proteger_adesao()') IS NOT NULL AS joins_guard_function,
    to_regprocedure('public.cp043_expire_reservations(integer)') IS NOT NULL AS expiry_function,
    EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid=to_regclass('public.campanhas_promocionais') AND tgname='cp_termos_guard' AND NOT tgisinternal AND tgenabled IN ('O','A')) AS terms_guard_trigger,
    EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid=to_regclass('public.campanhas_adesoes') AND tgname='cp_adesao_guard' AND NOT tgisinternal AND tgenabled IN ('O','A')) AS joins_guard_trigger,

    current_user = 'cp045_operador' AS is_campaign_operator,
    EXISTS (SELECT 1 FROM pg_roles WHERE rolname=current_user AND rolcanlogin
        AND NOT rolsuper AND NOT rolinherit AND NOT rolcreaterole AND NOT rolcreatedb AND NOT rolbypassrls) AS operator_role_safe,
    EXISTS (SELECT 1 FROM pg_roles WHERE rolname='cp045_owner' AND NOT rolcanlogin
        AND NOT rolsuper AND NOT rolinherit AND NOT rolcreaterole AND NOT rolcreatedb AND NOT rolbypassrls) AS owner_role_safe,
    NOT pg_has_role(current_user, 'cp045_owner', 'MEMBER') AS operator_not_owner_member,
    NOT EXISTS (SELECT 1 FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles WHERE rolname=current_user)) AS operator_has_no_memberships,
    NOT EXISTS (SELECT 1 FROM pg_auth_members WHERE roleid=(SELECT oid FROM pg_roles WHERE rolname=current_user) AND NOT (
                   grantor = 10 AND admin_option AND NOT inherit_option AND NOT set_option
                   AND member = (SELECT datdba FROM pg_database WHERE datname=current_database())
                   AND member IN (SELECT oid FROM pg_roles WHERE rolcreaterole AND NOT rolsuper)
               )) AS operator_members_safe,
    NOT EXISTS (SELECT 1 FROM pg_auth_members WHERE roleid=(SELECT oid FROM pg_roles WHERE rolname='cp045_owner') AND NOT (
                   grantor = 10 AND admin_option AND NOT inherit_option AND NOT set_option
                   AND member = (SELECT datdba FROM pg_database WHERE datname=current_database())
                   AND member IN (SELECT oid FROM pg_roles WHERE rolcreaterole AND NOT rolsuper)
               )) AS owner_members_safe,
    NOT EXISTS (SELECT 1 FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles WHERE rolname='cp045_owner')) AS owner_has_no_memberships,
    NOT has_schema_privilege('cp045_owner', 'public', 'CREATE') AS owner_cannot_create_in_public_schema,
    has_schema_privilege(current_user, 'public', 'USAGE') AS can_use_public_schema,
    NOT has_schema_privilege(current_user, 'public', 'CREATE') AS cannot_create_in_public_schema,

    has_table_privilege(current_user, 'public.campanhas_promocionais', 'SELECT') AS can_read_campaigns,
    has_table_privilege(current_user, 'public.campanhas_adesoes', 'SELECT') AS can_read_joins,
    has_table_privilege(current_user, 'public.campanhas_eventos', 'SELECT') AS can_read_events,
    (NOT has_table_privilege(current_user, 'public.empresa', 'SELECT')
     AND NOT has_any_column_privilege(current_user, 'public.empresa', 'UPDATE,INSERT,REFERENCES')
     AND NOT EXISTS (
        SELECT FROM pg_attribute
        WHERE attrelid = 'public.empresa'::regclass AND attnum > 0 AND NOT attisdropped
          AND has_column_privilege(current_user, attrelid, attnum, 'SELECT')
              <> (attname IN ('id','nome','apelido'))
     )) AS can_read_companies,
    NOT (has_table_privilege(current_user, 'public.campanhas_promocionais', 'INSERT') OR has_table_privilege(current_user, 'public.campanhas_promocionais', 'UPDATE') OR has_table_privilege(current_user, 'public.campanhas_promocionais', 'DELETE') OR has_table_privilege(current_user, 'public.campanhas_promocionais', 'TRUNCATE') OR has_table_privilege(current_user, 'public.campanhas_promocionais', 'REFERENCES') OR has_table_privilege(current_user, 'public.campanhas_promocionais', 'TRIGGER')) AS cannot_write_campaigns_directly,
    NOT (has_table_privilege(current_user, 'public.campanhas_vagas', 'INSERT') OR has_table_privilege(current_user, 'public.campanhas_vagas', 'UPDATE') OR has_table_privilege(current_user, 'public.campanhas_vagas', 'DELETE') OR has_table_privilege(current_user, 'public.campanhas_vagas', 'TRUNCATE') OR has_table_privilege(current_user, 'public.campanhas_vagas', 'REFERENCES') OR has_table_privilege(current_user, 'public.campanhas_vagas', 'TRIGGER')) AS cannot_write_slots_directly,
    NOT (has_table_privilege(current_user, 'public.campanhas_adesoes', 'INSERT') OR has_table_privilege(current_user, 'public.campanhas_adesoes', 'UPDATE') OR has_table_privilege(current_user, 'public.campanhas_adesoes', 'DELETE') OR has_table_privilege(current_user, 'public.campanhas_adesoes', 'TRUNCATE') OR has_table_privilege(current_user, 'public.campanhas_adesoes', 'REFERENCES') OR has_table_privilege(current_user, 'public.campanhas_adesoes', 'TRIGGER')) AS cannot_write_joins_directly,
    NOT (has_table_privilege(current_user, 'public.campanhas_eventos', 'INSERT') OR has_table_privilege(current_user, 'public.campanhas_eventos', 'UPDATE') OR has_table_privilege(current_user, 'public.campanhas_eventos', 'DELETE') OR has_table_privilege(current_user, 'public.campanhas_eventos', 'TRUNCATE') OR has_table_privilege(current_user, 'public.campanhas_eventos', 'REFERENCES') OR has_table_privilege(current_user, 'public.campanhas_eventos', 'TRIGGER')) AS cannot_write_events_directly,
    NOT (has_table_privilege(current_user, 'public.campanhas_notificacoes', 'INSERT') OR has_table_privilege(current_user, 'public.campanhas_notificacoes', 'UPDATE') OR has_table_privilege(current_user, 'public.campanhas_notificacoes', 'DELETE') OR has_table_privilege(current_user, 'public.campanhas_notificacoes', 'TRUNCATE') OR has_table_privilege(current_user, 'public.campanhas_notificacoes', 'REFERENCES') OR has_table_privilege(current_user, 'public.campanhas_notificacoes', 'TRIGGER')) AS cannot_write_notifications_directly,
    NOT (has_table_privilege(current_user, 'public.empresa', 'INSERT') OR has_table_privilege(current_user, 'public.empresa', 'UPDATE') OR has_table_privilege(current_user, 'public.empresa', 'DELETE') OR has_table_privilege(current_user, 'public.empresa', 'TRUNCATE') OR has_table_privilege(current_user, 'public.empresa', 'REFERENCES') OR has_table_privilege(current_user, 'public.empresa', 'TRIGGER')) AS cannot_write_companies_directly,

    has_function_privilege(current_user, 'public.cp_admin_save(bigint,text,text,integer,integer,integer,timestamp with time zone,timestamp with time zone,text)', 'EXECUTE') AS can_save,
    has_function_privilege(current_user, 'public.cp_admin_transition(bigint,text,text,boolean)', 'EXECUTE') AS can_transition,
    NOT has_function_privilege(current_user, 'public.cp043_expire_reservations(integer)', 'EXECUTE') AS cannot_expire_reservations,
    NOT has_function_privilege(current_user, 'public.cp_proteger_termos()', 'EXECUTE') AS cannot_execute_terms_guard,
    NOT has_function_privilege(current_user, 'public.cp_proteger_adesao()', 'EXECUTE') AS cannot_execute_joins_guard,

    (SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE oid=to_regprocedure('public.cp_admin_save(bigint,text,text,integer,integer,integer,timestamp with time zone,timestamp with time zone,text)')) = 'cp045_owner' AS save_owned_by_owner,
    (SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE oid=to_regprocedure('public.cp_admin_transition(bigint,text,text,boolean)')) = 'cp045_owner' AS transition_owned_by_owner,
    (SELECT prosecdef FROM pg_proc WHERE oid=to_regprocedure('public.cp_admin_save(bigint,text,text,integer,integer,integer,timestamp with time zone,timestamp with time zone,text)')) IS TRUE AS save_security_definer,
    (SELECT prosecdef FROM pg_proc WHERE oid=to_regprocedure('public.cp_admin_transition(bigint,text,text,boolean)')) IS TRUE AS transition_security_definer,
    (SELECT NOT prosecdef FROM pg_proc WHERE oid=to_regprocedure('public.cp_proteger_termos()')) IS TRUE AS terms_guard_invoker,
    (SELECT NOT prosecdef FROM pg_proc WHERE oid=to_regprocedure('public.cp_proteger_adesao()')) IS TRUE AS joins_guard_invoker,
    (SELECT NOT prosecdef FROM pg_proc WHERE oid=to_regprocedure('public.cp043_expire_reservations(integer)')) IS TRUE AS expiry_invoker,
    (SELECT proconfig @> ARRAY['search_path=pg_catalog, public, pg_temp']::text[] FROM pg_proc WHERE oid=to_regprocedure('public.cp_admin_save(bigint,text,text,integer,integer,integer,timestamp with time zone,timestamp with time zone,text)')) IS TRUE AS save_search_path_safe,
    (SELECT proconfig @> ARRAY['search_path=pg_catalog, public, pg_temp']::text[] FROM pg_proc WHERE oid=to_regprocedure('public.cp_admin_transition(bigint,text,text,boolean)')) IS TRUE AS transition_search_path_safe,
    (SELECT proconfig @> ARRAY['search_path=pg_catalog, public, pg_temp']::text[] FROM pg_proc WHERE oid=to_regprocedure('public.cp_proteger_termos()')) IS TRUE AS terms_search_path_safe,
    (SELECT proconfig @> ARRAY['search_path=pg_catalog, public, pg_temp']::text[] FROM pg_proc WHERE oid=to_regprocedure('public.cp_proteger_adesao()')) IS TRUE AS joins_search_path_safe,
    (SELECT proconfig @> ARRAY['search_path=pg_catalog, public, pg_temp']::text[] FROM pg_proc WHERE oid=to_regprocedure('public.cp043_expire_reservations(integer)')) IS TRUE AS expiry_search_path_safe,

    (has_table_privilege('cp045_owner', 'public.campanhas_promocionais', 'SELECT') AND has_table_privilege('cp045_owner', 'public.campanhas_promocionais', 'INSERT') AND has_table_privilege('cp045_owner', 'public.campanhas_promocionais', 'UPDATE')) AS owner_can_manage_campaigns,
    (has_table_privilege('cp045_owner', 'public.campanhas_vagas', 'SELECT') AND has_table_privilege('cp045_owner', 'public.campanhas_vagas', 'INSERT') AND has_table_privilege('cp045_owner', 'public.campanhas_vagas', 'DELETE')) AS owner_can_manage_slots,
    has_table_privilege('cp045_owner', 'public.campanhas_adesoes', 'SELECT') AS owner_can_read_joins,
    has_table_privilege('cp045_owner', 'public.campanhas_eventos', 'INSERT') AS owner_can_insert_events,
    has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_promocionais','id'), 'USAGE') AS owner_can_use_campaign_sequence,
    has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_eventos','id'), 'USAGE') AS owner_can_use_event_sequence,
    NOT (has_sequence_privilege(current_user, pg_get_serial_sequence('public.campanhas_promocionais','id'), 'USAGE') OR has_sequence_privilege(current_user, pg_get_serial_sequence('public.campanhas_promocionais','id'), 'SELECT') OR has_sequence_privilege(current_user, pg_get_serial_sequence('public.campanhas_promocionais','id'), 'UPDATE')) AS operator_cannot_use_campaign_sequence,
    NOT (has_sequence_privilege(current_user, pg_get_serial_sequence('public.campanhas_eventos','id'), 'USAGE') OR has_sequence_privilege(current_user, pg_get_serial_sequence('public.campanhas_eventos','id'), 'SELECT') OR has_sequence_privilege(current_user, pg_get_serial_sequence('public.campanhas_eventos','id'), 'UPDATE')) AS operator_cannot_use_event_sequence,
    NOT (has_sequence_privilege(current_user, pg_get_serial_sequence('public.campanhas_adesoes','id'), 'USAGE') OR has_sequence_privilege(current_user, pg_get_serial_sequence('public.campanhas_adesoes','id'), 'SELECT') OR has_sequence_privilege(current_user, pg_get_serial_sequence('public.campanhas_adesoes','id'), 'UPDATE')) AS operator_cannot_use_adhesion_sequence,
    NOT (has_sequence_privilege(current_user, pg_get_serial_sequence('public.campanhas_notificacoes','id'), 'USAGE') OR has_sequence_privilege(current_user, pg_get_serial_sequence('public.campanhas_notificacoes','id'), 'SELECT') OR has_sequence_privilege(current_user, pg_get_serial_sequence('public.campanhas_notificacoes','id'), 'UPDATE')) AS operator_cannot_use_notification_sequence,
    NOT has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_promocionais','id'), 'UPDATE') AS owner_cannot_update_campaign_sequence,
    NOT has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_eventos','id'), 'UPDATE') AS owner_cannot_update_event_sequence,
    NOT (has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_adesoes','id'), 'USAGE') OR has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_adesoes','id'), 'SELECT') OR has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_adesoes','id'), 'UPDATE')) AS owner_cannot_use_adhesion_sequence,
    NOT (has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_notificacoes','id'), 'USAGE') OR has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_notificacoes','id'), 'SELECT') OR has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_notificacoes','id'), 'UPDATE')) AS owner_cannot_use_notification_sequence,
    NOT (has_table_privilege('cp045_owner', 'public.campanhas_promocionais', 'DELETE') OR has_table_privilege('cp045_owner', 'public.campanhas_promocionais', 'TRUNCATE') OR has_table_privilege('cp045_owner', 'public.campanhas_promocionais', 'REFERENCES') OR has_table_privilege('cp045_owner', 'public.campanhas_promocionais', 'TRIGGER')) AS owner_no_excess_campaign_privileges,
    NOT (has_table_privilege('cp045_owner', 'public.campanhas_vagas', 'UPDATE') OR has_table_privilege('cp045_owner', 'public.campanhas_vagas', 'TRUNCATE') OR has_table_privilege('cp045_owner', 'public.campanhas_vagas', 'REFERENCES') OR has_table_privilege('cp045_owner', 'public.campanhas_vagas', 'TRIGGER')) AS owner_no_excess_slots_privileges,
    NOT (has_table_privilege('cp045_owner', 'public.campanhas_adesoes', 'INSERT') OR has_table_privilege('cp045_owner', 'public.campanhas_adesoes', 'UPDATE') OR has_table_privilege('cp045_owner', 'public.campanhas_adesoes', 'DELETE') OR has_table_privilege('cp045_owner', 'public.campanhas_adesoes', 'TRUNCATE') OR has_table_privilege('cp045_owner', 'public.campanhas_adesoes', 'REFERENCES') OR has_table_privilege('cp045_owner', 'public.campanhas_adesoes', 'TRIGGER')) AS owner_no_write_joins,
    NOT (has_table_privilege('cp045_owner', 'public.campanhas_eventos', 'SELECT') OR has_table_privilege('cp045_owner', 'public.campanhas_eventos', 'UPDATE') OR has_table_privilege('cp045_owner', 'public.campanhas_eventos', 'DELETE') OR has_table_privilege('cp045_owner', 'public.campanhas_eventos', 'TRUNCATE') OR has_table_privilege('cp045_owner', 'public.campanhas_eventos', 'REFERENCES') OR has_table_privilege('cp045_owner', 'public.campanhas_eventos', 'TRIGGER')) AS owner_no_excess_events_privileges,
    NOT (has_table_privilege('cp045_owner', 'public.campanhas_notificacoes', 'SELECT') OR has_table_privilege('cp045_owner', 'public.campanhas_notificacoes', 'INSERT') OR has_table_privilege('cp045_owner', 'public.campanhas_notificacoes', 'UPDATE') OR has_table_privilege('cp045_owner', 'public.campanhas_notificacoes', 'DELETE') OR has_table_privilege('cp045_owner', 'public.campanhas_notificacoes', 'TRUNCATE') OR has_table_privilege('cp045_owner', 'public.campanhas_notificacoes', 'REFERENCES') OR has_table_privilege('cp045_owner', 'public.campanhas_notificacoes', 'TRIGGER')) AS owner_no_notifications_privileges
""")

_REQUIRED_COLUMNS = {
    "campanhas_promocionais": {"id", "nome", "descricao", "status", "limite_vagas", "meses_gratis", "mensalidade_centavos", "moeda", "inicio_em", "fim_adesoes_em", "mp_plano_id", "criado_em"},
    "campanhas_vagas": {"campanha_id", "numero", "limite_vagas"},
    "campanhas_adesoes": {"id", "campanha_id", "empresa_id", "cnpj", "status", "reserva_expira_em", "referencia_externa", "liberacao_verificada_em", "liberacao_motivo", "confirmada_em", "gratuidade_inicio_em", "gratuidade_fim_em", "mp_assinatura_id"},
    "campanhas_eventos": {"id", "campanha_id", "adesao_id", "tipo", "origem", "chave_idempotencia", "admin_actor", "criado_em"},
    "campanhas_notificacoes": {"id", "adesao_id", "tipo", "programada_em", "status", "tentativas", "enviada_em"},
    "empresa": {"id", "nome", "apelido"},
}


def validate_production_config(engine: Any, expected_database: str | None = None) -> dict[str, Any]:
    """Fail closed unless the dedicated CP045 operator has only the approved rights."""
    expected = (expected_database or os.getenv("CP045_EXPECTED_DATABASE", "")).strip()
    if not expected or not _DB_NAME.fullmatch(expected):
        raise RuntimeError("CP045_EXPECTED_DATABASE ausente ou inválido; integração bloqueada.")
    if _enabled("CP045_PUBLIC_SIGNUPS_ENABLED") or _enabled("CP045_PROVIDER_ENABLED"):
        raise RuntimeError("CP045 não permite adesões públicas nem integração financeira nesta versão.")
    if getattr(getattr(engine, "dialect", None), "name", None) != "postgresql":
        raise RuntimeError("CP045 exige PostgreSQL; integração bloqueada.")

    with engine.connect() as connection:
        row = connection.execute(_SCHEMA_CHECK).mappings().one()
        if row["database_name"] != expected:
            raise RuntimeError("Identidade do banco CP045 divergente; integração bloqueada.")
        if row.get("database_user") != "cp045_operador":
            raise RuntimeError("Usuário operacional CP045 divergente; integração bloqueada.")
        if int(row["server_version_num"]) < 180000:
            raise RuntimeError("CP045 exige PostgreSQL 18 ou superior nesta release.")

        required_true = (
            "is_campaign_operator", "operator_role_safe", "owner_role_safe",
            "operator_not_owner_member", "operator_has_no_memberships", "operator_members_safe",
            "owner_members_safe", "owner_has_no_memberships", "owner_cannot_create_in_public_schema",
            "can_use_public_schema", "cannot_create_in_public_schema",
            "campaigns_table", "slots_table", "joins_table", "events_table", "notifications_table",
            "save_function", "transition_function", "terms_guard_function", "joins_guard_function",
            "expiry_function", "terms_guard_trigger", "joins_guard_trigger",
            "can_read_campaigns", "can_read_joins", "can_read_events", "can_read_companies",
            "cannot_write_campaigns_directly", "cannot_write_slots_directly",
            "cannot_write_joins_directly", "cannot_write_events_directly",
            "cannot_write_notifications_directly", "can_save", "can_transition",
            "cannot_expire_reservations", "cannot_execute_terms_guard", "cannot_execute_joins_guard",
            "save_owned_by_owner", "transition_owned_by_owner",
            "save_security_definer", "transition_security_definer",
            "terms_guard_invoker", "joins_guard_invoker", "expiry_invoker",
            "save_search_path_safe", "transition_search_path_safe", "terms_search_path_safe",
            "joins_search_path_safe", "expiry_search_path_safe",
            "owner_can_manage_campaigns", "owner_can_manage_slots", "owner_can_read_joins",
            "owner_can_insert_events", "owner_can_use_campaign_sequence", "owner_can_use_event_sequence",
            "operator_cannot_use_campaign_sequence", "operator_cannot_use_event_sequence",
            "operator_cannot_use_adhesion_sequence", "operator_cannot_use_notification_sequence",
            "owner_cannot_update_campaign_sequence", "owner_cannot_update_event_sequence",
            "owner_cannot_use_adhesion_sequence", "owner_cannot_use_notification_sequence",
            "cannot_write_companies_directly", "owner_no_excess_campaign_privileges",
            "owner_no_excess_slots_privileges", "owner_no_write_joins",
            "owner_no_excess_events_privileges", "owner_no_notifications_privileges",
        )
        missing = [key for key in required_true if row.get(key) is not True]
        if missing:
            raise RuntimeError("Pré-requisitos CP045 ausentes ou privilégios incompatíveis: " + ", ".join(missing))

        columns = connection.execute(_sql_text("""
            SELECT c.relname AS table_name, a.attname AS column_name
            FROM pg_catalog.pg_attribute AS a
            JOIN pg_catalog.pg_class AS c ON c.oid = a.attrelid
            JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public'
              AND c.relkind IN ('r','p')
              AND a.attnum > 0
              AND NOT a.attisdropped
              AND c.relname IN ('campanhas_promocionais','campanhas_vagas','campanhas_adesoes','campanhas_eventos','campanhas_notificacoes','empresa')
        """)).all()
        available = {}
        for table_name, column_name in columns:
            available.setdefault(table_name, set()).add(column_name)
        for table_name, required in _REQUIRED_COLUMNS.items():
            absent = required - available.get(table_name, set())
            if absent:
                raise RuntimeError(f"Colunas CP045 ausentes em {table_name}: " + ", ".join(sorted(absent)))

    return {"database": expected, "database_user": row["database_user"],
            "postgres_version_num": int(row["server_version_num"])}


def create_campaign_engine(database_url: str | None = None,
                           expected_database: str | None = None,
                           connection_mode: str | None = None) -> Any:
    # Render internal: TLS require (self-signed cert; verify-full is unsupported).
    # External: verify-full with a trusted CA. Loopback test is restricted to disposable ED01 DBs.
    raw_url = (database_url or os.getenv("CP045_DATABASE_URL", "")).strip()
    expected = (expected_database or os.getenv("CP045_EXPECTED_DATABASE", "")).strip()
    if not raw_url:
        raise RuntimeError("CP045_DATABASE_URL ausente; conexao isolada bloqueada.")
    if not expected or not _DB_NAME.fullmatch(expected):
        raise RuntimeError("CP045_EXPECTED_DATABASE ausente ou invalido.")
    try:
        from sqlalchemy import create_engine, make_url
        url = make_url(raw_url)
    except Exception as exc:
        raise RuntimeError("CP045_DATABASE_URL invalida.") from exc
    if url.get_backend_name() not in ("postgresql", "postgres"):
        raise RuntimeError("CP045_DATABASE_URL deve apontar para PostgreSQL.")
    if url.database != expected:
        raise RuntimeError("CP045_DATABASE_URL aponta para banco diferente do esperado.")
    if url.username != "cp045_operador":
        raise RuntimeError("CP045_DATABASE_URL deve utilizar cp045_operador.")
    if url.drivername in ("postgres", "postgresql"):
        url = url.set(drivername="postgresql+psycopg")
    if url.drivername != "postgresql+psycopg":
        raise RuntimeError("CP045 exige psycopg 3.")

    mode = (connection_mode or os.getenv("CP045_CONNECTION_MODE", "")).strip().lower()
    loopback = {"127.0.0.1", "localhost", "::1"}
    if not mode and _enabled("ED01_HOMOLOGACAO") and expected.startswith("achetece_cp045_") and url.host in loopback:
        mode = "loopback-test"
    if mode not in {"render-internal", "external-verify-full", "loopback-test"}:
        raise RuntimeError("CP045_CONNECTION_MODE ausente/invalido: use render-internal ou external-verify-full.")

    query = dict(url.query)
    sslmode = query.get("sslmode")
    if isinstance(sslmode, (tuple, list)):
        if len(sslmode) != 1: raise RuntimeError("sslmode deve ter um unico valor.")
        sslmode = sslmode[0]
    sslmode = str(sslmode).strip().lower() if sslmode is not None else ""

    if mode == "render-internal":
        if sslmode and sslmode != "require":
            raise RuntimeError("Render internal exige sslmode=require; verify-full nao e compativel com certificado autoassinado.")
        if query.get("sslrootcert"):
            raise RuntimeError("Nao configure sslrootcert na conexao interna Render.")
        query["sslmode"] = "require"

    elif mode == "external-verify-full":
        if sslmode and sslmode != "verify-full":
            raise RuntimeError("Conexao externa exige sslmode=verify-full; modo mais fraco recusado.")
        query["sslmode"] = "verify-full"
        rootcert = str(query.get("sslrootcert") or os.getenv("CP045_SSLROOTCERT", "system")).strip()
        if not rootcert:
            raise RuntimeError("CP045_SSLROOTCERT vazio.")
        if rootcert.lower() == "system":
            try:
                from psycopg import pq
                version = int(pq.version())
            except Exception as exc:
                raise RuntimeError("Nao foi possivel verificar libpq para sslrootcert=system.") from exc
            if version < 160000:
                raise RuntimeError("sslrootcert=system exige libpq 16+; informe um arquivo CA confiavel.")
            query["sslrootcert"] = "system"
        else:
            if not os.path.isfile(rootcert):
                raise RuntimeError("CP045_SSLROOTCERT nao aponta para arquivo existente.")
            query["sslrootcert"] = rootcert

    else:
        if not _enabled("ED01_HOMOLOGACAO"):
            raise RuntimeError("loopback-test permitido somente com ED01_HOMOLOGACAO=true.")
        if not expected.startswith("achetece_cp045_") or url.host not in loopback:
            raise RuntimeError("loopback-test exige banco achetece_cp045_* e host local.")
        if sslmode and sslmode != "disable":
            raise RuntimeError("loopback-test exige sslmode=disable no PostgreSQL descartavel.")
        if query.get("sslrootcert"):
            raise RuntimeError("loopback-test nao aceita CA.")
        query["sslmode"] = "disable"

    url = url.set(query=query)
    return create_engine(url, pool_pre_ping=True, pool_recycle=280, pool_timeout=30,
                         connect_args={"connect_timeout": 5})


def install_campaign_admin(app: Any, engine: Any, *, is_admin, csrf_token,
                           validate_csrf, actor, expected_database: str | None = None):
    """Register the protected admin UI/API only after all production checks pass."""
    from flask import Blueprint, abort, current_app, render_template
    from cp043_integration import register_campaign_admin

    if app.config.get("CP_CAMPAIGNS_ADMIN_ENABLED") is not True:
        return None
    if app.config.get("CP_ADMIN_LOGIN_CSRF_READY") is not True:
        raise RuntimeError("Login administrativo sem proteção CSRF homologada.")
    secret = app.config.get("SECRET_KEY")
    if not isinstance(secret, str) or len(secret) < 32 or secret == "dev-key-unsafe":
        raise RuntimeError("Chave de sessão forte obrigatória para habilitar campanhas.")

    identity = validate_production_config(engine, expected_database)
    app.config["CP045_DATABASE_IDENTITY"] = identity["database"]

    def authorized():
        if current_app.config.get("CP_CAMPAIGNS_ADMIN_ENABLED") is not True:
            abort(404)
        return bool(is_admin())

    repository = register_campaign_admin(
        app, engine, is_admin=authorized, csrf_token=csrf_token,
        validate_csrf=validate_csrf, actor=actor,
    )
    bp = Blueprint("cp045_pages", __name__, url_prefix="/admin/campanhas")

    @bp.get("")
    def index():
        if not authorized():
            abort(403)
        return render_template("cp_admin_campanhas.html", csrf_token=csrf_token())

    @bp.after_request
    def private(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    app.register_blueprint(bp)
    app.config["CP045_REGISTERED_BLUEPRINTS"] = tuple(app.blueprints.keys())
    return repository
