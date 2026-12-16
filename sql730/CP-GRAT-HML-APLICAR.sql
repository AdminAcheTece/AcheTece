-- CP-GRAT HML — pacote consolidado de migrações 009, 010 e 011.
-- Seguro para execução repetida: cada etapa é aditiva e valida o nome exato do banco.
-- Execute somente em achetece_release_v1_test.
-- As migrações individuais também estão versionadas ao lado deste arquivo.

-- CP-GRAT.01 — período promocional de 90 dias para cadastros elegíveis.
-- Aditiva e idempotente. Executar somente no banco isolado de homologação.
BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '60s';
SET LOCAL search_path = pg_catalog;

DO $$
BEGIN
    IF current_database() <> 'achetece_release_v1_test' THEN
        RAISE EXCEPTION 'CP-GRAT HML: banco incorreto; esperado achetece_release_v1_test';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.cp045_schema_migrations
        WHERE version = '008_cp045_access'
    ) THEN
        RAISE EXCEPTION 'A migração 008_cp045_access é obrigatória antes da CP-GRAT.01';
    END IF;
END $$;

ALTER TABLE public.empresa
    ADD COLUMN IF NOT EXISTS acesso_gratuito_inicio_em TIMESTAMP WITHOUT TIME ZONE NULL,
    ADD COLUMN IF NOT EXISTS acesso_gratuito_ate TIMESTAMP WITHOUT TIME ZONE NULL,
    ADD COLUMN IF NOT EXISTS acesso_gratuito_concedido_por VARCHAR(80) NULL,
    ADD COLUMN IF NOT EXISTS acesso_gratuito_origem VARCHAR(40) NULL;

CREATE INDEX IF NOT EXISTS ix_empresa_acesso_gratuito_ate
    ON public.empresa (acesso_gratuito_ate);

INSERT INTO public.cp045_schema_migrations(version, description)
VALUES ('009_cp_gratuidade_90d', 'Período promocional de 90 dias após cadastro completo elegível')
ON CONFLICT (version) DO NOTHING;

COMMIT;


-- CP-GRAT.03 — notificações idempotentes de vencimento da gratuidade.
-- Aditiva; executar somente após CP-GRAT.01 no banco isolado.
BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '60s';
SET LOCAL search_path = pg_catalog;

DO $$
BEGIN
    IF current_database() <> 'achetece_release_v1_test' THEN
        RAISE EXCEPTION 'CP-GRAT HML: banco incorreto; esperado achetece_release_v1_test';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.cp045_schema_migrations
        WHERE version = '009_cp_gratuidade_90d'
    ) THEN
        RAISE EXCEPTION 'A migração 009_cp_gratuidade_90d é obrigatória antes da CP-GRAT.03';
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS public.cp_gratuidade_lembrete (
    id BIGSERIAL PRIMARY KEY,
    empresa_id INTEGER NOT NULL REFERENCES public.empresa(id) ON DELETE CASCADE,
    chave VARCHAR(20) NOT NULL,
    titulo VARCHAR(160) NOT NULL,
    mensagem VARCHAR(500) NOT NULL,
    email_status VARCHAR(20) NOT NULL DEFAULT 'pendente',
    email_enviado_em TIMESTAMP WITHOUT TIME ZONE NULL,
    criado_em TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
    CONSTRAINT uq_cp_gratuidade_lembrete_empresa_chave UNIQUE (empresa_id, chave)
);

CREATE INDEX IF NOT EXISTS ix_cp_gratuidade_lembrete_empresa_criado
    ON public.cp_gratuidade_lembrete (empresa_id, criado_em DESC);

CREATE INDEX IF NOT EXISTS ix_cp_gratuidade_lembrete_email_status
    ON public.cp_gratuidade_lembrete (email_status, criado_em);

INSERT INTO public.cp045_schema_migrations(version, description)
VALUES ('010_cp_gratuidade_notificacoes', 'Notificações idempotentes no portal e por e-mail')
ON CONFLICT (version) DO NOTHING;

COMMIT;


-- CP-GRAT.04 — agendamento do início da vigência paga após o período gratuito.
-- Aditiva; mantém a data real de pagamento separada do início de cobertura.
BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '60s';
SET LOCAL search_path = pg_catalog;

DO $$
BEGIN
    IF current_database() <> 'achetece_release_v1_test' THEN
        RAISE EXCEPTION 'CP-GRAT HML: banco incorreto; esperado achetece_release_v1_test';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.cp045_schema_migrations
        WHERE version = '010_cp_gratuidade_notificacoes'
    ) THEN
        RAISE EXCEPTION 'A migração 010_cp_gratuidade_notificacoes é obrigatória antes da CP-GRAT.04';
    END IF;
END $$;

ALTER TABLE public.empresa
    ADD COLUMN IF NOT EXISTS assinatura_inicio_em TIMESTAMP WITHOUT TIME ZONE NULL;

ALTER TABLE public.billing_intent
    ADD COLUMN IF NOT EXISTS scheduled_start_at TIMESTAMP WITHOUT TIME ZONE NULL;

CREATE INDEX IF NOT EXISTS ix_empresa_assinatura_inicio_em
    ON public.empresa (assinatura_inicio_em);

INSERT INTO public.cp045_schema_migrations(version, description)
VALUES ('011_cp_gratuidade_inicio_pago', 'Início futuro da vigência paga e agendamento da primeira cobrança mensal')
ON CONFLICT (version) DO NOTHING;

COMMIT;
