\set ON_ERROR_STOP on
-- CP045-PRD.5B: operational role integration. Run only in the disposable PRD5B database.
BEGIN;

-- Seed a draft using the administrative function as the migration/test principal.
SELECT public.cp_admin_save(
    NULL, 'CP045 PRD5B role test', 'Synthetic operational-role integration test',
    3, 6, 3700, pg_catalog.clock_timestamp() + interval '1 day',
    pg_catalog.clock_timestamp() + interval '2 days', 'cp045-prd5b-test'
) AS campaign_id \gset

SELECT pg_catalog.set_config('cp045.test_campaign_id', :'campaign_id', true);

SET LOCAL ROLE cp045_operador;

-- The operator can edit a draft only through the SECURITY DEFINER entry point.
SELECT public.cp_admin_save(
    :'campaign_id'::bigint, 'CP045 PRD5B role test edited',
    'Synthetic operational-role integration test edited',
    4, 6, 3700, pg_catalog.clock_timestamp() + interval '1 day',
    pg_catalog.clock_timestamp() + interval '2 days', 'cp045-prd5b-test'
) AS edited_campaign_id;

SELECT count(*) >= 1 AS operator_can_read_campaign
FROM public.campanhas_promocionais;

DO $cp045_operator_test$
DECLARE
    v_id bigint := current_setting('cp045.test_campaign_id', true)::bigint;
BEGIN
    IF v_id IS NULL THEN
        RAISE EXCEPTION 'CP045_TEST_FAILURE_CAMPAIGN_ID_MISSING';
    END IF;

    BEGIN
        UPDATE public.campanhas_promocionais SET descricao='direct update' WHERE id=v_id;
        RAISE EXCEPTION 'CP045_TEST_FAILURE_DIRECT_UPDATE_ALLOWED';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'CP045_OPERATOR_DIRECT_UPDATE_BLOCKED_OK';
    END;

    BEGIN
        INSERT INTO public.campanhas_eventos(campanha_id,tipo,origem)
        VALUES(v_id,'direct_insert','admin');
        RAISE EXCEPTION 'CP045_TEST_FAILURE_DIRECT_INSERT_ALLOWED';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'CP045_OPERATOR_DIRECT_INSERT_BLOCKED_OK';
    END;

    BEGIN
        DELETE FROM public.campanhas_promocionais WHERE id=v_id;
        RAISE EXCEPTION 'CP045_TEST_FAILURE_DIRECT_DELETE_ALLOWED';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'CP045_OPERATOR_DIRECT_DELETE_BLOCKED_OK';
    END;

    BEGIN
        PERFORM public.cp043_expire_reservations(10);
        RAISE EXCEPTION 'CP045_TEST_FAILURE_EXPIRY_EXECUTE_ALLOWED';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'CP045_OPERATOR_EXPIRY_EXECUTE_BLOCKED_OK';
    END;

    BEGIN
        PERFORM public.cp_proteger_termos();
        RAISE EXCEPTION 'CP045_TEST_FAILURE_TRIGGER_EXECUTE_ALLOWED';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'CP045_OPERATOR_TRIGGER_EXECUTE_BLOCKED_OK';
    END;

    BEGIN
        CREATE TEMP TABLE cp045_operator_temp_probe(id integer);
        RAISE EXCEPTION 'CP045_TEST_FAILURE_TEMP_CREATE_ALLOWED';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'CP045_OPERATOR_TEMP_CREATE_BLOCKED_OK';
    END;
END;
$cp045_operator_test$;

RESET ROLE;
-- Simulate a pre-existing scheduled state using the disposable test administrator.
UPDATE public.campanhas_promocionais SET status='programada' WHERE id=:'campaign_id'::bigint;
SET LOCAL ROLE cp045_operador;
SELECT public.cp_admin_transition(:'campaign_id'::bigint, 'suspender', 'cp045-prd5b-test', true) AS suspended_status;
SELECT public.cp_admin_transition(:'campaign_id'::bigint, 'encerrar', 'cp045-prd5b-test', true) AS closed_status;
RESET ROLE;
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.campanhas_promocionais WHERE id = current_setting('cp045.test_campaign_id')::bigint AND status='encerrada') THEN
        RAISE EXCEPTION 'CP045_TEST_FAILURE_ADMIN_TRANSITION_NOT_PERSISTED';
    END IF;
END $$;
SELECT status='encerrada' AS admin_transition_persisted
FROM public.campanhas_promocionais WHERE id=:'campaign_id'::bigint;
ROLLBACK;

\echo CP045_PRD5B_OPERATIONAL_ROLE_TESTS_OK
