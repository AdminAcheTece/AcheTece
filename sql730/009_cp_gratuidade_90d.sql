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
