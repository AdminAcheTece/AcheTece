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
