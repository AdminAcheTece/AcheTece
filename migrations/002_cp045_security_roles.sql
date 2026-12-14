-- AcheTece CP045-PRD.5B | security release 002
-- Creates a non-login SECURITY DEFINER owner and a dedicated least-privilege login.
-- The operator password is intentionally set out-of-band with psql \password.
BEGIN;
SET LOCAL search_path = pg_catalog, public;
DO $$
BEGIN
    IF to_regclass('public.cp045_schema_migrations') IS NULL
       OR NOT EXISTS (SELECT 1 FROM public.cp045_schema_migrations WHERE version='001_cp045_campaigns_schema') THEN
        RAISE EXCEPTION 'CP045 schema release 001 must be applied first';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cp045_schema_migrations WHERE version='002_cp045_least_privilege_security') THEN
        RAISE EXCEPTION 'CP045 security release 002 already recorded; refusing to run twice';
    END IF;
    IF to_regclass('public.empresa') IS NULL THEN
        RAISE EXCEPTION 'Required public.empresa table is missing';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='empresa' AND column_name='id')
       OR NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='empresa' AND column_name='nome')
       OR NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='empresa' AND column_name='apelido') THEN
        RAISE EXCEPTION 'public.empresa does not have the CP045-required id, nome and apelido columns';
    END IF;
END $$;

DO $$
DECLARE v_owner pg_roles%ROWTYPE; v_operator pg_roles%ROWTYPE; v_migrator pg_roles%ROWTYPE;
BEGIN
    SELECT * INTO v_migrator FROM pg_roles WHERE rolname=current_user;
    IF NOT (v_migrator.rolsuper OR v_migrator.rolcreaterole) THEN
        RAISE EXCEPTION 'CP045 security migration requires a controlled role administrator (CREATEROLE)';
    END IF;
    IF NOT (v_migrator.rolsuper OR pg_has_role(current_user,
        (SELECT datdba FROM pg_database WHERE datname=current_database()), 'MEMBER')) THEN
        RAISE EXCEPTION 'CP045 security migration must run as the database owner or superuser';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='cp045_owner') THEN
        EXECUTE 'CREATE ROLE cp045_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='cp045_operador') THEN
        EXECUTE 'CREATE ROLE cp045_operador LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS';
    END IF;
    SELECT * INTO v_owner FROM pg_roles WHERE rolname='cp045_owner';
    SELECT * INTO v_operator FROM pg_roles WHERE rolname='cp045_operador';
    IF v_owner.rolcanlogin OR v_owner.rolsuper OR v_owner.rolcreatedb OR v_owner.rolcreaterole
       OR v_owner.rolinherit OR v_owner.rolreplication OR v_owner.rolbypassrls THEN
        RAISE EXCEPTION 'Existing cp045_owner role is not least-privilege; manual review required';
    END IF;
    IF NOT v_operator.rolcanlogin OR v_operator.rolsuper OR v_operator.rolcreatedb OR v_operator.rolcreaterole
       OR v_operator.rolinherit OR v_operator.rolreplication OR v_operator.rolbypassrls THEN
        RAISE EXCEPTION 'Existing cp045_operador role is not least-privilege; manual review required';
    END IF;
END $$;
-- PostgreSQL grants the creator ADMIN only through the bootstrap role (OID 10).
-- Reject inherited privileges, SET ROLE, outgoing edges and all other principals.
DO $$ BEGIN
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

GRANT USAGE ON SCHEMA public TO cp045_owner, cp045_operador;
REVOKE CREATE ON SCHEMA public FROM cp045_operador;
DO $$ BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO cp045_operador', current_database());
    EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM cp045_operador, cp045_owner', current_database());
END $$;

-- The definer role receives only the table rights required by cp_admin_save/transition.
GRANT SELECT, INSERT, UPDATE ON TABLE public.campanhas_promocionais TO cp045_owner;
GRANT SELECT, INSERT, DELETE ON TABLE public.campanhas_vagas TO cp045_owner;
GRANT SELECT ON TABLE public.campanhas_adesoes TO cp045_owner;
GRANT INSERT ON TABLE public.campanhas_eventos TO cp045_owner;

DO $$
DECLARE v_seq text;
BEGIN
    v_seq := pg_get_serial_sequence('public.campanhas_promocionais','id');
    IF v_seq IS NULL THEN RAISE EXCEPTION 'Campaign identity sequence missing'; END IF;
    EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE %s TO cp045_owner', v_seq::regclass);
    v_seq := pg_get_serial_sequence('public.campanhas_eventos','id');
    IF v_seq IS NULL THEN RAISE EXCEPTION 'Campaign event identity sequence missing'; END IF;
    EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE %s TO cp045_owner', v_seq::regclass);
END $$;

-- The runtime operator has read-only access to the exact tables used by the panel.
REVOKE ALL ON TABLE public.campanhas_promocionais, public.campanhas_vagas,
    public.campanhas_adesoes, public.campanhas_eventos, public.campanhas_notificacoes
    FROM PUBLIC, cp045_operador;
GRANT SELECT ON TABLE public.campanhas_promocionais, public.campanhas_adesoes,
    public.campanhas_eventos TO cp045_operador;
REVOKE ALL ON TABLE public.empresa FROM cp045_operador;
GRANT SELECT (id, nome, apelido) ON public.empresa TO cp045_operador;

-- No CP045 function is callable by PUBLIC. Grant only the two admin entry points.
REVOKE ALL ON FUNCTION public.cp_admin_save(bigint,text,text,integer,integer,integer,timestamptz,timestamptz,text) FROM PUBLIC, cp045_operador;
REVOKE ALL ON FUNCTION public.cp_admin_transition(bigint,text,text,boolean) FROM PUBLIC, cp045_operador;
REVOKE ALL ON FUNCTION public.cp_proteger_termos() FROM PUBLIC, cp045_operador;
REVOKE ALL ON FUNCTION public.cp_proteger_adesao() FROM PUBLIC, cp045_operador;
REVOKE ALL ON FUNCTION public.cp043_expire_reservations(integer) FROM PUBLIC, cp045_operador;

-- Set execution modes and fixed search_path while the migration principal still owns the functions.
ALTER FUNCTION public.cp_admin_save(bigint,text,text,integer,integer,integer,timestamptz,timestamptz,text) SECURITY DEFINER;
ALTER FUNCTION public.cp_admin_transition(bigint,text,text,boolean) SECURITY DEFINER;
ALTER FUNCTION public.cp_proteger_termos() SECURITY INVOKER;
ALTER FUNCTION public.cp_proteger_adesao() SECURITY INVOKER;
ALTER FUNCTION public.cp043_expire_reservations(integer) SECURITY INVOKER;
ALTER FUNCTION public.cp_admin_save(bigint,text,text,integer,integer,integer,timestamptz,timestamptz,text) SET search_path = pg_catalog, public, pg_temp;
ALTER FUNCTION public.cp_admin_transition(bigint,text,text,boolean) SET search_path = pg_catalog, public, pg_temp;
ALTER FUNCTION public.cp_proteger_termos() SET search_path = pg_catalog, public, pg_temp;
ALTER FUNCTION public.cp_proteger_adesao() SET search_path = pg_catalog, public, pg_temp;
ALTER FUNCTION public.cp043_expire_reservations(integer) SET search_path = pg_catalog, public, pg_temp;
GRANT EXECUTE ON FUNCTION public.cp_admin_save(bigint,text,text,integer,integer,integer,timestamptz,timestamptz,text) TO cp045_operador;
GRANT EXECUTE ON FUNCTION public.cp_admin_transition(bigint,text,text,boolean) TO cp045_operador;

-- Temporarily grant schema CREATE and role membership only for ownership transfer.
GRANT CREATE ON SCHEMA public TO cp045_owner;
GRANT cp045_owner TO CURRENT_USER WITH ADMIN FALSE, INHERIT FALSE, SET TRUE;
ALTER FUNCTION public.cp_admin_save(bigint,text,text,integer,integer,integer,timestamptz,timestamptz,text) OWNER TO cp045_owner;
ALTER FUNCTION public.cp_admin_transition(bigint,text,text,boolean) OWNER TO cp045_owner;
ALTER FUNCTION public.cp_proteger_termos() OWNER TO cp045_owner;
ALTER FUNCTION public.cp_proteger_adesao() OWNER TO cp045_owner;
ALTER FUNCTION public.cp043_expire_reservations(integer) OWNER TO cp045_owner;
REVOKE cp045_owner FROM CURRENT_USER;
REVOKE CREATE ON SCHEMA public FROM cp045_owner;

-- PostgreSQL grants the creator ADMIN only through the bootstrap role (OID 10).
-- Reject inherited privileges, SET ROLE, outgoing edges and all other principals.
DO $$ BEGIN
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

INSERT INTO public.cp045_schema_migrations(version, description)
VALUES ('002_cp045_least_privilege_security', 'Dedicated operator, non-login definer owner and least-privilege grants');
COMMIT;
