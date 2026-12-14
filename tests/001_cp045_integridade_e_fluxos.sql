-- CP045-PRD.3: teste integrado da cadeia CP032 + CP033 + CP042A + CP043.
-- Executar SOMENTE no banco descartavel criado pelo executor PowerShell.
-- Todos os dados de teste deste arquivo sao revertidos ao final.
BEGIN;

DO $cp045_test$
DECLARE
    v_campaign bigint;
    v_campaign2 bigint;
    v_reserved bigint;
    v_provider bigint;
    v_expired bigint;
    v_count integer;
    v_events integer;
    v_slots integer;
    v_status text;
    v_notification bigint;
BEGIN
    -- A. As cinco tabelas e os objetos essenciais precisam existir.
    IF to_regclass('public.campanhas_promocionais') IS NULL
       OR to_regclass('public.campanhas_vagas') IS NULL
       OR to_regclass('public.campanhas_adesoes') IS NULL
       OR to_regclass('public.campanhas_eventos') IS NULL
       OR to_regclass('public.campanhas_notificacoes') IS NULL THEN
        RAISE EXCEPTION 'CP045_A_SCHEMA_TABLES_MISSING';
    END IF;
    IF to_regprocedure('public.cp_admin_save(bigint,text,text,integer,integer,integer,timestamp with time zone,timestamp with time zone,text)') IS NULL
       OR to_regprocedure('public.cp_admin_transition(bigint,text,text,boolean)') IS NULL
       OR to_regprocedure('public.cp_proteger_termos()') IS NULL
       OR to_regprocedure('public.cp_proteger_adesao()') IS NULL
       OR to_regprocedure('public.cp043_expire_reservations(integer)') IS NULL THEN
        RAISE EXCEPTION 'CP045_A_REQUIRED_FUNCTION_MISSING';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid='public.campanhas_promocionais'::regclass AND tgname='cp_termos_guard' AND tgenabled IN ('O','A'))
       OR NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid='public.campanhas_adesoes'::regclass AND tgname='cp_adesao_guard' AND tgenabled IN ('O','A')) THEN
        RAISE EXCEPTION 'CP045_A_REQUIRED_TRIGGER_MISSING_OR_DISABLED';
    END IF;
    IF (SELECT count(*) FROM information_schema.columns WHERE table_schema='public' AND table_name='campanhas_notificacoes'
        AND column_name IN ('id','adesao_id','tipo','programada_em','status','tentativas','enviada_em')) <> 7 THEN
        RAISE EXCEPTION 'CP045_A_NOTIFICATION_COLUMNS_INCOMPLETE';
    END IF;
    IF (SELECT count(*) FROM information_schema.columns WHERE table_schema='public' AND table_name='campanhas_adesoes'
        AND column_name IN ('id','campanha_id','vaga_numero','empresa_id','cnpj','status','reserva_expira_em','mp_assinatura_id','referencia_externa','confirmada_em','gratuidade_inicio_em','gratuidade_fim_em','liberacao_verificada_em','liberacao_motivo')) <> 14 THEN
        RAISE EXCEPTION 'CP045_A_ADHESION_COLUMNS_INCOMPLETE';
    END IF;
    RAISE NOTICE 'CP045_01_FIVE_TABLES_FUNCTIONS_TRIGGERS_AND_REQUIRED_COLUMNS_OK';

    -- B. Cadastro administrativo e geração de vagas/evento.
    v_campaign := public.cp_admin_save(
        NULL, 'CP045 campanha teste principal', 'Campanha ficticia para homologacao isolada',
        4, 6, 3700, pg_catalog.clock_timestamp() - interval '1 hour', NULL,
        'cp045-admin-teste'
    );
    SELECT count(*) INTO v_slots FROM public.campanhas_vagas WHERE campanha_id=v_campaign;
    IF v_slots <> 4 THEN RAISE EXCEPTION 'CP045_B_EXPECTED_4_SLOTS_GOT_%', v_slots; END IF;
    IF NOT EXISTS (SELECT 1 FROM public.campanhas_eventos WHERE campanha_id=v_campaign AND tipo='admin_campanha_criada' AND admin_actor='cp045-admin-teste') THEN
        RAISE EXCEPTION 'CP045_B_ADMIN_CREATE_EVENT_MISSING';
    END IF;
    RAISE NOTICE 'CP045_02_ADMIN_SAVE_CREATES_CAMPAIGN_SLOTS_AND_EVENT_OK';

    -- C. Edicao de rascunho sem adesoes: altera limite e reconcilia vagas.
    PERFORM public.cp_admin_save(
        v_campaign, 'CP045 campanha teste principal editada', 'Descricao atualizada',
        5, 6, 3700, pg_catalog.clock_timestamp() - interval '1 hour', NULL,
        'cp045-admin-teste'
    );
    SELECT count(*) INTO v_slots FROM public.campanhas_vagas WHERE campanha_id=v_campaign;
    IF v_slots <> 5 THEN RAISE EXCEPTION 'CP045_C_EXPECTED_5_SLOTS_GOT_%', v_slots; END IF;
    RAISE NOTICE 'CP045_03_DRAFT_EDIT_REBUILDS_SLOTS_OK';

    -- D. Preparar campanha ativa de teste; ativacao e feita diretamente no fixture,
    -- pois a CP045 atual deliberadamente nao oferece ativacao via interface.
    UPDATE public.campanhas_promocionais SET mp_plano_id='cp045-fake-plan-main', status='ativa' WHERE id=v_campaign;

    -- E. Reserva valida e bloqueio de alteracao dos termos apos historico.
    INSERT INTO public.campanhas_adesoes (
        campanha_id, vaga_numero, empresa_id, cnpj, reserva_expira_em, referencia_externa
    ) VALUES (
        v_campaign, 1, 9901, '11222333000181',
        pg_catalog.clock_timestamp() + interval '30 minutes', 'cp045-main-reservation'
    ) RETURNING id INTO v_reserved;
    BEGIN
        UPDATE public.campanhas_promocionais SET mensalidade_centavos=9999 WHERE id=v_campaign;
        RAISE EXCEPTION 'CP045_E_TERM_MUTATION_WAS_ACCEPTED' USING ERRCODE='P0001';
    EXCEPTION WHEN SQLSTATE '23514' THEN
        NULL;
    END;
    RAISE NOTICE 'CP045_04_RESERVATION_AND_IMMUTABLE_COMMERCIAL_TERMS_OK';

    -- F. Protecao de identidade e exclusao do historico de adesao.
    BEGIN
        UPDATE public.campanhas_adesoes SET empresa_id=9902 WHERE id=v_reserved;
        RAISE EXCEPTION 'CP045_F_IDENTITY_MUTATION_WAS_ACCEPTED' USING ERRCODE='P0001';
    EXCEPTION WHEN SQLSTATE '23514' THEN NULL;
    END;
    BEGIN
        DELETE FROM public.campanhas_adesoes WHERE id=v_reserved;
        RAISE EXCEPTION 'CP045_F_ADHESION_DELETE_WAS_ACCEPTED' USING ERRCODE='P0001';
    EXCEPTION WHEN SQLSTATE '23514' THEN NULL;
    END;
    RAISE NOTICE 'CP045_05_ADHESION_IDENTITY_AND_DELETE_GUARDS_OK';

    -- G. Notificacoes: insercao e unicidade por adesao/tipo.
    INSERT INTO public.campanhas_notificacoes(adesao_id,tipo,programada_em)
    VALUES(v_reserved,'confirmacao',pg_catalog.clock_timestamp())
    RETURNING id INTO v_notification;
    BEGIN
        INSERT INTO public.campanhas_notificacoes(adesao_id,tipo,programada_em)
        VALUES(v_reserved,'confirmacao',pg_catalog.clock_timestamp());
        RAISE EXCEPTION 'CP045_G_DUPLICATE_NOTIFICATION_WAS_ACCEPTED' USING ERRCODE='P0001';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    RAISE NOTICE 'CP045_06_NOTIFICATION_INSERT_AND_UNIQUENESS_OK';

    -- H. Transicao administrativa validada e encerramento irreversivel.
    v_status := public.cp_admin_transition(v_campaign,'suspender','cp045-admin-teste',true);
    IF v_status <> 'suspensa' THEN RAISE EXCEPTION 'CP045_H_SUSPEND_FAILED'; END IF;
    v_status := public.cp_admin_transition(v_campaign,'encerrar','cp045-admin-teste',true);
    IF v_status <> 'encerrada' THEN RAISE EXCEPTION 'CP045_H_CLOSE_FAILED'; END IF;
    BEGIN
        UPDATE public.campanhas_promocionais SET status='ativa' WHERE id=v_campaign;
        RAISE EXCEPTION 'CP045_H_CLOSED_CAMPAIGN_REOPENED' USING ERRCODE='P0001';
    EXCEPTION WHEN SQLSTATE '23514' THEN NULL;
    END;
    RAISE NOTICE 'CP045_07_ADMIN_TRANSITIONS_AND_CLOSED_GUARD_OK';

    -- I. Campanha independente para exercitar expiracao e preservacao de tentativa no provedor.
    v_campaign2 := public.cp_admin_save(
        NULL, 'CP045 campanha teste expiracao', 'Fixture de expiracao',
        3, 6, 3700, pg_catalog.clock_timestamp() - interval '1 hour', NULL,
        'cp045-admin-teste'
    );
    UPDATE public.campanhas_promocionais SET mp_plano_id='cp045-fake-plan-expiry', status='ativa' WHERE id=v_campaign2;

    INSERT INTO public.campanhas_adesoes (
        campanha_id,vaga_numero,empresa_id,cnpj,reserva_expira_em,referencia_externa
    ) VALUES (
        v_campaign2,1,9902,'12ABC34501DE35',pg_catalog.clock_timestamp()+interval '1 second','cp045-expired-reservation'
    ) RETURNING id INTO v_expired;

    INSERT INTO public.campanhas_adesoes (
        campanha_id,vaga_numero,empresa_id,cnpj,reserva_expira_em,referencia_externa
    ) VALUES (
        v_campaign2,2,9903,'12ABC34502DE36',pg_catalog.clock_timestamp()+interval '1 second','cp045-provider-reservation'
    ) RETURNING id INTO v_provider;
    UPDATE public.campanhas_adesoes SET status='aguardando_provedor' WHERE id=v_provider;

    PERFORM pg_catalog.pg_sleep(1.2);
    v_count := public.cp043_expire_reservations(100);
    IF v_count <> 1 THEN RAISE EXCEPTION 'CP045_I_EXPECTED_ONE_EXPIRATION_GOT_%',v_count; END IF;
    SELECT status INTO v_status FROM public.campanhas_adesoes WHERE id=v_expired;
    IF v_status <> 'expirada' THEN RAISE EXCEPTION 'CP045_I_RESERVATION_NOT_EXPIRED'; END IF;
    SELECT status INTO v_status FROM public.campanhas_adesoes WHERE id=v_provider;
    IF v_status <> 'aguardando_provedor' THEN RAISE EXCEPTION 'CP045_I_PROVIDER_ATTEMPT_WAS_CHANGED'; END IF;
    SELECT count(*) INTO v_events FROM public.campanhas_eventos
     WHERE adesao_id=v_expired AND tipo='reserva_expirada_prazo'
       AND chave_idempotencia='cp043:reserva-expirada:'||v_expired::text;
    IF v_events <> 1 THEN RAISE EXCEPTION 'CP045_I_EXPIRATION_EVENT_MISSING_OR_DUPLICATED'; END IF;
    IF public.cp043_expire_reservations(100) <> 0 THEN RAISE EXCEPTION 'CP045_I_SECOND_RUN_NOT_IDEMPOTENT'; END IF;
    BEGIN
        PERFORM public.cp043_expire_reservations(0);
        RAISE EXCEPTION 'CP045_I_INVALID_BATCH_ACCEPTED' USING ERRCODE='P0001';
    EXCEPTION WHEN SQLSTATE '22023' THEN NULL;
    END;
    RAISE NOTICE 'CP045_08_EXPIRATION_IDEMPOTENCY_AND_PROVIDER_PRESERVATION_OK';

    -- J. Uma reserva ainda vigente nao pode ser expirada manualmente.
    BEGIN
        UPDATE public.campanhas_adesoes SET status='expirada' WHERE id=v_reserved;
        RAISE EXCEPTION 'CP045_J_EARLY_EXPIRATION_ACCEPTED' USING ERRCODE='P0001';
    EXCEPTION WHEN SQLSTATE '23514' THEN NULL;
    END;
    RAISE NOTICE 'CP045_09_EARLY_EXPIRATION_BLOCKED_OK';

    -- K. Limite comercial e confirmacao explicita da transicao administrativa.
    BEGIN
        PERFORM public.cp_admin_transition(v_campaign2,'encerrar','cp045-admin-teste',false);
        RAISE EXCEPTION 'CP045_K_UNCONFIRMED_TRANSITION_ACCEPTED' USING ERRCODE='P0001';
    EXCEPTION WHEN SQLSTATE '22023' THEN NULL;
    END;
    RAISE NOTICE 'CP045_10_UNCONFIRMED_ADMIN_TRANSITION_BLOCKED_OK';
END;
$cp045_test$;

ROLLBACK;
