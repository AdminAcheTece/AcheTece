\set ON_ERROR_STOP on
-- CP045-PRD.7.2: regression checks in the disposable PostgreSQL 18 CI database.
DO $cp045_prd72$
DECLARE
    v_operator oid;
    v_owner oid;
BEGIN
    SELECT oid INTO v_operator FROM pg_catalog.pg_roles WHERE rolname='cp045_operador';
    SELECT oid INTO v_owner FROM pg_catalog.pg_roles WHERE rolname='cp045_owner';
    IF v_operator IS NULL OR v_owner IS NULL THEN
        RAISE EXCEPTION 'CP045_PRD72_REQUIRED_ROLES_MISSING';
    END IF;

    IF EXISTS (SELECT 1 FROM pg_catalog.pg_auth_members
               WHERE member IN (v_operator, v_owner) OR (roleid IN (v_operator, v_owner) AND NOT (
                   grantor = 10 AND admin_option AND NOT inherit_option AND NOT set_option
                   AND member = (SELECT datdba FROM pg_database WHERE datname=current_database())
                   AND member IN (SELECT oid FROM pg_roles WHERE rolcreaterole AND NOT rolsuper)
               ))) THEN
        RAISE EXCEPTION 'CP045_PRD72_UNEXPECTED_ROLE_MEMBERSHIP';
    END IF;

    -- The shared database TEMPORARY baseline must remain available to unrelated roles.
    IF NOT has_database_privilege('achetece_ci_app', current_database(), 'TEMP') THEN
        RAISE EXCEPTION 'CP045_PRD72_DATABASE_PUBLIC_TEMP_BASELINE_CHANGED';
    END IF;

    -- PostgreSQL 18's default public-schema baseline must not be broadened or revoked globally.
    IF has_schema_privilege('achetece_ci_app', 'public', 'CREATE') THEN
        RAISE EXCEPTION 'CP045_PRD72_PUBLIC_SCHEMA_CREATE_BASELINE_CHANGED';
    END IF;
    IF has_schema_privilege('cp045_operador', 'public', 'CREATE') THEN
        RAISE EXCEPTION 'CP045_PRD72_OPERATOR_CAN_CREATE_IN_PUBLIC';
    END IF;

    IF has_table_privilege('cp045_operador', 'public.campanhas_promocionais', 'UPDATE')
       OR has_table_privilege('cp045_operador', 'public.campanhas_promocionais', 'DELETE')
       OR has_table_privilege('cp045_operador', 'public.campanhas_adesoes', 'INSERT')
       OR has_table_privilege('cp045_operador', 'public.campanhas_adesoes', 'UPDATE')
       OR has_table_privilege('cp045_operador', 'public.campanhas_eventos', 'INSERT') THEN
        RAISE EXCEPTION 'CP045_PRD72_OPERATOR_HAS_DIRECT_WRITE_PRIVILEGES';
    END IF;

    IF has_sequence_privilege('cp045_operador', pg_get_serial_sequence('public.campanhas_promocionais','id'), 'USAGE')
       OR has_sequence_privilege('cp045_operador', pg_get_serial_sequence('public.campanhas_promocionais','id'), 'SELECT')
       OR has_sequence_privilege('cp045_operador', pg_get_serial_sequence('public.campanhas_promocionais','id'), 'UPDATE')
       OR has_sequence_privilege('cp045_operador', pg_get_serial_sequence('public.campanhas_eventos','id'), 'USAGE')
       OR has_sequence_privilege('cp045_operador', pg_get_serial_sequence('public.campanhas_eventos','id'), 'SELECT')
       OR has_sequence_privilege('cp045_operador', pg_get_serial_sequence('public.campanhas_eventos','id'), 'UPDATE')
       OR has_sequence_privilege('cp045_operador', pg_get_serial_sequence('public.campanhas_adesoes','id'), 'USAGE')
       OR has_sequence_privilege('cp045_operador', pg_get_serial_sequence('public.campanhas_adesoes','id'), 'SELECT')
       OR has_sequence_privilege('cp045_operador', pg_get_serial_sequence('public.campanhas_adesoes','id'), 'UPDATE')
       OR has_sequence_privilege('cp045_operador', pg_get_serial_sequence('public.campanhas_notificacoes','id'), 'USAGE')
       OR has_sequence_privilege('cp045_operador', pg_get_serial_sequence('public.campanhas_notificacoes','id'), 'SELECT')
       OR has_sequence_privilege('cp045_operador', pg_get_serial_sequence('public.campanhas_notificacoes','id'), 'UPDATE') THEN
        RAISE EXCEPTION 'CP045_PRD72_OPERATOR_HAS_SEQUENCE_PRIVILEGES';
    END IF;

    IF NOT has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_promocionais','id'), 'USAGE')
       OR NOT has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_promocionais','id'), 'SELECT')
       OR NOT has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_eventos','id'), 'USAGE')
       OR NOT has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_eventos','id'), 'SELECT') THEN
        RAISE EXCEPTION 'CP045_PRD72_OWNER_MISSING_REQUIRED_SEQUENCE_PRIVILEGES';
    END IF;

    IF has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_promocionais','id'), 'UPDATE')
       OR has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_eventos','id'), 'UPDATE')
       OR has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_adesoes','id'), 'USAGE')
       OR has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_adesoes','id'), 'SELECT')
       OR has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_adesoes','id'), 'UPDATE')
       OR has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_notificacoes','id'), 'USAGE')
       OR has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_notificacoes','id'), 'SELECT')
       OR has_sequence_privilege('cp045_owner', pg_get_serial_sequence('public.campanhas_notificacoes','id'), 'UPDATE') THEN
        RAISE EXCEPTION 'CP045_PRD72_OWNER_HAS_EXCESS_SEQUENCE_PRIVILEGES';
    END IF;
END;
$cp045_prd72$;

\echo CP045_PRD72_SECURITY_REGRESSION_OK
