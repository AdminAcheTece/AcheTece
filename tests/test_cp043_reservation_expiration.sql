-- CP-04.3A: disposable PostgreSQL integration test. All fixture rows roll back.
BEGIN;

-- Fixture compatível com a tabela real public.empresa criada pelo ORM AcheTece.
-- No snapshot integrado, nome/email/senha/plano são NOT NULL; não presumir
-- que uma tabela existente tenha somente as três colunas mínimas.
CREATE TABLE IF NOT EXISTS public.empresa (
    id integer PRIMARY KEY,
    user_id integer,
    foto_url varchar(255),
    plano varchar(10) NOT NULL DEFAULT 'mensal',
    nome varchar(100) NOT NULL UNIQUE,
    apelido varchar(50) UNIQUE,
    email varchar(100) NOT NULL UNIQUE,
    senha varchar(200) NOT NULL,
    status_pagamento varchar(20) DEFAULT 'pendente'
);
INSERT INTO public.empresa (id, nome, apelido, email, senha, plano)
VALUES
    (9901, 'Malharia fictícia CP043 9901', 'CP043-9901', 'cp043-9901@example.invalid', 'somente-teste-local', 'mensal'),
    (9902, 'Malharia fictícia CP043 9902', 'CP043-9902', 'cp043-9902@example.invalid', 'somente-teste-local', 'mensal'),
    (9903, 'Malharia fictícia CP043 9903', 'CP043-9903', 'cp043-9903@example.invalid', 'somente-teste-local', 'mensal')
ON CONFLICT (id) DO NOTHING;

DO $test$
DECLARE
    campaign_id bigint;
    expired_id bigint;
    active_id bigint;
    provider_id bigint;
    expired_count integer;
    occupied_count integer;
    event_count integer;
BEGIN
    campaign_id := public.cp_admin_save(
        NULL,
        'CP043 teste expiração',
        'Campanha inteiramente fictícia para teste local',
        3,
        6,
        3700,
        pg_catalog.clock_timestamp() - interval '1 hour',
        NULL,
        'cp043-teste-local'
    );

    UPDATE public.campanhas_promocionais
       SET mp_plano_id = 'cp043-fake-plan'
     WHERE id = campaign_id;

    UPDATE public.campanhas_promocionais
       SET status = 'ativa'
     WHERE id = campaign_id;

    INSERT INTO public.campanhas_adesoes (
        campanha_id, vaga_numero, empresa_id, cnpj,
        reserva_expira_em, referencia_externa
    ) VALUES (
        campaign_id, 1, 9901, '11222333000181',
        pg_catalog.clock_timestamp() + interval '1 second', 'cp043-expired-reservation'
    ) RETURNING id INTO expired_id;

    INSERT INTO public.campanhas_adesoes (
        campanha_id, vaga_numero, empresa_id, cnpj,
        reserva_expira_em, referencia_externa
    ) VALUES (
        campaign_id, 2, 9902, '12ABC34501DE35',
        pg_catalog.clock_timestamp() + interval '30 minutes', 'cp043-active-reservation'
    ) RETURNING id INTO active_id;

    INSERT INTO public.campanhas_adesoes (
        campanha_id, vaga_numero, empresa_id, cnpj,
        reserva_expira_em, referencia_externa
    ) VALUES (
        campaign_id, 3, 9903, '12ABC34502DE36',
        pg_catalog.clock_timestamp() + interval '1 second', 'cp043-provider-attempt'
    ) RETURNING id INTO provider_id;

    UPDATE public.campanhas_adesoes
       SET status = 'aguardando_provedor'
     WHERE id = provider_id;

    PERFORM pg_catalog.pg_sleep(1.2);

    expired_count := public.cp043_expire_reservations(100);
    IF expired_count <> 1 THEN
        RAISE EXCEPTION 'Expected one expired reservation, got %', expired_count;
    END IF;

    IF (SELECT status FROM public.campanhas_adesoes WHERE id = expired_id) <> 'expirada' THEN
        RAISE EXCEPTION 'Expired reservation did not transition to expirada';
    END IF;

    IF (SELECT status FROM public.campanhas_adesoes WHERE id = active_id) <> 'reservada' THEN
        RAISE EXCEPTION 'Unexpired reservation was modified';
    END IF;

    IF (SELECT status FROM public.campanhas_adesoes WHERE id = provider_id) <> 'aguardando_provedor' THEN
        RAISE EXCEPTION 'Provider attempt must remain awaiting provider';
    END IF;

    event_count := (
        SELECT count(*)::integer
        FROM public.campanhas_eventos
        WHERE adesao_id = expired_id
          AND tipo = 'reserva_expirada_prazo'
          AND origem = 'sistema'
          AND chave_idempotencia = 'cp043:reserva-expirada:' || expired_id::text
    );
    IF event_count <> 1 THEN
        RAISE EXCEPTION 'Expected exactly one idempotent expiry event, got %', event_count;
    END IF;

    expired_count := public.cp043_expire_reservations(100);
    IF expired_count <> 0 THEN
        RAISE EXCEPTION 'Second run must be idempotent; got %', expired_count;
    END IF;

    event_count := (
        SELECT count(*)::integer
        FROM public.campanhas_eventos
        WHERE adesao_id = expired_id AND tipo = 'reserva_expirada_prazo'
    );
    IF event_count <> 1 THEN
        RAISE EXCEPTION 'Duplicate expiry event created';
    END IF;

    occupied_count := (
        SELECT count(*)::integer
        FROM public.campanhas_adesoes
        WHERE campanha_id = campaign_id
          AND (confirmada_em IS NOT NULL OR status IN ('reservada','aguardando_provedor','reconciliacao'))
    );
    IF occupied_count <> 2 THEN
        RAISE EXCEPTION 'Expected two occupied slots after expiry, got %', occupied_count;
    END IF;

    BEGIN
        PERFORM public.cp043_expire_reservations(0);
        RAISE EXCEPTION 'Invalid batch size was accepted';
    EXCEPTION WHEN SQLSTATE '22023' THEN
        NULL;
    END;

    RAISE NOTICE 'CP043_01_EXPIRED_RESERVATION_RELEASED_OK';
    RAISE NOTICE 'CP043_02_ACTIVE_RESERVATION_PRESERVED_OK';
    RAISE NOTICE 'CP043_03_PROVIDER_ATTEMPT_PRESERVED_OK';
    RAISE NOTICE 'CP043_04_AUDIT_EVENT_IDEMPOTENT_OK';
    RAISE NOTICE 'CP043_05_SECOND_RUN_NO_DUPLICATE_OK';
    RAISE NOTICE 'CP043_06_OCCUPIED_SLOTS_RECONCILED_OK';
    RAISE NOTICE 'CP043_07_BATCH_LIMIT_VALIDATED_OK';
END;
$test$;

ROLLBACK;
