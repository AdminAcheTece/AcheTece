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
