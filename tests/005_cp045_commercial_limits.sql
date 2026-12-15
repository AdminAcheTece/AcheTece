-- Disposable PostgreSQL only. Check the SQL boundary without Flask.
BEGIN;
DO $$
DECLARE
    cid bigint;
    field_name text;
    invalid record;
BEGIN
    cid := public.cp_admin_save(NULL, 'Teste 01', '', 30, 6, 3700, NULL, NULL, 'test');
    FOR invalid IN SELECT * FROM (VALUES
        (10, 6, 10000000, 'cp045_mensalidade'),
        (10001, 6, 3700, 'cp045_vagas'),
        (30, 61, 3700, 'cp045_meses')
    ) AS cases(vagas, meses, cents, expected)
    LOOP
        BEGIN
            UPDATE public.campanhas_promocionais SET limite_vagas=invalid.vagas,
                meses_gratis=invalid.meses, mensalidade_centavos=invalid.cents WHERE id=cid;
            RAISE EXCEPTION 'Expected constraint %', invalid.expected;
        EXCEPTION WHEN check_violation THEN
            GET STACKED DIAGNOSTICS field_name = CONSTRAINT_NAME;
            IF field_name IS DISTINCT FROM invalid.expected THEN RAISE; END IF;
        END;
    END LOOP;
    BEGIN
        PERFORM public.cp_admin_save(cid, 'Alterada', '', 10, 6, 10000000, NULL, NULL, 'test');
        RAISE EXCEPTION 'Price over cap accepted by cp_admin_save';
    EXCEPTION WHEN check_violation THEN
        GET STACKED DIAGNOSTICS field_name = CONSTRAINT_NAME;
        IF field_name IS DISTINCT FROM 'cp045_mensalidade' THEN RAISE; END IF;
    END;
    IF NOT EXISTS (SELECT FROM public.campanhas_promocionais WHERE id=cid AND nome='Teste 01'
        AND status='rascunho' AND limite_vagas=30 AND meses_gratis=6 AND mensalidade_centavos=3700)
        OR (SELECT count(*) FROM public.campanhas_vagas WHERE campanha_id=cid) <> 30
        OR (SELECT count(*) FROM public.campanhas_eventos WHERE campanha_id=cid) <> 1 THEN
        RAISE EXCEPTION 'Rejected edit changed draft, slots or history';
    END IF;
    PERFORM public.cp_admin_save(cid, 'Limite', '', 30, 60, 9999999, NULL, NULL, 'test');
END $$;
ROLLBACK;
