-- CP045-PRD.7.1 | privilege hardening release 003
-- CP045 object grants only; shared database/schema PUBLIC privileges are preserved.
BEGIN;
SET LOCAL search_path = pg_catalog, public;
DO $$
DECLARE v_migrator pg_roles%ROWTYPE;
BEGIN
    IF to_regclass('public.cp045_schema_migrations') IS NULL
       OR NOT EXISTS (SELECT 1 FROM public.cp045_schema_migrations
                      WHERE version='002_cp045_least_privilege_security') THEN
        RAISE EXCEPTION 'CP045 release 002 must be applied first';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cp045_schema_migrations
               WHERE version='003_cp045_privilege_hardening') THEN
        RAISE EXCEPTION 'CP045 release 003 already recorded; refusing to run twice';
    END IF;
    SELECT * INTO v_migrator FROM pg_roles WHERE rolname=current_user;
    IF NOT (v_migrator.rolsuper OR pg_has_role(
        current_user, (SELECT datdba FROM pg_database WHERE datname=current_database()), 'MEMBER')) THEN
        RAISE EXCEPTION 'CP045 release 003 must run as database owner or superuser';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='cp045_owner')
       OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='cp045_operador') THEN
        RAISE EXCEPTION 'CP045 roles missing; apply release 002 first';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_auth_members
        WHERE member IN (SELECT oid FROM pg_roles WHERE rolname IN ('cp045_owner','cp045_operador'))
           OR (roleid IN (SELECT oid FROM pg_roles WHERE rolname IN ('cp045_owner','cp045_operador')) AND NOT (
                   grantor = 10 AND admin_option AND NOT inherit_option AND NOT set_option
                   AND member = (SELECT datdba FROM pg_database WHERE datname=current_database())
                   AND member IN (SELECT oid FROM pg_roles WHERE rolcreaterole AND NOT rolsuper)
               ))) THEN
        RAISE EXCEPTION 'CP045 role memberships require manual reconciliation';
    END IF;
END $$;

REVOKE CREATE ON SCHEMA public FROM cp045_operador, cp045_owner;
DO $$ BEGIN
    EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM cp045_operador, cp045_owner', current_database());
END $$;

REVOKE ALL ON TABLE public.campanhas_promocionais, public.campanhas_vagas,
    public.campanhas_adesoes, public.campanhas_eventos, public.campanhas_notificacoes
    FROM PUBLIC, cp045_operador, cp045_owner;

GRANT SELECT, INSERT, UPDATE ON TABLE public.campanhas_promocionais TO cp045_owner;
GRANT SELECT, INSERT, DELETE ON TABLE public.campanhas_vagas TO cp045_owner;
GRANT SELECT ON TABLE public.campanhas_adesoes TO cp045_owner;
GRANT INSERT ON TABLE public.campanhas_eventos TO cp045_owner;

GRANT SELECT ON TABLE public.campanhas_promocionais, public.campanhas_adesoes,
    public.campanhas_eventos TO cp045_operador;
REVOKE ALL ON TABLE public.empresa FROM cp045_operador;
GRANT SELECT (id, nome, apelido) ON public.empresa TO cp045_operador;

DO $$
DECLARE v_seq text;
BEGIN
    v_seq := pg_get_serial_sequence('public.campanhas_promocionais','id');
    IF v_seq IS NULL THEN RAISE EXCEPTION 'Campaign sequence missing'; END IF;
    EXECUTE format('REVOKE ALL ON SEQUENCE %s FROM PUBLIC, cp045_operador, cp045_owner', v_seq::regclass);
    EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE %s TO cp045_owner', v_seq::regclass);
    v_seq := pg_get_serial_sequence('public.campanhas_eventos','id');
    IF v_seq IS NULL THEN RAISE EXCEPTION 'Campaign event sequence missing'; END IF;
    EXECUTE format('REVOKE ALL ON SEQUENCE %s FROM PUBLIC, cp045_operador, cp045_owner', v_seq::regclass);
    EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE %s TO cp045_owner', v_seq::regclass);

    v_seq := pg_get_serial_sequence('public.campanhas_adesoes','id');
    IF v_seq IS NULL THEN RAISE EXCEPTION 'Adhesion sequence missing'; END IF;
    EXECUTE format('REVOKE ALL ON SEQUENCE %s FROM PUBLIC, cp045_operador, cp045_owner', v_seq::regclass);

    v_seq := pg_get_serial_sequence('public.campanhas_notificacoes','id');
    IF v_seq IS NULL THEN RAISE EXCEPTION 'Notification sequence missing'; END IF;
    EXECUTE format('REVOKE ALL ON SEQUENCE %s FROM PUBLIC, cp045_operador, cp045_owner', v_seq::regclass);
END $$;

INSERT INTO public.cp045_schema_migrations(version, description)
VALUES ('003_cp045_privilege_hardening',
        'Restrict CP045 objects while preserving shared database and schema PUBLIC privileges');
COMMIT;
